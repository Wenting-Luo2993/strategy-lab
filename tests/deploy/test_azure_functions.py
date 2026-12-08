"""Actual Functions decorator and controller hosting boundaries; no cloud invocation."""

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "ibkr-docker"))
try:
    import azure_controller as controller
    import prepare_azure_functions as builder
    import prepare_azure_host as host_package
    spec = importlib.util.spec_from_file_location("function_app", ROOT / "deploy" / "azure-functions" / "function_app.py")
    function = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(function)
finally:
    sys.path.remove(str(ROOT / "deploy" / "ibkr-docker"))


@pytest.fixture
def package(tmp_path, monkeypatch):
    policy = {
        "schema": 1, "storage": "syntheticstorage", "job_seconds": 570,
        "runtime_policy": {
            "schema": 1, "storage": "syntheticstorage",
            "vm_id": "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-strategylab-paper-eus/providers/Microsoft.Compute/virtualMachines/vm-strategylab-paper-eus",
            "data_uuid": "00000000-0000-0000-0000-000000000002",
            "release_sha": "a" * 40, "image_sha": "b" * 64,
            "settings_sha": "c" * 64, "ruleset_sha": "d" * 64,
            "calendar": {
                "schema": 1, "calendar": "XNYS", "version": "synthetic",
                "first_day": "2026-12-07", "last_day": "2026-12-07",
                "sessions": {
                    "2026-12-07": {"open": "2026-12-07T14:30:00+00:00",
                                   "close": "2026-12-07T21:00:00+00:00", "early_close": False},
                },
            },
        },
    }
    raw = json.dumps(policy).encode()
    manifest = {"candidate_only": False, "release_sha": "a" * 40,
                "policy_sha": hashlib.sha256(raw).hexdigest()}
    (tmp_path / "policy.json").write_bytes(raw)
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(function, "ROOT", tmp_path)
    return tmp_path, policy, manifest


def test_actual_functions_decorator_uses_monitored_utc_timer_without_startup_replay():
    binding = function.app.get_functions()[0].get_bindings()[0].get_dict_repr()
    assert binding["type"] == "timerTrigger"
    assert binding["schedule"] == "0 15,30 * * * *"
    assert binding["runOnStartup"] is False and binding["useMonitor"] is True


def test_default_heartbeat_only_never_reads_policy_identity_or_controller(monkeypatch, caplog):
    monkeypatch.delenv("SL_CONTROLLER_MODE", raising=False)
    monkeypatch.setattr(function, "run_policy", lambda *args, **kwargs: pytest.fail("Unexpected cloud action"))
    with caplog.at_level("INFO"):
        function.paper_lifecycle(SimpleNamespace(past_due=True))
    assert "SL_HEARTBEAT " in caplog.text and "heartbeat-only" in caplog.text


def test_controller_mode_reuses_exact_policy_and_identity_even_when_timer_is_late(package, monkeypatch):
    _, policy, _ = package
    monkeypatch.setenv("SL_CONTROLLER_MODE", "controller")
    calls = []
    monkeypatch.setattr(function, "run_policy", lambda document, identity, **kwargs:
                        calls.append((document, identity)) or 0)
    function.paper_lifecycle(SimpleNamespace(past_due=True))
    assert calls[0][0] == policy and isinstance(calls[0][1], controller.FunctionsIdentity)


@pytest.mark.parametrize("fault", ["candidate", "revision", "policy", "deadline", "mode", "dispatch"])
def test_hosting_failure_refuses_success_and_logs_only_redacted_evidence(package, monkeypatch, caplog, fault):
    root, policy, manifest = package
    monkeypatch.setenv("SL_CONTROLLER_MODE", "unsupported" if fault == "mode" else "controller")
    if fault == "candidate":
        manifest["candidate_only"] = True
    elif fault == "revision":
        manifest["release_sha"] = "b" * 40
    elif fault == "policy":
        manifest["policy_sha"] = "0" * 64
    elif fault == "deadline":
        policy["job_seconds"] = 600
        raw = json.dumps(policy).encode()
        (root / "policy.json").write_bytes(raw)
        manifest["policy_sha"] = hashlib.sha256(raw).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest))
    calls = []
    monkeypatch.setattr(function, "run_policy", lambda *args, **kwargs: calls.append(True) or 1)
    with pytest.raises(controller.LifecycleBlocked):
        function.paper_lifecycle(SimpleNamespace(past_due=False))
    assert calls == ([True] if fault == "dispatch" else [])
    assert "SL_FAILURE " in caplog.text and "syntheticstorage" not in caplog.text


def test_functions_identity_uses_only_required_local_endpoint_version(monkeypatch):
    monkeypatch.setenv("IDENTITY_ENDPOINT", "http://169.254.130.1:8081/msi/token")
    monkeypatch.setenv("IDENTITY_HEADER", "synthetic-local-header")
    calls = []
    monkeypatch.setattr(controller, "read_json_url", lambda url, headers: calls.append((url, headers)) or {
        "access_token": "synthetic-token",
        "expires_on": str(int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())),
    })
    assert controller.FunctionsIdentity().get_token("https://management.azure.com/.default").token == "synthetic-token"
    assert parse_qs(urlsplit(calls[0][0]).query) == {
        "resource": ["https://management.azure.com/"], "api-version": ["2019-08-01"],
    }
    with pytest.raises(controller.LifecycleBlocked):
        controller.AutomationIdentity().get_token("https://management.azure.com/.default")
    monkeypatch.setenv("IDENTITY_ENDPOINT", "https://external.invalid/msi/token")
    with pytest.raises(controller.LifecycleBlocked):
        controller.FunctionsIdentity().get_token("https://management.azure.com/.default")
    assert len(calls) == 1


@pytest.fixture
def function_build_repo(tmp_path):
    repo = tmp_path / "repo"
    for name in (*host_package.SOURCES,
                 "deploy/azure-functions/function_app.py",
                 "deploy/azure-functions/host.json",
                 "deploy/azure-functions/requirements.txt"):
        target = repo.joinpath(*name.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT.joinpath(*name.split("/")), target)
    subprocess.run(["git", "-C", str(repo), "init", "-q", "-b", "main"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "core.autocrlf", "false"], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Offline",
                    "-c", "user.email=offline@example.invalid", "commit", "-qm", "fixture"], check=True)
    return repo


native_package = pytest.mark.skipif(
    sys.platform != "linux" or sys.version_info[:2] != (3, 12),
    reason="Actual LinuxPython3.12 package controls run in the native packaging CI job",
)


@native_package
@pytest.mark.parametrize("sdk", ["missing", "1.25.0"])
def test_function_package_refuses_missing_or_wrong_direct_sdk_before_install(
    tmp_path, function_build_repo, package, monkeypatch, sdk,
):
    from test_azure_host_package import wheel

    wheels = tmp_path / "wheels"
    wheels.mkdir()
    wheel(wheels)
    if sdk != "missing":
        wheel(wheels, "azure-functions", sdk)
    original_run, installs = subprocess.run, []

    def run(command, **options):
        if command[1:4] == ["-m", "pip", "install"]:
            installs.append(command)
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, **options)

    monkeypatch.setattr(builder.subprocess, "run", run)
    with pytest.raises(host_package.PreparationBlocked, match="pinned Functions SDK"):
        builder.build(function_build_repo, wheels, tmp_path / "artifact",
                      package[0] / "policy.json", candidate=True)
    assert not installs and not (tmp_path / "released-package.zip").exists()


@native_package
@pytest.mark.parametrize("installed_version", ["1.26.0", "1.25.0"])
def test_function_package_cannot_mask_missing_artifact_sdk_with_ambient_packages(
    tmp_path, function_build_repo, package, monkeypatch, installed_version,
):
    from test_azure_host_package import wheel

    wheels = tmp_path / "wheels"
    wheels.mkdir()
    wheel(wheels)
    wheel(wheels, "azure-functions", "1.26.0")
    original_run = subprocess.run
    subprocess.run([sys.executable, "-B", "-I", "-c", "import azure.functions"], check=True)

    def run(command, **options):
        if command[1:4] == ["-m", "pip", "install"]:
            target = Path(command[command.index("--target") + 1])
            metadata = target / f"azure_functions-{installed_version}.dist-info"
            metadata.mkdir(parents=True)
            (metadata / "METADATA").write_text(
                f"Name: azure-functions\nVersion: {installed_version}\n",
            )
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, **options)

    monkeypatch.setattr(builder.subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        builder.build(function_build_repo, wheels, tmp_path / "artifact",
                      package[0] / "policy.json", candidate=True)
    assert not (tmp_path / "released-package.zip").exists()
