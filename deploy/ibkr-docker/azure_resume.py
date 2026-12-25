"""Exact-set daily preparation through deploy.sh; never repair or erase inherited history."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import signal
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from azure_controller import validate_policy
from azure_runtime import (
    hydrate, read_reviewed_manifest, verify_data_mount, verify_deploy_links, fsync_directory,
)
from azure_stop import BOT, GATEWAY, DockerHost, FAILURE_FILE, mark_failed, validate_stop_policy
from vibe.trading_bot.core.azure_coordination import AzureOwnerReader, read_json_url
from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, SessionManifest, digest, verify_owner
from vibe.trading_bot.core.daily_lifecycle import aware
from vibe.trading_bot.core.durable_files import atomic_write_durable, read_regular_file
from vibe.trading_bot.core.first_install import COMMITTED, INTENT, STARTED, create_once, validate_first_install
from vibe.trading_bot.core.recovery_sets import MAX_MANIFEST_BYTES, VerifiedRecoverySets, file_digest, parse_manifest
from vibe.trading_bot.core.shutdown_receipt import strict_document
from vibe.trading_bot.core.shutdown_snapshot import tree_files
from vibe.trading_bot.storage.sync import AzureRecoveryStorage

BOOTSTRAP = Path("/run/strategy-lab/bootstrap.json")
DAILY_POLICY = Path("/etc/strategy-lab/azure-daily.json")
DEPLOY = Path("/opt/strategy-lab/deploy/ibkr-docker")
RETIREMENT_DIAGNOSTIC_FILES = frozenset({
    "azure_commission.py",
    "azure_runtime.py",
    "azure_stop.py",
    "docker_identity.py",
    "first_session_closure.py",
    "first_session_postroot.py",
    "first_session_review.py",
    "install_azure_host.py",
    "missed_first_session.py",
})


class InitializationPending(LifecycleBlocked):
    """Only the not-yet-inserted default-closed bootstrap row may be retried."""


def retirement_failure_location(error):
    """Return only a reviewed retirement helper basename and line."""
    root = Path(__file__).parent
    location = None
    trace = error.__traceback__
    while trace is not None:
        path = Path(trace.tb_frame.f_code.co_filename)
        if path.parent == root and path.name in RETIREMENT_DIAGNOSTIC_FILES and trace.tb_lineno > 0:
            location = f"{path.name}:{trace.tb_lineno}"
        trace = trace.tb_next
    return location


def roots(data_root):
    return {
        "data/trading-bot": data_root / "data" / "trading-bot",
        "logs/trading-bot": data_root / "logs" / "trading-bot",
        "deployment": data_root / "deployment",
        "gateway/tws_settings": data_root / "state" / "tws_settings",
        "logs/containers": data_root / "logs" / "containers",
    }


def prepare_first_install(data_root, authorization, runtime, owner, identity, check, *, clock=lambda: datetime.now(timezone.utc)):
    validate_first_install(authorization, runtime, owner, identity, clock())
    if str(data_root) != authorization["data_root"]:
        raise LifecycleBlocked("First-install namespace differs from the root-reviewed authorization")
    check()
    if any((data_root / name).exists() for name in (
        "history", "runtime/recovery", "runtime/resume-failed.json",
    )) or any((data_root / "runtime").glob("start-*.json")):
        raise LifecycleBlocked("First-install namespace contains an earlier runtime/recovery attempt")
    for path in roots(data_root).values():
        if path.exists() and (
            path.is_symlink() or not path.is_dir() or any(path.iterdir())
        ):
            raise LifecycleBlocked("First install requires a virgin bot/Gateway/log/deployment namespace")
    deployment = roots(data_root)["deployment"]
    deployment.mkdir(mode=0o750, exist_ok=True)
    fsync_directory(deployment.parent)
    create_once(deployment / INTENT, json.dumps({
        "schema": 1, "authorization": authorization, "identity": asdict(identity),
    }, sort_keys=True).encode())
    check()
    return digest({})


def restore_exact(
    data_root, recovery, storage, grant_id, gateway_files, check,
    *, operator_session=False, runtime_policy=None,
    clock=lambda: datetime.now(timezone.utc), stateless_gateway=False,
):
    """Stage verified files, archive all old roots (including late receipts), then promote."""
    if (data_root / "runtime" / "resume-failed.json").exists():
        raise LifecycleBlocked("Interrupted resume requires operator reconciliation")
    if not isinstance(recovery, dict) or set(recovery) != {"manifest", "sha256"}:
        raise LifecycleBlocked("Exact adopted recovery manifest required")
    selected = roots(data_root)
    archive = data_root / "history" / grant_id
    staging = data_root / "runtime" / "recovery" / grant_id
    if archive.exists() or staging.exists():
        raise LifecycleBlocked("This grant already attempted restore; history cannot be reset")
    check()
    with storage.exclusive():
        raw = storage.read(recovery["manifest"], MAX_MANIFEST_BYTES)
        if hashlib.sha256(raw).hexdigest() != recovery["sha256"]:
            raise LifecycleBlocked("Adopted manifest failed authenticated checksum verification")
        document = parse_manifest(raw, recovery["manifest"])
        genesis_paths = {name: selected["deployment"] / name for name in (INTENT, STARTED, COMMITTED)}
        if any(path.exists() for path in genesis_paths.values()):
            if not all(path.exists() for path in genesis_paths.values()):
                raise LifecycleBlocked("Interrupted genesis requires reconciliation, not restoration over its intent")
            for name, path in genesis_paths.items():
                size, checksum = file_digest(path, check)
                if document["files"].get("deployment/" + name) != {"size": size, "sha256": checksum}:
                    raise LifecycleBlocked("Normal recovery cannot erase or replace the existing genesis lineage")
        target_session = SessionManifest(
            runtime_policy["calendar"], digest(runtime_policy["calendar"]),
        ).session_at(clock())
        if target_session is None or not target_session.eligible:
            raise LifecycleBlocked("Daily restore has no eligible target session")
        target_day = target_session.day
        if document["identity"]["session"] >= target_day:
            raise LifecycleBlocked("Daily restore cannot replay the current or a future session")
        fence_path = selected["data/trading-bot"] / "local" / "daily_lifecycle.db"
        with closing(sqlite3.connect(fence_path.as_uri() + "?mode=ro", uri=True, timeout=5)) as connection:
            if connection.execute("SELECT 1 FROM daily_lifecycle WHERE session=?", (target_day,)).fetchone():
                raise LifecycleBlocked("Existing session attempt cannot be erased by restoring an older set")
        if VerifiedRecoverySets(storage, check).verify(recovery["manifest"]) != document:
            raise LifecycleBlocked("Adopted full recovery changed during verification")
        files = document["files"]
        if stateless_gateway and gateway_files:
            raise LifecycleBlocked("Stateless recovery cannot adopt persisted Gateway settings")
        if (
            {name for name in files if name.startswith("gateway/")} != gateway_files
            or set(files) - {name for name in files if any(name.startswith(root + "/") for root in selected)}
            or not {"logs/containers/trading-bot.jsonl", "logs/containers/ib-gateway.jsonl"}.issubset(files)
            or len([name for name in files if name.endswith(".db")]) != 7
        ):
            raise LifecycleBlocked("Complete configured bot/Gateway/log/database set required")
        if not operator_session and any(
            document["identity"][key] != value for key, value in {
                "vm_id": runtime_policy["vm_id"], "release_sha": runtime_policy["release_sha"],
                "config_sha": digest(runtime_policy), "image_sha": runtime_policy["image_sha"],
                "calendar_sha": digest(runtime_policy["calendar"]),
            }.items()
        ):
            raise LifecycleBlocked("Scheduled restore cannot adopt another runtime policy")
        if not operator_session:
            identity = Identity(**document["identity"])
            commit = strict_document(read_regular_file(
                selected["deployment"] / f"receipt-{identity.sha}.json",
                expected_uid=1000, forbidden_write_bits=0o077,
            ))
            if commit["receipt"]["backup"] != recovery:
                raise LifecycleBlocked("Post-backup local receipt does not reconcile the adopted final set")
        staging.mkdir(parents=True, mode=0o750)
        for name, metadata in files.items():
            check()
            target = staging.joinpath(*name.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
            storage.materialize(recovery["manifest"].removesuffix("manifest.json") + name, target, **metadata)
            if file_digest(target, check) != (metadata["size"], metadata["sha256"]):
                raise LifecycleBlocked("Restored component failed actual local readback")
            if name.endswith(".db"):
                with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True, timeout=5)) as connection:
                    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                        raise LifecycleBlocked("Restored database failed complete integrity verification")
        for prefix in selected:
            if prefix == "gateway/tws_settings" and stateless_gateway:
                (staging / "gateway" / "tws_settings").mkdir(parents=True, mode=0o750)
            if not staging.joinpath(*prefix.split("/")).is_dir():
                raise LifecycleBlocked("Adopted set is missing a required configured root")
        for directory in sorted(
            (path for path in staging.rglob("*") if path.is_dir()),
            key=lambda path: len(path.parts), reverse=True,
        ):
            fsync_directory(directory)
        fsync_directory(staging)
        old = tree_files({name: path for name, path in selected.items() if path.exists()}, check)
        for path in old.values():
            check()
            with path.open("rb") as stream:
                os.fsync(stream.fileno())
        evidence = {name: {"size": size, "sha256": sha} for name, path in old.items()
                    for size, sha in [file_digest(path, check)]}
        archive.mkdir(parents=True, mode=0o750)
        fsync_directory(archive.parent)
        fsync_directory(data_root)
        atomic_write_durable(archive / "archive-manifest.json", json.dumps({
            "schema": 1, "recovery": recovery, "files": evidence,
        }, sort_keys=True).encode())
        for prefix, destination in selected.items():
            check()
            retained = archive.joinpath(*prefix.split("/"))
            retained.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
            fsync_directory(archive)
            if destination.exists():
                os.rename(destination, retained)
                fsync_directory(retained.parent)
                fsync_directory(destination.parent)
            os.rename(staging.joinpath(*prefix.split("/")), destination)
            fsync_directory(destination.parent)
        check()
        if tree_files(selected, check).keys() != files.keys():
            raise LifecycleBlocked("Promoted recovery namespace differs from the complete adopted set")
        for name, path in tree_files(selected, check).items():
            if file_digest(path, check) != (files[name]["size"], files[name]["sha256"]):
                raise LifecycleBlocked("Promoted recovery failed exact-set readback")
        return digest({name: metadata for name, metadata in files.items() if name.startswith("gateway/")})


def load_context():
    policy = read_reviewed_manifest(DAILY_POLICY)
    if set(policy) not in (
        {"schema", "runtime_policy", "credentials_manifest", "data_root"},
        {"schema", "runtime_policy", "credentials_manifest", "data_root", "first_install"},
    ) or policy["schema"] != 1:
        raise LifecycleBlocked("Reviewed daily-host policy required")
    runtime = policy["runtime_policy"]
    validate_policy({"schema": 1, "storage": runtime["storage"], "runtime_policy": runtime, "job_seconds": 600})
    stop_policy = read_reviewed_manifest(Path("/etc/strategy-lab/azure-stop.json"))
    validate_stop_policy(stop_policy)
    if (
        stop_policy["binding"] != str(BOOTSTRAP)
        or stop_policy["data_root"] != policy["data_root"]
        or stop_policy["data_uuid"] != runtime["data_uuid"]
        or stop_policy["credentials_manifest"] != policy["credentials_manifest"]
    ):
        raise LifecycleBlocked("Daily and shutdown policies disagree")
    deploy = DEPLOY
    data_root = Path(policy["data_root"])
    owner_reader = AzureOwnerReader(runtime["storage"])
    owner = owner_reader._read()
    session = SessionManifest(runtime["calendar"], digest(runtime["calendar"])).session_at(datetime.now(timezone.utc))
    if session is None:
        raise LifecycleBlocked("Daily host has no eligible exchange session")
    session.check_resume_window(datetime.now(timezone.utc))
    identity = Identity(
        session.day, runtime["vm_id"], Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        runtime["release_sha"], digest(runtime), digest(runtime["calendar"]), owner["generation"], runtime["image_sha"],
    )
    verify_owner(owner, identity, datetime.now(timezone.utc))
    if datetime.now(timezone.utc) >= aware(datetime.fromisoformat(owner["operation_deadline"])):
        raise LifecycleBlocked("Controller's original daily operation deadline expired")
    if owner["admission"]["session"] != session.day:
        raise LifecycleBlocked("Current exact-session grant required")
    return policy, stop_policy, deploy, data_root, owner_reader, owner, identity, session


def prepare_user():
    if os.getuid() != 1000:
        raise LifecycleBlocked("Daily recovery requires deployment UID1000")
    policy, stop_policy, deploy, data_root, reader, owner, identity, session = load_context()
    runtime = policy["runtime_policy"]
    host = DockerHost(deploy, time.monotonic() + 500)

    def check():
        verify_data_mount(data_root, runtime["data_uuid"])
        verify_deploy_links(deploy, data_root)
        for prefix, path in roots(data_root).items():
            if path.exists() and (path.is_symlink() or path.stat().st_dev != data_root.stat().st_dev):
                raise LifecycleBlocked("Recovery layout escaped its persistent disk")
        if (data_root / "deployment" / FAILURE_FILE).exists():
            raise LifecycleBlocked("Failed stop requires reconciliation before daily restore")
        verify_owner(reader._read(), identity, datetime.now(timezone.utc))
        current = reader._read()
        if (
            current.get("recovery") != owner.get("recovery") or current["admission"] != owner["admission"]
            or current.get("first_install") != owner.get("first_install")
        ):
            raise LifecycleBlocked("Recovery adoption/grant changed during preparation")
        if datetime.now(timezone.utc) >= aware(datetime.fromisoformat(current["operation_deadline"])):
            raise LifecycleBlocked("Original daily operation deadline expired during recovery")
        session.check_resume_window(datetime.now(timezone.utc))
        existing = None
        if owner.get("first_install") is not None:
            existing = set(host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines())
        for name in (BOT, GATEWAY):
            if existing is not None and name not in existing:
                continue
            state = host.inspect(name)["state"]
            if state["Running"] or state.get("Restarting") or state.get("OOMKilled") or state.get("Dead"):
                raise LifecycleBlocked("Both previous configured containers must actually be stopped")

    check()
    compute = read_json_url(
        "http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01", {"Metadata": "true"},
    )
    if compute.get("resourceId") != identity.vm_id:
        raise LifecycleBlocked("Actual host differs from the reviewed VM")
    from docker_identity import verify_gateway_image

    verify_gateway_image(host, stop_policy["gateway_image_sha"])
    if host.run(["image", "inspect", "--format", "{{.Id}}",
                 "strategy-lab-trading-bot:local"]).strip() != "sha256:" + identity.image_sha:
        raise LifecycleBlocked("Pinned local bot image is missing or changed; no pull/build")
    if host.run(["image", "inspect", "--format", '{{index .Config.Labels "org.opencontainers.image.revision"}}',
                 "strategy-lab-trading-bot:local"]).strip() != identity.release_sha:
        raise LifecycleBlocked("Local bot image differs from the reviewed main revision")
    manifest = read_reviewed_manifest(Path(policy["credentials_manifest"]))
    if stop_policy.get("gateway_recovery_mode") is not None:
        from azure_commission import validate_stateless_evidence, gateway_config_sha

        base = json.loads(host.run(["compose", "-f", str(deploy / "docker-compose.paper.yml"),
                                   "-f", str(deploy / "docker-compose.azure.yml"), "config", "--format", "json"]))
        validate_stateless_evidence(
            read_reviewed_manifest(Path("/etc/strategy-lab/gateway-restore-evidence.json")),
            runtime, manifest, gateway_config_sha(base), stop_policy,
        )
    reviewed_authorization = policy.get("first_install")
    authorization = owner.get("first_install")
    if authorization is not None and authorization != reviewed_authorization:
        raise LifecycleBlocked("Root-reviewed first-install authority differs from cloud ownership")
    if authorization is None and reviewed_authorization is not None:
        committed = strict_document(read_regular_file(
            data_root / "deployment" / COMMITTED, expected_uid=1000, forbidden_write_bits=0o077,
        ))
        if committed.get("authorization") != reviewed_authorization or not isinstance(owner.get("recovery"), dict):
            raise LifecycleBlocked("Consumed root genesis authority requires its retained lineage and normal recovery")
    if authorization is not None:
        gateway_sha = prepare_first_install(data_root, authorization, runtime, owner, identity, check)
    hydrate(manifest, deploy, data_root, runtime["data_uuid"])
    if authorization is None:
        storage = AzureRecoveryStorage(runtime["storage"], check=check)
        try:
            gateway_sha = restore_exact(
                data_root, owner["recovery"], storage, owner["admission"]["grant_id"],
                set(stop_policy["gateway_nonsecret_files"]), check,
                operator_session=owner["admission"]["mode"] == "operator_session", runtime_policy=runtime,
                stateless_gateway=stop_policy.get("gateway_recovery_mode") == "stateless-cold-login-v1",
            )
        finally:
            storage.close()
    if gateway_sha != owner["gateway_sha"]:
        raise LifecycleBlocked("Restored Gateway differs from the cloud-adopted exact set")
    metadata = data_root.stat()
    binding = {
        "schema": 1, "policy": runtime, "session": session.day, "boot_id": identity.boot_id,
        "grant_id": owner["admission"]["grant_id"], "recovery": owner["recovery"],
        "gateway_sha": gateway_sha, "data_device": [os.major(metadata.st_dev), os.minor(metadata.st_dev)],
    }
    if authorization is not None:
        binding["first_install"] = authorization
    return binding


def session_initialized(deploy, data_root, binding, reader, host):
    policy = binding["policy"]
    owner = reader._read()
    identity = Identity(binding["session"], policy["vm_id"], binding["boot_id"], policy["release_sha"],
                        digest(policy), digest(policy["calendar"]), owner["generation"], policy["image_sha"])
    verify_owner(owner, identity, datetime.now(timezone.utc))
    if owner["admission"]["grant_id"] != binding["grant_id"] or (
        Path("/proc/sys/kernel/random/boot_id").read_text().strip() != identity.boot_id
    ):
        raise LifecycleBlocked("Session check belongs to another grant/boot")
    for name in (BOT, GATEWAY):
        state = host.inspect(name)["state"]
        if not state["Running"] or state.get("Restarting") or state.get("OOMKilled"):
            raise LifecycleBlocked("Configured session container is not running")
    path = data_root / "data" / "trading-bot" / "local" / "daily_lifecycle.db"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as connection:
        rows = connection.execute(
            "SELECT identity_sha,phase FROM daily_lifecycle WHERE session=?", (identity.session,),
        ).fetchall()
    if not rows:
        raise InitializationPending("Application has not inserted its default-closed bootstrap row")
    if len(rows) != 1 or rows[0][0] != identity.sha or rows[0][1] not in {"resumed", "admitted"}:
        raise LifecycleBlocked("Actual application bootstrap/default-closed fence is missing")
    if binding.get("first_install") is not None:
        commit_path = data_root / "deployment" / COMMITTED
        if not commit_path.exists():
            raise InitializationPending("Application has not committed its default-closed genesis")
        committed = strict_document(read_regular_file(commit_path, expected_uid=1000, forbidden_write_bits=0o077))
        if (
            committed.get("identity") != asdict(identity)
            or committed.get("authorization") != binding["first_install"]
            or committed.get("status") != "stores_initialized_entries_closed"
        ):
            raise LifecycleBlocked("Application genesis differs from the authorized first install")
    return identity


def start_user():
    policy, _, deploy, data_root, reader, owner, identity, session = load_context()
    binding = read_reviewed_manifest(BOOTSTRAP)
    if binding["policy"] != policy["runtime_policy"] or binding["grant_id"] != owner["admission"]["grant_id"]:
        raise LifecycleBlocked("Root bootstrap differs from the exact current grant")
    marker = data_root / "runtime" / f"start-{binding['grant_id']}.json"
    if marker.exists():
        raise LifecycleBlocked("This grant already attempted startup; no automatic resumption")
    atomic_write_durable(marker, json.dumps({"schema": 1, "identity": asdict(identity)}).encode())
    host = DockerHost(deploy, time.monotonic() + 420)
    compose = ["compose", "-f", str(deploy / "docker-compose.paper.yml"),
               "-f", str(deploy / "docker-compose.azure.yml")]

    def authorize_start():
        current = reader._read()
        now = datetime.now(timezone.utc)
        session.check_resume_window(now)
        verify_owner(current, identity, now)
        if current["admission"] != owner["admission"] or now >= aware(
            datetime.fromisoformat(current["operation_deadline"]),
        ):
            raise LifecycleBlocked("Original grant/start deadline changed or expired")

    authorize_start()
    host.run([*compose, "up", "-d", "--no-build", "--pull", "never", "--force-recreate", "ib-gateway"])
    ready_by = time.monotonic() + 300
    while time.monotonic() < ready_by:
        state = host.inspect(GATEWAY)["state"]
        if not state["Running"] or state.get("OOMKilled") or state.get("Dead"):
            raise LifecycleBlocked("Gateway exited or failed before bot startup")
        if state.get("Health", {}).get("Status") == "healthy":
            break
        authorize_start()
        time.sleep(2)
    else:
        raise LifecycleBlocked("Gateway failed its bounded API-liveness checkpoint")
    authorize_start()
    host.run([*compose, "up", "-d", "--no-build", "--pull", "never", "--no-deps", "--force-recreate", "trading-bot"])
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            initialized = session_initialized(deploy, data_root, binding, reader, host)
            print("SL_RESUMED " + json.dumps({"identity": asdict(initialized), "grant_id": binding["grant_id"]}))
            return
        except InitializationPending:
            # A process still starting is not initialized or broker/entry-ready.
            authorize_start()
            time.sleep(2)
    raise LifecycleBlocked("Application failed its bounded initialization checkpoint")


def deployment_child(script, action, timeout):
    process = subprocess.Popen(
        ["runuser", "-u", "ubuntu", "--", sys.executable, script, action],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        env={
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": str(Path(script).parents[2]) + os.pathsep + str(Path(script).parent),
        },
    )
    try:
        output, errors = process.communicate(timeout=timeout)
        return process.returncode, output
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate(timeout=15)
        raise LifecycleBlocked("Daily child timed out; original writer process group was stopped") from None


def main():
    if os.name == "posix" and os.getuid() == 0:
        if len(sys.argv) == 2 and sys.argv[1] in {
            "--first-session-retirement-observe", "--first-session-retirement-abort",
            "--first-session-retirement-successor-observe", "--first-session-retirement-successor-abort",
        }:
            try:
                from first_session_postroot import main as retirement_main

                retirement_main(sys.argv[1])
                return 0
            except Exception as error:
                failure = type(error).__name__
                location = retirement_failure_location(error)
                if location is not None:
                    failure += " at " + location
                print("Finite retirement observation failed (" + failure +
                      "); preserve original authority, evidence and sticky progress; no replay.", file=sys.stderr)
                return 1
        if len(sys.argv) == 2 and sys.argv[1] in {
            "--first-session-rollover-qualify", "--first-session-rollover-adopt", "--first-session-rollover-abort",
            "--first-session-rollover-release", "--first-session-rollover-inspect",
        }:
            from missed_first_session import main as rollover_main

            try:
                rollover_main(sys.argv[1])
                return 0
            except Exception as error:
                print("First-session rollover failed (" + type(error).__name__ +
                      "); preserve paused partial progress and all original evidence; no automatic retry.", file=sys.stderr)
                return 1
        from capital_requalification import POLICY as CAPITAL_POLICY, main as capital_main
        from azure_commission import POLICY as COMMISSION_POLICY, main as commission_main

        activated = False
        if not sys.argv[1:]:
            from install_azure_host import host_activation_required, root_activation_gate

            try:
                if host_activation_required():
                    root_activation_gate()
                    if os.path.lexists(CAPITAL_POLICY):
                        raise LifecycleBlocked("Activated first session conflicts with capital requalification")
                    activated = True
            except Exception as error:
                print("Installed host activation is incomplete or changed (" + type(error).__name__ +
                      "); no daily action performed.", file=sys.stderr)
                return 1
        if not sys.argv[1:] and os.path.lexists(CAPITAL_POLICY) and os.path.lexists(COMMISSION_POLICY):
            print("Conflicting first-install/requalification root selections; no operation performed", file=sys.stderr)
            return 1
        if not sys.argv[1:] and os.path.lexists(CAPITAL_POLICY):
            try:
                capital_main()
                return 0
            except Exception as error:
                print("Capital policy requalification failed (" + type(error).__name__ + ")", file=sys.stderr)
                return 1
        if sys.argv[1:] == ["--commission-abort"] or (
            not sys.argv[1:] and not activated and COMMISSION_POLICY.exists()
        ):
            return commission_main()
    try:
        if sys.argv[1:] == ["--prepare"]:
            print(json.dumps(prepare_user(), sort_keys=True))
        elif sys.argv[1:] == ["--start"]:
            start_user()
        elif sys.argv[1:] == ["--check"]:
            if os.getuid() != 1000:
                raise LifecycleBlocked("Deployment UID required")
            policy = read_reviewed_manifest(DAILY_POLICY)
            deploy, data_root = DEPLOY, Path(policy["data_root"])
            verify_data_mount(data_root, policy["runtime_policy"]["data_uuid"])
            binding = read_reviewed_manifest(BOOTSTRAP)
            identity = session_initialized(deploy, data_root, binding,
                                           AzureOwnerReader(policy["runtime_policy"]["storage"]),
                                           DockerHost(deploy, time.monotonic() + 30))
            print("SL_SESSION_INITIALIZED " + json.dumps({"identity_sha": identity.sha, "entry_admission_verified": False}))
        elif not sys.argv[1:] and os.getuid() == 0:
            script = str(Path(__file__).resolve())
            policy = read_reviewed_manifest(DAILY_POLICY)
            owner = AzureOwnerReader(policy["runtime_policy"]["storage"])._read()
            completed_by = aware(datetime.fromisoformat(owner["operation_deadline"]))
            remaining = (completed_by - datetime.now(timezone.utc)).total_seconds()
            if not 0 < remaining <= 600:
                raise LifecycleBlocked("Original bounded controller deadline required")
            code, output = deployment_child(script, "--prepare", remaining)
            if code:
                raise LifecycleBlocked("Daily restore/credential preparation failed")
            binding = strict_document(output)
            policy = read_reviewed_manifest(DAILY_POLICY)
            if binding["policy"] != policy["runtime_policy"] or (
                binding["boot_id"] != Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            ):
                raise LifecycleBlocked("Prepared binding differs from the root-reviewed actual host")
            BOOTSTRAP.parent.mkdir(exist_ok=True, mode=0o755)
            atomic_write_durable(BOOTSTRAP, json.dumps(binding, sort_keys=True).encode())
            BOOTSTRAP.chmod(0o444)
            with BOOTSTRAP.open("rb") as stream:
                os.fsync(stream.fileno())
            fsync_directory(BOOTSTRAP.parent)
            remaining = (completed_by - datetime.now(timezone.utc)).total_seconds()
            if remaining <= 0:
                raise LifecycleBlocked("Original start deadline expired after preparation")
            code, output = deployment_child(script, "--start", remaining)
            if code:
                raise LifecycleBlocked("Daily start failed; no automatic retry authorized")
            print(output.decode("utf-8"), end="")
        else:
            raise LifecycleBlocked("Only the reviewed root daily wrapper/deployment child is supported")
        return 0
    except Exception as error:
        try:
            policy = read_reviewed_manifest(DAILY_POLICY)
            root = Path(policy["data_root"])
            verify_data_mount(root, policy["runtime_policy"]["data_uuid"])
            path = root / "runtime" / "resume-failed.json"
            if not path.exists():
                atomic_write_durable(path, json.dumps({"schema": 1, "action": "no_automatic_resume"}).encode())
            mark_failed(root)
        except Exception:
            print("Daily resume failure marker unavailable; preserve all staged/original history.", file=sys.stderr)
        print(f"Daily Azure lifecycle failed ({type(error).__name__}); preserve history and reconcile.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
