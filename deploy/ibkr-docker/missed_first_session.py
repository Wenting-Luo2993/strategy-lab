"""Root-only, one-use rollover of an unused first-ever operator grant.

The installed bot and daily helper remain at the exact supported predecessor.
This sidecar never starts the trading application or manufactures a stop receipt.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import stat
import sys
import time
from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from docker_identity import canonical_container_inspect
from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, SessionManifest, aware, digest
from vibe.trading_bot.core.first_install import create_once, validate_first_install
from vibe.trading_bot.core.shutdown_receipt import strict_document

PREDECESSOR = "83aae1f7592e6973680a41ef103aba9bd670d862"
POLICY = Path("/etc/strategy-lab/azure-missed-first-session.json")
APPROVAL = Path("/etc/strategy-lab/azure-missed-first-session-adoption.json")
CONTROL = Path("/var/lib/strategy-lab-first-session-rollovers")
ABORT = Path("/usr/local/sbin/strategy-lab-first-session-rollover-abort")
DAILY = Path("/etc/strategy-lab/azure-daily.json")
STOP = Path("/etc/strategy-lab/azure-stop.json")
EVIDENCE = Path("/etc/strategy-lab/gateway-restore-evidence.json")
READABLE = Path("/etc/strategy-lab/azure-credentials-readable.json")
HYDRATION = Path("/etc/strategy-lab/azure-rollover-hydration.json")
PREPARATION = Path("/var/lib/strategy-lab-session-preparation")
COMMISSION_BASE = Path("/var/lib/strategy-lab-commission")
BOOTSTRAP = Path("/run/strategy-lab/bootstrap.json")
ROOT_INTENT_MAX_BYTES = 1024 * 1024


def raw(document):
    return json.dumps(document, sort_keys=True, allow_nan=False).encode()


def read_root_intent(path, *, review_sha):
    """Read the full review plus original-file snapshots, not a credential manifest."""
    from azure_runtime import strict_json
    from install_azure_host import root_path

    root_path(path, mode=0o600)
    before = path.lstat()
    if not 0 < before.st_size <= ROOT_INTENT_MAX_BYTES:
        raise LifecycleBlocked("Root qualification intent exceeds its bound")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode) or opened.st_uid != 0 or opened.st_nlink != 1
                or stat.S_IMODE(opened.st_mode) != 0o600 or opened.st_size != before.st_size):
            raise LifecycleBlocked("Exact private root qualification intent required")
        body = stream.read(ROOT_INTENT_MAX_BYTES + 1)
        finished = os.fstat(stream.fileno())
    current = path.lstat()

    def identity(row):
        return (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns,
                row.st_mode, row.st_uid, row.st_gid, row.st_nlink)

    if (path.resolve() != path or len(body) != before.st_size
            or any(identity(row) != identity(before) for row in (opened, finished, current))):
        raise LifecycleBlocked("Root qualification intent changed during readback")
    document = strict_json(body.decode("utf-8"))
    if (set(document) != {"schema", "review", "originals"}
            or type(document["schema"]) is not int or document["schema"] != 1
            or not isinstance(document["review"], dict) or not isinstance(document["originals"], dict)
            or any(not isinstance(value, str) for value in document["originals"].values())):
        raise LifecycleBlocked("Exact root qualification intent writer contract required")
    files = document["review"].get("files")
    if (digest(document["review"]) != review_sha or not isinstance(files, dict)
            or set(document["originals"]) != set(files)
            or any(hashlib.sha256(document["originals"][name].encode("utf-8")).hexdigest() != checksum
                   for name, checksum in files.items())):
        raise LifecycleBlocked("Root qualification intent review or original bytes changed")
    return document


def acceptance_template(document):
    result = {key: value for key, value in document.items() if key != "account_id"}
    for key in ("accepted_at", "expires_at"):
        result[key] = aware(datetime.fromisoformat(result[key])).astimezone(timezone.utc).isoformat()
    return result


def read_source_credentials(daily):
    """Keep the original readable copy; only its historical acceptance dates may differ."""
    from azure_runtime import CAD_ACCEPTANCE_KEY, read_reviewed_manifest, strict_json, validate_manifest

    authoritative = read_reviewed_manifest(Path(daily["credentials_manifest"]))
    readable = read_reviewed_manifest(READABLE)
    remaining = []
    for manifest in (authoritative, readable):
        validate_manifest(manifest)
        if CAD_ACCEPTANCE_KEY not in manifest["config"]:
            raise LifecycleBlocked("Complete original dated CAD acceptance metadata required")
        template = strict_json(manifest["config"][CAD_ACCEPTANCE_KEY])
        try:
            session = date.fromisoformat(template["session_date"])
            accepted = aware(datetime.fromisoformat(template["accepted_at"]))
            expires = aware(datetime.fromisoformat(template["expires_at"]))
        except (TypeError, ValueError):
            raise LifecycleBlocked("Canonical historical CAD acceptance dates required") from None
        if (template["policy"] != "SUPERVISED_PAPER_OBSERVED_CAD_V1_UNBOUNDED_MARK_ERROR"
                or session.isoformat() != template["session_date"] or accepted >= expires):
            raise LifecycleBlocked("Original supervised-paper CAD acceptance policy and valid dates required")
        body = copy.deepcopy(manifest)
        body["config"].pop(CAD_ACCEPTANCE_KEY)
        remaining.append(body)
    if remaining[0] != remaining[1]:
        raise LifecycleBlocked("Original readable metadata may differ only in the three CAD acceptance dates")
    return authoritative


def next_preparable_session(calendar, original_day, now):
    """First later eligible session whose original 08:30 qualification fence is still open."""
    return next((row for day, row in sorted(calendar.sessions.items())
                 if day > original_day and row is not None and row.eligible
                 and now < row.opens - timedelta(hours=1)), None)


PROBE_PREFIX = "commissioning/nontrading-20261208-04450e1e2b3e88dd5433491e/"
PROBE_SOURCE = "053ce752f1a0ef21d15436724a46e71013ab3ce0"
PROBE_PROFILE = "nontrading053-20261208-v1"
# Inward microsecond bounds of the original 100ns-resolution operation interval.
PROBE_START = datetime.fromisoformat("2026-12-08T21:19:14.790666+00:00")
PROBE_END = datetime.fromisoformat("2026-12-08T21:25:38.408449+00:00")


def validate_preparation(document):
    if document is None:
        return
    if (not isinstance(document, dict)
            or type(document.get("schema")) is not int
            or (document["schema"], frozenset(document)) not in (
                (1, frozenset({"schema", "previous_retirement_sha256", "artifacts"})),
                (2, frozenset({"schema", "previous_retirement_sha256", "artifacts", "history"})))
            or (document["previous_retirement_sha256"] is not None and re.fullmatch(
                "[0-9a-f]{64}", document["previous_retirement_sha256"]) is None)):
        raise LifecycleBlocked("Exact explicit preparation lineage required")
    if document["schema"] == 2:
        from first_session_closure import validate_history

        validate_history(document["history"])
        if document["previous_retirement_sha256"] is None:
            raise LifecycleBlocked("Derived history requires an exact completed predecessor")
    artifacts = document["artifacts"]
    if (not isinstance(artifacts, dict)
            or set(artifacts) != {"schema", "profile", "receipts", "backups"}
            or type(artifacts["schema"]) is not int or artifacts["schema"] != 1
            or artifacts["profile"] != PROBE_PROFILE):
        raise LifecycleBlocked("Exact historical nontrading probe profile required")
    if (not isinstance(artifacts["receipts"], list) or not isinstance(artifacts["backups"], list)
            or len(artifacts["receipts"]) != len(artifacts["backups"])):
        raise LifecycleBlocked("Original paired probe inventory required")
    for container in ("receipts", "backups"):
        rows = artifacts[container]
        if not isinstance(rows, list) or len(rows) > 1:
            raise LifecycleBlocked("Only the exact original finite commissioning probes are supported")
        for row in rows:
            if (not isinstance(row, dict)
                    or set(row) != {"name", "etag", "version_id", "size", "sha256"}
                    or not isinstance(row["name"], str)
                    or row["name"] != PROBE_PREFIX + "probe.json"
                    or not isinstance(row["etag"], str) or not 1 <= len(row["etag"]) <= 128
                    or (row["version_id"] is not None
                        and (not isinstance(row["version_id"], str) or not 1 <= len(row["version_id"]) <= 128))
                    or type(row["size"]) is not int or not 1 <= row["size"] <= 1024
                    or re.fullmatch("[0-9a-f]{64}", row["sha256"]) is None):
                raise LifecycleBlocked("Exact bounded nonsecret commissioning probe binding required")


def observe_probe_pair(receipts, backups, *, review_artifact=None, retained=None):
    """Authenticate only the two known original nonsecret objects, using the VM's existing MI."""
    from azure.core import MatchConditions
    from vibe.trading_bot.core.shutdown_receipt import strict_document

    baseline = {"schema": 1, "profile": PROBE_PROFILE, "receipts": [], "backups": []}
    bodies = []
    retained = retained or {}
    if retained:
        from first_session_closure import verify_bound

        verify_bound(receipts, retained)

    def inventory(client, allowed):
        names = set()
        for entry in client.list_blobs(timeout=10):
            if entry.name not in allowed or entry.name in names:
                raise LifecycleBlocked("Unknown or daily recovery artifacts exclude unused-first preparation")
            names.add(entry.name)
        return names

    for name, client in (("receipts", receipts), ("backups", backups)):
        allowed = {PROBE_PREFIX + "probe.json"}
        if name == "receipts" and review_artifact is not None:
            allowed.add(review_artifact)
        if name == "receipts":
            allowed.update(retained)
        names = inventory(client, allowed)
        if name == "receipts":
            if not set(retained) <= names:
                raise LifecycleBlocked("Retained closed encrypted review missing")
            names -= set(retained)
        if name == "receipts" and review_artifact is not None:
            if review_artifact not in names:
                raise LifecycleBlocked("Exact current encrypted review artifact missing")
            names.remove(review_artifact)
        if not names:
            bodies.append(None)
            continue
        if names != {PROBE_PREFIX + "probe.json"}:
            raise LifecycleBlocked("Unknown or daily recovery artifacts exclude unused-first preparation")
        blob = client.get_blob_client(PROBE_PREFIX + "probe.json")
        before = blob.get_blob_properties(timeout=10)
        if (type(before.size) is not int or not 1 <= before.size <= 1024
                or not PROBE_START <= aware(before.creation_time) <= aware(before.last_modified) <= PROBE_END):
            raise LifecycleBlocked("Original bounded December8 probe metadata required")
        body = blob.download_blob(offset=0, length=1025, timeout=10,
                                  etag=before.etag, match_condition=MatchConditions.IfNotModified).readall()
        after = blob.get_blob_properties(timeout=10)
        payload = strict_document(body)
        if (len(body) != before.size or set(payload) != {"schema", "kind", "release_sha", "prefix", "utc"}
                or type(payload["schema"]) is not int or payload["schema"] != 1
                or payload["kind"] != "non-trading-identity-probe" or payload["release_sha"] != PROBE_SOURCE
                or payload["prefix"] != PROBE_PREFIX
                or not PROBE_START <= aware(datetime.fromisoformat(payload["utc"])) <= PROBE_END
                or body != json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
                or (after.etag, after.size, after.version_id, after.creation_time, after.last_modified)
                != (before.etag, before.size, before.version_id, before.creation_time, before.last_modified)):
            raise LifecycleBlocked("Original canonical nontrading probe changed")
        expected = names | ({review_artifact} if name == "receipts" and review_artifact else set())
        if name == "receipts":
            expected |= set(retained)
        if inventory(client, expected) != expected:
            raise LifecycleBlocked("Probe inventory changed during authentication")
        baseline[name] = [{"name": PROBE_PREFIX + "probe.json", "etag": before.etag,
                           "version_id": before.version_id, "size": before.size,
                           "sha256": hashlib.sha256(body).hexdigest()}]
        bodies.append(body)
    if bodies[0] != bodies[1]:
        raise LifecycleBlocked("The original paired commissioning probes must have identical bytes")
    for name, client in (("receipts", receipts), ("backups", backups)):
        expected = {row["name"] for row in baseline[name]}
        if name == "receipts" and review_artifact is not None:
            expected.add(review_artifact)
        if name == "receipts":
            expected.update(retained)
        if inventory(client, expected) != expected:
            raise LifecycleBlocked("Complete probe inventory changed during authentication")
        for row in baseline[name]:
            properties = client.get_blob_client(row["name"]).get_blob_properties(timeout=10)
            if (properties.etag, properties.version_id, properties.size) != (
                row["etag"], row["version_id"], row["size"],
            ):
                raise LifecycleBlocked("Probe identity changed during paired authentication")
    if retained:
        verify_bound(receipts, retained)
    return baseline


def verify_preparation_artifacts(selection, receipts, backups, *, review_artifact=None):
    """A reviewed historical exact object is not a blanket namespace exemption."""
    preparation = selection.get("preparation")
    validate_preparation(preparation)
    baseline = preparation["artifacts"] if preparation else {"schema": 1, "profile": PROBE_PROFILE,
                                                           "receipts": [], "backups": []}
    from first_session_closure import history

    actual = observe_probe_pair(receipts, backups, review_artifact=review_artifact,
                                retained=history(selection)["receipts"])
    if actual != baseline:
        raise LifecycleBlocked("Exact root-reviewed historical probe bindings changed")


def retirement_history():
    """Validate the complete immutable chain; an interrupted retirement never disappears."""
    from azure_runtime import read_reviewed_manifest
    from install_azure_host import root_path

    directory = CONTROL / "retirements"
    if not os.path.lexists(directory):
        return None, {}
    root_path(directory, directory=True, mode=0o700)
    records, predecessors = {}, {}
    for path in directory.iterdir():
        root_path(path, directory=True, mode=0o700)
        if re.fullmatch("[0-9a-f]{32}", path.name) is None:
            raise LifecycleBlocked("Exact immutable retirement attempt ID required")
        if (path / "intent.json").is_file() and read_reviewed_manifest(path / "intent.json").get("schema") in (2, 3):
            from first_session_closure import read_closed

            checksum, record = read_closed(path)
            records[checksum] = record
            predecessors[checksum] = (record["input"].get("preparation") or {}).get("previous_retirement_sha256")
            continue
        if (re.fullmatch("[0-9a-f]{32}", path.name) is None
                or {p.name for p in path.iterdir()} != {
                    "input.json", "failure-evidence.bin", "intent.json", "closed.json",
                }):
            raise LifecycleBlocked("Partial or unknown preparation retirement; no replay or successor")
        for name in ("input.json", "failure-evidence.bin", "intent.json", "closed.json"):
            root_path(path / name, mode=0o600)
        body = (path / "input.json").read_bytes()
        original = read_reviewed_manifest(path / "input.json")
        intent = read_reviewed_manifest(path / "intent.json")
        closed = read_reviewed_manifest(path / "closed.json")
        if (set(intent) != {"schema", "review", "input_sha256", "snapshot", "started_at"}
                or type(intent["schema"]) is not int or intent["schema"] != 1
                or intent["input_sha256"] != hashlib.sha256(body).hexdigest()
                or original["attempt_id"] != path.name
                or intent["snapshot"]["input_sha256"] != intent["input_sha256"]
                or intent["review"]["attempt_id"] != path.name
                or intent["review"]["snapshot_sha256"] != digest(intent["snapshot"])
                or intent["review"]["failure_observed_before_derivation"] is not True
                or set(closed) != {"schema", "intent_sha256", "closed_at"}
                or type(closed["schema"]) is not int or closed["schema"] != 1
                or closed["intent_sha256"] != digest(intent)):
            raise LifecycleBlocked("Original authenticated preparation retirement changed")
        review = intent["review"]
        started = aware(datetime.fromisoformat(intent["started_at"]))
        expires = aware(datetime.fromisoformat(review["expires_at"]))
        if (set(review) != {"schema", "attempt_id", "helper_release", "expires_at", "snapshot_sha256",
                            "failure_evidence_sha256", "failure_observed_before_derivation"}
                or type(review["schema"]) is not int or review["schema"] != 1
                or re.fullmatch("[0-9a-f]{64}", review["failure_evidence_sha256"]) is None
                or hashlib.sha256((path / "failure-evidence.bin").read_bytes()).hexdigest()
                != review["failure_evidence_sha256"]
                or re.fullmatch("[0-9a-f]{40}", review["helper_release"]) is None
                or review["helper_release"] != intent["snapshot"]["release"]
                or not aware(datetime.fromisoformat(original["expires_at"])) <= started
                or not started <= aware(datetime.fromisoformat(closed["closed_at"])) < expires
                or not started < expires <= started + timedelta(minutes=10)):
            raise LifecycleBlocked("Exact historical finite retirement authority required")
        validate_preparation(original.get("preparation"))
        checksum = digest({"input_sha256": intent["input_sha256"], "intent": intent, "closed": closed})
        records[checksum] = {"input": original, "intent": intent, "snapshot": intent["snapshot"]}
        predecessors[checksum] = (original.get("preparation") or {}).get("previous_retirement_sha256")
    if not records:
        raise LifecycleBlocked("Empty uncommitted retirement directory is not an unused installation")
    heads = set(records) - {p for p in predecessors.values() if p is not None}
    if len(heads) != 1 or len(set(predecessors.values())) != len(predecessors):
        raise LifecycleBlocked("Preparation retirement history is branched or ambiguous")
    head = next(iter(heads))
    seen, node = set(), head
    while node is not None:
        if node not in records or node in seen:
            raise LifecycleBlocked("Preparation retirement predecessor is missing or cyclic")
        seen.add(node)
        node = predecessors[node]
    if seen != set(records):
        raise LifecycleBlocked("Disconnected preparation retirement history")
    return head, records


def verify_retirement_link(document):
    head, records = retirement_history()
    preparation = document.get("preparation")
    validate_preparation(preparation)
    predecessor = preparation["previous_retirement_sha256"] if preparation else None
    if predecessor != head or any(row["input"]["attempt_id"] == document["attempt_id"] for row in records.values()):
        raise LifecycleBlocked("Explicit fresh selection must link the exact closed predecessor, never replay it")
    if head is not None:
        original = records[head]["input"]
        snapshot = records[head]["snapshot"]
        from first_session_closure import history, verify_local

        retained = history(document)
        if retained != snapshot.get("history", {"control": {}, "receipts": {}, "local": {}, "settings": []}):
            raise LifecycleBlocked("Exact complete closed derived history must be retained")
        verify_local(retained)
        if (any(document["target_grant"] == row["input"]["target_grant"] for row in records.values())
                or any(document[key] != original[key] for key in (
                    "previous_tree_sha256", "previous_lock_sha256", "controller_policy_path",
                ) if key in document)
                or aware(datetime.fromisoformat(document["expires_at"]))
                <= aware(datetime.fromisoformat(original["expires_at"]))):
            raise LifecycleBlocked("A retired preparation grant/deadline cannot be reused or extended")
        if "source_runtime" in document and (
            digest(document["source_runtime"]) != snapshot["source_runtime_sha256"]
            or digest(document["source_owner"]) != snapshot["owner_sha256"]
        ):
            raise LifecycleBlocked("Retirement cannot authorize changed original runtime or genesis owner")
    return records[head]["snapshot"] if head is not None else None


def validate_selection(document, now):
    fields = {
        "schema", "attempt_id", "expires_at", "helper_release", "previous_tree_sha256",
        "previous_lock_sha256", "source_runtime", "target_runtime", "source_settings",
        "target_settings", "source_owner", "target_session", "target_grant",
    }
    if (
        set(document) not in (fields, fields | {"preparation"})
        or type(document["schema"]) is not int or document["schema"] != 1
        or any(re.fullmatch("[0-9a-f]{32}", document[key]) is None
               for key in ("attempt_id", "target_grant"))
        or re.fullmatch("[0-9a-f]{40}", document["helper_release"]) is None
        or document["helper_release"] == PREDECESSOR
        or any(re.fullmatch("[0-9a-f]{64}", document[key]) is None
               for key in ("previous_tree_sha256", "previous_lock_sha256"))
        or not now < aware(datetime.fromisoformat(document["expires_at"])) <= now + timedelta(minutes=15)
    ):
        raise LifecycleBlocked("Exact bounded unused-first-session selection required")
    validate_preparation(document.get("preparation"))
    source, target = document["source_runtime"], document["target_runtime"]
    from azure_controller import validate_policy

    for runtime in (source, target):
        validate_policy({"schema": 1, "storage": runtime["storage"], "runtime_policy": runtime, "job_seconds": 600})
    if (
        source["release_sha"] != PREDECESSOR or set(source) != set(target)
        or any(source[key] != target[key] for key in source if key != "settings_sha")
    ):
        raise LifecycleBlocked("Rollover cannot change installed source, image, host, calendar or ruleset")
    old, new = copy.deepcopy(document["source_settings"]), copy.deepcopy(document["target_settings"])
    if digest(old) != source["settings_sha"] or digest(new) != target["settings_sha"]:
        raise LifecycleBlocked("Complete settings hashes required; no digest exclusions")
    previous = old["broker"].pop("observed_cad_acceptance")
    acceptance = new["broker"].pop("observed_cad_acceptance")
    if (
        old != new or not isinstance(previous, dict) or not isinstance(acceptance, dict)
        or set(previous) != {"account_id", "policy", "session_date", "accepted_at", "expires_at"}
        or set(previous) != set(acceptance)
        or any(previous[key] != acceptance[key] for key in ("account_id", "policy"))
        or acceptance["session_date"] != document["target_session"]
        or not aware(datetime.fromisoformat(previous["accepted_at"]))
        < aware(datetime.fromisoformat(acceptance["accepted_at"])) <= now
        < aware(datetime.fromisoformat(acceptance["expires_at"]))
    ):
        raise LifecycleBlocked("Only fresh explicit same-account same-policy dated CAD acceptance may change")
    owner = document["source_owner"]
    if (
        set(owner) != {
            "schema", "owner_vm", "generation", "release_sha", "image_sha", "config_sha",
            "calendar_sha", "armed", "paused", "recovery", "gateway_sha", "admission", "first_install",
        }
        or owner["generation"] != 1 or type(owner["generation"]) is not int
        or owner["recovery"] is not None or owner["gateway_sha"] != digest({})
        or owner["armed"] is not False or owner["paused"] is not False
        or not isinstance(owner["first_install"], dict)
    ):
        raise LifecycleBlocked("Only exact never-started generation-one new-history authority may roll")
    original_day = owner["admission"]["session"]
    identity = Identity(original_day, source["vm_id"], "unused-grant", source["release_sha"],
                        digest(source), digest(source["calendar"]), 1, source["image_sha"])
    validate_first_install(owner["first_install"], source, {**owner, "observed_at": now.isoformat()}, identity, now)
    if (
        owner["first_install"]["account_id"] != old["broker"]["ib_account_id"]
        or owner["first_install"]["dashboard_account_id"] != old["dashboard"]["account_id"]
        or old["broker"]["ib_account_base_currency"] != "CAD"
    ):
        raise LifecycleBlocked("Original genesis account/dashboard identities and CAD policy must agree with settings")
    calendar = SessionManifest(source["calendar"], digest(source["calendar"]))
    previous_session = calendar.sessions.get(original_day)
    target_session = next_preparable_session(calendar, original_day, now)
    if (
        previous["session_date"] != original_day or previous_session is None
        or now < previous_session.closes or target_session is None or target_session.day != document["target_session"]
        or document["target_grant"] == owner["admission"]["grant_id"]
    ):
        raise LifecycleBlocked("Only the explicitly selected next eligible session before its boot window may roll")
    result = copy.deepcopy(owner)
    result.update(generation=2, config_sha=digest(target))
    result["admission"].update(session=document["target_session"], grant_id=document["target_grant"])
    result["first_install"].update(
        policy_sha=digest(target), owner_generation=2, session=document["target_session"],
        grant_id=document["target_grant"],
    )
    target_identity = Identity(document["target_session"], target["vm_id"], "unused-grant",
                               target["release_sha"], digest(target), digest(target["calendar"]), 2, target["image_sha"])
    validate_first_install(result["first_install"], target, {**result, "observed_at": now.isoformat()},
                           target_identity, now)
    return result


def load_review():
    from azure_runtime import read_reviewed_manifest
    from install_azure_host import root_path

    root_path(POLICY, mode=0o600)
    review = read_reviewed_manifest(POLICY)
    if set(review) != {"selection", "commission", "files", "trees", "containers", "target_credentials",
                       "controller_policy_path", "controller_policy"}:
        raise LifecycleBlocked("Complete fixed rollover review required")
    validate_selection(review["selection"], datetime.now(timezone.utc))
    verify_retirement_link(review["selection"])
    return review


class Rollover:
    def __init__(self, review, host, control, receipts, backups, *, clock=lambda: datetime.now(timezone.utc)):
        self.review, self.document = review, review["selection"]
        self.host, self.control, self.receipts, self.backups, self.clock = host, control, receipts, backups, clock
        self.target_owner = validate_selection(self.document, clock())
        self.root = Path(self.document["source_owner"]["first_install"]["data_root"])
        self.directory = CONTROL / self.document["attempt_id"]
        self.workspace = self.root / "first-session-rollovers"
        self.helper_release = self.document["helper_release"]
        self.abort_control, self.abort_argument = ABORT, "--first-session-rollover-abort"
        self.frozen = False
        self.action = None
        self.review_artifact = None
        if "sl-first-settings-" + self.document["attempt_id"] in review["containers"]:
            from azure_runtime import read_reviewed_manifest
            from install_azure_host import root_path

            path = CONTROL / ("review-" + self.document["attempt_id"]) / "derived.json"
            root_path(path, mode=0o600)
            derived = read_reviewed_manifest(path)
            if (set(derived) != {"schema", "review_sha", "encrypted_sha256"}
                    or derived["schema"] != 1 or derived["review_sha"] != digest(review)):
                raise LifecycleBlocked("Exact root-private frozen settings derivation required")
            self.review_artifact = "first-session-reviews/" + self.document["attempt_id"] + ".encrypted.json"
            encrypted = receipts.get_blob_client(self.review_artifact).download_blob(
                offset=0, length=262145, timeout=10,
            ).readall()
            if len(encrypted) > 262144 or hashlib.sha256(encrypted).hexdigest() != derived["encrypted_sha256"]:
                raise LifecycleBlocked("Exact encrypted full-review delivery artifact changed")

    def cloud_read(self, name):
        downloaded = self.control.get_blob_client(name).download_blob(timeout=10)
        return strict_document(downloaded.readall()), downloaded.properties.etag

    def cloud_check(self, *, target=False):
        from first_session_closure import history, verify_bound

        prefix = f"first-session-rollovers/{self.document['attempt_id']}"
        allowed = {"owner.json", "controller.json", prefix + ".json"}
        allowed.update(prefix + "/" + action + ".json" for action in ("qualify", "adopt", "release"))
        retained = history(self.document)["control"]
        allowed.update(verify_bound(self.control, retained))
        names = {row.name for row in self.control.list_blobs(timeout=10)}
        if not {"owner.json", "controller.json", *retained} <= names or names - allowed:
            raise LifecycleBlocked("Claim, dispatcher, pending operation or other cloud history excludes rollover")
        verify_preparation_artifacts(self.document, self.receipts, self.backups, review_artifact=self.review_artifact)
        expected = self.target_owner if target else self.document["source_owner"]
        if self.frozen:
            if not target:
                expected = {**expected, "paused": True}
            if self.cloud_read(prefix + ".json")[0] != {
                "schema": 1, "review_sha": digest(self.review), "source_owner": self.document["source_owner"],
            }:
                raise LifecycleBlocked("Original operator-created cloud rollover intent required")
            phase = self.cloud_read(prefix + "/" + self.action + ".json")[0]
            if (phase.get("schema") != 1 or phase.get("review_sha") != digest(self.review)
                    or phase.get("action") != self.action or phase.get("state") != "pending"):
                raise LifecycleBlocked("Current one-use operator phase intent is missing or uncertain")
            for name in ("owner.json", "controller.json"):
                lease = self.control.get_blob_client(name).get_blob_properties(timeout=10).lease
                if lease.status != "locked" or lease.state != "leased":
                    raise LifecycleBlocked("Selected operator must retain both cloud authority leases")
        if self.cloud_read("owner.json")[0] != expected:
            raise LifecycleBlocked("Exact unused predecessor owner changed during rollover")
        policy = self.review["controller_policy"]
        if target:
            policy = {**policy, "runtime_policy": self.document["target_runtime"]}
        if self.cloud_read("controller.json")[0] != {
            "schema": 1, "paused": self.frozen, "cost_paused": False, "policy_sha": digest(policy),
        }:
            raise LifecycleBlocked("Exact operator-held controller policy/pause required")

    def local_check(self, *, files=True):
        from first_session_closure import history

        import azure_commission as commission
        from azure_runtime import verify_data_mount, verify_deploy_links
        from install_azure_host import RELEASES, WRAPPER, SUDOERS, check_abort_controls, root_path, tree_digest, wrapper, sudoers
        from azure_runtime import read_reviewed_manifest

        if self.clock() >= aware(datetime.fromisoformat(self.document["expires_at"])):
            raise LifecycleBlocked("Original rollover deadline expired; preserve paused partial progress")
        validate_selection(self.document, self.clock())
        verify_retirement_link(self.document)
        allowed_controls = {
            "operation.lock", "retirements", self.document["attempt_id"],
            "review-" + self.document["attempt_id"], "preparing-" + self.helper_release + ".json",
            "prepared-" + self.helper_release + ".json", *history(self.document)["local"],
        }
        if any(path.name not in allowed_controls for path in CONTROL.iterdir()):
            raise LifecycleBlocked("Foreign or uncertain root preparation excludes rollover")
        if read_reviewed_manifest(POLICY) != self.review:
            raise LifecycleBlocked("Fixed root rollover review changed during operation")
        verify_data_mount(self.root, self.document["source_runtime"]["data_uuid"])
        verify_deploy_links(commission.DEPLOY, self.root)
        commission.virgin(self.root)
        if os.path.lexists(BOOTSTRAP):
            raise LifecycleBlocked("Any bootstrap excludes unused-first-session rollover")
        if tree_digest(RELEASES / PREDECESSOR) != self.document["previous_tree_sha256"]:
            raise LifecycleBlocked("Frozen installed predecessor helper changed")
        for path, body in ((WRAPPER, wrapper(RELEASES / PREDECESSOR).encode()), (SUDOERS, sudoers())):
            root_path(path, mode=0o755 if path == WRAPPER else 0o440)
            if path.read_bytes() != body:
                raise LifecycleBlocked("Original daily wrapper/sudoers must remain unchanged")
        check_abort_controls([RELEASES / PREDECESSOR], required=True)
        if files:
            for filename, checksum in self.review["files"].items():
                path = Path(filename)
                root_path(path)
                if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
                    raise LifecycleBlocked("Original root-reviewed policy/metadata changed")
        for filename, checksum in self.review["trees"].items():
            if commission.commissioning_history_digest(Path(filename)) != checksum:
                raise LifecycleBlocked("Original controls, preparation or commissioning history changed")
        expected_names = set(self.review["containers"])
        actual_names = set(self.host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines())
        allowed = set()
        active = self.directory / "commission" / "active.json"
        if active.exists():
            state = strict_document(active.read_bytes())
            if state["attempt_id"] != self.document["attempt_id"]:
                raise LifecycleBlocked("Foreign rollover commissioning control")
            allowed = {entry["name"] for entry in state["containers"]}
        if not expected_names <= actual_names or actual_names - expected_names - allowed:
            raise LifecycleBlocked("Missing predecessor or foreign container")
        for name, original in self.review["containers"].items():
            actual = self.host.inspect(name)
            if (
                canonical_container_inspect(actual) != canonical_container_inspect(original)
                or actual["restart"] != "no"
                or any(actual["state"].get(key) is not False for key in ("Running", "Restarting", "Dead", "OOMKilled"))
                or (re.fullmatch(r"sl-commission-[0-9a-f]{32}-(initial|restored)-(gateway|probe)", name) is None
                    and name not in history(self.document)["settings"]
                    and not (self.review_artifact and name == "sl-first-settings-" + self.document["attempt_id"]))
            ):
                raise LifecycleBlocked("Only exact retained stopped commissioning containers may precede genesis")

    def check(self):
        self.local_check()
        self.cloud_check()

    def require_target(self, evidence):
        self.check()
        runtime = self.document["target_runtime"]
        broker = evidence["observations"][0]["proof"]["broker"]
        settings = self.document["target_settings"]["broker"]
        if (
            evidence["runtime_policy"] != runtime
            or broker["account_sha"] != digest({
                "account": self.document["source_owner"]["first_install"]["account_id"],
                "currency": settings["ib_account_base_currency"],
            })
        ):
            raise LifecycleBlocked("Actual fresh target settings/account cold-login proof differs from review")

    def documents(self):
        """Only fixed policy selections change; preserve originals in the one-use intent."""
        from azure_runtime import read_reviewed_manifest, validate_manifest, CAD_ACCEPTANCE_KEY, strict_json
        from azure_controller import validate_policy
        from azure_stop import validate_stop_policy

        daily = read_reviewed_manifest(DAILY)
        stop = read_reviewed_manifest(STOP)
        source_credentials = Path(daily["credentials_manifest"])
        controller_path = Path(self.review["controller_policy_path"])
        required = {str(path) for path in (DAILY, STOP, EVIDENCE, READABLE, source_credentials, controller_path)}
        if set(self.review["files"]) != required:
            raise LifecycleBlocked("All six exact root policy/metadata sources must be bound")
        if any(Path(name).parent != DAILY.parent or Path(name).suffix != ".json" for name in required):
            raise LifecycleBlocked("Only original fixed /etc/strategy-lab JSON policy sources supported")
        expected_daily = {
            "schema": 1, "runtime_policy": self.document["source_runtime"],
            "credentials_manifest": str(source_credentials), "data_root": str(self.root),
            "first_install": self.document["source_owner"]["first_install"],
        }
        controller = read_reviewed_manifest(controller_path)
        validate_policy(controller)
        validate_stop_policy(stop)
        old = read_source_credentials(daily)
        target = self.review["target_credentials"]
        validate_manifest(old)
        validate_manifest(target)
        old_copy, new_copy = copy.deepcopy(old), copy.deepcopy(target)
        previous = strict_json(old_copy["config"].pop(CAD_ACCEPTANCE_KEY))
        acceptance = strict_json(new_copy["config"].pop(CAD_ACCEPTANCE_KEY))
        full = self.document["target_settings"]["broker"]["observed_cad_acceptance"]
        if (
            daily != expected_daily or controller != self.review["controller_policy"]
            or controller["runtime_policy"] != self.document["source_runtime"]
            or old_copy != new_copy
            or acceptance_template(previous) != acceptance_template(
                self.document["source_settings"]["broker"]["observed_cad_acceptance"],
            )
            or acceptance_template(acceptance) != acceptance_template(full)
            or stop["data_root"] != str(self.root) or stop["data_uuid"] != self.document["source_runtime"]["data_uuid"]
            or stop["binding"] != "/run/strategy-lab/bootstrap.json"
            or stop["credentials_manifest"] != str(source_credentials)
            or stop["schema"] != 2 or stop["gateway_nonsecret_files"] != []
            or stop["gateway_restore_evidence_sha"] != digest(read_reviewed_manifest(EVIDENCE))
        ):
            raise LifecycleBlocked("Original complete policies or unchanged credential versions/config disagree")
        from azure_commission import validate_stateless_evidence

        evidence = read_reviewed_manifest(EVIDENCE)
        validate_stateless_evidence(evidence, self.document["source_runtime"], old,
                                   evidence["gateway_config_sha"], stop)
        if evidence["observations"][0]["proof"]["broker"]["account_sha"] != digest({
            "account": self.document["source_owner"]["first_install"]["account_id"], "currency": "CAD",
        }):
            raise LifecycleBlocked("Original authenticated account proof differs from unused genesis authority")
        expected_trees = {str(self.root / "commissioning"), str(PREPARATION), str(COMMISSION_BASE)}
        expected_trees.update(str(path) for path in COMMISSION_BASE.parent.glob(COMMISSION_BASE.name + "-*"))
        if set(self.review["trees"]) != expected_trees:
            raise LifecycleBlocked("Complete original commissioning/control/preparation trees required")
        if not self.review["containers"]:
            raise LifecycleBlocked("Exact retained commissioning container inventory required")
        controller_state = {"schema": 1, "paused": False, "cost_paused": False, "policy_sha": digest(controller)}
        target_credentials = DAILY.with_name("credentials-rollover-" + self.document["attempt_id"] + ".json")
        return daily, stop, controller, controller_state, target_credentials

    def qualify(self):
        import azure_commission as commission
        from azure_runtime import read_reviewed_manifest

        self.frozen, self.action = True, "qualify"
        daily, stop, controller, controller_state, credentials_path = self.documents()
        self.check()
        policy = copy.deepcopy(self.review["commission"])
        if policy != {
            "schema": 1, "attempt_id": self.document["attempt_id"], "data_root": str(self.root),
            "data_uuid": self.document["target_runtime"]["data_uuid"],
            "release_sha": PREDECESSOR, "bot_image_sha": self.document["target_runtime"]["image_sha"],
            "credentials_manifest": str(credentials_path), "storage": self.document["target_runtime"]["storage"],
            "vm_id": self.document["target_runtime"]["vm_id"],
            "calendar_first": self.document["target_runtime"]["calendar"]["first_day"],
            "calendar_last": self.document["target_runtime"]["calendar"]["last_day"],
            "expires_at": self.document["expires_at"], "exclusive_paper_login_reviewed": True,
        }:
            raise LifecycleBlocked("Exact separately reviewed bounded target qualification required")
        commission.validate_policy(policy, self.clock())
        if any(os.path.lexists(path) for path in (credentials_path, HYDRATION, APPROVAL)):
            raise LifecycleBlocked("Earlier partial rollover metadata must be preserved, not reused")
        if self.directory.exists():
            raise LifecycleBlocked("One-use rollover already attempted; no automatic retry or rollback")
        originals = {name: Path(name).read_bytes().decode("utf-8") for name in self.review["files"]}
        intent = raw({"schema": 1, "review": self.review, "originals": originals})
        if len(intent) > ROOT_INTENT_MAX_BYTES:
            raise LifecycleBlocked("Root qualification intent exceeds its bound")
        self.directory.mkdir(mode=0o700)
        commission.fsync_directory(self.directory.parent)
        create_once(self.directory / "intent.json", intent)
        create_once(self.directory / "paused.json", raw({"schema": 1, "no_automatic_resume": True}))
        self.check()
        create_once(credentials_path, raw(self.review["target_credentials"]))
        credentials_path.chmod(0o640)
        os.chown(credentials_path, 0, 1000)
        with credentials_path.open("rb") as stream:
            os.fsync(stream.fileno())
        create_once(HYDRATION, raw({
            "schema": 1, "data_root": str(self.root),
            "data_uuid": self.document["source_runtime"]["data_uuid"],
            "credentials_manifest": str(credentials_path),
        }))
        HYDRATION.chmod(0o640)
        os.chown(HYDRATION, 0, 1000)
        with HYDRATION.open("rb") as stream:
            os.fsync(stream.fileno())
        # Hydrate only approved same-version credentials through the existing UID1000 path.
        from azure_resume import deployment_child

        script = str(Path(commission.__file__).with_name("missed_first_session.py"))
        code, output = deployment_child(script, "--hydrate", 120)
        if code:
            raise LifecycleBlocked("Fresh target credential hydration failed; owner remains paused")
        commission.CONTROL = self.directory / "commission"
        commission.ABORT_CONTROL = ABORT
        commission._commission(policy, self)
        candidate = self.workspace / self.document["attempt_id"] / "gateway-restore-evidence.json"
        evidence = read_reviewed_manifest(candidate)
        self.require_target(evidence)
        self.check()
        create_once(self.directory / "qualified.json", raw({"schema": 1, "evidence_sha": digest(evidence)}))
        return {"schema": 1, "review_sha": digest(self.review), "action": "qualify", "evidence_sha": digest(evidence)}

    def adopt(self):
        from azure_runtime import read_reviewed_manifest
        from install_azure_host import root_path, write_new, sync_directory

        self.frozen, self.action = True, "adopt"
        daily, stop, controller, controller_state, credentials_path = self.documents()
        self.check()
        intent = read_root_intent(self.directory / "intent.json", review_sha=digest(self.review))
        qualified = read_reviewed_manifest(self.directory / "qualified.json")
        root_path(APPROVAL, mode=0o600)
        approval = read_reviewed_manifest(APPROVAL)
        if (
            intent["review"] != self.review or qualified["schema"] != 1
            or approval != {
                "schema": 1, "review_sha": digest(self.review), "evidence_sha": qualified["evidence_sha"],
                "independently_reviewed": True,
            }
        ):
            raise LifecycleBlocked("Separate exact independently reviewed qualification adoption required")
        evidence = read_reviewed_manifest(self.workspace / self.document["attempt_id"] / "gateway-restore-evidence.json")
        self.require_target(evidence)
        if digest(evidence) != qualified["evidence_sha"]:
            raise LifecycleBlocked("Qualified evidence changed before adoption")
        from azure_commission import validate_stateless_evidence

        validate_stateless_evidence(
            evidence, self.document["target_runtime"], self.review["target_credentials"],
            evidence["gateway_config_sha"], {
                "gateway_image_sha": stop["gateway_image_sha"], "gateway_restore_evidence_sha": digest(evidence),
            },
        )
        if self.host.run(["ps", "-q"]).strip():
            raise LifecycleBlocked("All containers must be stopped before adoption")
        target_runtime = self.document["target_runtime"]
        target_controller = {**controller, "runtime_policy": target_runtime}
        target_daily = {**daily, "runtime_policy": target_runtime, "credentials_manifest": str(credentials_path),
                        "first_install": self.target_owner["first_install"]}
        target_stop = {**stop, "credentials_manifest": str(credentials_path),
                       "gateway_restore_evidence_sha": digest(evidence)}
        staged = {DAILY: target_daily, STOP: target_stop, EVIDENCE: evidence, READABLE: self.review["target_credentials"]}
        create_once(self.directory / "adopting.json", raw({
            "schema": 1, "target_owner": self.target_owner, "controller_policy": target_controller,
            "target_files": {str(path): value for path, value in staged.items()},
        }))
        create_once(self.directory / "controller-policy.json", raw(target_controller))
        for path, document in staged.items():
            root_path(path)
            metadata = path.stat()
            temporary = path.with_name(path.name + ".rollover-" + self.document["attempt_id"])
            write_new(temporary, raw(document), stat.S_IMODE(metadata.st_mode))
            os.chown(temporary, metadata.st_uid, metadata.st_gid)
            with temporary.open("rb") as stream:
                os.fsync(stream.fileno())
            if hashlib.sha256(path.read_bytes()).hexdigest() != self.review["files"][str(path)]:
                raise LifecycleBlocked("Root policy changed before publication; preserve paused partial progress")
            os.replace(temporary, path)
            sync_directory(path.parent)
            if read_reviewed_manifest(path) != document:
                raise LifecycleBlocked("Root policy publication readback failed; preserve paused partial progress")
        self.local_check(files=False)
        self.cloud_check()
        create_once(self.directory / "staged.json", raw({
            "schema": 1, "target_owner_sha": digest(self.target_owner), "controller_paused": True,
        }))
        return {
            "schema": 1, "review_sha": digest(self.review), "action": "adopt",
            "target_owner_sha": digest(self.target_owner), "controller_policy_sha": digest(target_controller),
        }

    def release(self):
        from azure_runtime import read_reviewed_manifest

        self.frozen, self.action = True, "release"
        committed = read_reviewed_manifest(self.directory / "staged.json")
        adopting = read_reviewed_manifest(self.directory / "adopting.json")
        if (
            committed != {"schema": 1, "target_owner_sha": digest(self.target_owner), "controller_paused": True}
            or adopting["target_owner"] != self.target_owner
        ):
            raise LifecycleBlocked("Exact completed adoption is required before operator release")
        self.local_check(files=False)
        if self.host.run(["ps", "-q"]).strip():
            raise LifecycleBlocked("All containers must remain off before release")
        for path, document in adopting["target_files"].items():
            if read_reviewed_manifest(Path(path)) != document:
                raise LifecycleBlocked("Adopted target policies changed before release")
        self.cloud_check(target=True)
        adopted = self.cloud_read(f"first-session-rollovers/{self.document['attempt_id']}/adopt.json")[0]
        if (adopted.get("state") != "completed" or adopted.get("review_sha") != digest(self.review)
                or adopted.get("result") != {
                    "schema": 1, "review_sha": digest(self.review), "action": "adopt",
                    "target_owner_sha": digest(self.target_owner),
                    "controller_policy_sha": digest(adopting["controller_policy"]),
                }):
            raise LifecycleBlocked("Exact external operator's completed adoption required")
        policy = adopting["controller_policy"]
        expected = {"schema": 1, "paused": True, "cost_paused": False, "policy_sha": digest(policy)}
        create_once(self.directory / "release-ready.json", raw({"schema": 1, "controller": expected}))
        return {
            "schema": 1, "review_sha": digest(self.review), "action": "release",
            "target_owner_sha": digest(self.target_owner), "controller_policy_sha": digest(policy),
        }


def main(action):
    import azure_commission as commission
    from azure_runtime import hydrate, read_reviewed_manifest
    from install_azure_host import root_path, RELEASES, tree_digest, wrapper

    if action == "--hydrate":
        if os.getuid() != 1000:
            raise LifecycleBlocked("Hydration requires deployment UID1000")
        hydration = read_reviewed_manifest(HYDRATION)
        if set(hydration) != {"schema", "data_root", "data_uuid", "credentials_manifest"} or hydration["schema"] != 1:
            raise LifecycleBlocked("Exact root-selected target hydration required")
        hydrate(read_reviewed_manifest(Path(hydration["credentials_manifest"])), commission.DEPLOY,
                Path(hydration["data_root"]), hydration["data_uuid"])
        return
    if sys.platform != "linux" or os.getuid() != 0:
        raise LifecycleBlocked("Explicit root operator sidecar required")
    if action == "--first-session-rollover-abort":
        root_path(POLICY, mode=0o600)
        document = read_reviewed_manifest(POLICY)["selection"]
        if re.fullmatch("[0-9a-f]{32}", document["attempt_id"]) is None:
            raise LifecycleBlocked("Original rollover attempt identity required")
        directory = CONTROL / document["attempt_id"]
        commission.CONTROL = directory / "commission"
        commission.abort()
        return
    review = load_review()
    document = review["selection"]
    directory = CONTROL / document["attempt_id"]
    if action not in ("--first-session-rollover-qualify", "--first-session-rollover-adopt",
                      "--first-session-rollover-release", "--first-session-rollover-inspect"):
        raise LifecycleBlocked("Explicit qualification or independently reviewed adoption required")
    release = Path(__file__).resolve().parents[3]
    manifest = read_reviewed_manifest(release / "manifest.json")
    if manifest["release_sha"] != document["helper_release"] or manifest["candidate_only"] is not False:
        raise LifecycleBlocked("Exact separately installed reviewed-main sidecar required")
    root_path(CONTROL, directory=True, mode=0o700)
    if not action.endswith("-inspect"):
        prepared = read_reviewed_manifest(CONTROL / ("prepared-" + document["helper_release"] + ".json"))
        if prepared != {"schema": 2, "review_sha": digest(review), "tree_sha256": tree_digest(release)}:
            raise LifecycleBlocked("Exact supported sidecar preparation is required")
        root_path(ABORT, mode=0o755)
        if ABORT.read_bytes() != wrapper(release).replace(
            "/launcher.py\n", "/launcher.py --first-session-rollover-abort\n",
        ).encode():
            raise LifecycleBlocked("Independent exact root-only rollover abort control required")
    from azure.storage.blob import ContainerClient
    from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity
    from azure_stop import DockerHost
    import fcntl

    with ExitStack() as stack:
        descriptor = os.open(CONTROL / "operation.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        stack.callback(os.close, descriptor)
        root_path(CONTROL / "operation.lock", mode=0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        clients = [stack.enter_context(ContainerClient(
            account_url=f"https://{document['source_runtime']['storage']}.blob.core.windows.net",
            container_name=name, credential=StorageManagedIdentity(), retry_total=0,
            connection_timeout=5, read_timeout=10, logging_enable=False, use_env_settings=False,
        )) for name in ("control", "receipts", "backups")]
        instance = Rollover(review, DockerHost(commission.DEPLOY, time.monotonic() + 900), *clients)
        if action.endswith("-inspect"):
            instance.documents()
            instance.check()
            if instance.host.run(["ps", "-q"]).strip():
                raise LifecycleBlocked("All containers must remain stopped")
        elif action.endswith("-qualify"):
            result = instance.qualify()
            print("SL_ROLLOVER " + json.dumps(result, sort_keys=True))
        elif action.endswith("-adopt"):
            result = instance.adopt()
            print("SL_ROLLOVER " + json.dumps(result, sort_keys=True))
        else:
            result = instance.release()
            print("SL_ROLLOVER " + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "")
