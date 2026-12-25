"""Disposable commissioning contracts; synthetic Docker/broker are never live acceptance."""

import copy
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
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


@NATIVE
def test_checked_run_clean_git_status_preserves_deploy_owned_index(tmp_path, monkeypatch):
    repo = tmp_path / "deploy-repo"
    repo.mkdir()

    def git(*arguments):
        subprocess.run(
            ["git", "-C", str(repo), *arguments], check=True, capture_output=True,
            env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "GIT_CONFIG_NOSYSTEM": "1"},
        )

    git("init", "-q")
    tracked = repo / "tracked.txt"
    tracked.write_text("unchanged synthetic content\n", encoding="utf-8")
    os.utime(tracked, ns=(1_600_000_000_000_000_000,) * 2)
    git("add", "tracked.txt")
    git("-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.invalid", "commit", "-qm", "Synthetic")
    for path in (repo, *repo.rglob("*")):
        os.chown(path, 1000, 1000)
    index = repo / ".git" / "index"
    index.chmod(0o600)
    original = (index.stat().st_uid, index.stat().st_mode, index.read_bytes())
    os.utime(tracked, ns=(1_600_000_002_000_000_000,) * 2)
    monkeypatch.setenv("GIT_OPTIONAL_LOCKS", "0")

    result = commission.checked_run([
        "git", "-c", f"safe.directory={repo}", "-C", str(repo), "status", "--porcelain",
    ])

    assert result == b""
    assert (index.stat().st_uid, index.stat().st_mode, index.read_bytes()) == original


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
    rows = [{"proof": copy.deepcopy(proof), "container_id": key * 64, "empty_before": True,
             "gateway_state": {"Running": False, "OOMKilled": False, "Dead": False, "Restarting": False, "ExitCode": 143},
             "excluded_inventory_sha": digest({})} for key in ("1", "2")]
    empty = json.dumps({"schema": 1, "mode": commission.MODE, "files": {}}, sort_keys=True).encode()
    return commission.stateless_evidence(p, proof["runtime_policy"], "e" * 64, rows, hashlib.sha256(empty).hexdigest())


def stamp(ns):
    seconds, fraction = divmod(ns, 10**9)
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{fraction:09d}Z"


@pytest.mark.parametrize("fraction", ["", ".0", ".000000000", ".1", ".100000000", ".48391969", ".483919690", ".123456789"])
def test_docker_process_time_accepts_rfc3339nano_precision_without_rounding(fraction):
    base = commission.docker_time_ns("2026-12-15T01:12:20Z")
    expected = int(fraction.removeprefix(".").ljust(9, "0"))
    assert commission.docker_time_ns("2026-12-15T01:12:20" + fraction + "Z") == base + expected
    assert commission.docker_time_ns("1970-01-01T00:00:00.000000001Z") == 1


@pytest.mark.parametrize("value", [
    None, 1, "", "2026-12-15T01:12:20.Z", "2026-12-15T01:12:20.1234567890Z",
    "2026-12-15T01:12:20+00:00", "2026-12-15T01:12:20z", "2026-12-15 01:12:20Z",
    "2026-02-29T01:12:20Z", "2026-13-15T01:12:20Z", "2026-12-15T24:12:20Z",
    "2026-12-15T01:12:60Z", "0000-12-15T01:12:20Z", "2026-12-15T01:12:20Z\n",
    "2026-12-15T01:12:20.\u0661Z",
])
def test_docker_process_time_refuses_invalid_format_or_calendar(value):
    with pytest.raises(LifecycleBlocked):
        commission.docker_time_ns(value)


def controlled_witness(row, attempt, phase, offset=0):
    base = int(NOW.timestamp()) * 10**9 + offset
    requested = base + 2 * 10**9
    name = f"sl-commission-{attempt}-{phase}-gateway"
    event = {"container_id": row["container_id"], "image": commission.GATEWAY_IMAGE, "name": name}
    return {
        "schema": 1, "profile": commission.CONTROLLED_STOP_PROFILE,
        "container_id": row["container_id"], "container_name": name,
        "image_ref": commission.GATEWAY_IMAGE, "image_id": "sha256:" + commission.GATEWAY_ID,
        "controls_sha256": dict(commission.CONTROLLED_STOP_CONTROLS),
        "proof_sha256": digest(row["proof"]),
        "pre_state": {"Running": True, "OOMKilled": False, "Dead": False, "Restarting": False,
                      "StartedAt": stamp(base - 10**9)},
        "post_started_at": stamp(base - 10**9), "finished_at": stamp(base + 2_350_000_000),
        "proof_completed_ns": base + 10**9, "probe_finished_at": stamp(base + 10**9), "requested_ns": requested,
        "returned_ns": base + 3 * 10**9, "observed_until_ns": base + 5_100_000_000,
        "observed_ns": base + 5_200_000_000, "elapsed_ns": 3_200_000_000,
        "command": ["stop", "--timeout", "60", row["container_id"]], "command_succeeded": True,
        "events": [
            {**event, "action": "kill", "time_ns": requested + 100_000_000, "signal": "15"},
            {**event, "action": "stop", "time_ns": requested + 400_000_000},
            {**event, "action": "die", "time_ns": requested + 413_000_000, "exit_code": "1"},
        ],
        "logs_sha256": "a" * 64,
        "log_markers": [{"time_ns": requested + 110_000_000 + i * 10_000_000, "line": line}
                        for i, line in enumerate(commission.SHUTDOWN_LINES)],
    }


@pytest.mark.parametrize("fault", [
    None, "profile", "image", "controls", "id", "started", "restarting", "oom",
    "proof", "stale", "clock", "timeout", "failed-command", "window", "event-id", "event-image",
    "signal9", "signal2", "early-die", "duplicate", "restart-event", "missing-event", "exit11",
    "exit137", "log-prefix", "log-missing", "log-order", "state137", "account",
])
def test_version3_controlled_stop_requires_every_independent_binding_without_weakening_plain_stop(fault):
    document = copy.deepcopy(evidence())
    document["schema"] = 3
    document["shutdown_profile"] = commission.CONTROLLED_STOP_PROFILE
    for phase, row, offset in zip(("initial", "restored"), document["observations"], (0, 20 * 10**9)):
        row["gateway_state"]["ExitCode"] = 1
        row["shutdown_witness"] = controlled_witness(row, document["attempt_id"], phase, offset)
    row = document["observations"][0]
    witness = row["shutdown_witness"]
    if fault == "profile":
        document["shutdown_profile"] = "generic-exit1"
    elif fault == "image":
        witness["image_id"] = "sha256:" + "f" * 64
    elif fault == "controls":
        witness["controls_sha256"] = {}
    elif fault == "id":
        witness["container_id"] = "f" * 64
    elif fault == "started":
        witness["post_started_at"] = stamp(int(NOW.timestamp()) * 10**9)
    elif fault == "restarting":
        witness["pre_state"]["Restarting"] = True
    elif fault == "oom":
        row["gateway_state"]["OOMKilled"] = True
    elif fault == "proof":
        witness["proof_sha256"] = "f" * 64
    elif fault == "stale":
        witness["requested_ns"] += 6 * 10**9
    elif fault == "clock":
        witness["elapsed_ns"] += 2 * 10**9
    elif fault == "timeout":
        witness["observed_ns"] += 100 * 10**9
        witness["elapsed_ns"] += 100 * 10**9
    elif fault == "failed-command":
        witness["command_succeeded"] = False
    elif fault == "window":
        witness["events"][0]["time_ns"] = witness["requested_ns"] - 1
    elif fault in ("event-id", "event-image"):
        witness["events"][0]["container_id" if fault == "event-id" else "image"] = "foreign"
    elif fault in ("signal9", "signal2"):
        witness["events"][0]["signal"] = "9" if fault == "signal9" else "2"
    elif fault == "early-die":
        witness["events"][2]["time_ns"] = witness["events"][0]["time_ns"] - 1
    elif fault == "duplicate":
        witness["events"][1] = copy.deepcopy(witness["events"][0])
    elif fault == "restart-event":
        witness["events"].append({**witness["events"][0], "action": "restart"})
    elif fault == "missing-event":
        witness["events"].pop()
    elif fault in ("exit11", "exit137"):
        witness["events"][2]["exit_code"] = "11" if fault == "exit11" else "137"
    elif fault == "log-prefix":
        witness["log_markers"][2]["line"] += "1"
    elif fault == "log-missing":
        witness["log_markers"].pop()
    elif fault == "log-order":
        witness["log_markers"].reverse()
    elif fault == "state137":
        row["gateway_state"]["ExitCode"] = 137
    elif fault == "account":
        row["proof"]["broker"]["account_sha"] = "f" * 64
        witness["proof_sha256"] = digest(row["proof"])
    args = (document, {"synthetic": True}, {"synthetic": True}, "e" * 64,
            {"gateway_image_sha": commission.GATEWAY_ID, "gateway_restore_evidence_sha": digest(document)})
    if fault is None:
        commission.validate_stateless_evidence(*args)
        # Docker stop may precede or follow die; neither ordering alone establishes shutdown.
        witness["events"][1]["time_ns"] = witness["events"][2]["time_ns"] + 1
        args[-1]["gateway_restore_evidence_sha"] = digest(document)
        commission.validate_stateless_evidence(*args)
        with pytest.raises(LifecycleBlocked):
            commission.verify_gateway_stop(row["gateway_state"])
    else:
        with pytest.raises(LifecycleBlocked):
            commission.validate_stateless_evidence(*args)


@pytest.mark.parametrize("fault", [None, "prefix11", "prefix137", "missing", "order", "exception", "sigkill", "timestamp"])
def test_controlled_stop_log_classifier_is_anchored_and_checks_both_streams(fault):
    start = int(NOW.timestamp()) * 10**9
    lines = list(commission.SHUTDOWN_LINES)
    if fault in ("prefix11", "prefix137"):
        lines[2] = "IBC returned exit status " + ("11" if fault == "prefix11" else "137")
    elif fault == "missing":
        lines.pop()
    elif fault == "order":
        lines.reverse()
    raw = b"STDOUT\n" + "\n".join(f"{stamp(start + i)} {line}" for i, line in enumerate(lines)).encode()
    raw += b"\nSTDERR\n"
    if fault in ("exception", "sigkill"):
        raw += (stamp(start) + (" java.lang.Exception" if fault == "exception" else " SIGKILL")).encode()
    elif fault == "timestamp":
        raw += b"not-a-timestamp unknown"
    if fault is None:
        assert [item["line"] for item in commission.shutdown_log_markers(raw, start, start + 10)] == lines
    else:
        with pytest.raises(LifecycleBlocked):
            commission.shutdown_log_markers(raw, start, start + 10)


@NATIVE
@pytest.mark.parametrize("indexed", [False, True])
@pytest.mark.parametrize("proof_delay", [0, 6 * 10**9])
def test_actual_controlled_stop_collector_binds_native_command_events_both_logs_and_private_files(
    tmp_path, monkeypatch, indexed, proof_delay,
):
    p = policy(tmp_path)
    proof = evidence()["observations"][0]["proof"]
    proof["runtime_policy"] = {
        "release_sha": p["release_sha"], "image_sha": p["bot_image_sha"],
        "storage": p["storage"], "vm_id": p["vm_id"], "data_uuid": p["data_uuid"],
    }
    row = {"proof": proof, "container_id": "1" * 64,
           "gateway_state": {"Running": False, "OOMKilled": False, "Dead": False, "Restarting": False, "ExitCode": 1}}
    expected = controlled_witness(row, p["attempt_id"], "initial")
    for key in ("requested_ns", "returned_ns", "observed_until_ns", "observed_ns"):
        expected[key] += proof_delay
    expected["finished_at"] = stamp(commission.docker_time_ns(expected["finished_at"]) + proof_delay)
    for item in expected["events"] + expected["log_markers"]:
        item["time_ns"] += proof_delay
    entry = {"id": row["container_id"], "name": expected["container_name"],
             "image": "sha256:" + (commission.GATEWAY_INDEX if indexed else commission.GATEWAY_ID)}
    before = {"id": entry["id"], "image": entry["image"], "state": dict(expected["pre_state"])}
    stopped = {"id": entry["id"], "image": entry["image"], "state": {
        **row["gateway_state"], "StartedAt": expected["post_started_at"], "FinishedAt": expected["finished_at"],
    }}
    commands = []

    class Host:
        def inspect(self, value):
            assert value == entry["id"]
            return before if not commands else stopped

        def run(self, args):
            commands.append(args)
            if args[0] == "stop":
                assert args == expected["command"]
                return ""
            assert args[0] == "events" and args[-3:-1] == ["container=" + entry["id"], "--format"]
            return "\n".join(json.dumps({
                "Type": "container", "Action": item["action"], "timeNano": item["time_ns"],
                "Actor": {"ID": entry["id"], "Attributes": {
                    "image": commission.GATEWAY_IMAGE, "name": entry["name"],
                    **({"signal": item["signal"]} if item["action"] == "kill" else
                       {"exitCode": item["exit_code"]} if item["action"] == "die" else {}),
                }},
            }) for item in expected["events"])

    logs = "\n".join(stamp(item["time_ns"]) + " " + item["line"] for item in expected["log_markers"]).encode()
    monkeypatch.setattr(commission.subprocess, "run", lambda args, **options: (
        commands.append(args) or SimpleNamespace(returncode=0, stdout=logs, stderr=b"")
    ))
    clock = iter(expected[key] - (2 * 10**9 if key == "observed_until_ns" else 0) for key in
                 ("requested_ns", "returned_ns", "observed_until_ns", "observed_ns"))
    mono = iter((100 * 10**9, 100 * 10**9 + expected["elapsed_ns"]))
    monkeypatch.setattr(commission.time, "time_ns", lambda: next(clock))
    monkeypatch.setattr(commission.time, "monotonic_ns", lambda: next(mono))
    (tmp_path / "initial").mkdir()
    if proof_delay:
        with pytest.raises(LifecycleBlocked, match="Fresh proof and bounded"):
            commission.stop_commission_gateway(
                Host(), entry, proof, dict(commission.CONTROLLED_STOP_CONTROLS), p, "initial", tmp_path,
                probe_finished_at=expected["probe_finished_at"],
            )
        assert not list((tmp_path / "initial").iterdir())
        return
    actual, witness = commission.stop_commission_gateway(
        Host(), entry, proof, dict(commission.CONTROLLED_STOP_CONTROLS), p, "initial", tmp_path,
        probe_finished_at=expected["probe_finished_at"],
    )
    assert actual == stopped and witness["image_id"] == entry["image"]
    commission.validate_controlled_gateway_stop(witness, row, p["attempt_id"], "initial")
    assert commands[-1][0:3] == ["docker", "logs", "--timestamps"]
    for name in ("gateway-shutdown.log", "gateway-shutdown-events.jsonl"):
        path = tmp_path / "initial" / name
        assert path.stat().st_mode & 0o777 == 0o600 and path.stat().st_uid == 0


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
        document["observations"][1]["gateway_state"]["ExitCode"] = 137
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


@pytest.mark.parametrize("outcome", ["absent", "owner", "container-missing", "authorization", "network"])
def test_commissioning_reads_exact_canonical_owner_and_only_blobnotfound_is_absence(monkeypatch, outcome):
    from azure.core.exceptions import ClientAuthenticationError, ResourceNotFoundError, ServiceRequestError
    import azure.storage.blob

    calls = []
    credential = object()
    monkeypatch.setattr(commission, "StorageManagedIdentity", lambda: credential)

    class Blob:
        def __init__(self, account, container, name, **kwargs):
            calls.append((account, container, name, kwargs))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get_blob_properties(self, *, timeout):
            assert timeout == 5
            if outcome in ("absent", "container-missing"):
                error = ResourceNotFoundError("synthetic")
                error.error_code = "BlobNotFound" if outcome == "absent" else "ContainerNotFound"
                raise error
            if outcome == "authorization":
                raise ClientAuthenticationError("synthetic")
            if outcome == "network":
                raise ServiceRequestError("synthetic")
            return {}

    monkeypatch.setattr(azure.storage.blob, "BlobClient", Blob)
    if outcome == "absent":
        commission.require_no_owner("syntheticstorage")
    else:
        with pytest.raises((LifecycleBlocked, ResourceNotFoundError, ClientAuthenticationError, ServiceRequestError)):
            commission.require_no_owner("syntheticstorage")
    assert calls == [("https://syntheticstorage.blob.core.windows.net", "control", "owner.json", {
        "credential": credential, "retry_total": 0, "connection_timeout": 5, "read_timeout": 5,
    })]


@pytest.mark.parametrize("key,value", [
    ("ExitCode", 137), ("ExitCode", 1), ("ExitCode", True),
    ("OOMKilled", True), ("Dead", True), ("Restarting", True), ("Running", True),
])
def test_stateless_evidence_refuses_abnormal_gateway_shutdown(key, value):
    document = evidence()
    document["observations"][1]["gateway_state"][key] = value
    with pytest.raises(LifecycleBlocked, match="non-OOM"):
        commission.validate_stateless_evidence(
            document, {"synthetic": True}, {"synthetic": True}, "e" * 64,
            {"gateway_image_sha": commission.GATEWAY_ID, "gateway_restore_evidence_sha": digest(document)},
        )


@pytest.fixture
def aborted_helper(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(DIRECTORY))
    root = tmp_path / "disk"
    root.mkdir()
    p = policy(root)
    p["release_sha"] = installation.CACHED_COMMISSION_SHA
    control = tmp_path / "control"
    control.mkdir(mode=0o700)
    selected = tmp_path / "commission.json"
    for key, path in (
        ("POLICY", selected), ("CONTROL", control), ("DEPLOY", tmp_path / "deploy"),
        ("DAILY_POLICY", tmp_path / "daily.json"), ("BOOTSTRAP", tmp_path / "bootstrap.json"),
    ):
        monkeypatch.setattr(commission, key, path)
    workspace = root / "commissioning"
    workspace.mkdir(mode=0o700)
    work = workspace / p["attempt_id"]
    work.mkdir()
    request = {key: p[key] for key in (
        "release_sha", "bot_image_sha", "storage", "vm_id", "data_uuid", "calendar_first", "calendar_last",
    )}
    (work / "request.json").write_text(json.dumps(request))
    (work / "request.json").chmod(0o444)
    runtime = {"release_sha": p["release_sha"], "image_sha": p["bot_image_sha"],
               "storage": p["storage"], "vm_id": p["vm_id"], "data_uuid": p["data_uuid"]}
    containers, inspections = [], {}
    for phase in ("initial", "restored"):
        (work / phase).mkdir()
        for service in ("gateway", "probe"):
            name = f'sl-commission-{p["attempt_id"]}-{phase}-{service}'
            image = "sha256:" + (commission.GATEWAY_IMAGE.split("@sha256:")[1]
                                 if service == "gateway" else p["bot_image_sha"])
            entry = {"name": name, "image": image}
            if phase == "initial":
                entry["id"] = ("1" if service == "gateway" else "2") * 64
                inspections[name] = {
                    "id": entry["id"], "name": "/" + name, "image": image, "restart": "no", "restart_count": 0,
                    "labels": {"strategy-lab.commission": p["attempt_id"]},
                    "state": {"Running": False, "Restarting": False, "Dead": False, "OOMKilled": False,
                              "ExitCode": 1 if service == "gateway" else 0},
                }
            containers.append(entry)
    proof = work / "initial" / "proof.json"
    proof.write_text(json.dumps({"runtime_policy": runtime, "private_marker": "never-display-private-fixture"}))
    proof.chmod(0o600)
    active = {
        "schema": 1, **{key: p[key] for key in ("attempt_id", "data_root", "data_uuid", "expires_at")},
        "supervisor_pid": 999999999,
        "supervisor_boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "containers": containers,
    }
    for path, body in (
        (selected, p), (control / "active.json", active),
        (control / "aborted.json", {"schema": 1, "automatic_resume": False}),
    ):
        path.write_text(json.dumps(body))
        path.chmod(0o600)
    review = {"previous_release": p["release_sha"],
              "history_sha256": commission.commissioning_history_digest(workspace)}
    for path, key in (
        (selected, "commission_policy_sha256"), (control / "active.json", "commission_active_sha256"),
        (control / "aborted.json", "commission_aborted_sha256"),
    ):
        review[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    review_path = tmp_path / "review.json"
    review_path.write_text(json.dumps(review))
    review_path.chmod(0o600)
    calls = []

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW + timedelta(hours=1)

    class Host:
        def __init__(self, *args):
            pass

        def run(self, args):
            calls.append(args)
            if args == ["ps", "-q"]:
                return ""
            if args == ["container", "ls", "-a", "--format", "{{.Names}}"]:
                return "\n".join(inspections)
            assert args[:2] == ["inspect", "--format"]
            return json.dumps(inspections[args[-1]])

    monkeypatch.setattr(commission, "datetime", Clock)
    monkeypatch.setattr(commission, "DockerHost", Host)
    monkeypatch.setattr(commission, "verify_data_mount", lambda *args: None)
    monkeypatch.setattr(commission, "verify_deploy_links", lambda *args: None)
    monkeypatch.setattr(commission, "read_json_url", lambda *args: {"resourceId": p["vm_id"]})
    monkeypatch.setattr(commission, "require_no_owner", lambda storage: calls.append(["no-owner", storage]))
    monkeypatch.setattr(commission.subprocess, "run", lambda command, **options: SimpleNamespace(
        returncode=0, stdout=b"LoadState=loaded\nActiveState=inactive\nUnitFileState=disabled\n",
    ))
    return SimpleNamespace(
        root=root, work=work, policy=p, active=active, review=review, path=review_path,
        inspections=inspections, calls=calls, proof=proof,
    )


@NATIVE
@pytest.mark.parametrize("fault", [
    None, "owner", "cloud-unknown", "watchdog", "watchdog-unknown", "foreign-running",
    "id", "image", "name", "label", "restart", "running", "missing", "uncreated",
    "runtime-source", "history-bytes", "history-mode", "history-alias", "history-hardlink",
    "policy-source", "active-attempt", "unexpired", "not-aborted", "supervisor-live",
    "vm", "mount", "daily", "boot", "request-source",
])
def test_aborted_helper_quiescence_is_read_only_exact_and_never_qualifies_gateway_exit1(
    aborted_helper, monkeypatch, capsys, fault,
):
    c = aborted_helper
    original = next(iter(c.inspections.values()))
    if fault in ("owner", "cloud-unknown"):
        def refused(storage):
            raise (LifecycleBlocked("Existing owner") if fault == "owner" else TimeoutError("Unknown owner"))
        monkeypatch.setattr(commission, "require_no_owner", refused)
    elif fault in ("watchdog", "watchdog-unknown"):
        monkeypatch.setattr(commission.subprocess, "run", lambda *args, **options: SimpleNamespace(
            returncode=0 if fault == "watchdog" else 1,
            stdout=b"LoadState=loaded\nActiveState=active\nUnitFileState=transient\n",
        ))
    elif fault == "foreign-running":
        run = commission.DockerHost.run
        monkeypatch.setattr(commission.DockerHost, "run",
                            lambda self, args: "foreign" if args == ["ps", "-q"] else run(self, args))
    elif fault in ("id", "image", "name", "label", "restart", "running"):
        if fault == "running":
            original["state"]["Running"] = True
        elif fault == "label":
            original["labels"]["strategy-lab.commission"] = "e" * 32
        else:
            original[fault] = {"id": "e" * 64, "image": "sha256:" + "e" * 64,
                               "name": "/foreign", "restart": "always"}[fault]
    elif fault == "missing":
        c.inspections.pop(next(iter(c.inspections)))
    elif fault == "uncreated":
        c.inspections[c.active["containers"][2]["name"]] = copy.deepcopy(original)
    elif fault == "runtime-source":
        proof = json.loads(c.proof.read_bytes())
        proof["runtime_policy"]["release_sha"] = "e" * 40
        c.proof.write_text(json.dumps(proof))
        c.review["history_sha256"] = commission.commissioning_history_digest(c.root / "commissioning")
    elif fault == "history-bytes":
        c.proof.write_bytes(b"changed")
    elif fault == "history-mode":
        c.proof.chmod(0o644)
    elif fault == "history-alias":
        (c.work / "alias").symlink_to(c.proof)
    elif fault == "history-hardlink":
        os.link(c.proof, c.work / "alias")
    elif fault in ("policy-source", "active-attempt", "unexpired", "not-aborted", "supervisor-live"):
        path, key = (
            (commission.POLICY, "commission_policy_sha256") if fault == "policy-source" else
            (commission.CONTROL / ("aborted.json" if fault == "not-aborted" else "active.json"),
             "commission_aborted_sha256" if fault == "not-aborted" else "commission_active_sha256")
        )
        document = json.loads(path.read_bytes())
        if fault == "policy-source":
            document["release_sha"] = "e" * 40
        elif fault == "active-attempt":
            document["attempt_id"] = "e" * 32
        elif fault == "unexpired":
            document["expires_at"] = (NOW + timedelta(days=1)).isoformat()
        elif fault == "not-aborted":
            document["automatic_resume"] = True
        else:
            document["supervisor_pid"] = os.getpid()
        path.write_text(json.dumps(document))
        c.review[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    elif fault == "vm":
        monkeypatch.setattr(commission, "read_json_url", lambda *args: {"resourceId": "foreign"})
    elif fault == "mount":
        def refused(*args):
            raise LifecycleBlocked("Wrong mount")
        monkeypatch.setattr(commission, "verify_data_mount", refused)
    elif fault in ("daily", "boot"):
        (commission.DAILY_POLICY if fault == "daily" else commission.BOOTSTRAP).symlink_to(c.root / "missing")
    elif fault == "request-source":
        path = c.work / "request.json"
        document = json.loads(path.read_bytes())
        document["release_sha"] = "e" * 40
        path.write_text(json.dumps(document))
    c.path.write_text(json.dumps(c.review))
    if fault is None:
        before = commission.commissioning_history_digest(c.root / "commissioning")
        commission.verify_aborted_helper_migration(str(c.path))
        assert commission.commissioning_history_digest(c.root / "commissioning") == before
        assert ["no-owner", c.policy["storage"]] in c.calls
        with pytest.raises(LifecycleBlocked, match="normal stopped"):
            commission.verify_gateway_stop(original["state"])
    else:
        with pytest.raises((LifecycleBlocked, TimeoutError)):
            commission.verify_aborted_helper_migration(str(c.path))
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


@NATIVE
def test_e874_quiescence_retains_historical_stopped_inventory_and_restart_semantics(aborted_helper):
    c = aborted_helper
    original = next(iter(c.inspections.values()))
    original["restart_count"] = 1
    c.inspections["foreign-stopped"] = copy.deepcopy(original)
    commission.verify_aborted_helper_migration(str(c.path))
    assert all(".RestartCount" not in command[2] for command in c.calls if command[0] == "inspect")


@NATIVE
@pytest.mark.parametrize("fault", [
    None, "archive-running", "archive-id", "archive-missing", "archive-supervisor",
    "archive-watchdog", "archive-bytes", "history-extra", "candidate", "archive-source",
    "archive-watchdog-not-found", "archive-watchdog-error", "archive-watchdog-active-error",
    "current-restarted", "archive-restarted", "current-restart-count-missing", "archive-restart-count-type",
    "foreign-stopped",
])
def test_a931_migration_quiescence_preserves_both_aborted_attempts(aborted_helper, monkeypatch, fault):
    c = aborted_helper
    old_attempt = c.policy["attempt_id"]
    archive = commission.CONTROL.with_name(commission.CONTROL.name + "-" + old_attempt)
    (commission.CONTROL / "lifecycle.lock").write_bytes(b"")
    (commission.CONTROL / "lifecycle.lock").chmod(0o600)
    commission.CONTROL.rename(archive)
    commission.CONTROL.mkdir(mode=0o700)
    (commission.CONTROL / "lifecycle.lock").write_bytes(b"")
    (commission.CONTROL / "lifecycle.lock").chmod(0o600)
    p = {**c.policy, "release_sha": installation.READINESS_SHA, "attempt_id": "d" * 32}
    work = c.root / "commissioning" / p["attempt_id"]
    work.mkdir()
    request = {key: p[key] for key in (
        "release_sha", "bot_image_sha", "storage", "vm_id", "data_uuid", "calendar_first", "calendar_last",
    )}
    (work / "request.json").write_text(json.dumps(request))
    (work / "request.json").chmod(0o444)
    active = copy.deepcopy(c.active)
    active["attempt_id"] = p["attempt_id"]
    for index, entry in enumerate(active["containers"]):
        old_name = entry["name"]
        entry["name"] = old_name.replace(old_attempt, p["attempt_id"])
        if "id" in entry:
            row = copy.deepcopy(c.inspections[old_name])
            row["id"] = entry["id"] = str(index + 3) * 64
            row["name"] = "/" + entry["name"]
            row["labels"]["strategy-lab.commission"] = p["attempt_id"]
            c.inspections[entry["name"]] = row
    for path, body in (
        (commission.POLICY, p), (commission.CONTROL / "active.json", active),
        (commission.CONTROL / "aborted.json", {"schema": 1, "automatic_resume": False}),
    ):
        path.write_text(json.dumps(body))
        path.chmod(0o600)
    c.review.update(previous_release=p["release_sha"], archived_attempt_id=old_attempt)
    for path, key in (
        (commission.POLICY, "commission_policy_sha256"),
        (commission.CONTROL / "active.json", "commission_active_sha256"),
        (archive / "active.json", "archived_active_sha256"),
        (archive / "aborted.json", "archived_aborted_sha256"),
    ):
        c.review[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    old_container = c.inspections[c.active["containers"][0]["name"]]
    current_container = c.inspections[active["containers"][0]["name"]]
    if fault == "archive-running":
        old_container["state"]["Running"] = True
    elif fault == "archive-id":
        old_container["id"] = "f" * 64
    elif fault == "archive-missing":
        del c.inspections[c.active["containers"][0]["name"]]
    elif fault == "archive-supervisor":
        archived = json.loads((archive / "active.json").read_bytes())
        archived["supervisor_pid"] = os.getpid()
        (archive / "active.json").write_text(json.dumps(archived))
        c.review["archived_active_sha256"] = hashlib.sha256((archive / "active.json").read_bytes()).hexdigest()
    elif fault in ("archive-watchdog", "archive-watchdog-not-found", "archive-watchdog-error",
                   "archive-watchdog-active-error"):
        original = commission.subprocess.run
        status = {
            "archive-watchdog": (0, b"LoadState=loaded\nActiveState=active\n"),
            "archive-watchdog-not-found": (4, b"LoadState=not-found\nActiveState=inactive\n"),
            "archive-watchdog-error": (1, b"LoadState=loaded\nActiveState=inactive\n"),
            "archive-watchdog-active-error": (1, b"LoadState=loaded\nActiveState=active\n"),
        }[fault]
        monkeypatch.setattr(commission.subprocess, "run", lambda args, **kwargs: (
            SimpleNamespace(returncode=status[0], stdout=status[1])
            if old_attempt in args[2] else original(args, **kwargs)
        ))
    elif fault == "archive-bytes":
        (archive / "aborted.json").write_bytes(b"{}")
    elif fault == "history-extra":
        (c.root / "commissioning" / ("e" * 32)).mkdir()
    elif fault == "candidate":
        (work / "gateway-restore-evidence.json").write_bytes(b"{}")
    elif fault == "archive-source":
        request = json.loads((c.work / "request.json").read_bytes())
        request["release_sha"] = installation.READINESS_SHA
        (c.work / "request.json").write_text(json.dumps(request))
    elif fault in ("current-restarted", "archive-restarted"):
        (current_container if fault == "current-restarted" else old_container)["restart_count"] = 1
    elif fault == "current-restart-count-missing":
        del current_container["restart_count"]
    elif fault == "archive-restart-count-type":
        old_container["restart_count"] = False
    elif fault == "foreign-stopped":
        foreign = copy.deepcopy(old_container)
        foreign["id"], foreign["name"] = "e" * 64, "/foreign-stopped"
        c.inspections["foreign-stopped"] = foreign
    c.review["history_sha256"] = commission.commissioning_history_digest(c.root / "commissioning")
    c.path.write_text(json.dumps(c.review))
    before = commission.commissioning_history_digest(c.root / "commissioning")
    controls = {path: path.read_bytes() for directory in (commission.CONTROL, archive) for path in directory.iterdir()}
    if fault not in (None, "archive-watchdog-not-found"):
        with pytest.raises(LifecycleBlocked):
            commission.verify_aborted_readiness_migration(str(c.path))
    else:
        commission.verify_aborted_readiness_migration(str(c.path))
        assert any(command[-1] == c.active["containers"][0]["name"]
                   for command in c.calls if command[0] == "inspect")
        assert all(".RestartCount" in command[2] for command in c.calls if command[0] == "inspect")
    assert commission.commissioning_history_digest(c.root / "commissioning") == before
    assert all(path.read_bytes() == body for path, body in controls.items())
    assert all(command[0] in ("ps", "container", "inspect", "no-owner") for command in c.calls)


@pytest.fixture
def three_aborted(aborted_helper):
    c = aborted_helper
    c.proof.unlink()
    archives, attempts = [], [c.active]
    original_attempt = c.policy["attempt_id"]
    for number, release in enumerate((installation.READINESS_SHA, installation.CONFIG_CHECK_SHA), 1):
        old = json.loads((commission.CONTROL / "active.json").read_bytes())
        archive = commission.CONTROL.with_name(commission.CONTROL.name + "-" + old["attempt_id"])
        if not (commission.CONTROL / "lifecycle.lock").exists():
            (commission.CONTROL / "lifecycle.lock").write_bytes(b"")
            (commission.CONTROL / "lifecycle.lock").chmod(0o600)
        commission.CONTROL.rename(archive)
        archives.append(archive)
        commission.CONTROL.mkdir(mode=0o700)
        (commission.CONTROL / "lifecycle.lock").write_bytes(b"")
        (commission.CONTROL / "lifecycle.lock").chmod(0o600)
        p = {**c.policy, "release_sha": release, "attempt_id": ("d" if number == 1 else "e") * 32}
        active = copy.deepcopy(c.active)
        active["attempt_id"] = p["attempt_id"]
        for index, entry in enumerate(active["containers"]):
            old_name = entry["name"]
            entry["name"] = old_name.replace(original_attempt, p["attempt_id"])
            if "id" in entry:
                row = copy.deepcopy(c.inspections[old_name])
                row["id"] = entry["id"] = str(1 + index + number * 2) * 64
                row["name"] = "/" + entry["name"]
                row["labels"]["strategy-lab.commission"] = p["attempt_id"]
                c.inspections[entry["name"]] = row
        work = c.root / "commissioning" / p["attempt_id"]
        work.mkdir()
        request = {key: p[key] for key in (
            "release_sha", "bot_image_sha", "storage", "vm_id", "data_uuid", "calendar_first", "calendar_last",
        )}
        (work / "request.json").write_text(json.dumps(request))
        (work / "request.json").chmod(0o444)
        for path, body in (
            (commission.POLICY, p), (commission.CONTROL / "active.json", active),
            (commission.CONTROL / "aborted.json", {"schema": 1, "automatic_resume": False}),
        ):
            path.write_text(json.dumps(body))
            path.chmod(0o600)
        attempts.append(active)
    reviewed_containers = copy.deepcopy(list(c.inspections.values()))
    for row in reviewed_containers:
        service = row["name"].rsplit("-", 1)[1]
        row["labels"].update({
            "org.opencontainers.image.created": "2026-12-01T00:00:00Z",
            "org.opencontainers.image.revision": "a" * 40,
            "org.opencontainers.image.source": "https://example.invalid/synthetic-image",
            "org.opencontainers.image.version": "synthetic",
            "com.docker.compose.config-hash": "f" * 64,
            "com.docker.compose.container-number": "1",
            "com.docker.compose.oneoff": "False",
            "com.docker.compose.project": "sl-commission-" + row["labels"]["strategy-lab.commission"],
            "com.docker.compose.service": service,
            "com.docker.compose.version": "2.40.3",
        })
        if service == "probe":
            row["labels"].update({
                "org.opencontainers.image.title": "Synthetic probe",
                "org.opencontainers.image.description": "Disposable test image",
                "org.opencontainers.image.licenses": "MIT",
                "org.opencontainers.image.url": "https://example.invalid/probe",
                "org.opencontainers.image.vendor": "Synthetic",
                "org.opencontainers.image.documentation": "https://example.invalid/probe/docs",
                "org.opencontainers.image.authors": "",
            })
        c.inspections[row["name"].removeprefix("/")] = copy.deepcopy(row)
    review = {
        "schema": 1, "previous_release": installation.CONFIG_CHECK_SHA,
        "previous_tree_sha256": "a" * 64, "predecessor_transaction_sha256": "b" * 64,
        "history_sha256": commission.commissioning_history_digest(c.root / "commissioning"),
        "containers_sha256": digest(reviewed_containers), "archived_attempts": [],
    }
    for archive, release in zip(archives, (installation.CACHED_COMMISSION_SHA, installation.READINESS_SHA)):
        review["archived_attempts"].append({
            "attempt_id": json.loads((archive / "active.json").read_bytes())["attempt_id"], "release_sha": release,
            "active_sha256": hashlib.sha256((archive / "active.json").read_bytes()).hexdigest(),
            "aborted_sha256": hashlib.sha256((archive / "aborted.json").read_bytes()).hexdigest(),
        })
    for path, key in (
        (commission.POLICY, "commission_policy_sha256"),
        (commission.CONTROL / "active.json", "commission_active_sha256"),
        (commission.CONTROL / "aborted.json", "commission_aborted_sha256"),
    ):
        review[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    c.path.write_text(json.dumps(review))
    return SimpleNamespace(
        **vars(c), current_policy=p, archives=archives, attempts=attempts, config_review=review,
        reviewed_containers=reviewed_containers,
    )


@NATIVE
def test_main27_quiescence_accepts_pinned_full_inherited_labels_for_all_six_containers(three_aborted):
    c = three_aborted
    before = c.path.read_bytes()
    commission.verify_aborted_config_migration(str(c.path))
    assert {command[-1] for command in c.calls if command[0] == "inspect"} == set(c.inspections)
    assert list(c.inspections.values()) == c.reviewed_containers
    assert c.path.read_bytes() == before


@NATIVE
@pytest.mark.parametrize("which", range(6))
@pytest.mark.parametrize("fault", [
    "add-inherited", "remove-inherited", "change-inherited",
    "add-commission-lookalike", "remove-commission", "change-commission",
])
def test_main27_quiescence_refuses_label_mutations_against_fixed_full_digest(three_aborted, which, fault):
    c = three_aborted
    labels = list(c.inspections.values())[which]["labels"]
    before = c.path.read_bytes()
    if fault == "add-inherited":
        labels["org.opencontainers.image.unreviewed"] = "new"
    elif fault == "remove-inherited":
        del labels["org.opencontainers.image.source"]
    elif fault == "change-inherited":
        labels["org.opencontainers.image.source"] = "https://example.invalid/changed"
    elif fault == "add-commission-lookalike":
        labels["strategy-lab.commission.unreviewed"] = "new"
    elif fault == "remove-commission":
        del labels["strategy-lab.commission"]
    else:
        labels["strategy-lab.commission"] = "f" * 32
    with pytest.raises(LifecycleBlocked, match=(
        "Original container identity" if fault in ("remove-commission", "change-commission")
        else "All six original stopped containers"
    )):
        commission.verify_aborted_config_migration(str(c.path))
    assert c.config_review["containers_sha256"] == digest(c.reviewed_containers)
    assert c.path.read_bytes() == before


@NATIVE
@pytest.mark.parametrize("which", [0, 1, 2])
@pytest.mark.parametrize("fault", [
    None, "running", "restarted", "restart-type", "id", "image", "labels", "state-timestamp",
    "missing-container", "new-container", "supervisor", "unexpired", "not-aborted", "extra-control",
    "lock-bytes", "watchdog-active", "watchdog-error", "watchdog-absent", "request-source", "candidate",
])
def test_main27_quiescence_checks_every_attempt_and_all_six_original_states(
    three_aborted, monkeypatch, capsys, which, fault,
):
    c = three_aborted
    directory = (*c.archives, commission.CONTROL)[which]
    active = c.attempts[which]
    selected = c.inspections[active["containers"][0]["name"]]
    review = c.config_review
    if fault == "running":
        selected["state"]["Running"] = True
    elif fault == "restarted":
        selected["restart_count"] = 1
    elif fault == "restart-type":
        selected["restart_count"] = False
    elif fault == "id":
        selected["id"] = "f" * 64
    elif fault == "image":
        selected["image"] = "sha256:" + "f" * 64
    elif fault == "labels":
        selected["labels"]["foreign"] = "unreviewed"
    elif fault == "state-timestamp":
        selected["state"]["FinishedAt"] = "2026-12-15T21:00:00Z"
    elif fault == "missing-container":
        del c.inspections[active["containers"][0]["name"]]
    elif fault == "new-container":
        c.inspections[active["containers"][2]["name"]] = copy.deepcopy(selected)
    elif fault in ("supervisor", "unexpired", "not-aborted"):
        path = directory / ("aborted.json" if fault == "not-aborted" else "active.json")
        body = json.loads(path.read_bytes())
        body[{"supervisor": "supervisor_pid", "unexpired": "expires_at", "not-aborted": "automatic_resume"}[fault]] = (
            os.getpid() if fault == "supervisor" else
            (NOW + timedelta(days=1)).isoformat() if fault == "unexpired" else True
        )
        path.write_text(json.dumps(body))
        pin = hashlib.sha256(path.read_bytes()).hexdigest()
        if which == 2:
            review["commission_aborted_sha256" if fault == "not-aborted" else "commission_active_sha256"] = pin
        else:
            review["archived_attempts"][which]["aborted_sha256" if fault == "not-aborted" else "active_sha256"] = pin
    elif fault == "extra-control":
        (directory / "foreign").write_bytes(b"preserve")
    elif fault == "lock-bytes":
        (directory / "lifecycle.lock").write_bytes(b"changed")
    elif fault in ("watchdog-active", "watchdog-error", "watchdog-absent"):
        original = commission.subprocess.run

        def units(args, **kwargs):
            if active["attempt_id"] in args[2]:
                return SimpleNamespace(
                    returncode=4 if fault == "watchdog-absent" else 1 if fault == "watchdog-error" else 0,
                    stdout=(b"LoadState=not-found\nActiveState=inactive\n" if fault == "watchdog-absent" else
                            b"LoadState=loaded\nActiveState=inactive\n" if fault == "watchdog-error" else
                            b"LoadState=loaded\nActiveState=active\n"),
                )
            return original(args, **kwargs)

        monkeypatch.setattr(commission.subprocess, "run", units)
    elif fault in ("candidate", "request-source"):
        work = c.root / "commissioning" / active["attempt_id"]
        if fault == "candidate":
            (work / "gateway-restore-evidence.json").write_bytes(b"{}")
        else:
            request = json.loads((work / "request.json").read_bytes())
            request["release_sha"] = "f" * 40
            (work / "request.json").write_text(json.dumps(request))
        review["history_sha256"] = commission.commissioning_history_digest(c.root / "commissioning")
    c.path.write_text(json.dumps(review))
    before = commission.commissioning_history_digest(c.root / "commissioning")
    controls = {path: path.read_bytes() for root in (*c.archives, commission.CONTROL) for path in root.iterdir()}
    if fault in (None, "watchdog-absent"):
        commission.verify_aborted_config_migration(str(c.path))
        inspected = {command[-1] for command in c.calls if command[0] == "inspect"}
        assert inspected == set(c.inspections)
        assert all(".RestartCount" in command[2] for command in c.calls if command[0] == "inspect")
    else:
        with pytest.raises(LifecycleBlocked):
            commission.verify_aborted_config_migration(str(c.path))
    assert commission.commissioning_history_digest(c.root / "commissioning") == before
    assert all(path.read_bytes() == body for path, body in controls.items())
    assert all(command[0] in ("ps", "container", "inspect", "no-owner") for command in c.calls)
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


@NATIVE
@pytest.mark.parametrize("fault", [
    "foreign-stopped", "foreign-running", "archive-directory", "history-directory", "history-bytes",
    "history-pin", "container-pin", "owner", "daily", "boot", "mount", "vm",
])
def test_main27_quiescence_refuses_additional_inventory_authority_or_changed_history(three_aborted, monkeypatch, fault):
    c = three_aborted
    if fault == "foreign-stopped":
        c.inspections["foreign-stopped"] = copy.deepcopy(next(iter(c.inspections.values())))
    elif fault == "foreign-running":
        original = commission.DockerHost.run
        monkeypatch.setattr(commission.DockerHost, "run", lambda self, args: (
            "foreign" if args == ["ps", "-q"] else original(self, args)
        ))
    elif fault == "archive-directory":
        commission.CONTROL.with_name(commission.CONTROL.name + "-" + "f" * 32).mkdir()
    elif fault == "history-directory":
        (c.root / "commissioning" / ("f" * 32)).mkdir()
    elif fault == "history-bytes":
        (c.work / "private").write_bytes(b"preserve")
    elif fault in ("history-pin", "container-pin"):
        c.config_review["history_sha256" if fault == "history-pin" else "containers_sha256"] = "f" * 64
        c.path.write_text(json.dumps(c.config_review))
    elif fault in ("owner", "mount"):
        def refuse(*args):
            raise LifecycleBlocked("synthetic refusal")
        monkeypatch.setattr(commission, "require_no_owner" if fault == "owner" else "verify_data_mount", refuse)
    elif fault in ("daily", "boot"):
        (commission.DAILY_POLICY if fault == "daily" else commission.BOOTSTRAP).symlink_to(c.root / "missing")
    elif fault == "vm":
        monkeypatch.setattr(commission, "read_json_url", lambda *args: {"resourceId": "foreign"})
    with pytest.raises(LifecycleBlocked):
        commission.verify_aborted_config_migration(str(c.path))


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
    tmp_path.chmod(0o755)
    parent = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        result = subprocess.run([sys.executable, "-c", """
import os, sys
os.setgroups([1000])
os.setgid(1000)
os.setuid(1000)
parent = int(sys.argv[1])
with os.fdopen(os.open("azure-credentials-readable.json", os.O_RDONLY, dir_fd=parent)) as stream:
    assert '"synthetic": true' in stream.read()
for name, flags in (("original.json", os.O_RDONLY), ("azure-credentials-readable.json", os.O_WRONLY)):
    try:
        os.close(os.open(name, flags, dir_fd=parent))
    except PermissionError:
        continue
    raise AssertionError("UID1000 accessed private source or modified reviewed metadata")
""", str(parent)], capture_output=True, pass_fds=(parent,))
        assert result.returncode == 0, result.stderr.decode()
    finally:
        os.close(parent)
    installation.copy_reviewed_manifest(source, destination)
    destination.write_text('{"tampered":true}')
    with pytest.raises(installation.PreparationBlocked):
        installation.copy_reviewed_manifest(source, destination)


@pytest.fixture
def disposable(tmp_path, monkeypatch, request):
    return disposable_host(tmp_path, monkeypatch, request)


def disposable_host(tmp_path, monkeypatch, request):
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
    import azure_runtime
    from azure_runtime import SECRET_TARGETS

    values = {key: key + "-synthetic" for key in SECRET_TARGETS}
    generation.parent.chmod(0o700)
    with monkeypatch.context() as hydration:
        hydration.setattr(os, "getuid", lambda: 1000)
        hydration.setattr(azure_runtime, "validate_manifest", lambda document: None)
        hydration.setattr(azure_runtime, "verify_compose_version", lambda: None)
        generation = azure_runtime.hydrate(
            {"synthetic": True, "config": {}}, deploy, data, p["data_uuid"], now=NOW,
            fetch=lambda *args: azure_runtime.RetrievedSecrets(values, NOW, None),
            mount_check=lambda *args: None, layout_check=lambda *args: None, clock=lambda: NOW,
        )
    for path in generation.iterdir():
        os.chown(path, 1000, 1000)
    assert (generation / "tws_password").stat().st_mode & 0o777 == 0o400
    assert (generation / "trading-bot.env").stat().st_mode & 0o777 == 0o600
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
    clock = SimpleNamespace(seconds=0)
    monkeypatch.setattr(commission.time, "monotonic", lambda: clock.seconds)
    monkeypatch.setattr(commission.time, "sleep",
                        lambda seconds: setattr(clock, "seconds", clock.seconds + seconds))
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
    gateway_docker_id = "sha256:" + (
        commission.GATEWAY_IMAGE.split("@sha256:")[1]
        if getattr(request, "param", "classic") == "docker29" else commission.GATEWAY_ID
    )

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
                            "image": gateway_docker_id if service == "gateway" else "sha256:" + p["bot_image_sha"],
                            "labels": spec["labels"], "mounts": [], "restart": "no",
                            "state": {"Running": False, "ExitCode": 0, "StartedAt": "synthetic",
                                      "FinishedAt": stamp(int(NOW.timestamp()) * 10**9 + 10**9),
                                      "OOMKilled": False, "Dead": False, "Restarting": False},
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
                containers[args[-1]]["state"]["ExitCode"] = 143
                return ""
            pytest.fail(str(args))

    monkeypatch.setattr(commission, "DockerHost", Host)
    monkeypatch.setattr(commission, "verify_gateway_image", lambda host: gateway_docker_id)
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
    native_run = subprocess.run
    monkeypatch.setattr(commission.subprocess, "run", lambda args, **kwargs: SimpleNamespace(
        returncode=0, stdout=b"LoadState=not-found\nActiveState=inactive\n" if args[0] == "systemctl" else b"",
    ))
    return SimpleNamespace(
        data=data, policy=p, calls=calls, containers=containers, control=control,
        work=data / "commissioning" / p["attempt_id"], base=base, run=run, retrieved=retrieved,
        credentials=generation, proof=proof, clock=clock,
        native_run=native_run, values=values, host_type=Host,
    )


@NATIVE
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("readonly,session,valid", [
    ("ReadOnlyApi=yes", "ExistingSessionDetectedAction=secondary", True),
    ("ReadOnlyApi=no", "ExistingSessionDetectedAction=secondary", False),
    ("ReadOnlyApi=yes", "ExistingSessionDetectedAction=primary", False),
    ("prefixReadOnlyApi=yes", "ExistingSessionDetectedAction=secondary", False),
    ("ReadOnlyApi=yes", "ExistingSessionDetectedAction=secondary-suffix", False),
])
def test_native_commission_config_consumes_large_input_and_requires_exact_lines(
    disposable, monkeypatch, newline, readonly, session, valid,
):
    host = disposable
    config = host.data / "synthetic-config.ini"
    config.write_bytes((newline.join([
        "# Synthetic IBC settings; never read the real credential-bearing config",
        readonly, session, *(["# unrelated=" + "x" * 100] * 40000), "",
    ])).encode())
    original = commission.DockerHost.run
    results = []

    def run(self, args):
        if args[0] == "exec":
            # Execute the actual flow's shell command, changing only the synthetic input path.
            command = [*args[2:-1], args[-1].replace(
                "/home/ibgateway/ibc/config.ini", shlex.quote(str(config)),
            )]
            result = host.native_run(command, capture_output=True, timeout=10)
            results.append(result.returncode)
            assert result.stdout == b"" and result.stderr == b""
            if result.returncode:
                raise LifecycleBlocked("Reviewed Docker operation failed or exceeded its output bound")
            return ""
        return original(self, args)

    monkeypatch.setattr(commission.DockerHost, "run", run)
    if valid:
        commission.commission()
        assert results == [0, 0]
        assert (host.work / "gateway-restore-evidence.json").exists()
    else:
        with pytest.raises(LifecycleBlocked, match="Reviewed Docker operation failed"):
            commission.commission()
        assert results == [1]
        assert not any(command[-2:] == ["start", "probe"] for command in host.calls)
        assert not (host.work / "gateway-restore-evidence.json").exists()
        assert (host.control / "aborted.json").exists()
    assert not any(row["state"]["Running"] for row in host.containers.values())


@NATIVE
@pytest.mark.parametrize("marker", [
    "Read-Only API checkbox is now set to: true",
    "Read-Only API checkbox is already set to: true",
])
def test_native_commission_waits_for_delayed_ibc_confirmation_before_each_probe(disposable, monkeypatch, marker):
    host = disposable
    original = commission.DockerHost.run
    reads, confirmed, started = {}, set(), set()

    def run(self, args):
        if args[0] == "logs" and args[-1].endswith("-gateway"):
            gateway = args[-1]
            assert any(command[:2] == ["exec", gateway] for command in host.calls)
            assert gateway not in started
            reads[gateway] = reads.get(gateway, 0) + 1
            if reads[gateway] == 3:
                confirmed.add(gateway)
                return marker
            return "Read-Only API checkbox is now set to: false"
        if args[0] == "compose" and args[-2:] == ["start", "probe"]:
            gateway = json.loads(Path(args[2]).read_bytes())["services"]["gateway"]["container_name"]
            assert gateway in confirmed
            started.add(gateway)
        return original(self, args)

    monkeypatch.setattr(commission.DockerHost, "run", run)
    commission.commission()
    assert len(confirmed) == 2 and list(reads.values()) == [3, 3]
    assert host.clock.seconds == 8
    assert (host.work / "gateway-restore-evidence.json").exists()
    assert not (host.control / "aborted.json").exists()
    assert not any(row["state"]["Running"] for row in host.containers.values())


@NATIVE
@pytest.mark.parametrize("service", ["gateway", "probe"])
@pytest.mark.parametrize("boundary", ["expiry", "market"])
def test_commission_rechecks_window_after_last_owner_read_before_start(disposable, monkeypatch, service, boundary):
    host = disposable
    current = NOW.replace(hour=14, minute=24)
    expiry = current + timedelta(minutes=14)
    host.policy["expires_at"] = expiry.isoformat()
    commission.POLICY.write_text(json.dumps(host.policy))
    confirmed = False

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current

    def slow_read(storage):
        nonlocal current, confirmed
        last = host.calls[-1]
        if service == "probe" and last[0] == "logs" and last[-1].endswith("-gateway"):
            if not confirmed:
                confirmed = True  # First read follows IBC logs; the next is inside the start lock.
                return
        elif service != "gateway" or last[:2] != ["docker", "cp"]:
            return
        current = expiry if boundary == "expiry" else current + timedelta(minutes=1)

    monkeypatch.setattr(commission, "datetime", Clock)
    monkeypatch.setattr(commission, "require_no_owner", slow_read)
    with pytest.raises(LifecycleBlocked, match="deadline expired" if boundary == "expiry" else "market hours"):
        commission.commission()
    starts = [args[-1] for args in host.calls if args[0] == "compose" and "start" in args]
    assert starts == ([] if service == "gateway" else ["gateway"])
    assert (host.control / "aborted.json").exists()
    assert not (host.work / "gateway-restore-evidence.json").exists()
    assert not any(row["state"]["Running"] for row in host.containers.values())


@NATIVE
@pytest.mark.parametrize("fault", [
    "no-confirmation", "late-confirmation", "gateway-exit", "gateway-oom", "abort",
    "original-expiry", "mount", "owner", "trading-history", "config",
])
def test_native_commission_readonly_wait_refuses_without_probe_or_candidate(disposable, monkeypatch, fault):
    host = disposable
    original = commission.DockerHost.run
    reads = []
    start = NOW

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return start + timedelta(seconds=host.clock.seconds)

    monkeypatch.setattr(commission, "datetime", Clock)
    subprocess_run = commission.subprocess.run

    def socket(args, **kwargs):
        if args[:2] == ["docker", "exec"] and fault in ("no-confirmation", "late-confirmation"):
            host.clock.seconds += 299
        return subprocess_run(args, **kwargs)

    monkeypatch.setattr(commission.subprocess, "run", socket)

    def blocked(*args):
        if fault == "mount":
            # The next mount verification succeeds so the original abort can stop safely.
            monkeypatch.setattr(commission, "verify_data_mount", lambda *args: None)
        raise LifecycleBlocked("synthetic readiness invariant")

    def run(self, args):
        nonlocal start
        if args[0] == "exec" and fault == "config":
            raise LifecycleBlocked("synthetic read-only config refusal")
        if args[0] == "logs" and args[-1].endswith("-gateway"):
            reads.append(args[-1])
            if fault == "late-confirmation":
                host.clock.seconds += 1
                return "Read-Only API checkbox is now set to: true"
            if fault == "gateway-exit":
                host.containers[args[-1]]["state"]["Running"] = False
            elif fault == "gateway-oom":
                host.containers[args[-1]]["state"]["OOMKilled"] = True
            elif fault == "abort":
                commission.create_once(host.control / "aborted.json", b"{}")
            elif fault == "original-expiry":
                start += timedelta(minutes=14)
            elif fault == "mount":
                monkeypatch.setattr(commission, "verify_data_mount", blocked)
            elif fault == "owner":
                monkeypatch.setattr(commission, "require_no_owner", blocked)
            elif fault == "trading-history":
                (host.data / "history").mkdir()
            return "Read-Only API checkbox is now set to: false"
        return original(self, args)

    monkeypatch.setattr(commission.DockerHost, "run", run)
    expected = {
        "no-confirmation": "Actual IBC did not confirm", "late-confirmation": "Actual IBC did not confirm",
        "gateway-exit": "Gateway exited", "gateway-oom": "Gateway exited", "abort": "Aborted commissioning",
        "original-expiry": "Original commissioning deadline expired",
        "mount": "synthetic readiness invariant", "owner": "synthetic readiness invariant",
        "trading-history": "Existing trading attempt", "config": "synthetic read-only config refusal",
    }
    with pytest.raises(LifecycleBlocked, match=expected[fault]):
        commission.commission()
    assert len(reads) == (0 if fault == "config" else 1)
    assert not any(command[-2:] == ["start", "probe"] for command in host.calls)
    assert not (host.work / "gateway-restore-evidence.json").exists()
    assert (host.control / "aborted.json").exists()
    assert not any(row["state"]["Running"] for row in host.containers.values())
    assert host.clock.seconds <= 300
    if fault in ("no-confirmation", "late-confirmation"):
        assert host.clock.seconds == 300


@NATIVE
@pytest.mark.parametrize("disposable", ["classic", "docker29"], indirect=True)
@pytest.mark.parametrize("fault", [
    None, "owner", "dirty-source", "missing-abort", "timer", "pinned-script", "api-config",
    "second-login", "credential-expired", "trading-history",
    "password-writable", "bot-env-readonly", "gateway-env-public", "created-image", "created-probe-image",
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
    elif fault in ("created-image", "created-probe-image"):
        original = commission.DockerHost.run

        def wrong_created_image(self, args):
            result = original(self, args)
            if args[0] == "compose" and "create" in args:
                service = "gateway" if fault == "created-image" else "probe"
                name = json.loads(Path(args[2]).read_bytes())["services"][service]["container_name"]
                host.containers[name]["image"] = "sha256:" + "0" * 64
            return result

        monkeypatch.setattr(commission.DockerHost, "run", wrong_created_image)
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
    elif fault == "password-writable":
        (host.credentials / "tws_password").chmod(0o600)
    elif fault == "bot-env-readonly":
        (host.credentials / "trading-bot.env").chmod(0o400)
    elif fault == "gateway-env-public":
        (host.credentials / "ib-gateway.env").chmod(0o644)
    if fault is None:
        commission.commission()
        output = json.loads((host.work / "gateway-restore-evidence.json").read_bytes())
        assert output["schema"] == 2 and output["files"] == []
        assert output["image_sha"] == commission.GATEWAY_ID
        active = json.loads((host.control / "active.json").read_bytes())
        assert all(entry["image"] == host.containers[entry["name"]]["image"] for entry in active["containers"])
        assert output["observations"][0]["container_id"] != output["observations"][1]["container_id"]
        assert not any(row["state"]["Running"] for row in host.containers.values())
        assert not (host.control / "aborted.json").exists()
        assert output["observations"][0]["gateway_state"]["ExitCode"] == 143
        with pytest.raises(LifecycleBlocked, match="cannot be reused"):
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
@pytest.mark.parametrize("disposable", ["classic", "docker29"], indirect=True)
@pytest.mark.parametrize("pause_after", [None, "probe-logs", "proof-file"])
def test_native_two_controlled_stops_emit_schema3_through_the_actual_commissioning_flow(
    disposable, monkeypatch, pause_after,
):
    host = disposable
    host.proof["runtime_policy"] = {
        "release_sha": host.policy["release_sha"], "image_sha": host.policy["bot_image_sha"],
        "storage": host.policy["storage"], "vm_id": host.policy["vm_id"], "data_uuid": host.policy["data_uuid"],
    }
    # The disposable pinned-control transport serves one synthetic script, never real vendor code.
    monkeypatch.setattr(commission, "CONTROLLED_STOP_CONTROLS", dict(commission.PINNED_CONTROLS))
    run = commission.DockerHost.run
    base = int(NOW.timestamp()) * 10**9
    delayed = [0]

    def row_and_phase(identity):
        name = next(name for name, row in host.containers.items()
                    if name.endswith("-gateway") and row["id"] == identity)
        return host.containers[name], name, "restored" if "-restored-" in name else "initial"

    def transport(self, args):
        if args[0] == "events":
            identity = next(value.removeprefix("container=") for value in args if value.startswith("container="))
            state, name, phase = row_and_phase(identity)
            row = {"container_id": identity, "proof": host.proof, "gateway_state": state["state"]}
            witness = controlled_witness(row, host.policy["attempt_id"], phase,
                                         (20 * 10**9 if phase == "restored" else 0) + delayed[0])
            return "\n".join(json.dumps({
                "Type": "container", "Action": item["action"], "timeNano": item["time_ns"],
                "Actor": {"ID": identity, "Attributes": {
                    "image": commission.GATEWAY_IMAGE, "name": name,
                    **({"signal": "15"} if item["action"] == "kill" else
                       {"exitCode": "1"} if item["action"] == "die" else {}),
                }},
            }) for item in witness["events"])
        result = run(self, args)
        if args[0] == "compose" and args[-2:] == ["start", "gateway"]:
            name = json.loads(Path(args[2]).read_bytes())["services"]["gateway"]["container_name"]
            offset = 20 * 10**9 if "-restored-" in name else 0
            host.containers[name]["state"]["StartedAt"] = stamp(base + offset - 10**9)
        elif args[0] == "compose" and args[-2:] == ["start", "probe"]:
            name = json.loads(Path(args[2]).read_bytes())["services"]["probe"]["container_name"]
            offset = 20 * 10**9 if "-restored-" in name else 0
            host.containers[name]["state"]["FinishedAt"] = stamp(base + offset + 10**9)
        elif args[0] == "stop":
            state, _, phase = row_and_phase(args[-1])
            state["state"]["ExitCode"] = 1
            state["state"]["FinishedAt"] = stamp(
                base + (20 * 10**9 if phase == "restored" else 0) + 2_350_000_000 + delayed[0],
            )
        elif (
            pause_after == "probe-logs" and args[0] == "logs"
            and any(name.endswith("-probe") and row["id"] == args[-1] for name, row in host.containers.items())
        ):
            delayed[0] = 6 * 10**9
        return result

    original_create = commission.create_once

    def persist(path, body):
        original_create(path, body)
        if pause_after == "proof-file" and path.name == "proof.json":
            delayed[0] = 6 * 10**9

    actual_subprocess = commission.subprocess.run

    def logs(args, **options):
        if args[:2] == ["docker", "logs"]:
            _, _, phase = row_and_phase(args[-1])
            offset = 20 * 10**9 if phase == "restored" else 0
            raw = "\n".join(stamp(base + offset + delayed[0] + 2_110_000_000 + i * 10_000_000) + " " + line
                            for i, line in enumerate(commission.SHUTDOWN_LINES)).encode()
            return SimpleNamespace(returncode=0, stdout=raw, stderr=b"")
        return actual_subprocess(args, **options)

    clock = iter(base + offset + point for offset in (0, 20 * 10**9)
                 for point in (2 * 10**9, 3 * 10**9, 3_100_000_000, 5_200_000_000))
    mono = iter((100 * 10**9, 103_200_000_000, 120 * 10**9, 123_200_000_000))
    monkeypatch.setattr(commission.DockerHost, "run", transport)
    monkeypatch.setattr(commission, "create_once", persist)
    monkeypatch.setattr(commission.subprocess, "run", logs)
    monkeypatch.setattr(commission.time, "time_ns", lambda: next(clock) + delayed[0])
    monkeypatch.setattr(commission.time, "monotonic_ns", lambda: next(mono))
    if pause_after:
        with pytest.raises(LifecycleBlocked, match="Fresh proof and bounded"):
            commission.commission()
        assert (host.control / "aborted.json").exists()
        assert not (host.work / "gateway-restore-evidence.json").exists()
        assert sum(args[0] == "compose" and args[-2:] == ["start", "probe"] for args in host.calls) == 1
        return
    commission.commission()
    result = json.loads((host.work / "gateway-restore-evidence.json").read_bytes())
    assert result["schema"] == 3 and result["shutdown_profile"] == commission.CONTROLLED_STOP_PROFILE
    assert all(row["gateway_state"]["ExitCode"] == 1 and "shutdown_witness" in row for row in result["observations"])
    assert not (host.control / "aborted.json").exists()
    assert not commission.DAILY_POLICY.exists() and not commission.BOOTSTRAP.exists()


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
@pytest.mark.parametrize("fault", [None, "history", "writer", "owner", "target"])
def test_native_requalification_engine_preserves_stopped_history_and_only_emits_exact_candidate(
    disposable, monkeypatch, capsys, fault,
):
    import capital_requalification as requalification
    from test_capital_requalification import fixture as transition_fixture

    host = disposable
    authorization, _, owner = transition_fixture()
    target = authorization["target_runtime"]
    target.update({key: host.policy[other] for key, other in (
        ("release_sha", "release_sha"), ("image_sha", "bot_image_sha"), ("storage", "storage"),
        ("vm_id", "vm_id"), ("data_uuid", "data_uuid"),
    )})
    source = authorization["source_runtime"]
    source.update({key: target[key] for key in ("storage", "vm_id", "data_uuid")})
    owner.update(
        owner_vm=source["vm_id"], config_sha=digest(source),
        release_sha=source["release_sha"], image_sha=source["image_sha"],
    )
    authorization.update(
        source_owner=copy.deepcopy(owner), attempt_id=host.policy["attempt_id"],
        expires_at=host.policy["expires_at"],
    )
    original = {
        "id": "4" * 64, "image": "sha256:" + source["image_sha"], "restart": "no", "mounts": [],
        "state": {"Running": False, "StartedAt": "retained", "ExitCode": 143,
                  "Restarting": False, "OOMKilled": False, "Dead": False},
    }
    host.containers.update({name: copy.deepcopy(original) for name in (stop.BOT, stop.GATEWAY)})
    retained = host.data / "data" / "trading-bot" / "history.db"
    retained.write_bytes(b"synthetic stopped original trading journal")
    commission.DAILY_POLICY.write_text("retained exact daily policy")
    commission.BOOTSTRAP.write_text("retained exact original boot binding")
    instance = requalification.Transition(
        authorization, host.policy, host.data, commission.DockerHost(), SimpleNamespace(_read=lambda: owner), None,
    )
    instance.original_containers = {name: copy.deepcopy(host.containers[name]) for name in (stop.BOT, stop.GATEWAY)}
    authorization["history_sha"] = instance.history()
    host.proof["runtime_policy"] = copy.deepcopy(target)
    monkeypatch.setattr(requalification, "datetime", commission.datetime)
    monkeypatch.setattr(commission, "require_no_owner", lambda *args: pytest.fail("first-install owner bypass"))
    if fault == "history":
        retained.write_bytes(b"unexpected original writer")
    elif fault == "writer":
        host.containers[stop.BOT]["state"]["Running"] = True
    elif fault == "owner":
        owner["armed"] = True
    elif fault == "target":
        host.proof["runtime_policy"]["settings_sha"] = "9" * 64
    before = instance.history()
    owner_before = copy.deepcopy(owner)
    if fault is None:
        commission._commission(host.policy, instance)
        document = json.loads((host.work / "gateway-restore-evidence.json").read_bytes())
        assert document["runtime_policy"] == target
    else:
        with pytest.raises(LifecycleBlocked):
            commission._commission(host.policy, instance)
        assert not (host.work / "gateway-restore-evidence.json").exists()
    assert instance.history() == before and owner == owner_before
    assert commission.DAILY_POLICY.read_text() == "retained exact daily policy"
    assert commission.BOOTSTRAP.read_text() == "retained exact original boot binding"
    assert not any(name in str(host.calls) for name in ("placeOrder", "cancelOrder", "vibe.trading_bot.main"))
    assert "DU-SYNTHETIC" not in capsys.readouterr().out


@NATIVE
def test_native_rollover_sidecar_qualifies_frozen_bot_without_rebinding_installed_source(disposable, monkeypatch):
    host = disposable
    helper_release = "9" * 40
    manifest = Path(commission.__file__).resolve().parents[3] / "manifest.json"
    manifest.write_text(json.dumps({"release_sha": helper_release, "candidate_only": False}))
    release = manifest.parent
    argument = "--first-session-rollover-abort"
    commission.ABORT_CONTROL.write_text(installation.wrapper(release).replace(
        "/launcher.py\n", "/launcher.py " + argument + "\n",
    ))
    commission.DAILY_POLICY.write_text("unchanged original daily policy")
    checks = []

    def run(arguments, **kwargs):
        if arguments[0] == "git" and "branch" not in arguments and "status" not in arguments:
            return helper_release.encode()
        if arguments[0] == "systemd-run":
            assert arguments[-1] == argument
            host.calls.append(arguments)
            return b""
        return host.run(arguments, **kwargs)

    monkeypatch.setattr(commission, "checked_run", run)
    monkeypatch.setattr(commission, "require_no_owner", lambda *args: pytest.fail("unused owner erased/bypassed"))
    transition = SimpleNamespace(
        helper_release=helper_release, abort_argument=argument,
        workspace=host.data / "first-session-rollovers",
        check=lambda: checks.append("exact-unused-owner-and-history"),
        require_target=lambda result: checks.append("fresh-target-proof"),
    )
    commission._commission(host.policy, transition)
    candidate = transition.workspace / host.policy["attempt_id"] / "gateway-restore-evidence.json"
    assert candidate.is_file()
    assert checks.count("fresh-target-proof") == 1
    assert commission.DAILY_POLICY.read_text() == "unchanged original daily policy"
    assert not host.work.exists()
    assert len([row for row in host.calls if row[:2] == ["image", "inspect"]]) == 2
    assert not any(word in row for row in host.calls for word in ("build", "placeOrder", "cancelOrder"))
    assert "vibe.trading_bot.main" not in str(host.calls)


@NATIVE
def test_fresh_reviewed_attempt_archives_expired_stopped_control_without_reusing_history(disposable):
    host = disposable
    commission.commission()
    original_proof = (host.work / "gateway-restore-evidence.json").read_bytes()
    commission.abort()
    state = json.loads((host.control / "active.json").read_bytes())
    state.update(expires_at=(NOW - timedelta(seconds=1)).isoformat(), supervisor_pid=999999999)
    (host.control / "active.json").write_text(json.dumps(state))
    new = {**host.policy, "attempt_id": "d" * 32}
    commission.POLICY.write_text(json.dumps(new))
    commission.commission()
    archived = host.control.with_name(host.control.name + "-" + host.policy["attempt_id"])
    assert json.loads((archived / "active.json").read_bytes()) == state
    assert (archived / "aborted.json").exists()
    assert (host.work / "gateway-restore-evidence.json").read_bytes() == original_proof
    assert (host.data / "commissioning" / new["attempt_id"] / "gateway-restore-evidence.json").exists()
    assert not (host.control / "aborted.json").exists()
    assert not any(row["state"]["Running"] for row in host.containers.values())


@NATIVE
@pytest.mark.parametrize("fault", ["same-intent", "unexpired", "supervisor-live", "timer", "archive"])
def test_reconciliation_preserves_old_control_when_original_attempt_cannot_be_settled(disposable, monkeypatch, fault):
    host = disposable
    commission.commission()
    state = json.loads((host.control / "active.json").read_bytes())
    state.update(expires_at=(NOW - timedelta(seconds=1)).isoformat(), supervisor_pid=999999999)
    new = {**host.policy, "attempt_id": "d" * 32}
    if fault == "same-intent":
        new["attempt_id"] = host.policy["attempt_id"]
    elif fault == "unexpired":
        state["expires_at"] = host.policy["expires_at"]
    elif fault == "supervisor-live":
        state["supervisor_pid"] = os.getpid()
    elif fault == "timer":
        monkeypatch.setattr(commission.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout=b"LoadState=loaded\nActiveState=active\n",
        ))
    elif fault == "archive":
        host.control.with_name(host.control.name + "-" + state["attempt_id"]).mkdir()
    (host.control / "active.json").write_text(json.dumps(state))
    with pytest.raises(LifecycleBlocked):
        commission.reconcile_previous(new, NOW)
    assert json.loads((host.control / "active.json").read_bytes()) == state
    assert (host.work / "gateway-restore-evidence.json").exists()


@NATIVE
def test_native_abort_wrapper_refuses_arguments_before_execution(tmp_path):
    script = tmp_path / "abort"
    script.write_text(installation.abort_wrapper(tmp_path / "nonexistent-release"))
    result = subprocess.run(["sh", str(script), "--foreign"], capture_output=True)
    assert result.returncode == 2


@NATIVE
def test_native_deploy_abort_route_is_independent_of_lock_market_and_credentials():
    text = (DIRECTORY / "deploy.sh").read_text()
    body = re.search(r"^do_azure_commission_abort\(\) \{\n.*?^\}", text, re.MULTILINE | re.DOTALL)
    script = """
set -euo pipefail
die() { echo "$*" >&2; exit 1; }
acquire_lock() { exit 91; }
in_market_hours() { exit 92; }
preflight() { exit 93; }
sudo() { printf '%s\\n' "$*"; }
""" + body.group(0) + "\ndo_azure_commission_abort\n"
    result = subprocess.run(["bash", "-c", script], cwd="/", capture_output=True, text=True,
                            user=1000, group=1000, extra_groups=(), timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "-n -- /usr/local/sbin/strategy-lab-azure-commission-abort"


@NATIVE
@pytest.mark.parametrize("fault", [None, "preflight", "market", "confirmation", "running", "image", "ref", "pull", "digest"])
def test_native_cache_only_action_pulls_exact_digest_without_start_build_or_history(fault):
    text = (DIRECTORY / "deploy.sh").read_text()
    body = re.search(r"^do_azure_commission_cache\(\) \{\n.*?^\}", text, re.MULTILINE | re.DOTALL)
    script = f"""
set -euo pipefail
COMPOSE=(docker compose -f paper.yml)
SCRIPT_DIR=/synthetic/deploy
REPO_DIR=/synthetic
python3() {{ [[ "$*" == /synthetic/deploy/docker_identity.py ]] || exit 95; return {1 if fault == "digest" else 0}; }}
die() {{ echo "$*" >&2; exit 1; }}
acquire_lock() {{ :; }}
preflight() {{ return {1 if fault == "preflight" else 0}; }}
in_market_hours() {{ return {0 if fault == "market" else 1}; }}
confirm() {{ return {1 if fault == "confirmation" else 0}; }}
git() {{
  if [[ "$*" == "rev-parse origin/main" ]]; then echo {"different" if fault == "ref" else "same"};
  else echo same; fi
}}
docker() {{
  printf 'docker:%s\\n' "$*" >&2
  case "$1 $2" in
    "ps -q") printf %s '{"running" if fault == "running" else ""}' ;;
    "compose -f") echo '{"different" if fault == "image" else commission.GATEWAY_IMAGE}' ;;
    "image pull") return {1 if fault == "pull" else 0} ;;
    "image inspect") echo 'sha256:{"0" * 64 if fault == "digest" else commission.GATEWAY_ID}' ;;
    *) exit 94 ;;
  esac
}}
{body.group(0)}
do_azure_commission_cache
"""
    result = subprocess.run(["bash", "-c", script], cwd="/", capture_output=True, text=True,
                            user=1000, group=1000, extra_groups=(), timeout=10)
    assert (result.returncode == 0) is (fault is None), result.stderr
    calls = [line.removeprefix("docker:") for line in result.stderr.splitlines() if line.startswith("docker:")]
    assert not any(word in call.split() for call in calls for word in ("start", "up", "run", "build", "tag", "stop"))
    pulled = any(call.startswith("image pull ") for call in calls)
    assert pulled is (fault in (None, "pull", "digest"))
    if pulled:
        assert "image pull --platform linux/amd64 " + commission.GATEWAY_IMAGE in calls
    for call in calls:
        if call.startswith("compose "):
            assert "-f /synthetic/deploy/docker-compose.azure.yml" in call


@NATIVE
def test_native_commission_phase_projects_preserve_all_four_container_identities(tmp_path):
    standalone = os.environ.get("STRATEGY_LAB_TEST_COMPOSE_BINARY")
    docker = shutil.which("docker")
    if not standalone and docker is None:
        pytest.skip("Actual Compose parser required")
    parser = [standalone] if standalone else [docker, "compose"]
    base = {"services": {"ib-gateway": {"environment": {"TWS_USERID": "synthetic"}},
                         "trading-bot": {"environment": {"BROKER__IB_ACCOUNT_ID": "SYNTHETIC"}}}}
    p = policy(tmp_path)
    identities, networks = {}, set()
    for phase in ("initial", "restored"):
        path = tmp_path / (phase + ".json")
        path.write_text(json.dumps(commission.compose_document(base, p, tmp_path, phase)))
        parsed = json.loads(subprocess.run(
            [*parser, "-f", str(path), "config", "--format", "json", "--no-interpolate"],
            check=True, capture_output=True, text=True, timeout=15,
        ).stdout)
        networks.add(parsed["networks"]["default"]["name"])
        # Compose reconciles existing containers by project/service, not container_name.
        for service, spec in parsed["services"].items():
            identities[(parsed["name"], service)] = spec["container_name"]
    assert set(identities.values()) == {
        f"sl-commission-{p['attempt_id']}-{phase}-{service}"
        for phase in ("initial", "restored") for service in ("gateway", "probe")
    }
    assert len(networks) == 2


@NATIVE
def test_native_cache_action_uses_actual_raw_compose_parser_without_credential_interpolation():
    standalone = os.environ.get("STRATEGY_LAB_TEST_COMPOSE_BINARY")
    docker = shutil.which("docker")
    if not standalone and docker is None:
        pytest.skip("Actual Compose parser required")
    text = (DIRECTORY / "deploy.sh").read_text()
    body = re.search(r"^do_azure_commission_cache\(\) \{\n.*?^\}", text, re.MULTILINE | re.DOTALL)
    with tempfile.TemporaryDirectory(prefix="sl-commission-cache-parser-") as directory:
        root = Path(directory)
        root.chmod(0o755)
        os.chown(root, 1000, 1000)
        secrets = root / "secrets"
        secrets.mkdir()
        literal = '"unfinished$DO_NOT_EXPAND'
        (secrets / "ib-gateway.env").write_text(commission.env_line("TWS_USERID", literal))
        (secrets / "trading-bot.env").write_text(commission.env_line("BROKER__IB_ACCOUNT_ID", literal))
        (secrets / "tws_password").write_text("synthetic")
        for name in ("docker-compose.paper.yml", "docker-compose.azure.yml"):
            shutil.copyfile(DIRECTORY / name, root / name)
        if standalone:
            parser = root / "compose"
            shutil.copyfile(standalone, parser)
            parser.chmod(0o755)
            parser_command = shlex.quote(str(parser))
        else:
            parser_command = shlex.quote(docker) + " compose"
        script = f"""
set -euo pipefail
SCRIPT_DIR={shlex.quote(str(root))}
REPO_DIR=/synthetic
python3() {{ [[ "$*" == "$SCRIPT_DIR/docker_identity.py" ]] || exit 95; }}
COMPOSE=(docker compose -f "$SCRIPT_DIR/docker-compose.paper.yml")
export DO_NOT_EXPAND=synthetic-poison
die() {{ echo "$*" >&2; exit 1; }}
acquire_lock() {{ :; }}
in_market_hours() {{ return 1; }}
confirm() {{ :; }}
git() {{ echo same; }}
preflight() {{ "${{COMPOSE[@]}}" config --format json > "$SCRIPT_DIR/parsed.json"; }}
docker() {{
  case "$1 $2" in
    "compose -f") shift; {parser_command} "$@" ;;
    "ps -q"|"image pull") : ;;
    "image inspect") echo sha256:{commission.GATEWAY_ID} ;;
    *) exit 94 ;;
  esac
}}
{body.group(0)}
do_azure_commission_cache
"""
        result = subprocess.run(["bash", "-c", script], cwd="/", capture_output=True, text=True,
                                user=1000, group=1000, extra_groups=(), timeout=30, env={
                                    "PATH": "/usr/bin:/bin", "HOME": str(root),
                                    "DOCKER_CONFIG": str(root / "docker-config"), "LANG": "C.UTF-8",
                                })
        assert result.returncode == 0, "Actual cache-only Compose parser rejected literal synthetic credentials"
        assert result.stderr == ""
        parsed = json.loads((root / "parsed.json").read_bytes())["services"]
        allowed = {literal, literal.replace("$", "$$")}
        assert parsed["ib-gateway"]["environment"]["TWS_USERID"] in allowed
        assert parsed["trading-bot"]["environment"]["BROKER__IB_ACCOUNT_ID"] in allowed
