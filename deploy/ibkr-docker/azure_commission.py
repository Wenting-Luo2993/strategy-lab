"""Root-supervised, one-use stateless paper Gateway commissioning, not daily admission."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from itertools import chain
from pathlib import Path
from zoneinfo import ZoneInfo

from azure_controller import VM_PATTERN, COMMISSION_SUCCESS_BANNER
from azure_runtime import (
    env_line, fetch_versions, fsync_directory, read_reviewed_manifest,
    validate_manifest, verify_data_mount, verify_deploy_links,
)
from azure_stop import DockerHost
from docker_identity import GATEWAY_IMAGE, GATEWAY_CONFIG, GATEWAY_INDEX, verify_gateway_image
from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity, read_json_url
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, aware, digest
from vibe.trading_bot.core.durable_files import atomic_write_durable
from vibe.trading_bot.core.first_install import create_once
from vibe.trading_bot.core.recovery_sets import file_digest
from vibe.trading_bot.core.shutdown_snapshot import tree_files

POLICY = Path("/etc/strategy-lab/azure-commission.json")
CONTROL = Path("/var/lib/strategy-lab-commission")
DEPLOY = Path("/opt/strategy-lab/deploy/ibkr-docker")
DAILY_POLICY = Path("/etc/strategy-lab/azure-daily.json")
BOOTSTRAP = Path("/run/strategy-lab/bootstrap.json")
ABORT_CONTROL = Path("/usr/local/sbin/strategy-lab-azure-commission-abort")
MODE = "stateless-cold-login-v1"
# Config digest of the linux/amd64 member of the pinned OCI index.
GATEWAY_ID = GATEWAY_CONFIG
PINNED_CONTROLS = {
    "/home/ibgateway/scripts/run.sh": "94cd5ef36d278ee2b0c0a684654a34c16c590f544b414f76b532250cf827047a",
    "/home/ibgateway/scripts/common.sh": "a6e7acf3ca29b30129d64c2825d1f128e069e0c6e8530f5bccd9e3e5c8a281ca",
    "/home/ibgateway/ibc/config.ini.tmpl": "a45969ef75ba1fb9a1efe74cdbeabef184e80c09ef976e7899ac1ca2966a83c9",
}
CONTROLLED_STOP_PROFILE = "pinned-readonly-stateless-sigterm-v1"
CONTROLLED_STOP_CONTROLS = dict(PINNED_CONTROLS)
SHUTDOWN_LINES = (
    ".> \U0001f618 Received SIGINT or SIGTERM. Shutting down IB Gateway.",
    ".> Stopping IBC.",
    "IBC returned exit status 1",
)


def outside_market(now):
    local = aware(now).astimezone(ZoneInfo("America/New_York"))
    if local.weekday() < 5 and (9, 25) <= (local.hour, local.minute) <= (16, 5):
        raise LifecycleBlocked("Commissioning refuses market hours; no override supported")


def validate_policy(policy, now):
    fields = {
        "schema", "attempt_id", "data_root", "data_uuid", "release_sha", "bot_image_sha",
        "credentials_manifest", "storage", "vm_id", "calendar_first", "calendar_last",
        "expires_at", "exclusive_paper_login_reviewed",
    }
    if (
        set(policy) != fields or type(policy["schema"]) is not int or policy["schema"] != 1
        or policy["exclusive_paper_login_reviewed"] is not True
        or re.fullmatch("[0-9a-f]{32}", policy["attempt_id"]) is None
        or re.fullmatch("[0-9a-f]{40}", policy["release_sha"]) is None
        or re.fullmatch("[0-9a-f]{64}", policy["bot_image_sha"]) is None
        or re.fullmatch("[a-z0-9]{3,24}", policy["storage"]) is None
        or VM_PATTERN.fullmatch(policy["vm_id"]) is None
        or not now < aware(datetime.fromisoformat(policy["expires_at"])) <= now + timedelta(minutes=15)
    ):
        raise LifecycleBlocked("One-use reviewed bounded commissioning policy required")
    for field in ("data_root", "credentials_manifest"):
        path = Path(policy[field])
        if not path.is_absolute() or path.resolve() != path or ".." in path.parts:
            raise LifecycleBlocked("Original absolute commissioning paths required")
    outside_market(now)


def root_directory(path):
    row = path.lstat()
    if (
        path.resolve() != path or not stat.S_ISDIR(row.st_mode) or row.st_uid != 0
        or stat.S_IMODE(row.st_mode) & 0o077
    ):
        raise LifecycleBlocked("Private root-owned commissioning control directory required")


def require_no_owner(storage):
    from azure.core.exceptions import ResourceNotFoundError
    from azure.storage.blob import BlobClient

    with BlobClient(
        f"https://{storage}.blob.core.windows.net", "control", "owner.json",
        credential=StorageManagedIdentity(), retry_total=0,
        connection_timeout=5, read_timeout=5,
    ) as blob:
        try:
            blob.get_blob_properties(timeout=5)
        except ResourceNotFoundError as error:
            if error.error_code == "BlobNotFound":
                return
            raise
    raise LifecycleBlocked("Existing daily ownership excludes first-run commissioning")


def virgin(root):
    from azure_resume import roots

    selected = roots(root)
    for path in selected.values():
        if path.exists() and (path.is_symlink() or not path.is_dir() or any(path.iterdir())):
            raise LifecycleBlocked("Actual trading roots must remain virgin")
    if any((root / name).exists() for name in ("history", "runtime/recovery", "runtime/resume-failed.json")):
        raise LifecycleBlocked("Existing trading attempt excludes commissioning")
    if any((root / "runtime").glob("start-*.json")):
        raise LifecycleBlocked("Existing daily startup excludes commissioning")


def checked_run(arguments, *, timeout=60):
    result = subprocess.run(arguments, capture_output=True, timeout=timeout, env={
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8",
        "GIT_OPTIONAL_LOCKS": "0",
    })
    if result.returncode:
        raise LifecycleBlocked("Commissioning host operation failed; private host diagnostics require review")
    return result.stdout


@contextmanager
def lifecycle_lock():
    import fcntl

    root_directory(CONTROL)
    path = CONTROL / "lifecycle.lock"
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        row = os.fstat(descriptor)
        if not stat.S_ISREG(row.st_mode) or row.st_uid != 0 or row.st_nlink != 1 or row.st_mode & 0o077:
            raise LifecycleBlocked("Original private root commissioning lock required")
        deadline = time.monotonic() + 90
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LifecycleBlocked("Commissioning lock timed out; leave allocated and alert") from None
                time.sleep(.1)
        yield
    finally:
        os.close(descriptor)


def abort(*, mark=True):
    """Independent root watchdog/operator path; no market, daily owner or credential prerequisite."""
    with lifecycle_lock():
        _abort(mark=mark)


def _abort(*, mark):
    root_directory(CONTROL)
    state = read_reviewed_manifest(CONTROL / "active.json")
    verify_data_mount(Path(state["data_root"]), state["data_uuid"])
    if mark and not (CONTROL / "aborted.json").exists():
        create_once(CONTROL / "aborted.json", b'{"schema":1,"automatic_resume":false}')
    host = DockerHost(DEPLOY, time.monotonic() + 180)
    existing = set(host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines())
    # Each phase's probe must stop before its Gateway.
    for entry in reversed(state["containers"]):
        if entry["name"] not in existing:
            continue
        actual = json.loads(host.run(["inspect", "--format",
            '{"id":{{json .Id}},"image":{{json .Image}},"labels":{{json .Config.Labels}},'
            '"mounts":{{json .Mounts}},"state":{{json .State}}}', entry["name"]]))
        if (
            actual["image"] != entry["image"]
            or (entry.get("id") is not None and actual["id"] != entry["id"])
            or actual["labels"].get("strategy-lab.commission") != state["attempt_id"]
            or any(item["Source"].startswith(state["data_root"] + "/data/") for item in actual["mounts"])
        ):
            raise LifecycleBlocked("Abort refuses an unrecognized container; operator intervention required")
        if actual["state"]["Running"]:
            host.run(["stop", "--timeout", "60", actual["id"]])
        if host.inspect(actual["id"])["state"]["Running"]:
            raise LifecycleBlocked("Commissioning writer did not stop; leave allocated and alert")

def reconcile_previous(policy, now):
    """A new reviewed intent may archive only an expired, dead supervisor's stopped attempt."""
    if not (CONTROL / "active.json").exists():
        return
    with lifecycle_lock():
        old = read_reviewed_manifest(CONTROL / "active.json")
        previous = old["attempt_id"]
        if (
            re.fullmatch("[0-9a-f]{32}", previous) is None or previous == policy["attempt_id"]
            or old["data_root"] != policy["data_root"] or old["data_uuid"] != policy["data_uuid"]
            or now < aware(datetime.fromisoformat(old["expires_at"]))
            or type(old["supervisor_pid"]) is not int or old["supervisor_pid"] <= 1
        ):
            raise LifecycleBlocked("Previous intent cannot be reused or reconciled before its deadline")
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        if old["supervisor_boot_id"] == boot and Path(f'/proc/{old["supervisor_pid"]}').exists():
            raise LifecycleBlocked("Previous supervisor still exists; do not reconcile a live attempt")
        _abort(mark=True)
        timer = "strategy-lab-commission-" + previous
        for suffix in (".timer", ".service"):
            unit = timer + suffix
            result = subprocess.run(
                ["systemctl", "show", unit, "--property=LoadState,ActiveState"],
                capture_output=True, timeout=10,
            )
            properties = dict(line.split("=", 1) for line in result.stdout.decode().splitlines() if "=" in line)
            if properties.get("LoadState") == "not-found" and properties.get("ActiveState") == "inactive":
                continue
            if result.returncode or properties.get("LoadState") != "loaded":
                raise LifecycleBlocked("Original watchdog state is unknown; preserve the attempt")
            checked_run(["systemctl", "stop", unit])
            if checked_run(["systemctl", "show", unit, "--property=ActiveState", "--value"]).strip() != b"inactive":
                raise LifecycleBlocked("Original watchdog did not settle; preserve the attempt")
        archive = CONTROL.with_name(CONTROL.name + "-" + previous)
        if os.path.lexists(archive):
            raise LifecycleBlocked("Prior commissioning archive already exists; preserve both records")
        os.rename(CONTROL, archive)
        fsync_directory(archive.parent)
        CONTROL.mkdir(mode=0o700)
        fsync_directory(CONTROL.parent)


def verify_gateway_stop(state):
    if (
        any(state.get(key) is not False for key in ("Running", "OOMKilled", "Dead", "Restarting"))
        or type(state.get("ExitCode")) is not int or state["ExitCode"] not in (0, 143)
    ):
        raise LifecycleBlocked("Gateway did not complete a normal stopped non-OOM shutdown")


def docker_time_ns(value):
    if not isinstance(value, str):
        raise LifecycleBlocked("Original nanosecond Docker process timestamp required")
    match = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z", value, flags=re.ASCII)
    if match is None:
        raise LifecycleBlocked("Original UTC Docker process timestamp required")
    try:
        elapsed = datetime.fromisoformat(match[1] + "+00:00") - datetime(1970, 1, 1, tzinfo=timezone.utc)
    except ValueError as exc:
        raise LifecycleBlocked("Valid Docker process calendar timestamp required") from exc
    return (elapsed.days * 86400 + elapsed.seconds) * 10**9 + int((match[2] or "").ljust(9, "0"))


def shutdown_log_markers(raw, since, until):
    if len(raw) > 1024 * 1024 or any(value in raw for value in (b"Exception", b"OutOfMemoryError", b"SIGKILL")):
        raise LifecycleBlocked("Controlled shutdown logs are incomplete or contain crash evidence")
    selected = []
    for line in raw.decode("utf-8").splitlines():
        if line in ("STDOUT", "STDERR", ""):
            continue
        stamp, separator, body = line.partition(" ")
        when = docker_time_ns(stamp)
        if not separator or not since <= when <= until:
            raise LifecycleBlocked("Controlled shutdown log timestamp is outside our observation")
        if "IBC returned exit status" in body and body != SHUTDOWN_LINES[2]:
            raise LifecycleBlocked("Ambiguous IBC shutdown status")
        if body in SHUTDOWN_LINES:
            selected.append({"time_ns": when, "line": body})
    selected.sort(key=lambda item: item["time_ns"])
    if [item["line"] for item in selected] != list(SHUTDOWN_LINES):
        raise LifecycleBlocked("Exact ordered pinned shutdown log lines required")
    return selected


def validate_controlled_gateway_stop(witness, row, attempt, phase):
    required = {
        "schema", "profile", "container_id", "container_name", "image_ref", "image_id", "controls_sha256",
        "proof_sha256", "pre_state", "post_started_at", "finished_at", "proof_completed_ns", "requested_ns",
        "returned_ns", "observed_until_ns", "observed_ns", "elapsed_ns", "command", "command_succeeded",
        "events", "logs_sha256", "log_markers", "probe_finished_at",
    }
    if not isinstance(witness, dict) or set(witness) != required:
        raise LifecycleBlocked("Complete pinned controlled-stop witness required")
    state, before = row["gateway_state"], witness["pre_state"]
    times = ("proof_completed_ns", "requested_ns", "returned_ns", "observed_until_ns", "observed_ns", "elapsed_ns")
    if (
        type(witness["schema"]) is not int or witness["schema"] != 1
        or witness["profile"] != CONTROLLED_STOP_PROFILE or witness["image_ref"] != GATEWAY_IMAGE
        or witness["image_id"] not in ("sha256:" + GATEWAY_CONFIG, "sha256:" + GATEWAY_INDEX)
        or witness["controls_sha256"] != CONTROLLED_STOP_CONTROLS
        or witness["container_id"] != row["container_id"]
        or witness["container_name"] != f"sl-commission-{attempt}-{phase}-gateway"
        or witness["proof_sha256"] != digest(row["proof"])
        or witness["command"] != ["stop", "--timeout", "60", row["container_id"]]
        or witness["command_succeeded"] is not True
        or not isinstance(before, dict) or set(before) != {"Running", "OOMKilled", "Dead", "Restarting", "StartedAt"}
        or before["Running"] is not True or any(before[key] is not False for key in ("OOMKilled", "Dead", "Restarting"))
        or set(state) != {"Running", "OOMKilled", "Dead", "Restarting", "ExitCode"}
        or any(state[key] is not False for key in ("Running", "OOMKilled", "Dead", "Restarting"))
        or type(state["ExitCode"]) is not int or state["ExitCode"] != 1
        or any(type(witness[key]) is not int or witness[key] < 0 for key in times)
        or witness["post_started_at"] != before["StartedAt"]
        or not isinstance(witness["logs_sha256"], str)
        or re.fullmatch("[0-9a-f]{64}", witness["logs_sha256"]) is None
    ):
        raise LifecycleBlocked("Controlled stop differs from the original broker-proved pinned process")
    proof, request, returned, until, observed = (witness[key] for key in times[:5])
    if not (
        proof == docker_time_ns(witness["probe_finished_at"])
        and docker_time_ns(before["StartedAt"]) < proof <= request <= docker_time_ns(witness["finished_at"])
        <= returned <= until <= observed
        and request - proof <= 5 * 10**9 and observed - request <= 90 * 10**9
        and abs(observed - request - witness["elapsed_ns"]) <= 10**9
    ):
        raise LifecycleBlocked("Fresh proof and bounded original stop/event observation required")
    events = witness["events"]
    if not isinstance(events, list) or len(events) != 3:
        raise LifecycleBlocked("Exactly one original SIGTERM, stop and die event required")
    for event in events:
        if not isinstance(event, dict):
            raise LifecycleBlocked("Original daemon event record required")
        extra = {"signal"} if event.get("action") == "kill" else {"exit_code"} if event.get("action") == "die" else set()
        if (
            set(event) != {"action", "time_ns", "container_id", "image", "name"} | extra
            or event["action"] not in ("kill", "stop", "die")
            or event["container_id"] != row["container_id"] or event["image"] != GATEWAY_IMAGE
            or event["name"] != witness["container_name"] or type(event["time_ns"]) is not int
            or not request <= event["time_ns"] <= until
        ):
            raise LifecycleBlocked("Original daemon event identity/window differs")
    actions = {event["action"]: event for event in events}
    if (
        set(actions) != {"kill", "stop", "die"} or actions["kill"].get("signal") != "15"
        or actions["die"].get("exit_code") != "1"
        or actions["kill"]["time_ns"] >= min(actions["stop"]["time_ns"], actions["die"]["time_ns"])
        or actions["die"]["time_ns"] < docker_time_ns(witness["finished_at"])
    ):
        raise LifecycleBlocked("Commanded SIGTERM must precede original stop/die1 without restart or SIGKILL")
    markers = witness["log_markers"]
    if (
        not isinstance(markers, list) or len(markers) != 3
        or any(not isinstance(item, dict) or set(item) != {"time_ns", "line"} or type(item["time_ns"]) is not int
               or not request <= item["time_ns"] <= until for item in markers)
        or [item["line"] for item in markers] != list(SHUTDOWN_LINES)
        or [item["time_ns"] for item in markers] != sorted(item["time_ns"] for item in markers)
    ):
        raise LifecycleBlocked("Exact anchored controlled-shutdown log markers required")
    broker = row["proof"]["broker"]
    if (
        set(row["proof"]) != {"schema", "runtime_policy", "broker"} or type(row["proof"]["schema"]) is not int
        or row["proof"]["schema"] != 1 or not isinstance(row["proof"]["runtime_policy"], dict)
        or set(broker) != {"account_sha", "single_paper_account", "flat", "working_orders", "server_version"}
        or broker.get("single_paper_account") is not True or broker.get("flat") is not True
        or type(broker.get("working_orders")) is not int or broker["working_orders"] != 0
        or type(broker.get("server_version")) is not int or broker["server_version"] <= 0
        or re.fullmatch("[0-9a-f]{64}", broker.get("account_sha", "")) is None
    ):
        raise LifecycleBlocked("Just-completed successful read-only account proof required")


def stop_commission_gateway(host, entry, proof, controls, policy, phase, work, *, probe_finished_at):
    """Keep normal stops unchanged; exit1 needs an independently corroborated finite witness."""
    completed = docker_time_ns(probe_finished_at)
    before = host.inspect(entry["id"])
    pre_state = {key: before["state"].get(key) for key in ("Running", "OOMKilled", "Dead", "Restarting", "StartedAt")}
    if (
        before["id"] != entry["id"] or before["image"] != entry["image"] or pre_state["Running"] is not True
        or any(pre_state[key] is not False for key in ("OOMKilled", "Dead", "Restarting"))
    ):
        raise LifecycleBlocked("Original read-only Gateway changed before stop")
    mono = time.monotonic_ns()
    requested = time.time_ns()
    command = ["stop", "--timeout", "60", entry["id"]]
    host.run(command)
    returned = time.time_ns()
    stopped = host.inspect(entry["id"])
    if stopped["id"] != entry["id"] or stopped["image"] != entry["image"]:
        raise LifecycleBlocked("Original Gateway identity changed during stop")
    if stopped["state"].get("ExitCode") != 1:
        verify_gateway_stop(stopped["state"])
        return stopped, None
    until = time.time_ns() + 2 * 10**9
    since_text = f"{requested // 10**9}.{requested % 10**9:09d}"
    until_text = f"{until // 10**9}.{until % 10**9:09d}"
    raw_events = host.run([
        "events", "--since", since_text, "--until", until_text,
        "--filter", "container=" + entry["id"], "--format", "{{json .}}",
    ])
    if len(raw_events) > 65536:
        raise LifecycleBlocked("Original shutdown event inventory exceeds its bound")
    events = []
    for line in raw_events.splitlines():
        raw = json.loads(line)
        actor = raw["Actor"]
        if raw.get("Type") != "container" or actor["ID"] != entry["id"]:
            raise LifecycleBlocked("Shutdown event belongs to another original process")
        attributes = actor["Attributes"]
        event = {"action": raw["Action"], "time_ns": raw["timeNano"], "container_id": actor["ID"],
                 "image": attributes["image"], "name": attributes["name"]}
        if raw["Action"] == "kill":
            event["signal"] = attributes.get("signal")
        elif raw["Action"] == "die":
            event["exit_code"] = attributes.get("exitCode")
        events.append(event)
    logs = subprocess.run(
        ["docker", "logs", "--timestamps", "--since", since_text, "--until", until_text, entry["id"]],
        capture_output=True, timeout=10,
    )
    if logs.returncode:
        raise LifecycleBlocked("Original controlled-stop logs unavailable")
    raw_logs = b"STDOUT\n" + logs.stdout + b"\nSTDERR\n" + logs.stderr
    markers = shutdown_log_markers(raw_logs, requested, until)
    witness = {
        "schema": 1, "profile": CONTROLLED_STOP_PROFILE, "container_id": entry["id"],
        "container_name": entry["name"], "image_ref": GATEWAY_IMAGE, "image_id": entry["image"],
        "controls_sha256": controls, "proof_sha256": digest(proof), "pre_state": pre_state,
        "post_started_at": stopped["state"].get("StartedAt"), "finished_at": stopped["state"].get("FinishedAt"),
        "proof_completed_ns": completed, "probe_finished_at": probe_finished_at,
        "requested_ns": requested, "returned_ns": returned,
        "observed_until_ns": until, "observed_ns": time.time_ns(), "elapsed_ns": time.monotonic_ns() - mono,
        "command": command, "command_succeeded": True, "events": events,
        "logs_sha256": hashlib.sha256(raw_logs).hexdigest(), "log_markers": markers,
    }
    row = {"container_id": entry["id"], "proof": proof, "gateway_state": {
        key: stopped["state"][key] for key in ("Running", "OOMKilled", "Dead", "Restarting", "ExitCode")
    }}
    validate_controlled_gateway_stop(witness, row, policy["attempt_id"], phase)
    expected = {"release_sha": policy["release_sha"], "image_sha": policy["bot_image_sha"],
                "storage": policy["storage"], "vm_id": policy["vm_id"], "data_uuid": policy["data_uuid"]}
    if any(proof["runtime_policy"].get(key) != value for key, value in expected.items()):
        raise LifecycleBlocked("Original broker proof runtime differs from the root source policy")
    create_once(work / phase / "gateway-shutdown.log", raw_logs)
    create_once(work / phase / "gateway-shutdown-events.jsonl", raw_events.encode())
    return stopped, witness


def commissioning_history_digest(root, *, attempt=False):
    """Private retained bytes and ownership; never return filenames or financial contents."""
    if attempt:
        root_directory(root.parent)
        row = root.lstat()
        if (re.fullmatch("[0-9a-f]{32}", root.name) is None or root.resolve() != root
                or not stat.S_ISDIR(row.st_mode) or row.st_uid != 0
                or stat.S_IMODE(row.st_mode) != 0o755):
            raise LifecycleBlocked("Exact native commissioning attempt directory required")
    else:
        root_directory(root)
    entries, total = {}, 0
    deadline = time.monotonic() + 60
    device = root.stat().st_dev

    def check():
        if time.monotonic() >= deadline:
            raise LifecycleBlocked("Retained commissioning history verification timed out")

    for path in chain((root,), root.rglob("*")):
        row = path.lstat()
        if (
            time.monotonic() >= deadline or len(entries) >= 10000
            or path.resolve() != path or row.st_dev != device or row.st_uid not in (0, 1000)
            or not (stat.S_ISDIR(row.st_mode) or stat.S_ISREG(row.st_mode))
            or (stat.S_ISREG(row.st_mode) and row.st_nlink != 1)
        ):
            raise LifecycleBlocked("Original bounded retained commissioning history required")
        name = path.relative_to(root).as_posix()
        body_sha = None
        if stat.S_ISREG(row.st_mode):
            total += row.st_size
            if total > 512 * 1024 * 1024:
                raise LifecycleBlocked("Retained commissioning history exceeds its review bound")
            body_sha = file_digest(path, check)[1]
            after = path.lstat()
            if (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
                row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns,
            ):
                raise LifecycleBlocked("Retained commissioning file changed during verification")
        entries[name] = [row.st_uid, row.st_gid, stat.S_IMODE(row.st_mode),
                         stat.S_ISDIR(row.st_mode), body_sha]
    return digest(entries)


def verify_aborted_helper_migration(review_path):
    """Read-only e874 quiescence, never successful commissioning or resumption authority."""
    _verify_aborted_helper_migration(review_path, "e874babc225f1252897dee7aa8afb488dec4aead")


def verify_aborted_readiness_migration(review_path):
    """Finite a931 no-cache migration; retain both failed attempts without qualifying them."""
    policy, active, host = _verify_aborted_helper_migration(
        review_path, "a9317843b9873012df47d185e8a88490e1d12aa5", never_restarted=True,
    )
    review = read_reviewed_manifest(Path(review_path))
    archive_id = review["archived_attempt_id"]
    if not isinstance(archive_id, str) or re.fullmatch("[0-9a-f]{32}", archive_id) is None:
        raise LifecycleBlocked("Exact original archived attempt identity required")
    archive = CONTROL.with_name(CONTROL.name + "-" + archive_id)
    root_directory(archive)
    if {path.name for path in archive.iterdir()} != {"lifecycle.lock", "active.json", "aborted.json"}:
        raise LifecycleBlocked("Exact original archived controls required")
    lock = archive / "lifecycle.lock"
    if lock.is_symlink() or lock.stat().st_uid != 0 or stat.S_IMODE(lock.stat().st_mode) != 0o600 or lock.read_bytes():
        raise LifecycleBlocked("Original empty archived lifecycle lock required")
    archived = read_reviewed_manifest(archive / "active.json")
    if (
        hashlib.sha256((archive / "active.json").read_bytes()).hexdigest() != review["archived_active_sha256"]
        or hashlib.sha256((archive / "aborted.json").read_bytes()).hexdigest() != review["archived_aborted_sha256"]
        or read_reviewed_manifest(archive / "aborted.json") != {"schema": 1, "automatic_resume": False}
        or set(archived) != set(active) or archived["schema"] != 1
        or archived["attempt_id"] != archive_id or archive_id == policy["attempt_id"]
        or any(archived[key] != policy[key] for key in ("data_root", "data_uuid"))
        or aware(datetime.fromisoformat(archived["expires_at"])) > datetime.now(timezone.utc)
        or type(archived["supervisor_pid"]) is not int or archived["supervisor_pid"] <= 1
        or not isinstance(archived["supervisor_boot_id"], str)
        or re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", archived["supervisor_boot_id"]) is None
        or (archived["supervisor_boot_id"] == Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            and Path(f'/proc/{archived["supervisor_pid"]}').exists())
    ):
        raise LifecycleBlocked("Exact expired aborted archived attempt and dead supervisor required")
    root = Path(policy["data_root"]) / "commissioning"
    if {path.name for path in root.iterdir()} != {archive_id, policy["attempt_id"]}:
        raise LifecycleBlocked("Only the two original retained commissioning histories are supported")
    for attempt in (archive_id, policy["attempt_id"]):
        if (root / attempt / "gateway-restore-evidence.json").exists():
            raise LifecycleBlocked("Aborted migration cannot adopt a commissioning candidate")
    request = read_reviewed_manifest(root / archive_id / "request.json")
    if request != {
        **{key: policy[key] for key in ("storage", "vm_id", "data_uuid", "calendar_first", "calendar_last")},
        "release_sha": "e874babc225f1252897dee7aa8afb488dec4aead",
        "bot_image_sha": request.get("bot_image_sha"),
    } or not isinstance(request["bot_image_sha"], str) or re.fullmatch("[0-9a-f]{64}", request["bot_image_sha"]) is None:
        raise LifecycleBlocked("Original e874 archived request identity required")
    _verify_stopped_commission_containers(host, {**request, "attempt_id": archive_id}, archived,
                                         never_restarted=True)
    for suffix in (".timer", ".service"):
        result = subprocess.run(
            ["systemctl", "show", "strategy-lab-commission-" + archive_id + suffix,
             "--property=LoadState,ActiveState,UnitFileState"], capture_output=True, timeout=10,
        )
        values = dict(line.split("=", 1) for line in result.stdout.decode().splitlines() if "=" in line)
        if values.get("LoadState") == "not-found" and values.get("ActiveState") == "inactive":
            continue
        if result.returncode or values.get("LoadState") != "loaded" or values.get("ActiveState") != "inactive":
            raise LifecycleBlocked("Archived commissioning watchdog is active or unknown")
    expected_names = {entry["name"] for attempt in (active, archived) for entry in attempt["containers"] if "id" in entry}
    if set(host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines()) != expected_names:
        raise LifecycleBlocked("Only the exact created containers from both reviewed attempts may exist")
    if host.run(["ps", "-q"]).strip() or commissioning_history_digest(root) != review["history_sha256"]:
        raise LifecycleBlocked("Retained stopped writers or both histories changed during a931 review")
    require_no_owner(policy["storage"])


def verify_aborted_config_migration(review_path):
    """Finite main27 migration: preserve all three failures and exact stopped daemon state."""
    policy, active, host = _verify_aborted_helper_migration(
        review_path, "27f629c6fb1fc7efbd84e7ad97ba1952ce6f37bf", never_restarted=True,
    )
    review = read_reviewed_manifest(Path(review_path))
    archives = review["archived_attempts"]
    if (
        type(active["schema"]) is not int
        or not isinstance(archives, list) or len(archives) != 2
        or any(not isinstance(row, dict)
               or set(row) != {"attempt_id", "release_sha", "active_sha256", "aborted_sha256"} for row in archives)
        or [row["release_sha"] for row in archives] != [
            "e874babc225f1252897dee7aa8afb488dec4aead",
            "a9317843b9873012df47d185e8a88490e1d12aa5",
        ]
        or any(set(row) != {"attempt_id", "release_sha", "active_sha256", "aborted_sha256"}
               or not isinstance(row["attempt_id"], str)
               or re.fullmatch("[0-9a-f]{32}", row["attempt_id"]) is None for row in archives)
        or len({policy["attempt_id"], *(row["attempt_id"] for row in archives)}) != 3
    ):
        raise LifecycleBlocked("Exactly the original e874/a931 archived attempts required")
    directories = {CONTROL.with_name(CONTROL.name + "-" + row["attempt_id"]) for row in archives}
    if set(CONTROL.parent.glob(CONTROL.name + "-*")) != directories:
        raise LifecycleBlocked("Only the two original archived control directories may exist")
    if {path.name for path in CONTROL.iterdir()} != {"lifecycle.lock", "active.json", "aborted.json"}:
        raise LifecycleBlocked("Exact original current controls required")
    metadata = (CONTROL / "lifecycle.lock").lstat()
    if (
        not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0 or metadata.st_nlink != 1
        or stat.S_IMODE(metadata.st_mode) != 0o600 or (CONTROL / "lifecycle.lock").read_bytes()
    ):
        raise LifecycleBlocked("Original empty current lifecycle lock required")
    root = Path(policy["data_root"]) / "commissioning"
    if {path.name for path in root.iterdir()} != {policy["attempt_id"], *(row["attempt_id"] for row in archives)}:
        raise LifecycleBlocked("Only the three original retained commissioning histories are supported")
    attempts, observed = [], []
    for row in archives:
        directory = CONTROL.with_name(CONTROL.name + "-" + row["attempt_id"])
        root_directory(directory)
        if {path.name for path in directory.iterdir()} != {"lifecycle.lock", "active.json", "aborted.json"}:
            raise LifecycleBlocked("Exact original archived controls required")
        lock = directory / "lifecycle.lock"
        metadata = lock.lstat()
        if (
            not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0 or metadata.st_nlink != 1
            or stat.S_IMODE(metadata.st_mode) != 0o600 or lock.read_bytes()
        ):
            raise LifecycleBlocked("Original empty archived lifecycle lock required")
        archived = read_reviewed_manifest(directory / "active.json")
        if (
            hashlib.sha256((directory / "active.json").read_bytes()).hexdigest() != row["active_sha256"]
            or hashlib.sha256((directory / "aborted.json").read_bytes()).hexdigest() != row["aborted_sha256"]
            or read_reviewed_manifest(directory / "aborted.json") != {"schema": 1, "automatic_resume": False}
            or set(archived) != set(active) or type(archived["schema"]) is not int or archived["schema"] != 1
            or archived["attempt_id"] != row["attempt_id"]
            or any(archived[key] != policy[key] for key in ("data_root", "data_uuid"))
            or aware(datetime.fromisoformat(archived["expires_at"])) > datetime.now(timezone.utc)
            or type(archived["supervisor_pid"]) is not int or archived["supervisor_pid"] <= 1
            or not isinstance(archived["supervisor_boot_id"], str)
            or re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", archived["supervisor_boot_id"]) is None
            or (archived["supervisor_boot_id"] == Path("/proc/sys/kernel/random/boot_id").read_text().strip()
                and Path(f'/proc/{archived["supervisor_pid"]}').exists())
        ):
            raise LifecycleBlocked("Exact expired aborted archives and dead supervisors required")
        request = read_reviewed_manifest(root / row["attempt_id"] / "request.json")
        if request != {
            **{key: policy[key] for key in ("storage", "vm_id", "data_uuid", "calendar_first", "calendar_last")},
            "release_sha": row["release_sha"], "bot_image_sha": request.get("bot_image_sha"),
        } or not isinstance(request["bot_image_sha"], str) or re.fullmatch("[0-9a-f]{64}", request["bot_image_sha"]) is None:
            raise LifecycleBlocked("Original archived request source identity required")
        attempts.append((archived, {**request, "attempt_id": row["attempt_id"]}))
        for suffix in (".timer", ".service"):
            result = subprocess.run(
                ["systemctl", "show", "strategy-lab-commission-" + row["attempt_id"] + suffix,
                 "--property=LoadState,ActiveState,UnitFileState"], capture_output=True, timeout=10,
            )
            values = dict(line.split("=", 1) for line in result.stdout.decode().splitlines() if "=" in line)
            if values.get("LoadState") == "not-found" and values.get("ActiveState") == "inactive":
                continue
            if result.returncode or values.get("LoadState") != "loaded" or values.get("ActiveState") != "inactive":
                raise LifecycleBlocked("Archived commissioning watchdog is active or unknown")
    attempts.append((active, policy))
    for attempt, request in attempts:
        if (
            [("id" in entry) for entry in attempt["containers"]] != [True, True, False, False]
            or os.path.lexists(root / attempt["attempt_id"] / "gateway-restore-evidence.json")
        ):
            raise LifecycleBlocked("Exactly two created containers per aborted attempt and no candidate required")
        rows = _verify_stopped_commission_containers(host, request, attempt, never_restarted=True)
        if rows[0]["image"] not in ("sha256:" + GATEWAY_CONFIG, "sha256:" + GATEWAY_INDEX):
            raise LifecycleBlocked("Original pinned Gateway image required")
        observed.extend(rows)
    if (
        digest(observed) != review["containers_sha256"]
        or set(host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines())
           != {row["name"].removeprefix("/") for row in observed}
        or host.run(["ps", "-q"]).strip()
        or commissioning_history_digest(root) != review["history_sha256"]
    ):
        raise LifecycleBlocked("All six original stopped containers and complete three-attempt history must remain exact")
    virgin(Path(policy["data_root"]))
    if os.path.lexists(DAILY_POLICY) or os.path.lexists(BOOTSTRAP):
        raise LifecycleBlocked("Migration cannot acquire daily or bootstrap authority")
    require_no_owner(policy["storage"])


def _verify_aborted_helper_migration(review_path, previous_release, *, never_restarted=False):
    review = read_reviewed_manifest(Path(review_path))
    policy = read_reviewed_manifest(POLICY)
    active = read_reviewed_manifest(CONTROL / "active.json")
    aborted = read_reviewed_manifest(CONTROL / "aborted.json")
    for path, key in (
        (POLICY, "commission_policy_sha256"),
        (CONTROL / "active.json", "commission_active_sha256"),
        (CONTROL / "aborted.json", "commission_aborted_sha256"),
    ):
        if hashlib.sha256(path.read_bytes()).hexdigest() != review[key]:
            raise LifecycleBlocked("Root-reviewed original commissioning identity changed")
    expiry = aware(datetime.fromisoformat(policy["expires_at"]))
    validate_policy(policy, expiry - timedelta(minutes=15))
    if (
        policy["release_sha"] != previous_release
        or review["previous_release"] != policy["release_sha"]
        or aborted != {"schema": 1, "automatic_resume": False}
        or set(active) != {"schema", "attempt_id", "data_root", "data_uuid", "containers",
                           "expires_at", "supervisor_pid", "supervisor_boot_id"}
        or active["schema"] != 1 or expiry > datetime.now(timezone.utc)
        or any(active[key] != policy[key] for key in ("attempt_id", "data_root", "data_uuid", "expires_at"))
        or type(active["supervisor_pid"]) is not int or active["supervisor_pid"] <= 1
        or re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", active["supervisor_boot_id"]) is None
        or (active["supervisor_boot_id"] == Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            and Path(f'/proc/{active["supervisor_pid"]}').exists())
        or os.path.lexists(DAILY_POLICY) or os.path.lexists(BOOTSTRAP)
    ):
        raise LifecycleBlocked("Expired aborted original attempt without daily authority required")
    root = Path(policy["data_root"])
    verify_data_mount(root, policy["data_uuid"])
    verify_deploy_links(DEPLOY, root)
    virgin(root)
    request = read_reviewed_manifest(root / "commissioning" / policy["attempt_id"] / "request.json")
    if request != {key: policy[key] for key in (
        "release_sha", "bot_image_sha", "storage", "vm_id", "data_uuid", "calendar_first", "calendar_last",
    )}:
        raise LifecycleBlocked("Original retained request differs from the original root policy")
    if commissioning_history_digest(root / "commissioning") != review["history_sha256"]:
        raise LifecycleBlocked("Original retained commissioning history changed")
    units = ["strategy-lab-commission-" + policy["attempt_id"] + suffix for suffix in (".timer", ".service")]
    units += ["trading-bot-phase2", "ibc-gateway", "x11vnc-ibkr", "xvfb-ibkr", "trading-bot-phase2-start.timer"]
    for unit in units:
        result = subprocess.run(
            ["systemctl", "show", unit, "--property=LoadState,ActiveState,UnitFileState"],
            capture_output=True, timeout=10,
        )
        values = dict(line.split("=", 1) for line in result.stdout.decode().splitlines() if "=" in line)
        if values.get("LoadState") == "not-found" and values.get("ActiveState") == "inactive":
            continue
        if (
            result.returncode or values.get("LoadState") != "loaded" or values.get("ActiveState") != "inactive"
            or (unit == "trading-bot-phase2-start.timer" and values.get("UnitFileState") != "disabled")
        ):
            raise LifecycleBlocked("Original watchdog or competing host writer is active or unknown")
    compute = read_json_url(
        "http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01", {"Metadata": "true"},
    )
    if compute.get("resourceId") != policy["vm_id"]:
        raise LifecycleBlocked("Original Azure VM identity changed")
    require_no_owner(policy["storage"])
    host = DockerHost(DEPLOY, time.monotonic() + 60)
    if host.run(["ps", "-q"]).strip():
        raise LifecycleBlocked("All original and foreign containers must remain stopped")
    _verify_stopped_commission_containers(host, policy, active, never_restarted=never_restarted)
    for phase in ("initial", "restored"):
        proof_path = root / "commissioning" / policy["attempt_id"] / phase / "proof.json"
        if proof_path.exists():
            runtime = read_reviewed_manifest(proof_path)["runtime_policy"]
            expected = {"release_sha": policy["release_sha"], "image_sha": policy["bot_image_sha"],
                        "storage": policy["storage"], "vm_id": policy["vm_id"], "data_uuid": policy["data_uuid"]}
            if any(runtime.get(key) != value for key, value in expected.items()):
                raise LifecycleBlocked("Original retained runtime proof differs from its source policy")
    virgin(root)
    if host.run(["ps", "-q"]).strip() or commissioning_history_digest(root / "commissioning") != review["history_sha256"]:
        raise LifecycleBlocked("Original stopped writers or retained history changed during review")
    require_no_owner(policy["storage"])
    return policy, active, host


def _verify_stopped_commission_containers(host, policy, active, *, never_restarted=False):
    existing = set(host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines())
    entries = active["containers"]
    names = [f'sl-commission-{policy["attempt_id"]}-{phase}-{service}'
             for phase in ("initial", "restored") for service in ("gateway", "probe")]
    if not isinstance(entries, list) or [entry.get("name") for entry in entries] != names:
        raise LifecycleBlocked("Exact original four-container attempt inventory required")
    observed = []
    for index, entry in enumerate(entries):
        if (
            set(entry) not in ({"name", "image"}, {"name", "image", "id"})
            or re.fullmatch(r"sha256:[0-9a-f]{64}", entry["image"]) is None
            or (index % 2 == 1 and entry["image"] != "sha256:" + policy["bot_image_sha"])
            or (index == 2 and entry["image"] != entries[0]["image"])
        ):
            raise LifecycleBlocked("Original container image identity differs from its source policy")
        if "id" not in entry:
            if entry["name"] in existing:
                raise LifecycleBlocked("Uncreated original container now exists")
            continue
        if entry["name"] not in existing or re.fullmatch("[0-9a-f]{64}", entry["id"]) is None:
            raise LifecycleBlocked("Recorded original stopped container is missing")
        actual = json.loads(host.run([
            "inspect", "--format",
            '{"id":{{json .Id}},"image":{{json .Image}},"name":{{json .Name}},'
            '"labels":{{json .Config.Labels}},"restart":{{json .HostConfig.RestartPolicy.Name}},' +
            ('"restart_count":{{json .RestartCount}},' if never_restarted else '') +
            '"state":{{json .State}}}', entry["name"],
        ]))
        if (
            actual["id"] != entry["id"] or actual["image"] != entry["image"]
            or actual["name"] != "/" + entry["name"] or actual["restart"] != "no"
            or actual["labels"].get("strategy-lab.commission") != policy["attempt_id"]
            or (never_restarted and (type(actual.get("restart_count")) is not int or actual["restart_count"] != 0))
            or any(actual["state"].get(key) is not False for key in ("Running", "Restarting", "Dead", "OOMKilled"))
            or type(actual["state"].get("ExitCode")) is not int
        ):
            raise LifecycleBlocked("Original container identity or stopped-writer state changed")
        observed.append(actual)
    return observed


def compose_document(base, policy, work, phase):
    if phase not in {"initial", "restored"}:
        raise LifecycleBlocked("Exact independent commissioning phase required")
    gateway = base["services"]["ib-gateway"]
    environment = dict(gateway["environment"])
    environment.update({
        "READ_ONLY_API": "yes", "EXISTING_SESSION_DETECTED_ACTION": "secondary",
        "AUTO_RESTART_TIME": "", "TWS_COLD_RESTART": "", "RELOGIN_AFTER_TWOFA_TIMEOUT": "no",
    })
    name = "sl-commission-" + policy["attempt_id"]
    common = {
        "restart": "no", "labels": {"strategy-lab.commission": policy["attempt_id"]},
        "security_opt": ["no-new-privileges:true"], "cap_drop": ["ALL"],
        "logging": {"driver": "json-file", "options": {"max-size": "20m", "max-file": "2"}},
    }
    return {
        "name": name + "-" + phase, "services": {
            "gateway": {
                **common, "image": GATEWAY_IMAGE, "platform": "linux/amd64",
                "container_name": name + "-" + phase + "-gateway",
                "environment": environment, "user": "1000:1000",
                "volumes": [
                    {"type": "bind", "source": str(work / phase / "settings"),
                     "target": "/home/ibgateway/tws_settings"},
                    {"type": "bind", "source": str(DEPLOY / "secrets" / "tws_password"),
                     "target": "/run/secrets/tws_password", "read_only": True},
                ],
                "networks": {"default": {"aliases": ["ib-gateway"]}},
            },
            "probe": {
                **common, "image": "sha256:" + policy["bot_image_sha"],
                "container_name": name + "-" + phase + "-probe", "read_only": True,
                "user": "1000:1000", "tmpfs": ["/tmp:size=64m,mode=1777"],
                "environment": base["services"]["trading-bot"]["environment"],
                "entrypoint": ["/app/venv/bin/python", "-m", "vibe.trading_bot.core.commission_probe"],
                "volumes": [
                    {"type": "bind", "source": str(work / "request.json"),
                     "target": "/commission/request.json", "read_only": True},
                    {"type": "bind", "source": str(work / phase / "private"),
                     "target": "/commission/private"},
                ],
            },
        },
    }


def stateless_evidence(policy, runtime, config_sha, observations, snapshot_sha):
    if (
        len(observations) != 2 or observations[0]["proof"] != observations[1]["proof"]
        or observations[0]["container_id"] == observations[1]["container_id"]
        or any(item["empty_before"] is not True for item in observations)
    ):
        raise LifecycleBlocked("Two independent successful cold logins from empty settings required")
    controlled = any("shutdown_witness" in row for row in observations)
    for phase, row in zip(("initial", "restored"), observations):
        if "shutdown_witness" in row:
            validate_controlled_gateway_stop(row["shutdown_witness"], row, policy["attempt_id"], phase)
        else:
            verify_gateway_stop(row["gateway_state"])
    result = {
        "schema": 3 if controlled else 2, "mode": MODE, "image_sha": GATEWAY_ID, "files": [],
        "cold_login_restored": True, "credentials_excluded": True,
        "runtime_policy": runtime, "gateway_config_sha": config_sha,
        "credentials_manifest_sha": policy["credentials_manifest_sha"],
        "attempt_id": policy["attempt_id"], "observations": observations,
        "empty_snapshot_sha": snapshot_sha,
    }
    if controlled:
        result["shutdown_profile"] = CONTROLLED_STOP_PROFILE
    return result


def validate_stateless_evidence(evidence, runtime, manifest, config_sha, stop_policy):
    required = {
        "schema", "mode", "image_sha", "files", "cold_login_restored", "credentials_excluded",
        "runtime_policy", "gateway_config_sha", "credentials_manifest_sha", "attempt_id",
        "observations", "empty_snapshot_sha",
    }
    controlled = evidence.get("schema") == 3
    if controlled:
        required.add("shutdown_profile")
    if (
        set(evidence) != required or type(evidence["schema"]) is not int or evidence["schema"] not in (2, 3)
        or (controlled and evidence["shutdown_profile"] != CONTROLLED_STOP_PROFILE)
        or evidence["mode"] != MODE or evidence["image_sha"] != GATEWAY_ID
        or evidence["image_sha"] != stop_policy["gateway_image_sha"]
        or evidence["files"] != [] or evidence["cold_login_restored"] is not True
        or evidence["credentials_excluded"] is not True or evidence["runtime_policy"] != runtime
        or evidence["gateway_config_sha"] != config_sha
        or evidence["credentials_manifest_sha"] != digest(manifest)
        or digest(evidence) != stop_policy["gateway_restore_evidence_sha"]
        or re.fullmatch("[0-9a-f]{32}", evidence["attempt_id"]) is None
    ):
        raise LifecycleBlocked("Exact root-reviewed stateless cold-login evidence required")
    rows = evidence["observations"]
    if not isinstance(rows, list) or len(rows) != 2:
        raise LifecycleBlocked("Two actual cold-login observations required")
    if controlled and not any("shutdown_witness" in row for row in rows):
        raise LifecycleBlocked("Version3 requires actual controlled-stop observations")
    for phase, row in zip(("initial", "restored"), rows):
        fields = {"proof", "container_id", "empty_before", "gateway_state", "excluded_inventory_sha"}
        witnessed = controlled and row["gateway_state"].get("ExitCode") == 1
        if witnessed:
            fields.add("shutdown_witness")
        if (
            set(row) != fields
            or re.fullmatch("[0-9a-f]{64}", row["container_id"]) is None
            or row["empty_before"] is not True
            or re.fullmatch("[0-9a-f]{64}", row["excluded_inventory_sha"]) is None
            or set(row["proof"]) != {"schema", "runtime_policy", "broker"}
            or row["proof"]["schema"] != 1 or row["proof"]["runtime_policy"] != runtime
        ):
            raise LifecycleBlocked("Cold-login observations are incomplete or conflict with runtime")
        if witnessed:
            validate_controlled_gateway_stop(row["shutdown_witness"], row, evidence["attempt_id"], phase)
        else:
            verify_gateway_stop(row["gateway_state"])
        broker = row["proof"]["broker"]
        if (
            set(broker) != {"account_sha", "single_paper_account", "flat", "working_orders", "server_version"}
            or re.fullmatch("[0-9a-f]{64}", broker["account_sha"]) is None
            or broker["single_paper_account"] is not True or broker["flat"] is not True
            or type(broker["working_orders"]) is not int or broker["working_orders"] != 0
            or type(broker["server_version"]) is not int or broker["server_version"] <= 0
        ):
            raise LifecycleBlocked("Actual single-account flat read-only API proof required")
    if rows[0]["container_id"] == rows[1]["container_id"] or rows[0]["proof"] != rows[1]["proof"]:
        raise LifecycleBlocked("Cold login must use distinct processes with the same actual account/configuration")
    snapshot = json.dumps({"schema": 1, "mode": MODE, "files": {}}, sort_keys=True).encode()
    if evidence["empty_snapshot_sha"] != hashlib.sha256(snapshot).hexdigest():
        raise LifecycleBlocked("Stateless recovery must restore the exact intentionally empty settings snapshot")


def commission():
    return _commission(read_reviewed_manifest(POLICY))


def _commission(policy, transition=None):
    if sys.platform != "linux" or os.getuid() != 0:
        raise LifecycleBlocked("Installed root Ubuntu helper required")
    now = datetime.now(timezone.utc)
    validate_policy(policy, now)
    if transition is None:
        for path in (DAILY_POLICY, BOOTSTRAP):
            if os.path.lexists(path):
                raise LifecycleBlocked("Commissioning cannot coexist with daily admission")
    else:
        transition.check()
    release = Path(__file__).resolve().parents[3]
    installed = read_reviewed_manifest(release / "manifest.json")
    helper_release = getattr(transition, "helper_release", policy["release_sha"])
    if installed["release_sha"] != helper_release or installed["candidate_only"] is not False:
        raise LifecycleBlocked("Installed reviewed-main helper differs from commissioning policy")
    abort_control = ABORT_CONTROL
    if (
        abort_control.is_symlink() or abort_control.stat().st_uid != 0
        or stat.S_IMODE(abort_control.stat().st_mode) != 0o755
        or abort_control.read_text() != (
            "#!/bin/sh\nset -eu\n"
            '[ "$#" -eq 0 ] || exit 2\n'
            "exec /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin "
            f"PYTHONDONTWRITEBYTECODE=1 {release.as_posix()}/venv/bin/python -I -B "
            f"{release.as_posix()}/launcher.py {getattr(transition, 'abort_argument', '--commission-abort')}\n"
        )
    ):
        raise LifecycleBlocked("Installed exact no-argument abort control required before starting")
    repo = DEPLOY.parents[1]
    for arguments, expected in (
        (["branch", "--show-current"], "main"), (["rev-parse", "HEAD"], helper_release),
        (["rev-parse", "origin/main"], helper_release), (["status", "--porcelain"], ""),
    ):
        if checked_run(["git", "-c", f"safe.directory={repo}", "-C", str(repo), *arguments]).decode().strip() != expected:
            raise LifecycleBlocked("Actual clean reviewed-main source required")
    root = Path(policy["data_root"])

    def check_window():
        current = datetime.now(timezone.utc)
        if current >= aware(datetime.fromisoformat(policy["expires_at"])):
            raise LifecycleBlocked("Original commissioning deadline expired")
        outside_market(current)

    def check():
        check_window()
        verify_data_mount(root, policy["data_uuid"])
        verify_deploy_links(DEPLOY, root)
        if transition is None:
            virgin(root)
        else:
            transition.check()
        if (CONTROL / "aborted.json").exists() and (
            read_reviewed_manifest(CONTROL / "active.json")["attempt_id"] == policy["attempt_id"]
        ):
            raise LifecycleBlocked("Aborted commissioning cannot resume")
        if transition is None:
            require_no_owner(policy["storage"])

    check()
    compute = read_json_url(
        "http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01", {"Metadata": "true"},
    )
    if compute.get("resourceId") != policy["vm_id"]:
        raise LifecycleBlocked("Actual Azure VM identity differs from review")
    host = DockerHost(DEPLOY, time.monotonic() + 900)
    if host.run(["ps", "-q"]).strip():
        raise LifecycleBlocked("No other container may run during commissioning")
    for unit in ("trading-bot-phase2", "ibc-gateway", "x11vnc-ibkr", "xvfb-ibkr", "trading-bot-phase2-start.timer"):
        # show can report an absent unit with a nonzero exit; distinguish LoadState explicitly.
        unit_state = subprocess.run(
            ["systemctl", "show", unit, "--property=LoadState,ActiveState,UnitFileState"],
            capture_output=True, timeout=10,
        )
        properties = dict(line.split("=", 1) for line in unit_state.stdout.decode().splitlines() if "=" in line)
        if properties.get("LoadState") == "not-found" and properties.get("ActiveState") == "inactive":
            continue
        if unit_state.returncode or properties.get("ActiveState") not in ("inactive", "failed"):
            raise LifecycleBlocked("Legacy competing process is active or unknown")
        if unit.endswith(".timer") and properties.get("UnitFileState") != "disabled":
            raise LifecycleBlocked("Competing legacy timer is enabled")
    gateway_docker_id = verify_gateway_image(host)
    if host.run(["image", "inspect", "--format", "{{.Id}}",
                 "sha256:" + policy["bot_image_sha"]]).strip() != "sha256:" + policy["bot_image_sha"]:
        raise LifecycleBlocked("Reviewed local immutable bot image missing; no pull/build")
    if host.run(["image", "inspect", "--format", '{{index .Config.Labels "org.opencontainers.image.revision"}}',
                 "sha256:" + policy["bot_image_sha"]]).strip() != policy["release_sha"]:
        raise LifecycleBlocked("Bot image revision differs from reviewed main")
    manifest = read_reviewed_manifest(Path(policy["credentials_manifest"]))
    validate_manifest(manifest)
    values = fetch_versions(manifest, now)
    values.require_active(datetime.now(timezone.utc))

    def start_service(compose, service):
        with lifecycle_lock():
            check()
            # Mount, Storage and container checks can consume the remaining window.
            values.require_active(datetime.now(timezone.utc))
            check_window()
            host.run([*compose, "start", service])

    from azure_runtime import CAD_ACCEPTANCE_KEY, SECRET_TARGETS, strict_json

    expected = {"ib-gateway.env": "", "tws_password": "", "trading-bot.env": ""}
    for key, (filename, environment_key) in SECRET_TARGETS.items():
        expected[filename] += values[key] if environment_key is None else env_line(environment_key, values[key])
    for key, value in manifest["config"].items():
        if key == CAD_ACCEPTANCE_KEY:
            value = json.dumps({**strict_json(value), "account_id": values["ib-account"]},
                               sort_keys=True, separators=(",", ":"))
        expected["trading-bot.env"] += env_line(key, value)
    for filename, body in expected.items():
        path = DEPLOY / "secrets" / filename
        resolved = path.resolve()
        row = resolved.lstat()
        if (
            not resolved.is_relative_to(root / "runtime" / "credentials")
            or not stat.S_ISREG(row.st_mode) or row.st_nlink != 1
            or row.st_uid != 1000
            or stat.S_IMODE(row.st_mode) != (0o400 if filename == "tws_password" else 0o600)
            or resolved.read_bytes() != body.encode()
        ):
            raise LifecycleBlocked("Active literal credentials differ from approved pinned versions")
    base = json.loads(host.run([
        "compose", "-f", str(DEPLOY / "docker-compose.paper.yml"),
        "-f", str(DEPLOY / "docker-compose.azure.yml"), "config", "--format", "json",
    ]))
    if (
        base["services"]["ib-gateway"]["image"] != GATEWAY_IMAGE
        or base["services"]["ib-gateway"]["environment"].get("EXISTING_SESSION_DETECTED_ACTION") != "secondary"
        or base["services"]["ib-gateway"]["environment"].get("TRADING_MODE") != "paper"
    ):
        raise LifecycleBlocked("Actual reviewed Compose must preserve paper/no-eviction settings")
    policy["credentials_manifest_sha"] = digest(manifest)
    # This directory and one-use intent are never in the daily trading namespace.
    CONTROL.mkdir(mode=0o700, exist_ok=True)
    root_directory(CONTROL)
    reconcile_previous(policy, now)
    workspace = getattr(transition, "workspace", root / "commissioning")
    workspace.mkdir(mode=0o700, exist_ok=True)
    root_directory(workspace)
    work = workspace / policy["attempt_id"]
    work.mkdir(mode=0o755)
    fsync_directory(work.parent)
    request = {key: policy[key] for key in (
        "release_sha", "bot_image_sha", "storage", "vm_id", "data_uuid", "calendar_first", "calendar_last",
    )}
    create_once(work / "request.json", json.dumps(request, sort_keys=True).encode())
    (work / "request.json").chmod(0o444)
    documents, entries = {}, []
    for phase in ("initial", "restored"):
        directory = work / phase
        directory.mkdir(mode=0o755)
        private = directory / "private"
        private.mkdir(mode=0o700)
        os.chown(private, 1000, 1000)
        settings = directory / "settings"
        settings.mkdir(mode=0o750)
        os.chown(settings, 1000, 1000)
        documents[phase] = compose_document(base, policy, work, phase)
        create_once(directory / "compose.json", json.dumps(documents[phase], sort_keys=True).encode())
        for service in ("gateway", "probe"):
            spec = documents[phase]["services"][service]
            entries.append({"name": spec["container_name"],
                            "image": gateway_docker_id if service == "gateway" else "sha256:" + policy["bot_image_sha"]})
    state = {
        "schema": 1, "attempt_id": policy["attempt_id"], "data_root": str(root),
        "data_uuid": policy["data_uuid"], "containers": entries,
        "expires_at": policy["expires_at"], "supervisor_pid": os.getpid(),
        "supervisor_boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
    }
    create_once(CONTROL / "active.json", json.dumps(state, sort_keys=True).encode())
    timer = "strategy-lab-commission-" + policy["attempt_id"]
    checked_run([
        "systemd-run", "--unit=" + timer, "--on-active=900s", "--timer-property=AccuracySec=1s",
        "/usr/bin/env", "-i", "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "PYTHONDONTWRITEBYTECODE=1",
        str(release / "venv/bin/python"), "-I", "-B", str(release / "launcher.py"),
        getattr(transition, "abort_argument", "--commission-abort"),
    ])
    if checked_run(["systemctl", "show", timer + ".timer", "--property=ActiveState", "--value"]).strip() != b"active":
        raise LifecycleBlocked("Independent abort timer was not armed; no login allowed")
    success = False
    try:
        observations = []
        snapshot_bytes = json.dumps({"schema": 1, "mode": MODE, "files": {}}, sort_keys=True).encode()
        create_once(work / "empty-snapshot.json", snapshot_bytes)
        snapshot_sha = file_digest(work / "empty-snapshot.json", check)[1]
        for phase in ("initial", "restored"):
            check()
            values.require_active(datetime.now(timezone.utc))
            settings = work / phase / "settings"
            if any(settings.iterdir()) or file_digest(work / "empty-snapshot.json", check)[1] != snapshot_sha:
                raise LifecycleBlocked("Exact stateless snapshot failed restore/readback")
            compose = ["compose", "-f", str(work / phase / "compose.json")]
            # Create does not execute image code; durable abort identity already exists.
            host.run([*compose, "create", "--no-build", "--pull", "never"])
            gateway = documents[phase]["services"]["gateway"]["container_name"]
            probe = documents[phase]["services"]["probe"]["container_name"]
            with lifecycle_lock():
                check()
                for entry in state["containers"]:
                    if entry["name"] in (gateway, probe):
                        created = host.inspect(entry["name"])
                        if created["image"] != entry["image"] or created["state"]["Running"]:
                            raise LifecycleBlocked("Created commissioning container image/state differs")
                        entry["id"] = created["id"]
                atomic_write_durable(CONTROL / "active.json", json.dumps(state, sort_keys=True).encode())
            observed_controls = {}
            for path, checksum in PINNED_CONTROLS.items():
                raw = checked_run(["docker", "cp", gateway + ":" + path, "-"])
                with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
                    members = archive.getmembers()
                    if len(members) != 1 or not members[0].isfile():
                        raise LifecycleBlocked("Pinned Gateway control inventory differs")
                    body = archive.extractfile(members[0]).read()
                if hashlib.sha256(body).hexdigest() != checksum:
                    raise LifecycleBlocked("Pinned Gateway controls differ from independently inspected OCI layer")
                observed_controls[path] = checksum
            start_service(compose, "gateway")
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                check()
                actual = host.inspect(gateway)
                if not actual["state"]["Running"] or actual["state"].get("OOMKilled"):
                    raise LifecycleBlocked("Gateway exited before read-only account proof")
                # Socket test is only liveness; the probe must separately prove account access.
                result = subprocess.run(
                    ["docker", "exec", gateway, "bash", "-c", "</dev/tcp/127.0.0.1/4002"],
                    capture_output=True, timeout=5,
                )
                if result.returncode == 0:
                    break
                time.sleep(2)
            else:
                raise LifecycleBlocked("Gateway API liveness deadline expired")
            check()
            host.run(["exec", gateway, "bash", "-o", "pipefail", "-c",
                      "tr -d '\\r' </home/ibgateway/ibc/config.ini | grep -x 'ReadOnlyApi=yes' >/dev/null && "
                      "tr -d '\\r' </home/ibgateway/ibc/config.ini | "
                      "grep -x 'ExistingSessionDetectedAction=secondary' >/dev/null"])
            # TCP can open before IBC applies read-only mode; share the startup deadline.
            while time.monotonic() < deadline:
                check()
                actual = host.inspect(gateway)
                if not actual["state"]["Running"] or actual["state"].get("OOMKilled"):
                    raise LifecycleBlocked("Gateway exited before read-only account proof")
                gateway_logs = host.run(["logs", gateway])
                check()
                if time.monotonic() >= deadline:
                    raise LifecycleBlocked("Actual IBC did not confirm the read-only API setting")
                if any(marker in gateway_logs for marker in (
                    "Read-Only API checkbox is now set to: true",
                    "Read-Only API checkbox is already set to: true",
                )):
                    break
                time.sleep(min(2, max(0, deadline - time.monotonic())))
            else:
                raise LifecycleBlocked("Actual IBC did not confirm the read-only API setting")
            start_service(compose, "probe")
            probe_deadline = time.monotonic() + 90
            while host.inspect(probe)["state"]["Running"]:
                check()
                if time.monotonic() >= probe_deadline:
                    raise LifecycleBlocked("Read-only probe deadline expired")
                time.sleep(1)
            probe_identity = next(entry for entry in state["containers"] if entry["name"] == probe)
            completed_probe = host.inspect(probe_identity["id"])
            if (
                completed_probe["id"] != probe_identity["id"] or completed_probe["image"] != probe_identity["image"]
                or any(completed_probe["state"].get(key) is not False
                       for key in ("Running", "OOMKilled", "Dead", "Restarting"))
                or type(completed_probe["state"].get("ExitCode")) is not int
                or completed_probe["state"]["ExitCode"] != 0
            ):
                raise LifecycleBlocked("Read-only account/configuration proof failed")
            probe_finished_at = completed_probe["state"]["FinishedAt"]
            proof = json.loads(host.run(["logs", probe_identity["id"]]))
            create_once(work / phase / "proof.json", json.dumps(proof, sort_keys=True).encode())
            identity = next(entry for entry in state["containers"] if entry["name"] == gateway)
            stopped, shutdown_witness = stop_commission_gateway(
                host, identity, proof, observed_controls, policy, phase, work, probe_finished_at=probe_finished_at,
            )
            inventory = {name: {"size": size, "sha256": sha}
                         for name, path in tree_files({"gateway/tws_settings": settings}, check).items()
                         for size, sha in [file_digest(path, check)]}
            create_once(work / phase / "excluded-inventory.json", json.dumps({
                "schema": 1, "classification": "potentially_secret_excluded_from_all_recovery",
                "files": inventory,
            }, sort_keys=True).encode())
            observation = {
                "proof": proof, "container_id": stopped["id"], "empty_before": True,
                "gateway_state": {key: stopped["state"][key] for key in (
                    "Running", "OOMKilled", "Dead", "Restarting", "ExitCode",
                )},
                "excluded_inventory_sha": digest(inventory),
            }
            if shutdown_witness is not None:
                observation["shutdown_witness"] = shutdown_witness
            observations.append(observation)
        runtime = observations[0]["proof"]["runtime_policy"]
        evidence = stateless_evidence(
            policy, runtime, gateway_config_sha(base), observations, snapshot_sha,
        )
        if transition is not None:
            transition.require_target(evidence)
        validate_stateless_evidence(evidence, runtime, manifest, gateway_config_sha(base), {
            "gateway_image_sha": GATEWAY_ID, "gateway_restore_evidence_sha": digest(evidence),
        })
        check()
        success = True
    finally:
        abort(mark=not success)
        checked_run(["systemctl", "stop", timer + ".timer"])
    check()
    create_once(work / "gateway-restore-evidence.json", json.dumps(evidence, sort_keys=True).encode())
    print(COMMISSION_SUCCESS_BANNER)


def gateway_config_sha(base):
    gateway = base["services"]["ib-gateway"]
    environment = dict(gateway["environment"])
    environment.pop("TWS_USERID", None)
    return digest({"image": gateway["image"], "environment": environment})


def main():
    try:
        if os.name != "posix" or os.getuid() != 0:
            raise LifecycleBlocked("Installed root commissioning helper required")
        if sys.argv[1:] == ["--commission-abort"]:
            abort()
            print("Commissioning containers confirmed stopped; retained evidence is not trading admission.")
        elif not sys.argv[1:]:
            commission()
        else:
            raise LifecycleBlocked("Fixed no-argument commissioning wrapper required")
        return 0
    except Exception as error:
        print(f"Azure commissioning failed ({type(error).__name__}); preserve private evidence, "
              "leave allocated and use the fixed abort route. No commissioned success.", file=sys.stderr)
        return 1
