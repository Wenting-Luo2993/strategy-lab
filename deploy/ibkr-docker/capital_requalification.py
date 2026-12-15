"""Root-selected, stopped-history policy qualification; never an entry grant."""

import hashlib
import json
import re
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, SessionManifest, aware, digest
from vibe.trading_bot.core.recovery_sets import MAX_MANIFEST_BYTES, VerifiedRecoverySets, file_digest, parse_manifest
from vibe.trading_bot.core.shutdown_receipt import strict_document, verify_application_stop
from vibe.trading_bot.core.shutdown_snapshot import tree_files
from vibe.trading_bot.core.durable_files import read_regular_file


POLICY = Path("/etc/strategy-lab/azure-capital-requalification.json")
CAPITAL_FIELDS = {
    "capital_policy_v2_enabled", "capital_profile", "capital_fraction", "funding_policy",
}


def validate_transition(document, commission, owner, now):
    """Full runtime/settings hashes remain exact; enumerate the only allowed deltas."""
    fields = {
        "schema", "attempt_id", "expires_at", "source_runtime", "target_runtime",
        "source_settings", "target_settings", "source_owner", "recovery",
        "target_session", "history_sha", "stopped_history_reviewed",
    }
    if (
        set(document) != fields or type(document["schema"]) is not int or document["schema"] != 1
        or document["stopped_history_reviewed"] is not True
        or document["attempt_id"] != commission["attempt_id"]
        or document["expires_at"] != commission["expires_at"]
        or not now < aware(datetime.fromisoformat(document["expires_at"])) <= now + timedelta(minutes=15)
        or re.fullmatch("[0-9a-f]{64}", document["history_sha"]) is None
    ):
        raise LifecycleBlocked("Exact bounded root-reviewed capital transition required")
    source, target = document["source_runtime"], document["target_runtime"]
    expected_runtime = {
        "schema", "storage", "vm_id", "data_uuid", "release_sha",
        "image_sha", "settings_sha", "ruleset_sha", "calendar",
    }
    if set(source) != expected_runtime or set(target) != expected_runtime:
        raise LifecycleBlocked("Complete source and target runtime identities required")
    if any(source[key] != target[key] for key in expected_runtime - {"release_sha", "image_sha", "settings_sha"}):
        raise LifecycleBlocked("Capital transition cannot change host, calendar, universe or ruleset")
    if any(target[key] != commission[other] for key, other in (
        ("release_sha", "release_sha"), ("image_sha", "bot_image_sha"), ("storage", "storage"),
        ("vm_id", "vm_id"), ("data_uuid", "data_uuid"),
    )):
        raise LifecycleBlocked("Target qualification differs from root-reviewed runtime")
    old, new = document["source_settings"], document["target_settings"]
    if digest(old) != source["settings_sha"] or digest(new) != target["settings_sha"]:
        raise LifecycleBlocked("Complete source/target settings hash mismatch")
    if set(old) != set(new) or any(old[key] != new[key] for key in old if key != "broker"):
        raise LifecycleBlocked("Only the reviewed capital-policy selection may change")
    old_broker, new_broker = old["broker"], new["broker"]
    if (set(old_broker) ^ set(new_broker)) - CAPITAL_FIELDS or any(
        old_broker[key] != new_broker[key]
        for key in old_broker.keys() & new_broker.keys()
        if key not in CAPITAL_FIELDS | {"observed_cad_acceptance"}
    ):
        raise LifecycleBlocked("Capital transition cannot replace account, credentials or broker controls")
    previous_acceptance = old_broker.get("observed_cad_acceptance")
    acceptance = new_broker.get("observed_cad_acceptance")
    if previous_acceptance is not None or acceptance is not None:
        if (
            not isinstance(previous_acceptance, dict) or not isinstance(acceptance, dict)
            or set(previous_acceptance) != set(acceptance)
            or any(previous_acceptance[key] != acceptance[key] for key in ("account_id", "policy"))
            or acceptance["session_date"] != document["target_session"]
            or not aware(datetime.fromisoformat(acceptance["accepted_at"])) <= now
            < aware(datetime.fromisoformat(acceptance["expires_at"]))
        ):
            raise LifecycleBlocked("Fresh same-policy target-session CAD acceptance required")
    # observed_at is added by the authenticated read, not part of cloud owner.json.
    actual_owner = {key: value for key, value in owner.items() if key != "observed_at"}
    if (
        actual_owner != document["source_owner"] or owner.get("schema") != 1
        or owner.get("paused") is not True or owner.get("armed") is not False
        or owner.get("owner_vm") != source["vm_id"]
        or owner.get("release_sha") != source["release_sha"]
        or owner.get("config_sha") != digest(source)
        or owner.get("image_sha") != source["image_sha"]
        or owner.get("calendar_sha") != digest(source["calendar"])
        or owner.get("recovery") != document["recovery"]
    ):
        raise LifecycleBlocked("Exact paused unarmed predecessor owner/recovery required")
    target_session = SessionManifest(target["calendar"], digest(target["calendar"])).sessions.get(document["target_session"])
    if (
        target_session is None or not target_session.eligible or now >= target_session.opens
        or target_session.day <= owner.get("admission", {}).get("session", "9999")
    ):
        raise LifecycleBlocked("Fresh later pre-open session required; no same-session policy switch")


class Transition:
    def __init__(self, document, commission, root, host, reader, storage):
        self.document, self.commission = document, commission
        self.root, self.host, self.reader, self.storage = root, host, reader, storage
        self.original_containers = None

    def history(self):
        from azure_resume import roots

        entries = tree_files(roots(self.root), lambda: None)
        return digest({name: {"size": size, "sha256": checksum}
                       for name, path in entries.items()
                       for size, checksum in [file_digest(path, lambda: None)]})

    def check(self):
        from azure_stop import BOT, GATEWAY, verify_container

        now = datetime.now(timezone.utc)
        validate_transition(self.document, self.commission, self.reader._read(), now)
        if self.history() != self.document["history_sha"]:
            raise LifecycleBlocked("Stopped trading history changed during requalification")
        for name in (BOT, GATEWAY):
            current = self.host.inspect(name)
            if self.original_containers is None:
                raise LifecycleBlocked("Verified predecessor stop has not been loaded")
            verify_container(current, self.original_containers[name], stopped=True)

    def prepare(self):
        recovery = self.document["recovery"]
        raw = self.storage.read(recovery["manifest"], MAX_MANIFEST_BYTES)
        if hashlib.sha256(raw).hexdigest() != recovery["sha256"]:
            raise LifecycleBlocked("Adopted predecessor recovery checksum mismatch")
        manifest = parse_manifest(raw, recovery["manifest"])
        identity = Identity(**manifest["identity"])
        source = self.document["source_runtime"]
        if (
            identity.config_sha != digest(source) or identity.release_sha != source["release_sha"]
            or identity.image_sha != source["image_sha"] or identity.vm_id != source["vm_id"]
            or identity.calendar_sha != digest(source["calendar"])
            or identity.session >= self.document["target_session"]
            or VerifiedRecoverySets(self.storage).verify(recovery["manifest"]) != manifest
        ):
            raise LifecycleBlocked("Complete exact predecessor recovery verification required")
        deployment = self.root / "deployment"
        if (deployment / "azure-stop-failed.json").exists() or (self.root / "runtime" / "resume-failed.json").exists():
            raise LifecycleBlocked("Unreconciled lifecycle failure blocks policy transition")
        commit = strict_document(read_regular_file(
            deployment / f"receipt-{identity.sha}.json", expected_uid=1000, forbidden_write_bits=0o077,
        ))
        receipt = commit["receipt"]
        chain_path = deployment / f"stop-{identity.sha}.json"
        chain = read_regular_file(chain_path, expected_uid=1000, forbidden_write_bits=0o077)
        if (
            receipt["identity"] != asdict(identity) or receipt["backup"] != recovery
            or receipt["application_sha"] != hashlib.sha256(chain).hexdigest()
            or manifest["files"].get("deployment/" + chain_path.name, {}).get("sha256") != receipt["application_sha"]
        ):
            raise LifecycleBlocked("Original completed stop and full backup chain required")
        application = strict_document(chain)
        verify_application_stop(
            application, identity, aware(datetime.fromisoformat(application["broker"]["observed_at"])),
            aware(datetime.fromisoformat(receipt["bot_stopped_at"])),
        )
        # The old receipt is historical evidence only. Fresh root transition
        # authority, authenticated owner and stopped-writer checks authorize this probe.
        self.original_containers = commit["containers"]
        from azure_stop import BOT

        if self.original_containers[BOT]["image"] != "sha256:" + source["image_sha"]:
            raise LifecycleBlocked("Original stopped bot differs from authenticated predecessor runtime")
        self.check()

    def require_target(self, evidence):
        self.check()
        if evidence["runtime_policy"] != self.document["target_runtime"]:
            raise LifecycleBlocked("Actual cold-login proof differs from complete target runtime/settings")


def main():
    from azure_commission import _commission, validate_policy, DEPLOY, POLICY as FIRST_POLICY
    from azure_runtime import read_reviewed_manifest, verify_data_mount, verify_deploy_links
    from azure_stop import DockerHost
    from vibe.trading_bot.core.azure_coordination import AzureOwnerReader
    from vibe.trading_bot.storage.sync import AzureRecoveryStorage
    import os
    import sys
    import time

    if sys.platform != "linux" or os.getuid() != 0 or os.path.lexists(FIRST_POLICY):
        raise LifecycleBlocked("Exclusive installed root transition route required")
    document = read_reviewed_manifest(POLICY)
    if set(document) != {"commission", "transition"}:
        raise LifecycleBlocked("Fixed reviewed requalification policy required")
    commission, authorization = document["commission"], document["transition"]
    validate_policy(commission, datetime.now(timezone.utc))
    root = Path(commission["data_root"])
    verify_data_mount(root, commission["data_uuid"])
    verify_deploy_links(DEPLOY, root)
    host = DockerHost(Path("/opt/strategy-lab/deploy/ibkr-docker"), time.monotonic() + 900)
    storage = AzureRecoveryStorage(commission["storage"])
    try:
        transition = Transition(
            authorization, commission, root, host, AzureOwnerReader(commission["storage"]), storage,
        )
        transition.prepare()
        _commission(commission, transition)
    finally:
        storage.close()
