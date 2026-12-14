"""Offline host artifact/import and fixed root launcher tests; no install or cloud calls."""

import hashlib
import ast
import json
import os
import py_compile
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

DIRECTORY = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"
sys.path.insert(0, str(DIRECTORY))
try:
    import prepare_azure_host as preparation
    import install_azure_host as installation
finally:
    sys.path.remove(str(DIRECTORY))


def wheel(directory, name="azure-storage-blob", version="12.30.3", tag="py3-none-any"):
    filename = name.replace("-", "_") + "-" + version + "-" + tag + ".whl"
    path = directory / filename
    metadata = name.replace("-", "_") + "-" + version + ".dist-info/"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(metadata + "METADATA", f"Name: {name}\nVersion: {version}\n")
        archive.writestr(metadata + "WHEEL", "Wheel-Version: 1.0\nTag: " + tag + "\n")
    return path


@pytest.fixture
def bundle(tmp_path):
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    wheel(wheels)
    hashes, lock = preparation.wheel_lock(wheels)
    output = tmp_path / "bundle"
    output.mkdir()
    (output / "wheels").mkdir()
    for path in wheels.iterdir():
        (output / "wheels" / path.name).write_bytes(path.read_bytes())
    sources = {}
    repo = DIRECTORY.parents[1]
    for name in preparation.SOURCES:
        target = output.joinpath("source", *name.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        body = repo.joinpath(*name.split("/")).read_bytes()
        target.write_bytes(body)
        sources[name] = hashlib.sha256(body).hexdigest()
    (output / "requirements.lock").write_bytes(lock.encode())
    manifest = {
        "schema": 1, "release_sha": "a" * 40, "candidate_only": False,
        "runtime": "Ubuntu24.04-Python3.12-x86_64", "source": sources,
        "wheels": hashes, "requirements_sha": hashlib.sha256(lock.encode()).hexdigest(),
    }
    (output / "manifest.json").write_text(json.dumps(manifest))
    return output, manifest


@pytest.mark.skipif(os.name != "posix", reason="Supported host import contract requires native Linux and system tzdata")
def test_verified_bundle_imports_actual_host_source_without_trading_application(bundle):
    output, manifest = bundle
    assert installation.verify_bundle(output, manifest["release_sha"]) == manifest
    subprocess.run([sys.executable, "-I", "-c", (
        f"import sys;sys.path[:0]=[{str(output / 'source')!r},"
        f"{str(output / 'source' / 'deploy' / 'ibkr-docker')!r}];"
        f"sys.path.extend({[p for p in sys.path if (Path(p) / 'azure' / 'storage' / 'blob').is_dir()]!r});"
        "import azure_resume,azure_stop;"
        "assert 'vibe.trading_bot.main' not in sys.modules;"
        "assert 'vibe.trading_bot.brokers.interactive_brokers' not in sys.modules;"
        "assert str(azure_resume.DEPLOY)=='/opt/strategy-lab/deploy/ibkr-docker'"
    )], check=True)


@pytest.mark.parametrize("fault", ["candidate", "revision", "missing", "foreign", "extra", "wheel", "lock", "runtime"])
def test_bundle_refuses_partial_foreign_candidate_or_unlocked_installation(bundle, fault):
    output, manifest = bundle
    if fault in {"candidate", "revision", "runtime"}:
        manifest[{"candidate": "candidate_only", "revision": "release_sha", "runtime": "runtime"}[fault]] = {
            "candidate": True, "revision": "b" * 40, "runtime": "Automation-Python3.10",
        }[fault]
        (output / "manifest.json").write_text(json.dumps(manifest))
    elif fault in {"missing", "foreign"}:
        source = output.joinpath("source", *preparation.SOURCES[0].split("/"))
        if fault == "missing":
            source.unlink()
        else:
            source.write_text("raise RuntimeError('foreign helper')\n")
    elif fault == "extra":
        (output / "source" / "foreign.py").write_text("foreign")
    elif fault == "wheel":
        next((output / "wheels").iterdir()).write_bytes(b"altered")
    else:
        (output / "requirements.lock").write_text("azure-storage-blob\n")
    with pytest.raises((preparation.PreparationBlocked, zipfile.BadZipFile)):
        installation.verify_bundle(output, "a" * 40)


@pytest.mark.parametrize("tag", ["cp312-cp312-win_amd64", "cp311-cp311-manylinux_2_17_x86_64", "py3-none-any"])
def test_wheel_lock_rejects_wrong_host_abi_and_locks_supported_wheels(tmp_path, tag):
    wheel(tmp_path, tag=tag)
    if tag != "py3-none-any":
        with pytest.raises(preparation.PreparationBlocked):
            preparation.wheel_lock(tmp_path)
    else:
        wheel(tmp_path, "requests", "2.34.2")
        hashes, lock = preparation.wheel_lock(tmp_path)
        assert len(hashes) == 2
        assert "requests==2.34.2 --hash=sha256:" in lock
        assert "azure-storage-blob==12.30.3 --hash=sha256:" in lock


def test_fixed_root_wrapper_cannot_accept_path_environment_or_arguments(tmp_path):
    release = Path("/opt/strategy-lab-host/releases") / ("a" * 40)
    wrapper = installation.wrapper(release)
    assert '/usr/bin/env -i ' in wrapper and '-I ' in wrapper
    assert '"$#"' in wrapper and 'exit 2' in wrapper
    assert (release / "venv" / "bin" / "python").as_posix() in wrapper
    assert 'PYTHONPATH' not in wrapper
    script = tmp_path / "wrapper"
    script.write_text(wrapper)
    if os.name == "posix":
        result = subprocess.run(["sh", str(script), "/tmp/foreign.py"], capture_output=True)
        assert result.returncode == 2


def test_preparation_requires_clean_reviewed_main_and_candidate_is_not_installable(tmp_path):
    repo, wheels = tmp_path / "repo", tmp_path / "wheels"
    repo.mkdir()
    wheels.mkdir()
    wheel(wheels)
    for name in preparation.SOURCES:
        path = repo.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"# synthetic committed helper\n")

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    git("init", "-q", "-b", "main")
    git("config", "core.autocrlf", "false")
    git("add", ".")
    git("-c", "user.name=Offline", "-c", "user.email=offline@example.invalid", "commit", "-qm", "fixture")
    sha = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/main", sha)
    result = preparation.prepare(repo, wheels, tmp_path / "approved")
    assert result["release_sha"] == sha and result["candidate_only"] is False
    git("switch", "-qc", "candidate")
    with pytest.raises(preparation.PreparationBlocked, match="reviewed main"):
        preparation.prepare(repo, wheels, tmp_path / "refused")
    result = preparation.prepare(repo, wheels, tmp_path / "candidate", candidate=True)
    assert result["candidate_only"] is True
    with pytest.raises(preparation.PreparationBlocked):
        installation.verify_bundle(tmp_path / "candidate", sha)
    repo.joinpath(*preparation.SOURCES[0].split("/")).write_text("# dirty\n")
    with pytest.raises(preparation.PreparationBlocked, match="clean committed"):
        preparation.prepare(repo, wheels, tmp_path / "dirty", candidate=True)


def test_non_linux_installation_refuses_before_any_uid_or_host_operation(bundle, monkeypatch):
    output, manifest = bundle
    monkeypatch.setattr(installation.sys, "platform", "win32")
    with pytest.raises(preparation.PreparationBlocked, match="Ubuntu Python3.12"):
        installation.install(output, manifest["release_sha"])


def test_deployment_child_keeps_installed_python_without_forwarding_root_credentials(monkeypatch):
    monkeypatch.syspath_prepend(str(DIRECTORY))
    import azure_resume

    calls = []

    class Child:
        returncode = 0

        def communicate(self, *, timeout):
            assert timeout == 30
            return b"completed", b""

    monkeypatch.setenv("IDENTITY_HEADER", "synthetic-root-only")
    monkeypatch.setenv("PYTHONPATH", "/tmp/foreign")
    monkeypatch.setattr(azure_resume.subprocess, "Popen",
                        lambda command, **options: calls.append((command, options)) or Child())
    script = Path("/opt/strategy-lab-host/releases/reviewed/source/deploy/ibkr-docker/azure_resume.py")
    assert azure_resume.deployment_child(script, "--prepare", 30) == (0, b"completed")
    command, options = calls[0]
    assert command[4] == sys.executable
    assert "IDENTITY_HEADER" not in options["env"] and "/tmp/foreign" not in options["env"]["PYTHONPATH"]
    assert str(script.parents[2]) in options["env"]["PYTHONPATH"]


@pytest.mark.skipif(sys.version_info[:2] != (3, 12), reason="Installed helper bytecode is CPython3.12 only")
def test_bytecode_verification_matches_real_compiler_and_refuses_altered_code(tmp_path):
    source = tmp_path / "source.py"
    body = b'"""offline module"""\nvalue = "original"\n'
    source.write_bytes(body)
    cache = Path(py_compile.compile(str(source), doraise=True))
    installation.verify_bytecode(cache, source, body)
    py_compile.compile(str(source), cfile=str(cache), doraise=True, optimize=2)
    with pytest.raises(preparation.PreparationBlocked):
        installation.verify_bytecode(cache, source, body)


native_migration = pytest.mark.skipif(
    sys.platform != "linux" or sys.version_info[:2] != (3, 12) or getattr(os, "getuid", lambda: -1)() != 0,
    reason="Disposable migration fixture requires native root Ubuntu24.04/Python3.12 with venv and visudo",
)


@pytest.fixture(scope="session")
def native_wheels():
    directories = [os.environ.get(name) for name in (
        "STRATEGY_LAB_TEST_HOST_WHEELS", "STRATEGY_LAB_TEST_LEGACY_WHEELS",
    )]
    if not all(directories):
        pytest.fail("Native migration tests require the workflow's actual new/legacy host wheelhouses")
    return tuple(Path(directory) for directory in directories)


@pytest.fixture
def legacy_host(tmp_path, monkeypatch, native_wheels, request):
    return installed_host(tmp_path, monkeypatch, native_wheels, request, installation.LEGACY_SHA)


@pytest.fixture
def modern_host(tmp_path, monkeypatch, native_wheels, request):
    return installed_host(tmp_path, monkeypatch, native_wheels, request, installation.MODERN_SHA)


@pytest.fixture
def released_host(tmp_path, monkeypatch, native_wheels, request):
    return installed_host(tmp_path, monkeypatch, native_wheels, request, installation.RELEASED_SHA)


@pytest.fixture
def commission_host(tmp_path, monkeypatch, native_wheels, request):
    return installed_host(tmp_path, monkeypatch, native_wheels, request, installation.COMMISSION_SHA)


def test_exact9d_inventory_is_the_actual_historical_twenty_sources_not_current_bundle():
    repo = DIRECTORY.parents[1]
    source = subprocess.check_output([
        "git", "-c", f"safe.directory={repo}", "-C", str(repo), "show",
        installation.COMMISSION_SHA + ":deploy/ibkr-docker/prepare_azure_host.py",
    ])
    inventory = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                     if isinstance(node, ast.Assign) and any(
                         isinstance(target, ast.Name) and target.id == "SOURCES" for target in node.targets))
    assert inventory == installation.COMMISSION_SOURCES
    assert len(inventory) == 20
    assert set(preparation.SOURCES) - set(inventory) == {"deploy/ibkr-docker/docker_identity.py"}


def installed_host(tmp_path, monkeypatch, native_wheels, request, previous):
    """Run the exact historical preparer/installer in a disposable filesystem."""
    import pwd

    if getattr(request, "param", None) == "short":
        directory = tempfile.TemporaryDirectory(prefix="slh-")
        request.addfinalizer(directory.cleanup)
        tmp_path = Path(directory.name)
    source = DIRECTORY.parents[1]

    def origin_git(*args):
        return subprocess.check_output(
            ["git", "-c", f"safe.directory={source}", "-C", str(source), *args],
        )

    head = origin_git("rev-parse", "HEAD").decode().strip()
    repo = tmp_path / "repo"
    subprocess.run(["git", "-c", f"safe.directory={source}", "clone", "-q", "--shared", "--no-checkout",
                    str(source), str(repo)], check=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    # Sparse checkout keeps this fixture small but retains real historical objects and clean-main checks.
    git("sparse-checkout", "set", "--no-cone", *preparation.SOURCES,
        "deploy/ibkr-docker/install_azure_host.py", "deploy/ibkr-docker/prepare_azure_host.py")
    git("checkout", "-q", "-B", "main", previous)
    git("update-ref", "refs/remotes/origin/main", previous)
    previous_prepare = {"__name__": "offline_previous_preparer"}
    previous_install = {"__name__": "offline_previous_installer"}
    for name, namespace in (("prepare", previous_prepare), ("install", previous_install)):
        filename = f"deploy/ibkr-docker/{name}_azure_host.py"
        with monkeypatch.context() as historical:
            if name == "install":
                historical.setattr(preparation, "SOURCES", previous_prepare["SOURCES"])
            exec(compile(git("show", f"{previous}:{filename}"), filename, "exec"), namespace)
    previous_install["SOURCES"] = previous_prepare["SOURCES"]
    root = tmp_path / "host"
    releases, wrapper, sudoers = root / "releases", root / "bin" / "resume", root / "sudoers" / "resume"
    root.mkdir(mode=0o755)
    for path in (wrapper.parent, sudoers.parent):
        path.mkdir(mode=0o755)
    for name, path in (("REPO", repo), ("RELEASES", releases), ("WRAPPER", wrapper), ("SUDOERS", sudoers)):
        previous_install[name] = path
        monkeypatch.setattr(installation, name, path)
    monkeypatch.setattr(installation, "DAILY_POLICY", root / "daily.json")
    monkeypatch.setattr(installation, "BOOTSTRAP", root / "bootstrap.json")
    monkeypatch.setattr(installation, "COMMISSION_POLICY", root / "commission.json")
    monkeypatch.setattr(installation, "COMMISSION_CONTROL", root / "commission-control")
    monkeypatch.setattr(pwd, "getpwnam", lambda name: SimpleNamespace(pw_uid=1000))
    old_bundle = tmp_path / "previous-bundle"
    target_wheels, legacy_wheels = native_wheels
    previous_prepare["prepare"](repo, legacy_wheels, old_bundle)
    previous_install["install"](old_bundle, previous)
    old = releases / previous
    before = installation.tree_digest(old)
    assert (old / "manifest.json").exists() == (previous != installation.LEGACY_SHA)
    git("checkout", "-q", "-B", "main", head)
    git("update-ref", "refs/remotes/origin/main", head)
    bundle = tmp_path / "new-bundle"
    preparation.prepare(repo, target_wheels, bundle)
    private = root / "private-install-state"
    private.mkdir(mode=0o700)
    (private / "retained").write_bytes(b"synthetic-private-state-must-not-be-read-or-changed")
    return SimpleNamespace(
        root=root, old=old, before=before, wrapper=wrapper, sudoers=sudoers, repo=repo, git=git,
        private=private, bundle=bundle, sha=head, pin=hashlib.sha256((old_bundle / "requirements.lock").read_bytes()).hexdigest(),
        previous=previous, target=releases / head, record=root / "migrations" / f"{previous}-{head}.json",
    )


def migrate_host(host):
    installation.migrate(
        host.bundle, host.sha, host.previous, host.pin,
        host.before if host.previous in (installation.RELEASED_SHA, installation.COMMISSION_SHA) else None,
    )


@native_migration
def test_actual_796_install_migrates_with_exact_independent_tree_and_retains_abort_control(released_host, monkeypatch):
    host = released_host
    assert_migrates_offline_and_retries(host, monkeypatch)
    abort = host.wrapper.with_name("strategy-lab-azure-commission-abort")
    rule = host.sudoers.with_name("strategy-lab-azure-commission-abort")
    assert abort.read_bytes() == installation.abort_wrapper(host.target).encode()
    assert rule.read_bytes() == f'ubuntu ALL=(root) NOPASSWD: {abort} ""\n'.encode()
    assert rule.stat().st_mode & 0o777 == 0o440


@native_migration
def test_actual9d_twenty_source_install_migrates_both_wrappers_and_retains_daily_grant(commission_host, monkeypatch):
    host = commission_host
    abort = host.wrapper.with_name("strategy-lab-azure-commission-abort")
    rule = host.sudoers.with_name("strategy-lab-azure-commission-abort")
    assert abort.read_bytes() == installation.abort_wrapper(host.old).encode()
    before_rule = rule.read_bytes()
    assert len(json.loads((host.old / "manifest.json").read_bytes())["source"]) == 20
    assert_migrates_offline_and_retries(host, monkeypatch)
    assert abort.read_bytes() == installation.abort_wrapper(host.target).encode()
    assert rule.read_bytes() == before_rule


@native_migration
@pytest.mark.parametrize("fault", [
    "missing-tree", "wrong-tree", "lock", "commission-source", "source-inventory",
    "abort-wrapper", "abort-rule", "abort-missing", "commission-policy", "commission-control",
    "daily-policy", "boot", "package", "target-not-descendant",
])
def test_exact9d_refuses_unproven_history_or_controls_before_handover(commission_host, fault):
    host = commission_host
    pin, tree = host.pin, host.before
    if fault == "missing-tree":
        tree = None
    elif fault == "wrong-tree":
        tree = "0" * 64
    elif fault == "lock":
        pin = "0" * 64
    elif fault == "commission-source":
        host.old.joinpath("source", *installation.COMMISSION_SOURCES[0].split("/")).write_bytes(b"tampered")
    elif fault == "source-inventory":
        path = host.old / "manifest.json"
        manifest = json.loads(path.read_bytes())
        del manifest["source"]["deploy/ibkr-docker/azure_commission.py"]
        path.write_text(json.dumps(manifest))
    elif fault.startswith("abort"):
        path = (host.sudoers if fault == "abort-rule" else host.wrapper).with_name("strategy-lab-azure-commission-abort")
        if fault == "abort-missing":
            path.unlink()
        else:
            path.write_bytes(b"unknown control")
    elif fault in ("commission-policy", "commission-control", "daily-policy", "boot"):
        path = {
            "commission-policy": installation.COMMISSION_POLICY,
            "commission-control": installation.COMMISSION_CONTROL,
            "daily-policy": installation.DAILY_POLICY, "boot": installation.BOOTSTRAP,
        }[fault]
        path.symlink_to(host.root / "absent")
    elif fault == "package":
        next((host.old / "venv" / "lib").rglob("azure/storage/blob/__init__.py")).write_bytes(b"tampered")
    else:
        host.sha = installation.RELEASED_SHA
        host.git("checkout", "-q", "-B", "main", host.sha)
        host.git("update-ref", "refs/remotes/origin/main", host.sha)
    before = host.wrapper.read_bytes()
    with pytest.raises((installation.PreparationBlocked, subprocess.CalledProcessError)):
        installation.migrate(host.bundle, host.sha, host.previous, pin, tree)
    assert host.wrapper.read_bytes() == before
    assert not host.target.exists() and not host.record.exists()


@native_migration
@pytest.mark.parametrize("step", ["daily-switch", "abort-switch", "committed-record"])
def test_exact9d_interrupted_dual_control_handover_resumes_only_recorded_target(commission_host, monkeypatch, step):
    host = commission_host
    replace = installation.os.replace
    abort = host.wrapper.with_name("strategy-lab-azure-commission-abort")
    triggered = False

    def interrupt(source, target):
        nonlocal triggered
        replace(source, target)
        selected = ((step == "daily-switch" and target == host.wrapper)
                    or (step == "abort-switch" and target == abort)
                    or (step == "committed-record" and target == host.record
                        and json.loads(host.record.read_bytes())["state"] == "committed"))
        if selected and not triggered:
            triggered = True
            raise OSError("synthetic recorded handover interruption")

    monkeypatch.setattr(installation.os, "replace", interrupt)
    # Abort control publication uses rename; inject that independent boundary too.
    rename = installation.os.rename

    def interrupt_abort(source, target):
        nonlocal triggered
        rename(source, target)
        if step == "abort-switch" and target == abort and not triggered:
            triggered = True
            raise OSError("synthetic abort handover interruption")

    monkeypatch.setattr(installation.os, "rename", interrupt_abort)
    with pytest.raises(OSError):
        migrate_host(host)
    assert triggered and host.record.exists()
    monkeypatch.setattr(installation.os, "replace", replace)
    monkeypatch.setattr(installation.os, "rename", rename)
    migrate_host(host)
    assert host.wrapper.read_bytes() == installation.wrapper(host.target).encode()
    assert abort.read_bytes() == installation.abort_wrapper(host.target).encode()
    assert installation.tree_digest(host.old) == host.before


@native_migration
@pytest.mark.parametrize("fault", ["missing-tree", "wrong-tree", "lock", "source"])
def test_exact796_migration_rejects_unproven_predecessor_without_changing_controls(released_host, fault):
    host = released_host
    pin, tree = host.pin, host.before
    if fault == "missing-tree":
        tree = None
    elif fault == "wrong-tree":
        tree = "0" * 64
    elif fault == "lock":
        pin = "0" * 64
    else:
        host.old.joinpath("source", *installation.PRE_COMMISSION_SOURCES[0].split("/")).write_bytes(b"tampered")
    before = host.wrapper.read_bytes()
    with pytest.raises(installation.PreparationBlocked):
        installation.migrate(host.bundle, host.sha, host.previous, pin, tree)
    assert host.wrapper.read_bytes() == before and not host.target.exists()


@native_migration
@pytest.mark.parametrize("modern_host", ["short", "long"], indirect=True)
def test_actual_a50_install_migrates_offline_and_retries_without_startup(modern_host, monkeypatch):
    assert_migrates_offline_and_retries(modern_host, monkeypatch)


@native_migration
@pytest.mark.parametrize("target", ["forward", "backward", "non-descendant"])
def test_native_a50_migration_from_deploy_user_owned_checkout(modern_host, monkeypatch, target):
    host = modern_host
    if target != "forward":
        sha = installation.LEGACY_SHA
        if target == "non-descendant":
            sha = host.git(
                "-c", "user.name=Offline", "-c", "user.email=offline@example.invalid",
                "commit-tree", host.git("rev-parse", f"{sha}^{{tree}}").decode().strip(),
                "-p", sha, "-m", "offline non-descendant fixture",
            ).decode().strip()
        host.git("checkout", "-q", "-B", "main", sha)
        host.git("update-ref", "refs/remotes/origin/main", sha)
        host.sha = sha
        host.target = installation.RELEASES / sha
        host.record = host.root / "migrations" / f"{host.previous}-{sha}.json"
    for path in [host.repo, *host.repo.rglob("*")]:
        os.chown(path, 1000, 1000, follow_symlinks=False)
    assert host.repo.stat().st_uid == 1000 and (host.repo / ".git").stat().st_uid == 1000
    # Runner-wide Git trust must not bypass this disposable ownership regression.
    for key, value in (("GIT_CONFIG_NOSYSTEM", "1"), ("GIT_CONFIG_GLOBAL", "/dev/null")):
        monkeypatch.setenv(key, value)
        monkeypatch.setitem(installation.BUILD_ENV, key, value)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "safe.directory")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", str(host.repo))
    installation.check_host(host.sha)
    untrusted = subprocess.run(
        ["git", "-C", str(host.repo), "merge-base", "--is-ancestor", host.previous, host.sha],
        capture_output=True, env=installation.BUILD_ENV,
    )
    assert untrusted.returncode == 128 and b"detected dubious ownership" in untrusted.stderr
    if target == "forward":
        assert_migrates_offline_and_retries(host, monkeypatch)
    else:
        before = host.wrapper.read_bytes()
        with pytest.raises(subprocess.CalledProcessError) as refused:
            migrate_host(host)
        assert refused.value.returncode == 1
        assert host.wrapper.read_bytes() == before
        assert installation.tree_digest(host.old) == host.before
        assert not host.target.exists() and not host.record.exists()
        assert not host.record.parent.exists()


@native_migration
@pytest.mark.parametrize("legacy_host", ["short", "long"], indirect=True)
def test_actual_legacy053_install_migrates_offline_and_retries_without_startup(legacy_host, monkeypatch):
    assert_migrates_offline_and_retries(legacy_host, monkeypatch)


def assert_migrates_offline_and_retries(host, monkeypatch):
    old_rule = host.sudoers.read_bytes()
    real_run = installation.subprocess.run
    commands = []

    def recorded(command, **options):
        commands.append(command)
        assert str(host.old / "venv" / "bin" / "python") not in command
        assert str(host.wrapper) not in command
        assert not any(name in command for name in ("docker", "az", "systemctl", "runuser"))
        return real_run(command, **options)

    monkeypatch.setattr(installation.subprocess, "run", recorded)
    migrate_host(host)
    state = json.loads(host.record.read_bytes())
    assert state["state"] == "committed"
    assert host.wrapper.read_bytes() == installation.wrapper(host.target).encode()
    assert host.sudoers.read_bytes() == old_rule
    assert installation.tree_digest(host.old) == host.before
    assert (host.private / "retained").read_bytes() == b"synthetic-private-state-must-not-be-read-or-changed"
    assert installation.verify_bundle(host.target, host.sha)["release_sha"] == host.sha
    target_before = installation.tree_digest(host.target)
    migrate_host(host)
    assert installation.tree_digest(host.target) == target_before
    assert installation.tree_digest(host.old) == host.before
    assert commands


@native_migration
@pytest.mark.parametrize("fault", [
    "source", "bytecode", "package", "wheel", "lock-pin", "launcher", "wrapper", "sudoers",
    "partial", "alias", "writable", "owner", "daily-policy", "policy-parent", "boot-binding", "uid",
    "dirty-main", "remote-main", "candidate", "unknown-target", "unknown-temporary",
])
def test_native_migration_preserves_and_refuses_mismatched_existing_installations(legacy_host, monkeypatch, fault):
    import pwd

    host = legacy_host
    if fault == "source":
        host.old.joinpath("source", *installation.LEGACY_SOURCES[0].split("/")).write_bytes(b"tampered")
    elif fault == "bytecode":
        next((host.old / "source").rglob("*.pyc")).write_bytes(b"tampered")
    elif fault == "package":
        next((host.old / "venv" / "lib").rglob("azure/storage/blob/__init__.py")).write_bytes(b"tampered")
    elif fault == "wheel":
        next((host.old / "wheels").iterdir()).write_bytes(b"tampered")
    elif fault == "lock-pin":
        host.pin = "0" * 64
    elif fault in {"launcher", "wrapper", "sudoers"}:
        path = {"launcher": host.old / "launcher.py", "wrapper": host.wrapper, "sudoers": host.sudoers}[fault]
        path.write_bytes(b"tampered")
    elif fault == "partial":
        (host.old / "launcher.py").unlink()
    elif fault == "alias":
        host.wrapper.unlink()
        host.wrapper.symlink_to(host.old / "launcher.py")
    elif fault == "writable":
        (host.old / "requirements.lock").chmod(0o666)
    elif fault == "owner":
        os.chown(host.old / "launcher.py", 1000, 1000)
    elif fault == "daily-policy":
        installation.DAILY_POLICY.symlink_to(host.root / "missing-private-policy")
    elif fault == "policy-parent":
        parent = host.root / "aliased-policy-parent"
        parent.symlink_to(host.root, target_is_directory=True)
        monkeypatch.setattr(installation, "DAILY_POLICY", parent / "missing-policy")
    elif fault == "boot-binding":
        installation.BOOTSTRAP.write_bytes(b"synthetic")
    elif fault == "uid":
        monkeypatch.setattr(pwd, "getpwnam", lambda name: SimpleNamespace(pw_uid=1001))
    elif fault == "dirty-main":
        (host.repo / "foreign").write_bytes(b"dirty")
    elif fault == "remote-main":
        host.git("update-ref", "refs/remotes/origin/main", installation.LEGACY_SHA)
    elif fault == "candidate":
        manifest = json.loads((host.bundle / "manifest.json").read_bytes())
        manifest["candidate_only"] = True
        (host.bundle / "manifest.json").write_text(json.dumps(manifest))
    elif fault == "unknown-target":
        host.target.mkdir()
    else:
        host.wrapper.with_suffix(".new").write_bytes(b"unknown")
    wrapper_before = host.wrapper.read_bytes()
    with pytest.raises((preparation.PreparationBlocked, OSError, zipfile.BadZipFile)):
        migrate_host(host)
    assert host.wrapper.read_bytes() == wrapper_before
    assert not host.record.exists()


@native_migration
@pytest.mark.parametrize("host_fixture", ["legacy_host", "modern_host"])
def test_initial_install_still_refuses_existing_controls(request, host_fixture):
    host = request.getfixturevalue(host_fixture)
    before = host.wrapper.read_bytes()
    with pytest.raises(preparation.PreparationBlocked, match="separately reviewed migration"):
        installation.install(host.bundle, host.sha)
    assert host.wrapper.read_bytes() == before
    assert not host.target.exists()


@native_migration
@pytest.mark.parametrize("fault", [
    "source-manifest", "lock-pin", "manifest", "package", "daily-policy", "boot-binding",
    "unknown-predecessor", "older-target",
])
def test_native_a50_migration_requires_independent_source_lock_and_uncommissioned_host(modern_host, fault):
    host = modern_host
    if fault == "source-manifest":
        name = "vibe/trading_bot/core/first_install.py"
        body = b"# internally consistent but not the reviewed a50 source\n"
        host.old.joinpath("source", *name.split("/")).write_bytes(body)
        path = host.old / "manifest.json"
        manifest = json.loads(path.read_bytes())
        manifest["source"][name] = hashlib.sha256(body).hexdigest()
        path.write_text(json.dumps(manifest))
        installation.verify_bundle(host.old, host.previous, sources=installation.PRE_COMMISSION_SOURCES)
    elif fault == "lock-pin":
        host.pin = "0" * 64
    elif fault == "manifest":
        (host.old / "manifest.json").unlink()
    elif fault == "package":
        next((host.old / "venv" / "lib").rglob("azure/storage/blob/__init__.py")).write_bytes(b"tampered")
    elif fault == "daily-policy":
        installation.DAILY_POLICY.write_bytes(b"synthetic")
    elif fault == "boot-binding":
        installation.BOOTSTRAP.symlink_to(host.root / "missing-binding")
    elif fault == "unknown-predecessor":
        host.previous = "b" * 40
    else:
        host.sha = installation.LEGACY_SHA
        host.git("checkout", "-q", "-B", "main", host.sha)
        host.git("update-ref", "refs/remotes/origin/main", host.sha)
    before = host.wrapper.read_bytes()
    old_tree = installation.tree_digest(host.old)
    with pytest.raises((preparation.PreparationBlocked, subprocess.CalledProcessError)):
        migrate_host(host)
    assert host.wrapper.read_bytes() == before
    assert installation.tree_digest(host.old) == old_tree
    assert not host.target.exists()
    assert not host.record.exists()


@native_migration
@pytest.mark.parametrize("host_fixture", ["legacy_host", "modern_host"])
@pytest.mark.parametrize("fault", [
    "before-switch", "after-switch", "partial-build", "source-mismatch", "dependency-failure",
    "changed-target", "changed-bundle", "changed-intent",
])
def test_native_interrupted_handover_retries_only_the_exact_complete_recorded_target(
    request, host_fixture, monkeypatch, fault,
):
    host = request.getfixturevalue(host_fixture)
    old_wrapper = host.wrapper.read_bytes()
    replace = installation.os.replace
    build = installation.build_release
    triggered = False

    def interrupt_replace(source, target):
        nonlocal triggered
        if target == host.wrapper and not triggered:
            triggered = True
            if fault == "after-switch":
                replace(source, target)
            raise OSError("synthetic handover interruption")
        return replace(source, target)

    def interrupt_build(bundle, sha, manifest):
        host.target.mkdir()
        (host.target / "retained-partial").write_bytes(b"never overwrite or erase me")
        raise OSError("synthetic package failure")

    if fault in {"source-mismatch", "dependency-failure"}:
        manifest_path = host.bundle / "manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        if fault == "source-mismatch":
            name = preparation.SOURCES[0]
            body = b"# mismatched but internally hash-consistent source\n"
            host.bundle.joinpath("source", *name.split("/")).write_bytes(body)
            manifest["source"][name] = hashlib.sha256(body).hexdigest()
        else:
            for path in (host.bundle / "wheels").iterdir():
                if not path.name.startswith("azure_storage_blob-"):
                    path.unlink()
            wheels, lock = preparation.wheel_lock(host.bundle / "wheels")
            (host.bundle / "requirements.lock").write_bytes(lock.encode())
            manifest.update(wheels=wheels, requirements_sha=hashlib.sha256(lock.encode()).hexdigest())
        manifest_path.write_text(json.dumps(manifest))
    if fault == "partial-build":
        monkeypatch.setattr(installation, "build_release", interrupt_build)
    elif fault not in {"source-mismatch", "dependency-failure"}:
        monkeypatch.setattr(installation.os, "replace", interrupt_replace)
    with pytest.raises((OSError, preparation.PreparationBlocked, subprocess.CalledProcessError)):
        migrate_host(host)
    expected_state = "preparing" if fault in {"partial-build", "source-mismatch", "dependency-failure"} else "ready"
    assert json.loads(host.record.read_bytes())["state"] == expected_state
    assert host.target.is_dir()
    assert installation.tree_digest(host.old) == host.before
    assert host.wrapper.read_bytes() == (
        installation.wrapper(host.target).encode() if fault == "after-switch" else old_wrapper
    )
    monkeypatch.setattr(installation.os, "replace", replace)
    monkeypatch.setattr(installation, "build_release", build)
    if fault == "changed-target":
        (host.target / "launcher.py").write_bytes(b"tampered")
    elif fault == "changed-bundle":
        manifest_path = host.bundle / "manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        manifest["runtime"] = "foreign"
        manifest_path.write_text(json.dumps(manifest))
    elif fault == "changed-intent":
        host.record.write_text('{"schema": 1}')
    if fault in {"partial-build", "source-mismatch", "dependency-failure",
                 "changed-target", "changed-bundle", "changed-intent"}:
        with pytest.raises(preparation.PreparationBlocked):
            migrate_host(host)
        assert host.wrapper.read_bytes() == old_wrapper
        if fault == "partial-build":
            assert (host.target / "retained-partial").read_bytes() == b"never overwrite or erase me"
    else:
        migrate_host(host)
        assert json.loads(host.record.read_bytes())["state"] == "committed"
        assert host.wrapper.read_bytes() == installation.wrapper(host.target).encode()
