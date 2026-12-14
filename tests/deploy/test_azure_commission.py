"""Disposable commissioning contracts; synthetic Docker/broker are never live acceptance."""

import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

DIRECTORY = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"
sys.path.insert(0, str(DIRECTORY))
try:
    import azure_commission as commission
    import azure_stop as stop
    import install_azure_host as installation
finally:
    sys.path.remove(str(DIRECTORY))

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, digest

NOW = datetime(2026, 12, 14, 22, tzinfo=timezone.utc)
NATIVE = pytest.mark.skipif(
    sys.platform != "linux" or getattr(os, "getuid", lambda: -1)() != 0,
    reason="Disposable root/UID1000 Linux file and directory contracts",
)


def policy(root):
    return {
        "schema": 1, "attempt_id": "c" * 32, "data_root": str(root), "data_uuid": "1" * 36,
        "release_sha": "a" * 40, "bot_image_sha": "b" * 64, "credentials_manifest": str(root / "credentials.json"),
        "storage": "syntheticstorage",
        "vm_id": "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/"
                 "rg-strategylab-paper-eus/providers/Microsoft.Compute/virtualMachines/vm-strategylab-paper-eus",
        "calendar_first": "2026-12-14", "calendar_last": "2026-12-31",
        "expires_at": (NOW + timedelta(minutes=14)).isoformat(), "exclusive_paper_login_reviewed": True,
    }


@pytest.mark.parametrize("at,blocked", [
    ("2026-12-14T14:24:59+00:00", False), ("2026-12-14T14:25:00+00:00", True),
    ("2026-12-14T21:05:59+00:00", True), ("2026-12-14T21:06:00+00:00", False),
    ("2026-07-06T13:25:00+00:00", True), ("2026-07-06T20:06:00+00:00", False),
    ("2026-12-13T15:00:00+00:00", False),
])
def test_commissioning_market_refusal_handles_dst_and_has_no_override(at, blocked):
    if blocked:
        with pytest.raises(LifecycleBlocked, match="market hours"):
            commission.outside_market(datetime.fromisoformat(at))
    else:
        commission.outside_market(datetime.fromisoformat(at))


def evidence():
    p = policy(Path("/mnt/synthetic"))
    p["credentials_manifest_sha"] = digest({"synthetic": True})
    proof = {
        "schema": 1, "runtime_policy": {"synthetic": True},
        "broker": {"account_sha": "d" * 64, "single_paper_account": True, "flat": True,
                   "working_orders": 0, "server_version": 180},
    }
    rows = [{"proof": copy.deepcopy(proof), "container_id": key * 64, "empty_before": True, "exit_code": 0,
             "excluded_inventory_sha": digest({})} for key in ("1", "2")]
    empty = json.dumps({"schema": 1, "mode": commission.MODE, "files": {}}, sort_keys=True).encode()
    return commission.stateless_evidence(p, proof["runtime_policy"], "e" * 64, rows, hashlib.sha256(empty).hexdigest())


@pytest.mark.parametrize("fault", [
    None, "one-login", "same-process", "account", "settings", "orders", "nonempty",
    "files", "image", "exit", "credential-version", "opaque-scan", "snapshot", "config",
])
def test_versioned_stateless_evidence_never_accepts_arbitrary_empty_or_opaque_contract(fault):
    document = copy.deepcopy(evidence())
    if fault == "one-login":
        document["observations"].pop()
    elif fault == "same-process":
        document["observations"][1]["container_id"] = "1" * 64
    elif fault == "account":
        document["observations"][1]["proof"]["broker"]["account_sha"] = "f" * 64
    elif fault == "settings":
        document["runtime_policy"] = {"unreviewed": True}
    elif fault == "orders":
        document["observations"][0]["proof"]["broker"]["working_orders"] = 1
    elif fault == "nonempty":
        document["observations"][0]["empty_before"] = False
    elif fault == "files":
        document["files"] = ["gateway/tws_settings/arbitrary-opaque-token"]
    elif fault == "image":
        document["image_sha"] = "f" * 64
    elif fault == "exit":
        document["observations"][1]["exit_code"] = 137
    elif fault == "credential-version":
        document["credentials_manifest_sha"] = "f" * 64
    elif fault == "opaque-scan":
        document["literal_secret_scan_passed"] = True
    elif fault == "snapshot":
        document["empty_snapshot_sha"] = "f" * 64
    elif fault == "config":
        document["gateway_config_sha"] = "f" * 64
    args = (
        document, {"synthetic": True}, {"synthetic": True}, "e" * 64,
        {"gateway_image_sha": commission.GATEWAY_ID, "gateway_restore_evidence_sha": digest(document)},
    )
    if fault is None:
        commission.validate_stateless_evidence(*args)
    else:
        with pytest.raises(LifecycleBlocked):
            commission.validate_stateless_evidence(*args)


def test_existing_v1_contract_still_requires_nonempty_classified_files(tmp_path):
    base = {
        "schema": 1, "binding": str(tmp_path / "bootstrap.json"), "credentials_manifest": str(tmp_path / "manifest.json"),
        "data_root": str(tmp_path / "disk"), "data_uuid": "00000000-0000-0000-0000-000000000000",
        "gateway_image_sha": commission.GATEWAY_ID, "gateway_nonsecret_files": [],
        "gateway_restore_evidence_sha": "f" * 64, "deadline_seconds": 300,
    }
    with pytest.raises(LifecycleBlocked):
        stop.validate_stop_policy(base)
    base.update(schema=2, gateway_recovery_mode=commission.MODE)
    stop.validate_stop_policy(base)
    base["gateway_nonsecret_files"] = ["gateway/tws_settings/dummy"]
    with pytest.raises(LifecycleBlocked):
        stop.validate_stop_policy(base)


@NATIVE
def test_deployment_readable_metadata_is_independent_root_owned_and_original_stays_private(tmp_path, monkeypatch):
    source = tmp_path / "original.json"
    body = {"schema": 1, "synthetic": True}
    source.write_text(json.dumps(body))
    source.chmod(0o600)
    monkeypatch.setattr(installation, "DAILY_POLICY", tmp_path / "azure-daily.json")
    monkeypatch.setattr(commission, "validate_manifest", lambda document: None)
    monkeypatch.syspath_prepend(str(DIRECTORY))
    import azure_runtime

    monkeypatch.setattr(azure_runtime, "validate_manifest", lambda document: None)
    destination = tmp_path / "azure-credentials-readable.json"
    installation.copy_reviewed_manifest(source, destination)
    assert destination.stat().st_uid == 0 and destination.stat().st_gid == 1000
    assert destination.stat().st_mode & 0o777 == 0o640
    assert source.stat().st_mode & 0o777 == 0o600
    assert source.stat().st_ino != destination.stat().st_ino
    installation.copy_reviewed_manifest(source, destination)
    destination.write_text('{"tampered":true}')
    with pytest.raises(installation.PreparationBlocked):
        installation.copy_reviewed_manifest(source, destination)


@pytest.fixture
def disposable(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(DIRECTORY))
    data = tmp_path / "disk"
    data.mkdir()
    p = policy(data)
    control = tmp_path / "control"
    deploy = tmp_path / "repo" / "deploy" / "ibkr-docker"
    deploy.mkdir(parents=True)
    release = tmp_path / "release"
    source = release / "source" / "deploy" / "ibkr-docker" / "azure_commission.py"
    source.parent.mkdir(parents=True)
    manifest = release / "manifest.json"
    manifest.write_text(json.dumps({"release_sha": p["release_sha"], "candidate_only": False}))
    manifest.chmod(0o600)
    private = Path(p["credentials_manifest"])
    private.write_text(json.dumps({"synthetic": True}))
    private.chmod(0o600)
    reviewed = tmp_path / "commission.json"
    reviewed.write_text(json.dumps(p))
    reviewed.chmod(0o600)
    abort_control = tmp_path / "abort"
    abort_control.write_text(installation.abort_wrapper(release))
    abort_control.chmod(0o755)
    for key, value in (
        ("POLICY", reviewed), ("CONTROL", control), ("DEPLOY", deploy), ("__file__", str(source)),
        ("ABORT_CONTROL", abort_control), ("DAILY_POLICY", tmp_path / "daily.json"),
        ("BOOTSTRAP", tmp_path / "bootstrap.json"),
    ):
        monkeypatch.setattr(commission, key, value)
    from azure_resume import roots

    for path in roots(data).values():
        path.mkdir(parents=True)
    (data / "runtime").mkdir()
    generation = data / "runtime" / "credentials" / "generation-synthetic"
    generation.mkdir(parents=True)
    (deploy / "secrets").symlink_to(generation, target_is_directory=True)
    from azure_runtime import SECRET_TARGETS

    values = {key: key + "-synthetic" for key in SECRET_TARGETS}
    active = {filename: "" for filename, _ in SECRET_TARGETS.values()}
    for key, (filename, environment_key) in SECRET_TARGETS.items():
        active[filename] += values[key] if environment_key is None else commission.env_line(environment_key, values[key])
    for filename, body in active.items():
        path = generation / filename
        path.write_text(body)
        path.chmod(0o600)
        os.chown(path, 1000, 1000)
    monkeypatch.setattr(commission, "validate_manifest", lambda document: None)
    retrieved = SimpleNamespace(require_active=lambda now: None)

    class Values(dict):
        require_active = lambda self, now: retrieved.require_active(now)

    monkeypatch.setattr(commission, "fetch_versions", lambda manifest, now: Values(values))
    # Private fixture is schema-synthetic; hydration equivalence is still exercised byte-for-byte.
    private.write_text(json.dumps({"synthetic": True, "config": {}}))
    monkeypatch.setattr(commission, "verify_data_mount", lambda *args: None)
    monkeypatch.setattr(commission, "verify_deploy_links", lambda *args: None)
    monkeypatch.setattr(commission, "require_no_owner", lambda storage: None)
    monkeypatch.setattr(commission, "read_json_url", lambda *args: {"resourceId": p["vm_id"]})

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(commission, "datetime", Clock)
    monkeypatch.setattr(commission.time, "sleep", lambda seconds: None)
    script = b"synthetic-pinned-script"
    monkeypatch.setattr(commission, "PINNED_CONTROLS", {"/pinned": hashlib.sha256(script).hexdigest()})
    base = {
        "services": {
            "ib-gateway": {"image": commission.GATEWAY_IMAGE,
                           "environment": {"TRADING_MODE": "paper", "TWS_USERID": values["ib-username"],
                                           "EXISTING_SESSION_DETECTED_ACTION": "secondary"}},
            "trading-bot": {"environment": {"SYNTHETIC": "private-config"}},
        },
    }
    proof = evidence()["observations"][0]["proof"]
    calls, containers = [], {}

    class Host:
        def __init__(self, *args):
            pass

        def inspect(self, name):
            return containers[name]

        def run(self, args):
            calls.append(args)
            if args == ["ps", "-q"]:
                return ""
            if args[:2] == ["image", "inspect"]:
                if "revision" in args[3]:
                    return p["release_sha"]
                return "sha256:" + (commission.GATEWAY_ID if args[-1] == commission.GATEWAY_IMAGE else p["bot_image_sha"])
            if args[:2] == ["container", "ls"]:
                return "\n".join(containers)
            if args[0] == "inspect":
                return json.dumps(containers[args[-1]])
            if args[0] == "compose":
                if "config" in args:
                    return json.dumps(base)
                config = json.loads(Path(args[2]).read_bytes())
                if "create" in args:
                    for service, spec in config["services"].items():
                        name = spec["container_name"]
                        row = {
                            "id": hashlib.sha256(name.encode()).hexdigest(),
                            "image": "sha256:" + (commission.GATEWAY_ID if service == "gateway" else p["bot_image_sha"]),
                            "labels": spec["labels"], "mounts": [], "restart": "no",
                            "state": {"Running": False, "ExitCode": 0, "StartedAt": "synthetic"},
                        }
                        containers[name] = row
                        containers[row["id"]] = row
                elif "start" in args:
                    service = args[-1]
                    name = config["services"][service]["container_name"]
                    containers[name]["state"]["Running"] = service == "gateway"
                else:
                    pytest.fail(str(args))
                return ""
            if args[0] == "logs":
                return ("Read-Only API checkbox is now set to: true" if args[-1].endswith("gateway") else json.dumps(proof))
            if args[0] == "exec":
                return ""
            if args[0] == "stop":
                containers[args[-1]]["state"]["Running"] = False
                return ""
            pytest.fail(str(args))

    monkeypatch.setattr(commission, "DockerHost", Host)
    monkeypatch.setattr(commission, "gateway_config_sha", lambda base: "e" * 64)

    def run(args, *, timeout=60):
        calls.append(args)
        if args[0] == "git":
            if "branch" in args:
                return b"main\n"
            if "status" in args:
                return b""
            return p["release_sha"].encode()
        if args[:2] == ["docker", "cp"]:
            raw = io.BytesIO()
            with tarfile.open(fileobj=raw, mode="w") as archive:
                item = tarfile.TarInfo("pinned")
                item.size = len(script)
                archive.addfile(item, io.BytesIO(script))
            return raw.getvalue()
        if args[0] == "systemd-run":
            assert args[-1] == "--commission-abort"
            return b""
        if args[0] == "systemctl":
            return b"active\n" if "show" in args else b""
        pytest.fail(str(args))

    monkeypatch.setattr(commission, "checked_run", run)
    monkeypatch.setattr(commission.subprocess, "run", lambda args, **kwargs: SimpleNamespace(
        returncode=0, stdout=b"LoadState=not-found\nActiveState=inactive\n" if args[0] == "systemctl" else b"",
    ))
    return SimpleNamespace(
        data=data, policy=p, calls=calls, containers=containers, control=control,
        work=data / "commissioning" / p["attempt_id"], base=base, run=run, retrieved=retrieved,
    )


@NATIVE
@pytest.mark.parametrize("fault", [
    None, "owner", "dirty-source", "missing-abort", "timer", "pinned-script", "api-config",
    "second-login", "credential-expired", "trading-history",
])
def test_native_supervised_two_cold_logins_stop_before_evidence_and_never_touch_trading_roots(
    disposable, monkeypatch, fault,
):
    host = disposable
    if fault == "owner":
        monkeypatch.setattr(commission, "require_no_owner",
                            lambda storage: (_ for _ in ()).throw(LifecycleBlocked("existing owner")))
    elif fault == "dirty-source":
        monkeypatch.setattr(commission, "checked_run", lambda args, **kwargs: b"dirty")
    elif fault == "missing-abort":
        commission.ABORT_CONTROL.unlink()
    elif fault == "timer":
        monkeypatch.setattr(commission, "checked_run", lambda args, **kwargs: (
            b"inactive" if args[:2] == ["systemctl", "show"] else host.run(args, **kwargs)
        ))
    elif fault == "pinned-script":
        monkeypatch.setattr(commission, "PINNED_CONTROLS", {"/pinned": "0" * 64})
    elif fault == "api-config":
        original = commission.DockerHost.run

        def no_confirmation(self, args):
            if args[0] == "logs" and args[-1].endswith("gateway"):
                return "Read-Only API checkbox is now set to: false"
            return original(self, args)

        monkeypatch.setattr(commission.DockerHost, "run", no_confirmation)
    elif fault == "second-login":
        original = commission.DockerHost.run

        def failed_second(self, args):
            result = original(self, args)
            if args[0] == "compose" and args[-2:] == ["start", "probe"] and "restored" in args[2]:
                name = json.loads(Path(args[2]).read_bytes())["services"]["probe"]["container_name"]
                host.containers[name]["state"]["ExitCode"] = 1
            return result

        monkeypatch.setattr(commission.DockerHost, "run", failed_second)
    elif fault == "credential-expired":
        host.retrieved.require_active = lambda now: (_ for _ in ()).throw(LifecycleBlocked("expired"))
    elif fault == "trading-history":
        (host.data / "data" / "trading-bot" / "retained.db").write_bytes(b"do not touch")
    if fault is None:
        commission.commission()
        output = json.loads((host.work / "gateway-restore-evidence.json").read_bytes())
        assert output["schema"] == 2 and output["files"] == []
        assert output["observations"][0]["container_id"] != output["observations"][1]["container_id"]
        assert not any(row["state"]["Running"] for row in host.containers.values())
        assert not (host.control / "aborted.json").exists()
        with pytest.raises(FileExistsError):
            commission.commission()
    else:
        with pytest.raises((LifecycleBlocked, OSError)):
            commission.commission()
        assert not (host.work / "gateway-restore-evidence.json").exists()
        assert not any(row["state"]["Running"] for row in host.containers.values())
    assert not any(command[:2] == ["compose", "up"] for command in host.calls)
    assert not any("vibe.trading_bot.main" in str(command) for command in host.calls)
    assert not (host.data / "deployment" / "deploys.log").exists()
    assert not commission.DAILY_POLICY.exists() and not commission.BOOTSTRAP.exists()
    assert not (host.data / "runtime" / "resume-failed.json").exists()
    from azure_resume import roots

    for prefix, root in roots(host.data).items():
        if prefix == "data/trading-bot" and fault == "trading-history":
            assert (root / "retained.db").read_bytes() == b"do not touch"
        else:
            assert not any(root.iterdir())


@NATIVE
def test_abort_is_available_without_daily_credentials_or_market_gate(disposable, monkeypatch):
    host = disposable
    commission.commission()
    # A stale/missing commissioning policy must never disable the abort capability.
    commission.POLICY.unlink()
    monkeypatch.setattr(commission, "outside_market", lambda now: pytest.fail("abort checked market clock"))
    monkeypatch.setattr(commission, "fetch_versions", lambda *args: pytest.fail("abort fetched credentials"))
    commission.abort()
    assert (host.control / "aborted.json").exists()


@NATIVE
def test_native_abort_wrapper_refuses_arguments_before_execution(tmp_path):
    script = tmp_path / "abort"
    script.write_text(installation.abort_wrapper(tmp_path / "nonexistent-release"))
    result = subprocess.run(["sh", str(script), "--foreign"], capture_output=True)
    assert result.returncode == 2
