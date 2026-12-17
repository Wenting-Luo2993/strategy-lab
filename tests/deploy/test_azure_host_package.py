"""Offline host artifact/import and fixed root launcher tests; no install or cloud calls."""

import hashlib
import ast
import json
import marshal
import os
import py_compile
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone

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
        "import azure_resume,azure_stop,missed_first_session;"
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


@pytest.mark.skipif(sys.version_info[:2] != (3, 12), reason="Pinned helper bytecode uses CPython3.12")
@pytest.mark.parametrize("fault", [None, "reencoded", "filename", "nested-filename", "trailing", "code"])
def test_pinned_venv_code_comparison_preserves_complete_code_and_recursive_original_paths(tmp_path, fault):
    source = tmp_path / "source.py"
    body = b"def nested():\n    return 1\n"
    source.write_bytes(body)
    cache = Path(py_compile.compile(str(source), doraise=True))
    code = compile(body, str(source), "exec", dont_inherit=True)
    if fault == "filename":
        code = code.replace(co_filename="/untrusted/source.py")
    elif fault == "nested-filename":
        code = code.replace(co_consts=tuple(
            item.replace(co_filename="/untrusted/nested.py") if isinstance(item, type(code)) else item
            for item in code.co_consts
        ))
    elif fault == "code":
        code = compile(b"def nested():\n    return 2\n", str(source), "exec", dont_inherit=True)
    cache.write_bytes(cache.read_bytes()[:16] + marshal.dumps(code, 0 if fault == "reencoded" else 4)
                      + (b"extra" if fault == "trailing" else b""))
    if fault in (None, "reencoded"):
        installation.verify_bytecode(cache, source, body, code_equality=True)
    else:
        with pytest.raises(installation.PreparationBlocked):
            installation.verify_bytecode(cache, source, body, code_equality=True)


native_migration = pytest.mark.skipif(
    sys.platform != "linux" or sys.version_info[:2] != (3, 12) or getattr(os, "getuid", lambda: -1)() != 0,
    reason="Disposable migration fixture requires native root Ubuntu24.04/Python3.12 with venv and visudo",
)


@native_migration
@pytest.mark.parametrize("abort", [False, True])
@pytest.mark.parametrize("activation_mode", [0o644, 0o777])
def test_actual_isolated_wrapper_imports_leave_release_tree_unchanged(tmp_path, abort, activation_mode):
    release = tmp_path / "release"
    release.mkdir(mode=0o755)
    subprocess.run(
        [sys.executable, "-I", "-m", "venv", "--without-pip", str(release / "venv")],
        check=True, capture_output=True, env=installation.BUILD_ENV,
    )
    modules = release / "source" / "deploy" / "ibkr-docker"
    modules.mkdir(parents=True)
    (modules / "dependency.py").write_text("value = 1\n", encoding="utf-8")
    (modules / "azure_resume.py").write_text(
        "import sys\nimport dependency\n"
        f"def main():\n    assert sys.argv[1:] == {['--commission-abort'] if abort else []!r}\n"
        "    return 0\n", encoding="utf-8",
    )
    (release / "launcher.py").write_text(installation.launcher(release), encoding="utf-8")
    script = tmp_path / "invoke"
    script.write_text(
        installation.abort_wrapper(release) if abort else installation.wrapper(release),
        encoding="utf-8",
    )
    script.chmod(0o755)
    activation = release / "venv" / "bin" / "Activate.ps1"
    activation.chmod(activation_mode)
    if activation_mode == 0o777:
        with pytest.raises(installation.PreparationBlocked, match="restricted and root-owned"):
            installation.root_path(activation)
    # Match build_release, including inherited writable hosted-toolcache scripts.
    for path in release.rglob("*"):
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() or path.parent.name == "bin" else 0o644)
    before = installation.tree_digest(release)

    result = subprocess.run(
        [str(script)], capture_output=True, timeout=30,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "0", "PYTHONPATH": "/synthetic/foreign"},
    )

    assert result.returncode == 0, result.stderr.decode()
    assert installation.tree_digest(release) == before


def cache_review(root, original, observed, transaction):
    control = installation.COMMISSION_CONTROL
    control.mkdir(mode=0o700)
    (control / "lifecycle.lock").write_bytes(b"")
    (control / "lifecycle.lock").chmod(0o600)
    p = {
        "release_sha": installation.CACHED_COMMISSION_SHA, "attempt_id": "c" * 32,
        "expires_at": "2000-01-01T22:14:00+00:00",
        "data_root": str(root / "synthetic-data"), "data_uuid": "1" * 36,
    }
    active = {**p, "supervisor_pid": 999999999,
              "supervisor_boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip()}
    bodies = (
        (installation.COMMISSION_POLICY, "commission_policy_sha256", p),
        (control / "active.json", "commission_active_sha256", active),
        (control / "aborted.json", "commission_aborted_sha256", {"schema": 1, "automatic_resume": False}),
    )
    document = {
        "schema": 1, "previous_release": installation.CACHED_COMMISSION_SHA,
        "original_tree_sha256": original, "observed_tree_sha256": observed,
        "predecessor_transaction_sha256": installation.sha256(transaction.read_bytes()),
        "history_sha256": "d" * 64,
    }
    for path, key, body in bodies:
        path.write_text(json.dumps(body))
        path.chmod(0o600)
        document[key] = installation.sha256(path.read_bytes())
    path = root / "cache-review.json"
    path.write_text(json.dumps(document))
    path.chmod(0o600)
    return path, document


@pytest.fixture
def cache_only(tmp_path, monkeypatch):
    releases = tmp_path / "releases"
    release = releases / installation.CACHED_COMMISSION_SHA
    source = release / "source" / "deploy" / "ibkr-docker" / "azure_commission.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"value = 1\n")
    manifest = {"schema": 1, "release_sha": installation.CACHED_COMMISSION_SHA}
    (release / "manifest.json").write_text(json.dumps(manifest))
    old = releases / installation.COMMISSION_SHA
    old.mkdir()
    (old / "requirements.lock").write_bytes(b"synthetic historical lock\n")
    original = installation.tree_digest(release)
    transactions = tmp_path / "migrations"
    transactions.mkdir(mode=0o700)
    record = transactions / f"{installation.COMMISSION_SHA}-{installation.CACHED_COMMISSION_SHA}.json"
    record.write_text(json.dumps({
        "schema": 1, "from": installation.COMMISSION_SHA, "to": installation.CACHED_COMMISSION_SHA,
        "previous_lock_sha256": installation.sha256((old / "requirements.lock").read_bytes()),
        "bundle_sha256": installation.sha256(json.dumps(manifest, sort_keys=True).encode()),
        "legacy_tree_sha256": installation.tree_digest(old), "state": "committed",
        "target_tree_sha256": original,
    }))
    record.chmod(0o600)
    cache = Path(py_compile.compile(str(source), doraise=True))
    for key, path in (
        ("RELEASES", releases), ("COMMISSION_POLICY", tmp_path / "commission.json"),
        ("COMMISSION_CONTROL", tmp_path / "control"),
        ("DAILY_POLICY", tmp_path / "daily.json"), ("BOOTSTRAP", tmp_path / "bootstrap.json"),
    ):
        monkeypatch.setattr(installation, key, path)
    review, document = cache_review(tmp_path, original, installation.tree_digest(release), record)
    return SimpleNamespace(
        release=release, source=source, cache=cache, record=record, review=review, document=document,
        original=original, transactions=transactions, old=old,
    )


@native_migration
@pytest.mark.parametrize("fault", [
    None, "code", "header", "optimized", "unknown-cache", "extra-file", "empty-directory",
    "source-mode", "original-pin", "observed-pin", "record-pin", "record-target",
    "old9d-tree", "unexpired", "not-aborted", "live-supervisor", "policy-source", "active-attempt",
])
def test_cache_only_reconstruction_and_original_attempt_refuse_every_other_delta(cache_only, fault):
    c = cache_only
    if fault == "code":
        c.cache.write_bytes(c.cache.read_bytes()[:16] + b"untrusted")
    elif fault == "header":
        body = bytearray(c.cache.read_bytes())
        body[8] ^= 1
        c.cache.write_bytes(body)
    elif fault == "optimized":
        c.cache.unlink()
        py_compile.compile(str(c.source), doraise=True, optimize=1)
    elif fault == "unknown-cache":
        c.cache.with_name("unknown.cpython-312.pyc").write_bytes(c.cache.read_bytes())
    elif fault == "extra-file":
        (c.release / "extra").write_bytes(b"unreviewed")
    elif fault == "empty-directory":
        (c.release / "empty").mkdir()
    elif fault == "source-mode":
        c.source.chmod(0o600)
    elif fault == "original-pin":
        c.document["original_tree_sha256"] = "0" * 64
    elif fault == "observed-pin":
        c.document["observed_tree_sha256"] = "0" * 64
    elif fault == "record-pin":
        c.document["predecessor_transaction_sha256"] = "0" * 64
    elif fault == "record-target":
        record = json.loads(c.record.read_bytes())
        record["target_tree_sha256"] = "0" * 64
        c.record.write_text(json.dumps(record))
        c.document["predecessor_transaction_sha256"] = installation.sha256(c.record.read_bytes())
    elif fault == "old9d-tree":
        (c.old / "extra").write_bytes(b"unreviewed")
    elif fault in ("unexpired", "not-aborted", "live-supervisor", "policy-source", "active-attempt"):
        path, key = (
            (installation.COMMISSION_POLICY, "commission_policy_sha256") if fault == "policy-source" else
            (installation.COMMISSION_CONTROL / ("aborted.json" if fault == "not-aborted" else "active.json"),
             "commission_aborted_sha256" if fault == "not-aborted" else "commission_active_sha256")
        )
        value = json.loads(path.read_bytes())
        if fault == "unexpired":
            value["expires_at"] = "2999-01-01T22:14:00+00:00"
        elif fault == "not-aborted":
            value["automatic_resume"] = True
        elif fault == "live-supervisor":
            value["supervisor_pid"] = os.getpid()
        elif fault == "active-attempt":
            value["attempt_id"] = "a" * 32
        else:
            value["release_sha"] = "a" * 40
        path.write_text(json.dumps(value))
        c.document[key] = installation.sha256(path.read_bytes())
    if fault not in ("observed-pin",):
        c.document["observed_tree_sha256"] = installation.tree_digest(c.release)
    c.review.write_text(json.dumps(c.document))
    migration = None
    before = installation.tree_digest(c.release)

    def verify():
        nonlocal migration
        migration = installation.CacheOnlyMigration(c.review, c.original, c.transactions)
        migration.acquire()
        migration.check_tree(c.release)

    try:
        if fault is None:
            verify()
        else:
            with pytest.raises((installation.PreparationBlocked, ValueError, FileNotFoundError)):
                verify()
    finally:
        if migration is not None:
            migration.close()
    assert installation.tree_digest(c.release) == before


@native_migration
@pytest.mark.parametrize("fault", [
    "target", "daily-wrapper", "abort-wrapper", "daily-rule", "review", "old-tree", "daily-policy", "bootstrap",
])
def test_cache_worker_final_readbacks_refuse_intervening_changes_before_control_publication(
    cache_only, monkeypatch, fault,
):
    c = cache_only
    target = installation.RELEASES / ("f" * 40)
    target.mkdir()
    (target / "source").mkdir()
    wrapper, rule = c.review.parent / "bin" / "resume", c.review.parent / "sudoers" / "resume"
    wrapper.parent.mkdir()
    rule.parent.mkdir()
    monkeypatch.setattr(installation, "WRAPPER", wrapper)
    monkeypatch.setattr(installation, "SUDOERS", rule)
    wrapper.write_text(installation.wrapper(c.release, historical=True))
    wrapper.chmod(0o755)
    rule.write_bytes(installation.sudoers())
    rule.chmod(0o440)
    abort = wrapper.with_name("strategy-lab-azure-commission-abort")
    abort.write_text(installation.abort_wrapper(c.release, historical=True))
    abort.chmod(0o755)
    abort_rule = rule.with_name("strategy-lab-azure-commission-abort")
    abort_rule.write_text(f'ubuntu ALL=(root) NOPASSWD: {abort} ""\n')
    abort_rule.chmod(0o440)
    target_tree = installation.tree_digest(target)
    mutation = {
        "target": target / "unexpected", "daily-wrapper": wrapper, "abort-wrapper": abort,
        "daily-rule": rule, "review": c.review, "old-tree": c.release / "unexpected",
        "daily-policy": installation.DAILY_POLICY, "bootstrap": installation.BOOTSTRAP,
    }[fault]

    def worker(command, **options):
        assert command[:3] == [str(target / "venv" / "bin" / "python"), "-I", "-B"]
        mutation.write_bytes(b"synthetic-intervening-write")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(installation.subprocess, "run", worker)
    migration = installation.CacheOnlyMigration(c.review, c.original, c.transactions)
    try:
        migration.acquire()
        with pytest.raises((installation.PreparationBlocked, ValueError)):
            migration.check(target, target_tree)
    finally:
        migration.close()
    assert mutation.read_bytes() == b"synthetic-intervening-write"
    if fault != "daily-wrapper":
        assert wrapper.read_bytes() == installation.wrapper(c.release, historical=True).encode()


@pytest.fixture(scope="session")
def native_wheels():
    directories = [os.environ.get(name) for name in (
        "STRATEGY_LAB_TEST_HOST_WHEELS", "STRATEGY_LAB_TEST_LEGACY_WHEELS",
    )]
    if not all(directories):
        pytest.fail("Native migration tests require the workflow's actual new/legacy host wheelhouses")
    return tuple(Path(directory) for directory in directories)


def readiness_review(root, previous_tree, transaction):
    """Keep the original aborted e874 controls as the native archived directory."""
    control = installation.COMMISSION_CONTROL
    old_active = json.loads((control / "active.json").read_bytes())
    old_policy = json.loads(installation.COMMISSION_POLICY.read_bytes())
    old_attempt = old_active["attempt_id"]
    archive = control.with_name(control.name + "-" + old_attempt)
    control.rename(archive)
    control.mkdir(mode=0o700)
    (control / "lifecycle.lock").write_bytes(b"")
    (control / "lifecycle.lock").chmod(0o600)
    policy = {**old_policy, "release_sha": installation.READINESS_SHA, "attempt_id": "d" * 32}
    active = {**old_active, "attempt_id": policy["attempt_id"]}
    document = {
        "schema": 1, "previous_release": installation.READINESS_SHA, "previous_tree_sha256": previous_tree,
        "predecessor_transaction_sha256": installation.sha256(transaction.read_bytes()),
        "history_sha256": "d" * 64, "archived_attempt_id": old_attempt,
    }
    for path, key, body in (
        (installation.COMMISSION_POLICY, "commission_policy_sha256", policy),
        (control / "active.json", "commission_active_sha256", active),
        (control / "aborted.json", "commission_aborted_sha256", {"schema": 1, "automatic_resume": False}),
        (archive / "active.json", "archived_active_sha256", old_active),
        (archive / "aborted.json", "archived_aborted_sha256", {"schema": 1, "automatic_resume": False}),
    ):
        path.write_text(json.dumps(body))
        path.chmod(0o600)
        document[key] = installation.sha256(path.read_bytes())
    path = root / "a931-review.json"
    path.write_text(json.dumps(document))
    path.chmod(0o600)
    return path, document, archive


@pytest.fixture
def readiness_only(cache_only, monkeypatch):
    import pwd

    monkeypatch.setattr(pwd, "getpwnam", lambda name: SimpleNamespace(pw_uid=1000))
    c = cache_only
    release = installation.RELEASES / installation.READINESS_SHA
    release.mkdir()
    (release / "manifest.json").write_text(json.dumps({"release_sha": installation.READINESS_SHA}))
    tree = installation.tree_digest(release)
    record = c.transactions / f"{installation.CACHED_COMMISSION_SHA}-{installation.READINESS_SHA}.json"
    record.write_text(json.dumps({
        "schema": 1, "from": installation.CACHED_COMMISSION_SHA, "to": installation.READINESS_SHA,
        "previous_lock_sha256": installation.sha256((c.old / "requirements.lock").read_bytes()),
        "bundle_sha256": installation.sha256(json.dumps(json.loads((release / "manifest.json").read_bytes()),
                                                      sort_keys=True).encode()),
        "legacy_tree_sha256": installation.tree_digest(c.release),
        "original_tree_sha256": c.original, "observed_tree_sha256": installation.tree_digest(c.release),
        "cache_review_sha256": installation.sha256(c.review.read_bytes()),
        "predecessor_transaction_sha256": installation.sha256(c.record.read_bytes()),
        "history_sha256": "d" * 64, "state": "committed", "target_tree_sha256": tree,
    }))
    record.chmod(0o600)
    # This unit fixture needs a lock file, not a real venv; actual venv coverage is below.
    (c.release / "requirements.lock").write_bytes((c.old / "requirements.lock").read_bytes())
    document = json.loads(record.read_bytes())
    document["legacy_tree_sha256"] = document["observed_tree_sha256"] = installation.tree_digest(c.release)
    record.write_text(json.dumps(document))
    review, document, archive = readiness_review(c.review.parent, tree, record)
    return SimpleNamespace(
        release=release, tree=tree, record=record, review=review, document=document, archive=archive,
        transactions=c.transactions, cached=c.release,
    )


@pytest.mark.parametrize("previous,cache_review,attempt_review,tree", [
    (installation.READINESS_SHA, None, None, "e" * 64),
    (installation.READINESS_SHA, None, Path("/synthetic/review"), None),
    (installation.READINESS_SHA, Path("/synthetic/cache"), Path("/synthetic/review"), "e" * 64),
    (installation.CACHED_COMMISSION_SHA, Path("/synthetic/cache"), Path("/synthetic/review"), "e" * 64),
    (installation.COMMISSION_SHA, None, Path("/synthetic/review"), "e" * 64),
    ("e" * 40, None, Path("/synthetic/review"), "e" * 64),
])
def test_a931_review_cannot_select_another_route_or_omit_independent_tree(previous, cache_review, attempt_review, tree):
    with pytest.raises(preparation.PreparationBlocked):
        installation.migrate(Path("/synthetic/bundle"), "f" * 40, previous, "a" * 64, tree,
                             cache_review, attempt_review)


@native_migration
@pytest.mark.parametrize("fault", [
    None, "release", "tree", "transaction-pin", "transaction-target", "transaction-state", "cached-tree",
    "archive-pin", "archive-attempt", "archive-live", "current-live", "current-not-aborted",
    "daily", "boot", "extra-control", "lock-bytes", "review-mode",
])
def test_exact_a931_selection_and_provenance_refuse_every_other_state(readiness_only, fault):
    c = readiness_only
    if fault == "release":
        c.document["previous_release"] = "e" * 40
    elif fault == "tree":
        c.document["previous_tree_sha256"] = "e" * 64
    elif fault == "transaction-pin":
        c.document["predecessor_transaction_sha256"] = "e" * 64
    elif fault in ("transaction-target", "transaction-state"):
        row = json.loads(c.record.read_bytes())
        row["target_tree_sha256" if fault == "transaction-target" else "state"] = (
            "e" * 64 if fault == "transaction-target" else "ready"
        )
        c.record.write_text(json.dumps(row))
        c.document["predecessor_transaction_sha256"] = installation.sha256(c.record.read_bytes())
    elif fault == "cached-tree":
        (c.cached / "foreign").write_bytes(b"unreviewed")
    elif fault == "archive-pin":
        c.document["archived_active_sha256"] = "e" * 64
    elif fault in ("archive-attempt", "archive-live", "current-live", "current-not-aborted"):
        directory = c.archive if fault.startswith("archive") else installation.COMMISSION_CONTROL
        path = directory / ("aborted.json" if fault == "current-not-aborted" else "active.json")
        row = json.loads(path.read_bytes())
        row[{"archive-attempt": "attempt_id", "archive-live": "supervisor_pid",
             "current-live": "supervisor_pid", "current-not-aborted": "automatic_resume"}[fault]] = (
            "e" * 32 if fault == "archive-attempt" else True if fault == "current-not-aborted" else os.getpid()
        )
        path.write_text(json.dumps(row))
        key = ("archived_active_sha256" if fault.startswith("archive") else
               "commission_aborted_sha256" if fault == "current-not-aborted" else "commission_active_sha256")
        c.document[key] = installation.sha256(path.read_bytes())
    elif fault in ("daily", "boot"):
        (installation.DAILY_POLICY if fault == "daily" else installation.BOOTSTRAP).write_bytes(b"{}")
    elif fault == "extra-control":
        (c.archive / "unknown").write_bytes(b"retained")
    elif fault == "lock-bytes":
        (installation.COMMISSION_CONTROL / "lifecycle.lock").write_bytes(b"changed")
    c.review.write_text(json.dumps(c.document))
    if fault == "review-mode":
        c.review.chmod(0o644)
    migration = None

    def verify():
        nonlocal migration
        migration = installation.AbortedReadinessMigration(c.review, c.tree, c.transactions)
        migration.acquire()
        migration.check_tree(c.release)

    try:
        if fault is None:
            verify()
        else:
            with pytest.raises(installation.PreparationBlocked):
                verify()
    finally:
        if migration is not None:
            migration.close()


@native_migration
@pytest.mark.parametrize("fault", [
    "target", "wrapper", "abort", "sudoers", "review", "archive", "old-tree", "daily", "boot",
    "historical-wrapper", "historical-abort",
])
def test_a931_worker_final_readback_preserves_intervening_changes(readiness_only, monkeypatch, fault):
    c = readiness_only
    root = c.review.parent
    target = installation.RELEASES / ("f" * 40)
    (target / "source").mkdir(parents=True)
    wrapper, rule = root / "bin" / "resume", root / "sudoers" / "resume"
    wrapper.parent.mkdir()
    rule.parent.mkdir()
    monkeypatch.setattr(installation, "WRAPPER", wrapper)
    monkeypatch.setattr(installation, "SUDOERS", rule)
    wrapper.write_text(installation.wrapper(c.release, historical=fault == "historical-wrapper"))
    wrapper.chmod(0o755)
    rule.write_bytes(installation.sudoers())
    rule.chmod(0o440)
    abort = wrapper.with_name("strategy-lab-azure-commission-abort")
    abort.write_text(installation.abort_wrapper(c.release, historical=fault == "historical-abort"))
    abort.chmod(0o755)
    abort_rule = rule.with_name("strategy-lab-azure-commission-abort")
    abort_rule.write_text(f'ubuntu ALL=(root) NOPASSWD: {abort} ""\n')
    abort_rule.chmod(0o440)
    tree = installation.tree_digest(target)
    mutation = {
        "target": target / "unexpected", "wrapper": wrapper, "abort": abort, "sudoers": rule,
        "review": c.review, "archive": c.archive / "aborted.json", "old-tree": c.release / "unexpected",
        "daily": installation.DAILY_POLICY, "boot": installation.BOOTSTRAP,
    }.get(fault)
    calls = []

    def worker(command, **options):
        calls.append(command)
        assert command[:3] == [str(target / "venv" / "bin" / "python"), "-I", "-B"]
        mutation.write_bytes(b"intervening-write")

    monkeypatch.setattr(installation.subprocess, "run", worker)
    migration = installation.AbortedReadinessMigration(c.review, c.tree, c.transactions)
    try:
        migration.acquire()
        with pytest.raises((installation.PreparationBlocked, ValueError)):
            migration.check(target, tree)
    finally:
        migration.close()
    if mutation is None:
        assert calls == []
    else:
        assert len(calls) == 1 and mutation.read_bytes() == b"intervening-write"


def config_review(root, previous_tree, transaction, readiness_document):
    control = installation.COMMISSION_CONTROL
    old_active = json.loads((control / "active.json").read_bytes())
    old_policy = json.loads(installation.COMMISSION_POLICY.read_bytes())
    archive = control.with_name(control.name + "-" + old_active["attempt_id"])
    control.rename(archive)
    control.mkdir(mode=0o700)
    (control / "lifecycle.lock").write_bytes(b"")
    (control / "lifecycle.lock").chmod(0o600)
    policy = {**old_policy, "release_sha": installation.CONFIG_CHECK_SHA, "attempt_id": "e" * 32}
    active = {**old_active, "attempt_id": policy["attempt_id"]}
    original = control.with_name(control.name + "-" + readiness_document["archived_attempt_id"])
    document = {
        "schema": 1, "previous_release": installation.CONFIG_CHECK_SHA, "previous_tree_sha256": previous_tree,
        "predecessor_transaction_sha256": installation.sha256(transaction.read_bytes()),
        "history_sha256": "d" * 64, "containers_sha256": "c" * 64, "archived_attempts": [],
    }
    for path, key, body in (
        (installation.COMMISSION_POLICY, "commission_policy_sha256", policy),
        (control / "active.json", "commission_active_sha256", active),
        (control / "aborted.json", "commission_aborted_sha256", {"schema": 1, "automatic_resume": False}),
    ):
        path.write_text(json.dumps(body))
        path.chmod(0o600)
        document[key] = installation.sha256(path.read_bytes())
    for directory, release in ((original, installation.CACHED_COMMISSION_SHA), (archive, installation.READINESS_SHA)):
        document["archived_attempts"].append({
            "attempt_id": json.loads((directory / "active.json").read_bytes())["attempt_id"], "release_sha": release,
            "active_sha256": installation.sha256((directory / "active.json").read_bytes()),
            "aborted_sha256": installation.sha256((directory / "aborted.json").read_bytes()),
        })
    path = root / "main27-review.json"
    path.write_text(json.dumps(document))
    path.chmod(0o600)
    return path, document, (original, archive)


@pytest.fixture
def config_only(readiness_only):
    c = readiness_only
    # Bind the original a931 tree/lock before constructing its committed successor.
    (c.release / "requirements.lock").write_bytes(b"synthetic readiness lock\n")
    readiness_tree = installation.tree_digest(c.release)
    old_record = json.loads(c.record.read_bytes())
    old_record["target_tree_sha256"] = readiness_tree
    c.record.write_text(json.dumps(old_record))
    release = installation.RELEASES / installation.CONFIG_CHECK_SHA
    release.mkdir()
    (release / "manifest.json").write_text(json.dumps({"release_sha": installation.CONFIG_CHECK_SHA}))
    tree = installation.tree_digest(release)
    record = c.transactions / f"{installation.READINESS_SHA}-{installation.CONFIG_CHECK_SHA}.json"
    record.write_text(json.dumps({
        "schema": 1, "from": installation.READINESS_SHA, "to": installation.CONFIG_CHECK_SHA,
        "previous_lock_sha256": installation.sha256((c.release / "requirements.lock").read_bytes()),
        "bundle_sha256": installation.sha256(json.dumps(json.loads((release / "manifest.json").read_bytes()),
                                                      sort_keys=True).encode()),
        "legacy_tree_sha256": readiness_tree,
        "attempt_review_sha256": installation.sha256(c.review.read_bytes()),
        "predecessor_transaction_sha256": installation.sha256(c.record.read_bytes()),
        "history_sha256": "d" * 64, "state": "committed", "target_tree_sha256": tree,
    }))
    record.chmod(0o600)
    review, document, archives = config_review(c.review.parent, tree, record, c.document)
    return SimpleNamespace(
        release=release, tree=tree, record=record, review=review, document=document, archives=archives,
        transactions=c.transactions, readiness=c.release, readiness_record=c.record, cached=c.cached,
    )


@pytest.mark.parametrize("tree,cache,review", [
    (None, None, Path("/synthetic/review")),
    ("e" * 64, None, None),
    ("e" * 64, Path("/synthetic/cache"), Path("/synthetic/review")),
])
def test_main27_requires_independent_tree_and_only_its_separate_attempt_review(tree, cache, review):
    with pytest.raises(preparation.PreparationBlocked):
        installation.migrate(Path("/synthetic/bundle"), "f" * 40, installation.CONFIG_CHECK_SHA,
                             "a" * 64, tree, cache, review)


@native_migration
@pytest.mark.parametrize("fault", [
    None, "release", "tree", "transaction-pin", "transaction-target", "transaction-state",
    "readiness-tree", "readiness-transaction", "cached-tree", "archive-order", "archive-source",
    "archive-pin", "oldest-live", "middle-live", "current-live", "current-not-aborted",
    "daily", "boot", "extra-archive", "extra-control", "lock-bytes", "review-mode",
])
def test_exact_main27_tree_ancestry_and_three_aborted_control_selection(config_only, fault):
    c = config_only
    if fault == "release":
        c.document["previous_release"] = "f" * 40
    elif fault == "tree":
        c.document["previous_tree_sha256"] = "f" * 64
    elif fault == "transaction-pin":
        c.document["predecessor_transaction_sha256"] = "f" * 64
    elif fault in ("transaction-target", "transaction-state"):
        row = json.loads(c.record.read_bytes())
        row["target_tree_sha256" if fault == "transaction-target" else "state"] = (
            "f" * 64 if fault == "transaction-target" else "ready"
        )
        c.record.write_text(json.dumps(row))
        c.document["predecessor_transaction_sha256"] = installation.sha256(c.record.read_bytes())
    elif fault in ("readiness-tree", "cached-tree"):
        (c.readiness if fault == "readiness-tree" else c.cached).joinpath("foreign").write_bytes(b"preserve")
    elif fault == "readiness-transaction":
        row = json.loads(c.readiness_record.read_bytes())
        row["state"] = "ready"
        c.readiness_record.write_text(json.dumps(row))
    elif fault == "archive-order":
        c.document["archived_attempts"].reverse()
    elif fault == "archive-source":
        c.document["archived_attempts"][0]["release_sha"] = "f" * 40
    elif fault == "archive-pin":
        c.document["archived_attempts"][0]["active_sha256"] = "f" * 64
    elif fault in ("oldest-live", "middle-live", "current-live", "current-not-aborted"):
        which = 0 if fault == "oldest-live" else 1 if fault == "middle-live" else 2
        directory = (*c.archives, installation.COMMISSION_CONTROL)[which]
        path = directory / ("aborted.json" if fault == "current-not-aborted" else "active.json")
        row = json.loads(path.read_bytes())
        row["automatic_resume" if fault == "current-not-aborted" else "supervisor_pid"] = (
            True if fault == "current-not-aborted" else os.getpid()
        )
        path.write_text(json.dumps(row))
        pin = installation.sha256(path.read_bytes())
        if which == 2:
            c.document["commission_aborted_sha256" if fault == "current-not-aborted" else "commission_active_sha256"] = pin
        else:
            c.document["archived_attempts"][which]["active_sha256"] = pin
    elif fault in ("daily", "boot"):
        (installation.DAILY_POLICY if fault == "daily" else installation.BOOTSTRAP).write_bytes(b"{}")
    elif fault == "extra-archive":
        control = installation.COMMISSION_CONTROL
        control.with_name(control.name + "-" + "f" * 32).mkdir()
    elif fault == "extra-control":
        (c.archives[0] / "unknown").write_bytes(b"preserve")
    elif fault == "lock-bytes":
        (installation.COMMISSION_CONTROL / "lifecycle.lock").write_bytes(b"changed")
    c.review.write_text(json.dumps(c.document))
    if fault == "review-mode":
        c.review.chmod(0o644)
    migration = None

    def verify():
        nonlocal migration
        migration = installation.AbortedConfigMigration(c.review, c.tree, c.transactions)
        migration.acquire()
        migration.check_tree(c.release)

    try:
        if fault is None:
            verify()
        else:
            with pytest.raises(installation.PreparationBlocked):
                verify()
    finally:
        if migration is not None:
            migration.close()


@native_migration
@pytest.mark.parametrize("fault", [
    "target", "wrapper", "abort", "sudoers", "review", "oldest", "middle", "current",
    "predecessor", "ancestry", "daily", "boot", "historical-wrapper", "historical-abort",
])
def test_main27_worker_final_readback_preserves_intervening_changes(config_only, monkeypatch, fault):
    c = config_only
    root = c.review.parent
    target = installation.RELEASES / ("f" * 40)
    (target / "source").mkdir(parents=True)
    wrapper, rule = root / "bin" / "resume", root / "sudoers" / "resume"
    wrapper.parent.mkdir()
    rule.parent.mkdir()
    monkeypatch.setattr(installation, "WRAPPER", wrapper)
    monkeypatch.setattr(installation, "SUDOERS", rule)
    wrapper.write_text(installation.wrapper(c.release, historical=fault == "historical-wrapper"))
    wrapper.chmod(0o755)
    rule.write_bytes(installation.sudoers())
    rule.chmod(0o440)
    abort = wrapper.with_name("strategy-lab-azure-commission-abort")
    abort.write_text(installation.abort_wrapper(c.release, historical=fault == "historical-abort"))
    abort.chmod(0o755)
    abort_rule = rule.with_name("strategy-lab-azure-commission-abort")
    abort_rule.write_text(f'ubuntu ALL=(root) NOPASSWD: {abort} ""\n')
    abort_rule.chmod(0o440)
    tree = installation.tree_digest(target)
    mutation = {
        "target": target / "unexpected", "wrapper": wrapper, "abort": abort, "sudoers": rule,
        "review": c.review, "oldest": c.archives[0] / "aborted.json", "middle": c.archives[1] / "aborted.json",
        "current": installation.COMMISSION_CONTROL / "aborted.json",
        "predecessor": c.release / "unexpected", "ancestry": c.readiness / "unexpected",
        "daily": installation.DAILY_POLICY, "boot": installation.BOOTSTRAP,
    }.get(fault)
    calls = []

    def worker(command, **options):
        calls.append(command)
        assert command[:3] == [str(target / "venv" / "bin" / "python"), "-I", "-B"]
        assert "azure_commission.verify_aborted_config_migration(" in command[-1]
        mutation.write_bytes(b"intervening-write")

    monkeypatch.setattr(installation.subprocess, "run", worker)
    migration = installation.AbortedConfigMigration(c.review, c.tree, c.transactions)
    try:
        migration.acquire()
        with pytest.raises((installation.PreparationBlocked, ValueError)):
            migration.check(target, tree)
    finally:
        migration.close()
    if mutation is None:
        assert calls == []
    else:
        assert len(calls) == 1 and mutation.read_bytes() == b"intervening-write"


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


@native_migration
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
    assert "deploy/ibkr-docker/docker_identity.py" not in inventory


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
    # UID1000 must not need to traverse the private CI checkout to read Git objects.
    subprocess.run(["git", "-c", f"safe.directory={source}", "clone", "-q", "--shared", "--dissociate", "--no-checkout",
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
    monkeypatch.setattr(installation, "verify_previous", isolated_previous_verifier(
        installation.__dict__, Path(installation.__file__).read_text(),
    ))
    private = root / "private-install-state"
    private.mkdir(mode=0o700)
    (private / "retained").write_bytes(b"synthetic-private-state-must-not-be-read-or-changed")
    return SimpleNamespace(
        root=root, old=old, before=before, wrapper=wrapper, sudoers=sudoers, repo=repo, git=git,
        private=private, bundle=bundle, sha=head, pin=hashlib.sha256((old_bundle / "requirements.lock").read_bytes()).hexdigest(),
        previous=previous, target=releases / head, record=root / "migrations" / f"{previous}-{head}.json",
    )


@native_migration
def test_standalone83_sidecar_preparer_imports_only_after_exact_host_check():
    script = f"""
import sys
from pathlib import Path
sys.path.insert(0, {str(DIRECTORY)!r})
import install_azure_host as installer
installer.REPO = Path({str(DIRECTORY.parents[1])!r})
assert str(installer.REPO) not in sys.path
checked = []
installer.check_host = lambda sha: checked.append(sha)
class ReachedReview(Exception):
    pass
def root_path(*args, **kwargs):
    assert checked == ["synthetic-reviewed-main"]
    raise ReachedReview
installer.root_path = root_path
try:
    installer.prepare_missed_first_sidecar(Path("unused"), "synthetic-reviewed-main")
except ReachedReview:
    print("isolated-preparer-import-ok")
else:
    raise AssertionError("Private review must not be bypassed")
"""
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", script], check=True, capture_output=True,
        text=True, timeout=30, env=installation.BUILD_ENV,
    )
    assert result.stdout.strip() == "isolated-preparer-import-ok"


@native_migration
@pytest.mark.parametrize("fault", [None, "tree", "wrapper", "deploy-owned"])
def test_actual83_sidecar_preparation_retains_installed_wrappers_and_bot_identity(
    tmp_path, monkeypatch, native_wheels, request, fault,
):
    monkeypatch.syspath_prepend(str(DIRECTORY))
    import missed_first_session as rollover

    host = installed_host(tmp_path, monkeypatch, native_wheels, request, installation.UNUSED_FIRST_SHA)
    if fault == "deploy-owned":
        for path in [host.repo, *host.repo.rglob("*")]:
            os.chown(path, 1000, 1000, follow_symlinks=False)
        monkeypatch.setitem(installation.BUILD_ENV, "GIT_CONFIG_NOSYSTEM", "1")
        monkeypatch.setitem(installation.BUILD_ENV, "GIT_CONFIG_GLOBAL", "/dev/null")
    review = {"selection": {
        "helper_release": host.sha, "previous_tree_sha256": host.before,
        "previous_lock_sha256": host.pin,
    }}
    monkeypatch.setattr(rollover, "load_review", lambda: review)
    control, abort = host.root / "rollover", host.root / "bin" / "rollover-abort"
    monkeypatch.setattr(rollover, "CONTROL", control)
    monkeypatch.setattr(rollover, "ABORT", abort)
    before = host.wrapper.read_bytes(), host.sudoers.read_bytes()
    old_abort = host.wrapper.with_name("strategy-lab-azure-commission-abort")
    old_abort_body = old_abort.read_bytes()
    actual_run = installation.subprocess.run
    probes = []

    def run(command, **kwargs):
        if command[-1] == "--first-session-rollover-inspect":
            probes.append(command)
            assert installation.tree_digest(host.old) == host.before
            assert (host.wrapper.read_bytes(), host.sudoers.read_bytes()) == before
            assert (host.target / "source" / "deploy" / "ibkr-docker" / "missed_first_session.py").is_file()
            return SimpleNamespace(returncode=0)
        return actual_run(command, **kwargs)

    monkeypatch.setattr(installation.subprocess, "run", run)
    if fault == "tree":
        review["selection"]["previous_tree_sha256"] = "0" * 64
    elif fault == "wrapper":
        host.wrapper.write_bytes(b"unknown control")
    if fault in {None, "deploy-owned"}:
        installation.prepare_missed_first_sidecar(host.bundle, host.sha)
        assert len(probes) == 1
        assert (control / ("prepared-" + host.sha + ".json")).is_file()
        assert abort.read_bytes() == installation.wrapper(host.target).replace(
            "/launcher.py\n", "/launcher.py --first-session-rollover-abort\n",
        ).encode()
        assert (host.wrapper.read_bytes(), host.sudoers.read_bytes()) == before
    else:
        with pytest.raises(preparation.PreparationBlocked):
            installation.prepare_missed_first_sidecar(host.bundle, host.sha)
        assert probes == [] and not abort.exists()
    assert installation.tree_digest(host.old) == host.before
    assert old_abort.read_bytes() == old_abort_body


def isolated_previous_verifier(namespace, source, *, git_environment=None, standalone=False):
    """Match the real CLI process: do not inherit pytest's marshal reference state."""
    def verify(previous, pin, workspace):
        payload = {
            "source": source, "directory": str(DIRECTORY), "previous": previous, "pin": pin,
            "workspace": str(workspace), "repo": str(namespace["REPO"]),
            "releases": str(namespace["RELEASES"]), "sources": namespace["SOURCES"],
        }
        script = """
import json, sys
from pathlib import Path
request = json.load(sys.stdin)
sys.path.insert(0, request["directory"])
scope = {"__name__": "isolated_real_installer"}
exec(compile(request["source"], "actual_installer.py", "exec"), scope)
scope.update(REPO=Path(request["repo"]), RELEASES=Path(request["releases"]), SOURCES=request["sources"])
result = scope["verify_previous"](request["previous"], request["pin"], Path(request["workspace"]))
print(json.dumps({"tree_sha256": result}))
"""
        if standalone:
            del payload["source"]
            script = """
import json, sys
from pathlib import Path
request = json.load(sys.stdin)
sys.path.insert(0, request["directory"])
import install_azure_host as installer
installer.REPO = Path(request["repo"])
installer.RELEASES = Path(request["releases"])
print(json.dumps({"tree_sha256": installer.verify_previous(
    request["previous"], request["pin"], Path(request["workspace"]))}))
"""
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-c", script],
                input=json.dumps(payload).encode(), check=True, capture_output=True,
                timeout=120, env={**installation.BUILD_ENV, **(git_environment or {})},
            )
        except subprocess.CalledProcessError as exc:
            raise preparation.PreparationBlocked(
                "Actual isolated predecessor verifier refused:\n" + exc.stderr.decode(errors="replace"),
            ) from exc
        document = json.loads(result.stdout)
        assert set(document) == {"tree_sha256"}
        digest = document["tree_sha256"]
        assert isinstance(digest, str) and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
        return digest

    return verify


def migrate_host(host):
    installation.migrate(
        host.bundle, host.sha, host.previous, host.pin,
        host.before if host.previous in (installation.RELEASED_SHA, installation.COMMISSION_SHA) else None,
    )


@pytest.fixture
def cached_commission_host(commission_host, monkeypatch, native_wheels):
    """Actual historical9d install/migration to e874, then harmless imports in its real venv."""
    host = commission_host
    head = host.sha
    previous = installation.CACHED_COMMISSION_SHA
    host.git("checkout", "-q", "-B", "main", previous)
    host.git("update-ref", "refs/remotes/origin/main", previous)
    namespaces = {}
    for name in ("prepare", "install"):
        namespace = {"__name__": "offline_e874_" + name}
        filename = f"deploy/ibkr-docker/{name}_azure_host.py"
        with monkeypatch.context() as historical:
            if name == "install":
                historical.setattr(preparation, "SOURCES", namespaces["prepare"]["SOURCES"])
            exec(compile(host.git("show", f"{previous}:{filename}"), filename, "exec"), namespace)
        namespaces[name] = namespace
    old_bundle = host.root / "e874-bundle"
    namespaces["prepare"]["prepare"](host.repo, native_wheels[0], old_bundle)
    historical = namespaces["install"]
    for name in ("REPO", "RELEASES", "WRAPPER", "SUDOERS", "DAILY_POLICY", "BOOTSTRAP",
                 "COMMISSION_POLICY", "COMMISSION_CONTROL"):
        historical[name] = getattr(installation, name)
    historical["verify_previous"] = isolated_previous_verifier(
        historical, host.git("show", f"{previous}:deploy/ibkr-docker/install_azure_host.py").decode(),
    )
    historical["migrate"](old_bundle, previous, host.previous, host.pin, host.before)
    original_record = host.record.parent / f"{host.previous}-{previous}.json"
    old9d, old9d_tree = host.old, host.before
    host.old = installation.RELEASES / previous
    host.before = installation.tree_digest(host.old)
    host.pin = installation.sha256((host.old / "requirements.lock").read_bytes())
    host.previous = previous
    host.record = original_record.parent / f"{previous}-{head}.json"
    host.git("checkout", "-q", "-B", "main", head)
    host.git("update-ref", "refs/remotes/origin/main", head)
    root = host.old / "source"
    subprocess.run(
        [str(host.old / "venv" / "bin" / "python"), "-I", "-c",
         f"import sys; sys.path[:0]=[{str(root)!r},{str(root / 'deploy' / 'ibkr-docker')!r}]; import azure_resume"],
        check=True, capture_output=True, timeout=30, env=installation.BUILD_ENV,
    )
    observed = installation.tree_digest(host.old)
    assert observed != host.before and list((host.old / "source").rglob("*.pyc"))
    review, document = cache_review(host.root, host.before, observed, original_record)
    host.review, host.document = review, document
    host.old9d, host.old9d_tree = old9d, old9d_tree
    host.original_record, host.original_record_bytes = original_record, original_record.read_bytes()
    return host


@native_migration
@pytest.mark.parametrize("fault", ["source", "bytecode", "permission", "inventory"])
def test_actual_isolated_verifier_retains_strict_mutation_refusals(legacy_host, fault):
    host = legacy_host
    workspace = host.root / "isolated-verification"
    workspace.mkdir(mode=0o700)
    if fault == "source":
        host.old.joinpath("source", *installation.LEGACY_SOURCES[0].split("/")).write_bytes(b"tampered")
    elif fault == "bytecode":
        next((host.old / "venv" / "lib").rglob("*.pyc")).write_bytes(b"tampered")
    elif fault == "permission":
        (host.old / "launcher.py").chmod(0o666)
    else:
        (host.old / "unexpected").write_bytes(b"retain unknown inventory")
    before = host.wrapper.read_bytes()
    with pytest.raises(preparation.PreparationBlocked) as failure:
        installation.verify_previous(host.previous, host.pin, workspace)
    assert isinstance(failure.value.__cause__, subprocess.CalledProcessError)
    assert failure.value.__cause__.stderr
    assert host.wrapper.read_bytes() == before and not host.target.exists() and not host.record.exists()


@pytest.fixture
def readiness_host(
    cached_commission_host, monkeypatch, native_wheels,
):
    host = cached_commission_host
    head = host.sha
    previous = installation.READINESS_SHA
    host.git("checkout", "-q", "-B", "main", previous)
    host.git("update-ref", "refs/remotes/origin/main", previous)
    namespaces = {}
    for name in ("prepare", "install"):
        namespace = {"__name__": "offline_a931_" + name}
        filename = f"deploy/ibkr-docker/{name}_azure_host.py"
        with monkeypatch.context() as historical:
            if name == "install":
                historical.setattr(preparation, "SOURCES", namespaces["prepare"]["SOURCES"])
            exec(compile(host.git("show", f"{previous}:{filename}"), filename, "exec"), namespace)
        namespaces[name] = namespace
    old_bundle = host.root / "a931-bundle"
    namespaces["prepare"]["prepare"](host.repo, native_wheels[0], old_bundle)
    historical = namespaces["install"]
    for name in ("REPO", "RELEASES", "WRAPPER", "SUDOERS", "DAILY_POLICY", "BOOTSTRAP",
                 "COMMISSION_POLICY", "COMMISSION_CONTROL"):
        historical[name] = getattr(installation, name)
    historical["verify_previous"] = isolated_previous_verifier(
        historical, host.git("show", f"{previous}:deploy/ibkr-docker/install_azure_host.py").decode(),
    )
    actual_run = installation.subprocess.run

    def historical_worker(command, **options):
        if command[-2:-1] == ["-c"] and " azure_commission.verify_aborted_helper_migration(" in command[-1]:
            command = [*command[:-1], command[-1].replace(
                " azure_commission.verify_aborted_helper_migration(",
                " azure_commission.verify_aborted_helper_migration=lambda path: None\n"
                " azure_commission.verify_aborted_helper_migration(",
            )]
        assert command[0] not in ("docker", "az", "systemctl", "runuser")
        return actual_run(command, **options)

    with monkeypatch.context() as external:
        external.setattr(installation.subprocess, "run", historical_worker)
        historical["migrate"](old_bundle, previous, host.previous, host.pin, host.before, host.review)
    original_record = host.record.parent / f"{host.previous}-{previous}.json"
    cached_tree = installation.tree_digest(host.old)
    old = installation.RELEASES / previous
    before = installation.tree_digest(old)
    assert not list((old / "source").rglob("*.pyc"))
    review, document, archive = readiness_review(host.root, before, original_record)
    host.readiness = SimpleNamespace(
        old=old, before=before, review=review, document=document, archive=archive,
        record=original_record, cached_tree=cached_tree,
    )
    return host


@native_migration
def test_actual_a931_forward_migration_retains_both_histories_and_resumes_each_control_boundary(
    readiness_host, monkeypatch, native_wheels,
):
    host = readiness_host
    head, previous = host.sha, installation.READINESS_SHA
    old, before = host.readiness.old, host.readiness.before
    review, document, archive = host.readiness.review, host.readiness.document, host.readiness.archive
    original_record, cached_tree = host.readiness.record, host.readiness.cached_tree
    actual_run = installation.subprocess.run
    # Commit the current implementation only inside the disposable clean-main fixture.
    host.git("checkout", "-q", "-B", "main", head)
    for name in ("azure_commission.py", "install_azure_host.py"):
        (host.repo / "deploy" / "ibkr-docker" / name).write_bytes((DIRECTORY / name).read_bytes())
    host.git("add", "deploy/ibkr-docker/azure_commission.py", "deploy/ibkr-docker/install_azure_host.py")
    host.git("-c", "user.name=Offline", "-c", "user.email=offline@example.invalid",
             "commit", "-qm", "Current finite a931 fixture", "--allow-empty")
    target_sha = host.git("rev-parse", "HEAD").decode().strip()
    host.git("update-ref", "refs/remotes/origin/main", target_sha)
    bundle = host.root / "a931-target-bundle"
    preparation.prepare(host.repo, native_wheels[0], bundle)
    target = installation.RELEASES / target_sha
    record = original_record.parent / f"{previous}-{target_sha}.json"
    pin = installation.sha256((old / "requirements.lock").read_bytes())
    monkeypatch.setattr(installation, "verify_previous", isolated_previous_verifier(
        installation.__dict__, "", standalone=True,
    ))
    old_record_bytes = original_record.read_bytes()
    old_wrapper = host.wrapper.read_bytes()
    abort = host.wrapper.with_name("strategy-lab-azure-commission-abort")
    old_abort = abort.read_bytes()
    assert old_wrapper == installation.wrapper(old).encode()
    assert old_abort == installation.abort_wrapper(old).encode()
    verification = host.root / "a931-verification"
    verification.mkdir(mode=0o700)
    source = old / "source" / "deploy" / "ibkr-docker" / "azure_commission.py"
    cache = Path(py_compile.compile(str(source), doraise=True))
    with pytest.raises(preparation.PreparationBlocked):
        installation.verify_previous(previous, pin, verification)
    cache.unlink()
    cache.parent.rmdir()
    bytecode = next((old / "venv" / "lib").rglob("*.pyc"))
    raw = bytecode.read_bytes()
    observed = marshal.loads(raw[16:])
    for changed in (raw[:16] + b"malformed", raw[:16] + marshal.dumps(observed.replace(co_filename="/foreign.py"))):
        bytecode.write_bytes(changed)
        with pytest.raises(preparation.PreparationBlocked):
            installation.verify_previous(previous, pin, verification)
    bytecode.write_bytes(raw)
    assert installation.tree_digest(old) == before and not target.exists()
    protected = {path: path.read_bytes() for directory in (installation.COMMISSION_CONTROL, archive)
                 for path in directory.iterdir()}
    protected[host.sudoers] = host.sudoers.read_bytes()
    calls = []

    def run(command, **options):
        if command[-2:-1] == ["-c"] and " azure_commission.verify_aborted_readiness_migration(" in command[-1]:
            calls.append(command)
            assert command[:3] == [str(target / "venv" / "bin" / "python"), "-I", "-B"]
            command = [*command[:-1], command[-1].replace(
                " azure_commission.verify_aborted_readiness_migration(",
                " assert callable(azure_commission.verify_aborted_readiness_migration)\n"
                " azure_commission.verify_aborted_readiness_migration=lambda path: None\n"
                " azure_commission.verify_aborted_readiness_migration(",
            )]
            result = actual_run(command, **options)
            if len(calls) in (1, 3, 6):
                raise subprocess.CalledProcessError(1, ["synthetic-quiescence-interruption"])
            return result
        assert command[0] not in ("docker", "az", "systemctl", "runuser")
        return actual_run(command, **options)

    monkeypatch.setattr(installation.subprocess, "run", run)

    def migrate():
        installation.migrate(bundle, target_sha, previous, pin, before, attempt_review=review)

    for stage in range(3):
        with pytest.raises(subprocess.CalledProcessError):
            migrate()
        assert json.loads(record.read_bytes())["state"] == "ready"
        assert host.wrapper.read_bytes() == (old_wrapper if stage == 0 else installation.wrapper(target).encode())
        assert abort.read_bytes() == (installation.abort_wrapper(target).encode() if stage == 2 else old_abort)
    migrate()
    committed = json.loads(record.read_bytes())
    assert committed["state"] == "committed" and committed["legacy_tree_sha256"] == before
    assert committed["attempt_review_sha256"] == installation.sha256(review.read_bytes())
    assert committed["predecessor_transaction_sha256"] == document["predecessor_transaction_sha256"]
    assert host.wrapper.read_bytes() == installation.wrapper(target).encode()
    assert abort.read_bytes() == installation.abort_wrapper(target).encode()
    target_tree = installation.tree_digest(target)
    migrate()
    assert len(calls) == 12 and installation.tree_digest(target) == target_tree
    assert installation.tree_digest(old) == before and not list((old / "source").rglob("*.pyc"))
    assert installation.tree_digest(host.old) == cached_tree
    assert installation.tree_digest(host.old9d) == host.old9d_tree
    assert original_record.read_bytes() == old_record_bytes
    assert all(path.read_bytes() == body for path, body in protected.items())


@pytest.fixture
def config_host(readiness_host, monkeypatch, native_wheels):
    host = readiness_host
    previous = installation.CONFIG_CHECK_SHA
    host.git("checkout", "-q", "-B", "main", previous)
    host.git("update-ref", "refs/remotes/origin/main", previous)
    namespaces = {}
    for name in ("prepare", "install"):
        namespace = {"__name__": "offline_main27_" + name}
        filename = f"deploy/ibkr-docker/{name}_azure_host.py"
        with monkeypatch.context() as historical:
            if name == "install":
                historical.setattr(preparation, "SOURCES", namespaces["prepare"]["SOURCES"])
            exec(compile(host.git("show", f"{previous}:{filename}"), filename, "exec"), namespace)
        namespaces[name] = namespace
    bundle = host.root / "main27-bundle"
    namespaces["prepare"]["prepare"](host.repo, native_wheels[0], bundle)
    historical = namespaces["install"]
    for name in ("REPO", "RELEASES", "WRAPPER", "SUDOERS", "DAILY_POLICY", "BOOTSTRAP",
                 "COMMISSION_POLICY", "COMMISSION_CONTROL"):
        historical[name] = getattr(installation, name)
    historical["verify_previous"] = isolated_previous_verifier(
        historical, host.git("show", f"{previous}:deploy/ibkr-docker/install_azure_host.py").decode(),
    )
    actual_run = installation.subprocess.run

    def historical_worker(command, **options):
        if command[-2:-1] == ["-c"] and " azure_commission.verify_aborted_readiness_migration(" in command[-1]:
            command = [*command[:-1], command[-1].replace(
                " azure_commission.verify_aborted_readiness_migration(",
                " azure_commission.verify_aborted_readiness_migration=lambda path: None\n"
                " azure_commission.verify_aborted_readiness_migration(",
            )]
        assert command[0] not in ("docker", "az", "systemctl", "runuser")
        return actual_run(command, **options)

    with monkeypatch.context() as external:
        external.setattr(installation.subprocess, "run", historical_worker)
        historical["migrate"](
            bundle, previous, installation.READINESS_SHA,
            installation.sha256((host.readiness.old / "requirements.lock").read_bytes()),
            host.readiness.before, attempt_review=host.readiness.review,
        )
    old = installation.RELEASES / previous
    before = installation.tree_digest(old)
    record = host.record.parent / f"{installation.READINESS_SHA}-{previous}.json"
    review, document, archives = config_review(host.root, before, record, host.readiness.document)
    host.config = SimpleNamespace(
        old=old, before=before, record=record, review=review, document=document, archives=archives,
    )
    return host


@native_migration
def test_actual_main27_forward_migration_retains_three_histories_and_resumes_each_control_boundary(
    config_host, monkeypatch, native_wheels,
):
    host = config_host
    c = host.config
    previous = installation.CONFIG_CHECK_SHA
    host.git("checkout", "-q", "-B", "main", host.sha)
    for name in ("azure_commission.py", "install_azure_host.py"):
        (host.repo / "deploy" / "ibkr-docker" / name).write_bytes((DIRECTORY / name).read_bytes())
    host.git("add", "deploy/ibkr-docker/azure_commission.py", "deploy/ibkr-docker/install_azure_host.py")
    host.git("-c", "user.name=Offline", "-c", "user.email=offline@example.invalid",
             "commit", "-qm", "Current finite main27 fixture", "--allow-empty")
    target_sha = host.git("rev-parse", "HEAD").decode().strip()
    host.git("update-ref", "refs/remotes/origin/main", target_sha)
    bundle = host.root / "main27-target-bundle"
    preparation.prepare(host.repo, native_wheels[0], bundle)
    target = installation.RELEASES / target_sha
    record = c.record.parent / f"{previous}-{target_sha}.json"
    pin = installation.sha256((c.old / "requirements.lock").read_bytes())
    monkeypatch.setattr(installation, "verify_previous", isolated_previous_verifier(
        installation.__dict__, "", standalone=True,
    ))
    verification = host.root / "main27-verification"
    verification.mkdir(mode=0o700)
    # This first check is the actual standalone CLI verifier, not a pytest-context comparison.
    assert installation.verify_previous(previous, pin, verification) == c.before
    source = c.old / "source" / "deploy" / "ibkr-docker" / "azure_commission.py"
    cache = Path(py_compile.compile(str(source), doraise=True))
    with pytest.raises(preparation.PreparationBlocked):
        installation.verify_previous(previous, pin, verification)
    cache.unlink()
    cache.parent.rmdir()
    bytecode = next((c.old / "venv" / "lib").rglob("*.pyc"))
    raw = bytecode.read_bytes()
    observed = marshal.loads(raw[16:])
    for changed in (
        raw[:16] + b"malformed", raw + b"trailing",
        raw[:16] + marshal.dumps(observed.replace(co_filename="/foreign.py")),
    ):
        bytecode.write_bytes(changed)
        with pytest.raises(preparation.PreparationBlocked):
            installation.verify_previous(previous, pin, verification)
    bytecode.write_bytes(raw)
    protected = {path: path.read_bytes()
                 for directory in (*c.archives, installation.COMMISSION_CONTROL)
                 for path in directory.iterdir()}
    protected[host.sudoers] = host.sudoers.read_bytes()
    original_trees = {path: installation.tree_digest(path) for path in (
        host.old9d, host.old, host.readiness.old, c.old,
    )}
    original_transactions = {path: path.read_bytes() for path in c.record.parent.iterdir()}
    old_wrapper = host.wrapper.read_bytes()
    abort = host.wrapper.with_name("strategy-lab-azure-commission-abort")
    old_abort = abort.read_bytes()
    assert old_wrapper == installation.wrapper(c.old).encode()
    assert old_abort == installation.abort_wrapper(c.old).encode()
    actual_run, calls = installation.subprocess.run, []

    def run(command, **options):
        if command[-2:-1] == ["-c"] and " azure_commission.verify_aborted_config_migration(" in command[-1]:
            calls.append(command)
            assert command[:3] == [str(target / "venv" / "bin" / "python"), "-I", "-B"]
            command = [*command[:-1], command[-1].replace(
                " azure_commission.verify_aborted_config_migration(",
                " assert callable(azure_commission.verify_aborted_config_migration)\n"
                " azure_commission.verify_aborted_config_migration=lambda path: None\n"
                " azure_commission.verify_aborted_config_migration(",
            )]
            result = actual_run(command, **options)
            if len(calls) in (1, 3, 6):
                raise subprocess.CalledProcessError(1, ["synthetic-quiescence-interruption"])
            if len(calls) == 9:
                abort.write_bytes(old_abort)
            return result
        assert command[0] not in ("docker", "az", "systemctl", "runuser")
        return actual_run(command, **options)

    monkeypatch.setattr(installation.subprocess, "run", run)

    def migrate():
        installation.migrate(bundle, target_sha, previous, pin, c.before, attempt_review=c.review)

    for stage in range(3):
        with pytest.raises(subprocess.CalledProcessError):
            migrate()
        assert json.loads(record.read_bytes())["state"] == "ready"
        assert host.wrapper.read_bytes() == (old_wrapper if stage == 0 else installation.wrapper(target).encode())
        assert abort.read_bytes() == (installation.abort_wrapper(target).encode() if stage == 2 else old_abort)
    with pytest.raises(preparation.PreparationBlocked):
        migrate()
    assert json.loads(record.read_bytes())["state"] == "ready"
    assert abort.read_bytes() == old_abort
    migrate()
    committed = json.loads(record.read_bytes())
    assert committed["state"] == "committed" and committed["legacy_tree_sha256"] == c.before
    assert committed["attempt_review_sha256"] == installation.sha256(c.review.read_bytes())
    assert committed["predecessor_transaction_sha256"] == c.document["predecessor_transaction_sha256"]
    assert committed["history_sha256"] == c.document["history_sha256"]
    target_tree = installation.tree_digest(target)
    migrate()
    assert len(calls) == 15 and installation.tree_digest(target) == target_tree
    assert all(installation.tree_digest(path) == tree for path, tree in original_trees.items())
    assert all(path.read_bytes() == body for path, body in original_transactions.items())
    assert all(path.read_bytes() == body for path, body in protected.items())
    assert not list((c.old / "source").rglob("*.pyc"))
    assert host.wrapper.read_bytes() == installation.wrapper(target).encode()
    assert abort.read_bytes() == installation.abort_wrapper(target).encode()


@native_migration
@pytest.mark.parametrize("fault", [None, "first-check", "late-check"])
def test_actual_e874_cache_migration_preserves_both_historical_trees_and_rechecks_before_each_control(
    cached_commission_host, monkeypatch, fault,
):
    host = cached_commission_host
    actual_run = installation.subprocess.run
    checks = 0
    failed = False
    old_wrapper = host.wrapper.read_bytes()
    abort = host.wrapper.with_name("strategy-lab-azure-commission-abort")
    old_abort = abort.read_bytes()
    original_sudoers = host.sudoers.read_bytes()
    observed = installation.tree_digest(host.old)
    retained = {path: path.read_bytes() for path in installation.COMMISSION_CONTROL.iterdir()}

    def run(command, **options):
        nonlocal checks, failed
        assert command[0] != str(host.old / "venv" / "bin" / "python")
        if command[-2:-1] == ["-c"] and "verify_aborted_helper_migration" in command[-1]:
            checks += 1
            assert command[:3] == [str(host.target / "venv" / "bin" / "python"), "-I", "-B"]
            assert options["capture_output"] and options["timeout"] == 120
            # Only external host/cloud quiescence is stubbed here; companion native tests exercise it.
            command = [*command[:-1], command[-1].replace(
                " azure_commission.verify_aborted_helper_migration(",
                " azure_commission.verify_aborted_helper_migration=lambda path: None\n"
                " azure_commission.verify_aborted_helper_migration(",
            )]
            result = actual_run(command, **options)
            if not failed and ((fault == "first-check" and checks == 1) or (fault == "late-check" and checks == 2)):
                failed = True
                raise subprocess.CalledProcessError(1, ["synthetic-read-only-quiescence"])
            return result
        assert not any(name in command for name in ("docker", "az", "systemctl", "runuser"))
        return actual_run(command, **options)

    monkeypatch.setattr(installation.subprocess, "run", run)

    def migrate():
        installation.migrate(host.bundle, host.sha, host.previous, host.pin, host.before, host.review)

    if fault:
        with pytest.raises(subprocess.CalledProcessError):
            migrate()
        assert json.loads(host.record.read_bytes())["state"] == "ready"
        assert abort.read_bytes() == old_abort
        assert host.wrapper.read_bytes() == (old_wrapper if fault == "first-check"
                                            else installation.wrapper(host.target).encode())
    migrate()
    state = json.loads(host.record.read_bytes())
    assert state["state"] == "committed"
    assert state["original_tree_sha256"] == host.before
    assert state["observed_tree_sha256"] == state["legacy_tree_sha256"] == observed
    assert state["predecessor_transaction_sha256"] == installation.sha256(host.original_record_bytes)
    assert host.original_record.read_bytes() == host.original_record_bytes
    assert installation.tree_digest(host.old) == observed
    assert installation.tree_digest(host.old9d) == host.old9d_tree
    assert host.wrapper.read_bytes() == installation.wrapper(host.target).encode()
    assert abort.read_bytes() == installation.abort_wrapper(host.target).encode()
    assert host.sudoers.read_bytes() == original_sudoers
    assert {path: path.read_bytes() for path in installation.COMMISSION_CONTROL.iterdir()} == retained
    target_tree = installation.tree_digest(host.target)
    migrate()
    assert installation.tree_digest(host.target) == target_tree
    assert checks >= 4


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
    assert abort.read_bytes() == installation.abort_wrapper(host.old, historical=True).encode()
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
    git_environment = {
        "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": str(host.repo),
    }
    for key, value in git_environment.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(installation, "verify_previous", isolated_previous_verifier(
        installation.__dict__, Path(installation.__file__).read_text(), git_environment=git_environment,
    ))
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
