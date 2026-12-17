"""Reviewed host stop chain. No login, resource mutation or automatic restart."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from azure_runtime import fetch_versions, read_reviewed_manifest, validate_manifest, verify_data_mount, verify_deploy_links
from docker_identity import canonical_mounts, verify_gateway_image
from vibe.trading_bot.core.azure_coordination import AzureOwnerReader
from vibe.trading_bot.core.daily_lifecycle import (
    Identity, LifecycleBlocked, SessionManifest, digest, verify_owner,
)
from vibe.trading_bot.core.durable_files import atomic_write_durable, read_regular_file
from vibe.trading_bot.core.recovery_sets import MAX_MANIFEST_BYTES, VerifiedRecoverySets, component_name, parse_manifest
from vibe.trading_bot.core.shutdown_receipt import (
    AzureStopReceipts, strict_document, verify_application_stop, verify_receipt,
)
from vibe.trading_bot.core.shutdown_snapshot import require_nonsecret_files, snapshot
from vibe.trading_bot.storage.sqlite_store import retained_sqlite_inventory
from vibe.trading_bot.storage.sync import AzureRecoveryStorage

BOT = "strategy-lab-trading-bot"
GATEWAY = "strategy-lab-ib-gateway"
FAILURE_FILE = "azure-stop-failed.json"
INSPECT = (
    '{"id":{{json .Id}},"image":{{json .Image}},"state":{{json .State}},'
    '"restart":{{json .HostConfig.RestartPolicy.Name}},'
    '"readonly":{{json .HostConfig.ReadonlyRootfs}},"mounts":{{json .Mounts}},'
    '"command":{{json .Config.Cmd}}}'
)


class DockerHost:
    def __init__(self, deploy: Path, deadline: float):
        self.deploy, self.deadline = deploy, deadline

    def run(self, arguments: list[str]) -> str:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise LifecycleBlocked("Host stop deadline expired")
        try:
            result = subprocess.run(
                ["docker", *arguments], capture_output=True, text=True, timeout=min(70, remaining),
            )
        except (OSError, subprocess.TimeoutExpired):
            raise LifecycleBlocked("Reviewed Docker operation failed or timed out") from None
        if result.returncode or len(result.stdout) > MAX_MANIFEST_BYTES:
            raise LifecycleBlocked("Reviewed Docker operation failed or exceeded its output bound")
        return result.stdout

    def inspect(self, container: str) -> dict:
        return strict_document(self.run(["inspect", "--format", INSPECT, container]).encode())

    def stop_bot(self) -> None:
        self.run(["kill", "--signal=SIGINT", BOT])

    def stop_gateway(self) -> None:
        self.run([
            "compose", "-f", str(self.deploy / "docker-compose.paper.yml"),
            "-f", str(self.deploy / "docker-compose.azure.yml"),
            "stop", "--timeout", "60", "ib-gateway",
        ])

    def logs(self, container: str, target: Path) -> None:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise LifecycleBlocked("Host log capture deadline expired")
        with target.open("xb") as stream:
            try:
                result = subprocess.run(
                    ["docker", "logs", "--timestamps", container], stdout=stream,
                    stderr=subprocess.STDOUT, timeout=min(60, remaining),
                )
            except (OSError, subprocess.TimeoutExpired):
                raise LifecycleBlocked("Stopped container log capture failed or timed out") from None
            stream.flush()
            os.fsync(stream.fileno())
            if result.returncode or stream.tell() > 110 * 1024 * 1024:
                raise LifecycleBlocked("Stopped container logs failed or exceed the reviewed rotation bound")
        target.chmod(0o600)


def validate_stop_policy(policy: dict) -> None:
    try:
        stateless = policy.get("schema") == 2
        required = {
            "schema", "binding", "credentials_manifest", "data_root", "data_uuid", "gateway_image_sha",
            "gateway_nonsecret_files", "gateway_restore_evidence_sha", "deadline_seconds",
        }
        if stateless:
            required.add("gateway_recovery_mode")
        if (
            set(policy) != required
            or type(policy["schema"]) is not int or policy["schema"] not in (1, 2)
            or type(policy["deadline_seconds"]) is not int or not 30 <= policy["deadline_seconds"] <= 900
            or any(not re.fullmatch("[0-9a-f]{64}", policy[key]) for key in (
                "gateway_image_sha", "gateway_restore_evidence_sha",
            ))
            or not isinstance(policy["data_uuid"], str) or not re.fullmatch(
                r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", policy["data_uuid"],
            )
            or any(
                not isinstance(policy[key], str) or not Path(policy[key]).is_absolute()
                or ".." in Path(policy[key]).parts or "\x00" in policy[key]
                for key in ("binding", "credentials_manifest", "data_root")
            )
            or not isinstance(policy["gateway_nonsecret_files"], list)
            or (not stateless and not 1 <= len(policy["gateway_nonsecret_files"]) <= 1024)
            or (stateless and (
                policy["gateway_nonsecret_files"] != []
                or policy["gateway_recovery_mode"] != "stateless-cold-login-v1"
            ))
        ):
            raise LifecycleBlocked("Complete reviewed stopped-writer policy required")
        files = policy["gateway_nonsecret_files"]
        if len(set(files)) != len(files) or any(
            not component_name(name).startswith("gateway/tws_settings/") for name in files
        ):
            raise LifecycleBlocked("Exact reviewed non-secret Gateway inventory required")
    except (KeyError, TypeError, ValueError):
        raise LifecycleBlocked("Malformed reviewed stopped-writer policy") from None


def mark_failed(data_root: Path, check_mount=lambda: None) -> None:
    check_mount()
    root = data_root / "deployment"
    if root.resolve() != root.absolute() or not root.is_dir():
        raise LifecycleBlocked("Cannot persist failure on an unverified deployment directory")
    path = root / FAILURE_FILE
    if not path.exists() and not path.is_symlink():
        atomic_write_durable(path, json.dumps({
            "schema": 1, "failed_at": datetime.now(timezone.utc).isoformat(),
            "action": "preserve_history_leave_allocated_no_automatic_resume",
        }).encode())


def stop_and_backup(
    binding: dict, policy: dict, data_root: Path, host, storage, receipts, reader,
    *, clock=lambda: datetime.now(timezone.utc), check_mount=lambda: None, sleep=time.sleep,
    secrets: tuple[str, ...],
) -> str:
    try:
        return _stop_and_backup(
            binding, policy, data_root, host, storage, receipts, reader,
            clock=clock, check_mount=check_mount, sleep=sleep, secrets=secrets,
        )
    except Exception:
        mark_failed(data_root, check_mount)
        raise


def verify_container(document: dict, original: dict, *, stopped: bool) -> None:
    state = document["state"]
    if (
        document["id"] != original["id"] or document["image"] != original["image"]
        or canonical_mounts(document["mounts"]) != canonical_mounts(original["mounts"])
        or document["restart"] != "no"
        or state["StartedAt"] != original["state"]["StartedAt"]
        or state["Running"] is not (not stopped)
        or state.get("Restarting") is not False or state.get("OOMKilled") is not False
        or state.get("Dead") is not False or (stopped and state["ExitCode"] == 137)
    ):
        raise LifecycleBlocked("Original configured container changed, restarted or failed to stop")


def _stop_and_backup(
    binding: dict, policy: dict, data_root: Path, host, storage, receipts, reader,
    *, clock=lambda: datetime.now(timezone.utc), check_mount=lambda: None,
    sleep=time.sleep, secrets: tuple[str, ...],
) -> str:
    """Caller owns the deploy lock; failed steps never reach receipt publication."""
    deadline = time.monotonic() + policy["deadline_seconds"]
    started = clock()
    failure = data_root / "deployment" / FAILURE_FILE
    if failure.exists() or failure.is_symlink():
        raise LifecycleBlocked("Prior failed stop requires explicit operator reconciliation")
    owner = reader()
    runtime_policy = binding["policy"]
    identity = Identity(
        binding["session"], runtime_policy["vm_id"], binding["boot_id"],
        runtime_policy["release_sha"], digest(runtime_policy),
        digest(runtime_policy["calendar"]), owner["generation"], runtime_policy["image_sha"],
    )
    session = SessionManifest(runtime_policy["calendar"], identity.calendar_sha).session_at(started)
    if session is None or not session.eligible or started < session.closes:
        raise LifecycleBlocked("Guarded stop requires a completed eligible exchange session")
    if Path("/proc/sys/kernel/random/boot_id").read_text().strip() != identity.boot_id:
        raise LifecycleBlocked("Actual kernel boot differs from the reviewed stop binding")
    initial = {name: host.inspect(name) for name in (BOT, GATEWAY)}
    if initial[BOT]["image"] != "sha256:" + identity.image_sha or (
        initial[GATEWAY]["image"] != verify_gateway_image(host, policy["gateway_image_sha"])
    ):
        raise LifecycleBlocked("Running bot/Gateway image differs from the reviewed pinned release")
    if not initial[BOT]["readonly"] or "--azure-bootstrap" not in initial[BOT]["command"]:
        raise LifecycleBlocked("Only the prepared immutable Azure application can produce stop evidence")
    expected_mounts = {
        "/app/data": data_root / "data" / "trading-bot",
        "/app/logs": data_root / "logs" / "trading-bot",
        "/run/strategy-lab/deployment": data_root / "deployment",
    }
    for target, source in expected_mounts.items():
        matches = [item for item in initial[BOT]["mounts"] if item["Destination"] == target]
        if len(matches) != 1 or Path(matches[0]["Source"]).resolve() != source:
            raise LifecycleBlocked("Running bot mounts differ from the verified recovery disk")
    gateway_mount = [
        item for item in initial[GATEWAY]["mounts"]
        if item["Destination"] == "/home/ibgateway/tws_settings"
    ]
    if len(gateway_mount) != 1 or Path(gateway_mount[0]["Source"]).resolve() != data_root / "state" / "tws_settings":
        raise LifecycleBlocked("Running Gateway settings are outside the verified data disk")
    chain_path = data_root / "deployment" / f"stop-{identity.sha}.json"
    if chain_path.exists() or chain_path.is_symlink():
        raise LifecycleBlocked("Existing stop evidence cannot authorize another shutdown attempt")

    def check():
        if time.monotonic() >= deadline or clock() < started:
            raise LifecycleBlocked("Guarded stop deadline expired or clock retreated")
        check_mount()
        verify_owner(reader(), identity, clock())

    check()
    for name in (BOT, GATEWAY):
        verify_container(initial[name], initial[name], stopped=False)
    host.stop_bot()
    while host.inspect(BOT)["state"]["Running"]:
        check()
        sleep(.2)
    stopped_bot = host.inspect(BOT)
    verify_container(stopped_bot, initial[BOT], stopped=True)
    if stopped_bot["state"]["ExitCode"] != 0:
        raise LifecycleBlocked("Bot did not exit successfully; Gateway must remain running")
    raw_chain = read_regular_file(chain_path, expected_uid=1000, forbidden_write_bits=0o077)
    chain = strict_document(raw_chain)
    bot_stopped_at = clock()
    verify_application_stop(chain, identity, started, bot_stopped_at)
    checkpoint = storage.read(chain["checkpoint"]["manifest"], MAX_MANIFEST_BYTES)
    if hashlib.sha256(checkpoint).hexdigest() != chain["checkpoint"]["sha256"]:
        raise LifecycleBlocked("Provisional checkpoint conflicts with the actual application chain")
    checkpoint_document = parse_manifest(checkpoint, chain["checkpoint"]["manifest"], checkpoint=True)
    if checkpoint_document["identity"] != asdict(identity):
        raise LifecycleBlocked("Provisional checkpoint belongs to another session")
    prefix = chain["checkpoint"]["manifest"].removesuffix("manifest.json")
    for name, metadata in checkpoint_document["files"].items():
        check()
        if storage.verify(prefix + name, **metadata) is not True:
            raise LifecycleBlocked("Provisional checkpoint is no longer complete")
    check()
    verify_container(host.inspect(GATEWAY), initial[GATEWAY], stopped=False)
    host.stop_gateway()
    verify_container(host.inspect(GATEWAY), initial[GATEWAY], stopped=True)
    gateway_stopped_at = clock()
    # Hold the existing process ownership lock through capture/upload/receipt.
    import fcntl

    descriptor = os.open(
        data_root / "data" / "trading-bot" / ".azure-runtime.lock", os.O_RDWR | os.O_NOFOLLOW,
    )
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def stopped_check():
            check()
            for name in (BOT, GATEWAY):
                verify_container(host.inspect(name), initial[name], stopped=True)

        roots = {
            "data/trading-bot": expected_mounts["/app/data"], "logs/trading-bot": expected_mounts["/app/logs"],
            "deployment": expected_mounts["/run/strategy-lab/deployment"],
            "gateway/tws_settings": data_root / "state" / "tws_settings",
        }
        if policy.get("gateway_recovery_mode") == "stateless-cold-login-v1":
            # Generated settings may contain encrypted credentials. Retain locally, never upload.
            del roots["gateway/tws_settings"]
        with tempfile.TemporaryDirectory(prefix="strategy-lab-final-") as staging:
            databases = {data_root.joinpath(*name.split("/")) for name in chain["databases"]}
            files = snapshot(
                roots, databases, Path(staging), stopped_check,
                gateway_files=set(policy["gateway_nonsecret_files"]),
            )
            for name, expected in chain["databases"].items():
                if name not in files or retained_sqlite_inventory(files[name], None) != expected:
                    raise LifecycleBlocked("Stopped database differs from the actual joined application inventory")
            for container, filename in ((BOT, "trading-bot"), (GATEWAY, "ib-gateway")):
                path = Path(staging) / f"{filename}.jsonl"
                host.logs(container, path)
                files[f"logs/containers/{filename}.jsonl"] = path
            require_nonsecret_files(files, secrets, stopped_check)
            manager = VerifiedRecoverySets(storage, stopped_check)
            manifest = manager.commit(files, identity, clock())
            stopped_check()
            final = manager.verify(manifest)
            raw_manifest = storage.read(manifest, MAX_MANIFEST_BYTES)
            if final["identity"] != asdict(identity) or final["files"][f"deployment/{chain_path.name}"]["sha256"] != hashlib.sha256(raw_chain).hexdigest():
                raise LifecycleBlocked("Final recovery set does not bind the original safe-stop chain")
            issued = clock()
            document = {
                "schema": 1, "identity": asdict(identity), "nonce": uuid.uuid4().hex,
                "application_sha": hashlib.sha256(raw_chain).hexdigest(), "fence": "closed",
                "backup": {"manifest": manifest, "sha256": hashlib.sha256(raw_manifest).hexdigest()},
                "bot_stopped_at": bot_stopped_at.isoformat(), "gateway_stopped_at": gateway_stopped_at.isoformat(),
                "issued_at": issued.isoformat(), "expires_at": (issued + timedelta(minutes=5)).isoformat(),
                "completed_by": (started + timedelta(seconds=policy["deadline_seconds"])).isoformat(),
            }
            stopped_check()
            verify_receipt(document, identity, reader(), clock())
            name = receipts.publish(document)
            stopped_check()
            verify_receipt(document, identity, reader(), clock())
            commit_path = roots["deployment"] / f"receipt-{identity.sha}.json"
            atomic_write_durable(commit_path, json.dumps({
                "schema": 1, "receipt": document, "containers": initial,
                "gateway_restore_evidence_sha": policy["gateway_restore_evidence_sha"],
            }, sort_keys=True, separators=(",", ":")).encode())
            stopped_check()
            verify_receipt(document, identity, reader(), clock())
            return name
    finally:
        os.close(descriptor)


def verify_stopped_receipt(
    document: dict, data_root: Path, host, storage, reader,
    *, clock=lambda: datetime.now(timezone.utc),
) -> dict:
    """B4 must call this read-only guest barrier before ARM, not just parse a Blob."""
    failure = data_root / "deployment" / FAILURE_FILE
    if failure.exists() or failure.is_symlink():
        raise LifecycleBlocked("Failed stop has no deallocation authority")
    identity = Identity(**document["identity"])
    if Path("/proc/sys/kernel/random/boot_id").read_text().strip() != identity.boot_id:
        raise LifecycleBlocked("Receipt no longer belongs to this actual boot")
    path = data_root / "deployment" / f"receipt-{identity.sha}.json"
    committed = strict_document(read_regular_file(path, expected_uid=1000, forbidden_write_bits=0o077))
    if committed.get("schema") != 1 or committed.get("receipt") != document:
        raise LifecycleBlocked("Receipt publication did not complete its local stop barrier")
    verify_receipt(document, identity, reader(), clock())
    for name in (BOT, GATEWAY):
        verify_container(host.inspect(name), committed["containers"][name], stopped=True)
    raw = storage.read(document["backup"]["manifest"], MAX_MANIFEST_BYTES)
    if hashlib.sha256(raw).hexdigest() != document["backup"]["sha256"]:
        raise LifecycleBlocked("Receipt backup changed or is unavailable")
    final = VerifiedRecoverySets(storage).verify(document["backup"]["manifest"])
    if (
        final["identity"] != asdict(identity)
        or final["files"][f"deployment/stop-{identity.sha}.json"]["sha256"] != document["application_sha"]
    ):
        raise LifecycleBlocked("Receipt does not bind the verified original application chain")
    verify_receipt(document, identity, reader(), clock())
    for name in (BOT, GATEWAY):
        verify_container(host.inspect(name), committed["containers"][name], stopped=True)
    if failure.exists() or failure.is_symlink():
        raise LifecycleBlocked("Stop failure appeared during confirmation")
    return {
        "identity_sha": identity.sha, "backup": document["backup"],
        "gateway_sha": digest({
            name: metadata for name, metadata in final["files"].items() if name.startswith("gateway/")
        }),
    }


def main(*, deploy=None, activation=None) -> int:
    deploy = deploy or Path(__file__).resolve().parent
    try:
        if os.name != "posix" or os.getuid() != 1000:
            raise LifecycleBlocked("Reviewed Linux deployment UID required")
        policy = read_reviewed_manifest(Path("/etc/strategy-lab/azure-stop.json"))
        validate_stop_policy(policy)
        binding = read_reviewed_manifest(Path(policy["binding"]))
        data_root = Path(policy["data_root"])
        from install_azure_host import HOST_ACTIVATION, HOST_ACTIVATION_STATE, verify_activated_binding

        if activation is not None:
            verify_activated_binding(activation, binding, policy)
        elif os.path.lexists(HOST_ACTIVATION) or os.path.lexists(HOST_ACTIVATION_STATE):
            raise LifecycleBlocked("Activated host requires the exact installed unprivileged stop launcher")

        def mount_check():
            verify_data_mount(data_root, policy["data_uuid"])
            verify_deploy_links(deploy, data_root)
            log = deploy / "deploys.log"
            if not log.is_symlink() or log.resolve() != data_root / "deployment" / "deploys.log":
                raise LifecycleBlocked("Required deployment history is outside the recovery disk")

        mount_check()
        mount_verified = True
        evidence = read_reviewed_manifest(Path("/etc/strategy-lab/gateway-restore-evidence.json"))
        if policy.get("gateway_recovery_mode") == "stateless-cold-login-v1":
            from azure_commission import validate_stateless_evidence, gateway_config_sha

            base = json.loads(DockerHost(deploy, time.monotonic() + 30).run([
                "compose", "-f", str(deploy / "docker-compose.paper.yml"),
                "-f", str(deploy / "docker-compose.azure.yml"), "config", "--format", "json",
            ]))
            validate_stateless_evidence(
                evidence, binding["policy"], read_reviewed_manifest(Path(policy["credentials_manifest"])),
                gateway_config_sha(base), policy,
            )
        elif (
            set(evidence) != {"schema", "image_sha", "files", "cold_login_restored", "credentials_excluded"}
            or type(evidence["schema"]) is not int or evidence["schema"] != 1
            or evidence["image_sha"] != policy["gateway_image_sha"]
            or evidence["files"] != policy["gateway_nonsecret_files"]
            or evidence["cold_login_restored"] is not True or evidence["credentials_excluded"] is not True
            or digest(evidence) != policy["gateway_restore_evidence_sha"]
        ):
            raise LifecycleBlocked("Pinned Gateway non-secret classification and commissioned restore evidence required")
        evidence_path = data_root / "deployment" / "gateway-restore-evidence.json"
        evidence_bytes = json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()
        if evidence_path.exists():
            if read_regular_file(evidence_path, expected_uid=1000, forbidden_write_bits=0o077) != evidence_bytes:
                raise LifecycleBlocked("Recorded Gateway restore evidence requires operator reconciliation")
        elif "--verify-receipt" not in sys.argv:
            atomic_write_durable(evidence_path, evidence_bytes)
        else:
            raise LifecycleBlocked("Original commissioned Gateway restore evidence is missing")
        release = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=deploy, capture_output=True, text=True, timeout=10,
        )
        expected_release = Path(activation["release"]).name if activation is not None else binding["policy"]["release_sha"]
        if release.returncode or release.stdout.strip() != expected_release:
            raise LifecycleBlocked("Host checkout differs from the reviewed running release")
        storage = AzureRecoveryStorage(binding["policy"]["storage"])
        receipts = AzureStopReceipts(binding["policy"]["storage"])
        reader = AzureOwnerReader(binding["policy"]["storage"])

        def read_owner():
            owner = reader._read()
            if activation is not None:
                verify_activated_binding(activation, binding, policy, owner)
            return owner

        try:
            host = DockerHost(deploy, time.monotonic() + policy["deadline_seconds"])
            if len(sys.argv) == 3 and sys.argv[1] == "--verify-receipt":
                document = receipts.read(sys.argv[2])
                mount_check()
                evidence = verify_stopped_receipt(document, data_root, host, storage, read_owner)
                mount_check()
                print("SL_STOP_CONFIRMED " + json.dumps(evidence, sort_keys=True, separators=(",", ":")))
                print("Guarded Azure stop confirmation verified. No ARM operation requested.")
            elif len(sys.argv) == 1:
                credentials = read_reviewed_manifest(Path(policy["credentials_manifest"]))
                validate_manifest(credentials)
                values = fetch_versions(credentials, datetime.now(timezone.utc))
                values.require_active(datetime.now(timezone.utc))
                name = stop_and_backup(
                    binding, policy, data_root, host, storage, receipts, read_owner, check_mount=mount_check,
                    secrets=tuple(values[key] for key in (
                        "ib-username", "ib-password", "supabase-service-key", "discord-webhook", "metrics-anon-key",
                    )),
                )
                print("SL_STOP_RECEIPT " + json.dumps({"name": name}, separators=(",", ":")))
                print("Guarded stop and final backup verified; ARM deallocation is separate.")
            else:
                raise LifecycleBlocked("Only reviewed stop or exact receipt confirmation is supported")
        finally:
            storage.close()
            receipts.close()
        return 0
    except Exception as error:
        if locals().get("mount_verified") is True and "--verify-receipt" not in sys.argv:
            try:
                mark_failed(data_root, mount_check)
            except Exception:
                print("Durable stop-failure marker could not be written; guest confirmation remains required.", file=sys.stderr)
        # No SDK/process error bodies, paths, credentials or log records escape.
        print(
            f"Guarded Azure stop failed ({type(error).__name__}); no deallocation authority. "
            "Preserve history, alert the operator, leave allocated and do not automatically resume.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
