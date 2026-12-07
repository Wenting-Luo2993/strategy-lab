"""Offline host artifact/import and fixed root launcher tests; no install or cloud calls."""

import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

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
