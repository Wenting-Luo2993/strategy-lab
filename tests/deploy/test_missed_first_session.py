"""Synthetic unused-genesis rollover; never contacts Docker, Azure or IB."""

import copy
import base64
import hashlib
import json
import os
import stat
import sys
import tempfile
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

DIRECTORY = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"
sys.path.insert(0, str(DIRECTORY))
try:
    import missed_first_session as rollover
    import capital_requalification
    import azure_commission
    import azure_resume
    import install_azure_host
    import azure_runtime
    import azure_first_session_operator as operator
    import first_session_review as review_builder
    import first_session_closure as closure
    import first_session_postroot as postroot
finally:
    sys.path.remove(str(DIRECTORY))

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, digest

NOW = datetime(2026, 12, 17, 3, tzinfo=timezone.utc)
OBSERVED_CAD_POLICY = "SUPERVISED_PAPER_OBSERVED_CAD_V1_UNBOUNDED_MARK_ERROR"
NATIVE_COMMISSION = azure_commission._commission


@pytest.fixture(autouse=True)
def host_modules(monkeypatch):
    monkeypatch.syspath_prepend(str(DIRECTORY))


def selection():
    old_acceptance = {
        "account_id": "DU-SYNTHETIC", "policy": OBSERVED_CAD_POLICY,
        "session_date": "2026-12-16", "accepted_at": "2026-12-16T02:00:00+00:00",
        "expires_at": "2026-12-17T02:00:00+00:00",
    }
    settings = {"broker": {"ib_account_id": "DU-SYNTHETIC", "ib_account_base_currency": "CAD",
                           "observed_cad_acceptance": old_acceptance},
                "dashboard": {"account_id": "synthetic"},
                "symbols": ["QQQ", "AMZN", "GOOGL", "MSFT", "TSLA"], "cap": 123}
    calendar = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic",
        "first_day": "2026-12-16", "last_day": "2026-12-18",
        "sessions": {day: {
            "open": day + "T14:30:00+00:00", "close": day + "T21:00:00+00:00", "early_close": False,
        } for day in ("2026-12-16", "2026-12-17", "2026-12-18")},
    }
    runtime = {
        "schema": 1, "storage": "syntheticstorage",
        "vm_id": "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/"
                 "rg-strategylab-paper-eus/providers/Microsoft.Compute/virtualMachines/vm-strategylab-paper-eus",
        "data_uuid": "00000000-0000-0000-0000-000000000001",
        "release_sha": rollover.PREDECESSOR, "image_sha": "b" * 64,
        "settings_sha": digest(settings), "ruleset_sha": "c" * 64, "calendar": calendar,
    }
    authorization = {
        "schema": 1, "history_boundary": "new_history_no_oracle_import", "lineage_id": "d" * 32,
        "data_root": "/srv/strategy-lab", "account_id": "DU-SYNTHETIC",
        "dashboard_account_id": "synthetic", "client_id": 201, "policy_sha": digest(runtime),
        "owner_generation": 1, "session": "2026-12-16", "grant_id": "e" * 32,
    }
    owner = {
        "schema": 1, "owner_vm": runtime["vm_id"], "generation": 1,
        "release_sha": runtime["release_sha"], "image_sha": runtime["image_sha"],
        "config_sha": digest(runtime), "calendar_sha": digest(calendar),
        "armed": False, "paused": False, "recovery": None, "gateway_sha": digest({}),
        "admission": {"session": authorization["session"], "mode": "operator_session",
                      "grant_id": authorization["grant_id"]}, "first_install": authorization,
    }
    target_settings = copy.deepcopy(settings)
    target_settings["broker"]["observed_cad_acceptance"].update(
        session_date="2026-12-17", accepted_at=NOW.isoformat(),
        expires_at="2026-12-18T02:00:00+00:00",
    )
    document = {
        "schema": 1, "attempt_id": "f" * 32, "expires_at": (NOW + timedelta(minutes=14)).isoformat(),
        "helper_release": "1" * 40, "previous_tree_sha256": "2" * 64, "previous_lock_sha256": "3" * 64,
        "source_runtime": runtime, "target_runtime": {**runtime, "settings_sha": digest(target_settings)},
        "source_settings": settings, "target_settings": target_settings,
        "source_owner": owner, "target_session": "2026-12-17", "target_grant": "4" * 32,
    }
    return document


def test_existing_routes_reject_genuine_unused_earlier_grant():
    document = selection()
    transition = {key: document[key] for key in (
        "schema", "attempt_id", "expires_at", "source_runtime", "target_runtime",
        "source_settings", "target_settings", "source_owner", "target_session",
    )}
    transition.update(recovery=None, history_sha="0" * 64, stopped_history_reviewed=True)
    commission = {key: document[key] for key in ("attempt_id", "expires_at")}
    commission.update({
        other: document["target_runtime"][key] for key, other in (
            ("release_sha", "release_sha"), ("image_sha", "bot_image_sha"), ("storage", "storage"),
            ("vm_id", "vm_id"), ("data_uuid", "data_uuid"),
        )
    })
    with pytest.raises(LifecycleBlocked, match="Exact paused unarmed predecessor owner/recovery"):
        capital_requalification.validate_transition(transition, commission, document["source_owner"], NOW)
    assert digest(document["source_settings"]) != digest(document["target_settings"])


@pytest.mark.parametrize("fault", [
    None, "same-day", "past", "skip-eligible", "early-close", "consumed", "recovery", "armed",
    "paused", "generation", "extra-owner", "deadline", "account", "cap", "symbol", "ruleset",
    "source", "image", "settings-hash", "expired", "acceptance-policy", "acceptance-account",
    "acceptance-date", "acceptance-expired", "acceptance-old", "grant-reuse", "lineage-policy",
])
def test_only_fresh_explicit_same_policy_unused_genesis_can_roll(fault):
    document = selection()
    owner = document["source_owner"]
    if fault == "same-day":
        document["target_session"] = "2026-12-16"
    elif fault == "past":
        document["target_session"] = "2026-12-15"
    elif fault == "skip-eligible":
        document["target_session"] = "2026-12-18"
    elif fault == "early-close":
        document["target_runtime"]["calendar"]["sessions"]["2026-12-17"]["early_close"] = True
    elif fault == "consumed":
        owner["first_install"] = None
    elif fault == "recovery":
        owner["recovery"] = {"manifest": "actual-history"}
    elif fault in {"armed", "paused"}:
        owner[fault] = True
    elif fault == "generation":
        owner["generation"] = 2
    elif fault == "extra-owner":
        owner["unknown"] = True
    elif fault == "deadline":
        owner["operation_deadline"] = NOW.isoformat()
    elif fault in {"account", "cap", "symbol"}:
        if fault == "account":
            document["target_settings"]["broker"]["ib_account_id"] = "DU-OTHER"
        else:
            document["target_settings"][{"cap": "cap", "symbol": "symbols"}[fault]] = "changed"
        document["target_runtime"]["settings_sha"] = digest(document["target_settings"])
    elif fault in {"ruleset", "source", "image", "settings-hash"}:
        document["target_runtime"][{"ruleset": "ruleset_sha", "source": "release_sha",
                                    "image": "image_sha", "settings-hash": "settings_sha"}[fault]] = "9" * 64
    elif fault == "expired":
        document["expires_at"] = NOW.isoformat()
    elif fault and fault.startswith("acceptance-"):
        acceptance = document["target_settings"]["broker"]["observed_cad_acceptance"]
        key, value = {
            "acceptance-policy": ("policy", "changed"), "acceptance-account": ("account_id", "DU-OTHER"),
            "acceptance-date": ("session_date", "2026-12-16"),
            "acceptance-expired": ("expires_at", NOW.isoformat()),
            "acceptance-old": ("accepted_at", "2026-12-16T02:00:00+00:00"),
        }[fault]
        acceptance[key] = value
        document["target_runtime"]["settings_sha"] = digest(document["target_settings"])
    elif fault == "grant-reuse":
        document["target_grant"] = owner["admission"]["grant_id"]
    elif fault == "lineage-policy":
        owner["first_install"]["policy_sha"] = "0" * 64
    if fault is None:
        result = rollover.validate_selection(document, NOW)
        assert result["generation"] == 2 and result["armed"] is False and result["paused"] is False
        assert result["first_install"]["lineage_id"] == owner["first_install"]["lineage_id"]
        assert result["admission"]["session"] == "2026-12-17"
        assert result["first_install"]["policy_sha"] == digest(document["target_runtime"])
    else:
        with pytest.raises((LifecycleBlocked, ValueError)):
            rollover.validate_selection(document, NOW)


@pytest.mark.parametrize("artifact", [
    "deployment/first-install-intent.json", "deployment/genesis-started.json",
    "deployment/genesis-committed.json", "data/trading-bot/local/orders.db",
    "history/anything", "runtime/start-grant.json", "runtime/resume-failed.json",
    "runtime/recovery/grant/manifest.json",
])
def test_local_history_or_even_partial_attempt_is_never_virgin(tmp_path, artifact):
    target = tmp_path.joinpath(*artifact.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"retained real or partial attempt")
    with pytest.raises(LifecycleBlocked):
        azure_commission.virgin(tmp_path)
    assert target.read_bytes() == b"retained real or partial attempt"


NATIVE = pytest.mark.skipif(sys.platform != "linux" or getattr(os, "getuid", lambda: -1)() != 0,
                           reason="Native root durable files and ownership contracts")


class Cloud:
    def __init__(self, documents=None):
        self.documents = copy.deepcopy(documents or {})
        self.writes = []
        self.fail = None
        self.fail_after = None
        self.leased = True
        self.payloads, self.metadata = {}, {}

    def list_blobs(self, **kwargs):
        prefix = kwargs.get("name_starts_with", "")
        return iter(SimpleNamespace(name=name) for name in self.documents if name.startswith(prefix))

    def get_blob_client(self, name):
        cloud = self

        class Blob:
            def get_blob_properties(self, **kwargs):
                return SimpleNamespace(lease=SimpleNamespace(
                    status="locked" if cloud.leased and name in {"owner.json", "controller.json"} else "unlocked",
                    state="leased" if cloud.leased and name in {"owner.json", "controller.json"} else "available",
                ), etag=digest(cloud.documents[name]), version_id=None, **{
                    "size": len(cloud.payloads.get(name, rollover.raw(cloud.documents[name]))),
                    **cloud.metadata.get(name, {}),
                })

            def acquire_lease(self, **kwargs):
                class Lease:
                    def __enter__(self):
                        self.previous = cloud.leased
                        cloud.leased = True
                        return self

                    def __exit__(self, *args):
                        cloud.leased = self.previous

                    def renew(self, **kwargs):
                        pass
                return Lease()

            def download_blob(self, **kwargs):
                if name in cloud.payloads:
                    from azure.core import MatchConditions

                    assert kwargs["etag"] == digest(cloud.documents[name])
                    assert kwargs["match_condition"] == MatchConditions.IfNotModified
                    assert kwargs["offset"] == 0 and kwargs["length"] == 1025
                return SimpleNamespace(readall=lambda: cloud.payloads.get(name, rollover.raw(cloud.documents[name])),
                                       properties=SimpleNamespace(etag=digest(cloud.documents[name])))

            def upload_blob(self, body, **kwargs):
                if cloud.fail == name:
                    raise OSError("synthetic lost mutation response")
                if kwargs["overwrite"]:
                    if name in {"owner.json", "controller.json"}:
                        assert kwargs["lease"] is not None
                    assert kwargs["etag"] == digest(cloud.documents[name])
                else:
                    assert name not in cloud.documents
                cloud.documents[name] = json.loads(body)
                cloud.writes.append(name)
                if cloud.fail_after == name:
                    raise OSError("synthetic response lost after actual durable CAS")

        return Blob()


def original_probes(receipts, backups):
    payload = {
        "schema": 1, "kind": "non-trading-identity-probe", "release_sha": rollover.PROBE_SOURCE,
        "prefix": rollover.PROBE_PREFIX, "utc": "2026-12-08T21:22:00Z",
    }
    name = rollover.PROBE_PREFIX + "probe.json"
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    for cloud in (receipts, backups):
        cloud.documents[name] = copy.deepcopy(payload)
        cloud.payloads[name] = body
        cloud.metadata[name] = {
            "size": len(body), "creation_time": datetime(2026, 12, 8, 21, 22, tzinfo=timezone.utc),
            "last_modified": datetime(2026, 12, 8, 21, 22, 1, tzinfo=timezone.utc),
        }
    return rollover.observe_probe_pair(receipts, backups)


def test_original_probe_pair_requires_explicit_complete_authenticated_baseline():
    receipts, backups = Cloud(), Cloud()
    rollover.verify_preparation_artifacts({}, receipts, backups)
    baseline = original_probes(receipts, backups)
    with pytest.raises(LifecycleBlocked, match="root-reviewed"):
        rollover.verify_preparation_artifacts({}, receipts, backups)
    selection = {"preparation": {"schema": 1, "previous_retirement_sha256": None, "artifacts": baseline}}
    rollover.verify_preparation_artifacts(selection, receipts, backups)
    artifact = "first-session-reviews/" + "f" * 32 + ".encrypted.json"
    receipts.documents[artifact] = {"ciphertext": "synthetic"}
    rollover.verify_preparation_artifacts(selection, receipts, backups, review_artifact=artifact)
    assert receipts.writes == backups.writes == []


@pytest.mark.parametrize("fault", [
    "unknown-prefix", "new", "deleted", "unequal", "schema", "kind", "source", "utc", "prefix",
    "canonical", "oversize", "created", "modified", "etag", "denied", "during-read", "empty-race",
])
def test_probe_authentication_refuses_unknown_mutated_and_uncertain_artifacts(monkeypatch, fault):
    receipts, backups = Cloud(), Cloud()
    baseline = original_probes(receipts, backups)
    name = rollover.PROBE_PREFIX + "probe.json"
    selected = {"preparation": {"schema": 1, "previous_retirement_sha256": None, "artifacts": baseline}}
    if fault == "unknown-prefix":
        receipts.documents["commissioning/other/probe.json"] = receipts.documents.pop(name)
    elif fault == "new":
        backups.documents["daily/receipt.json"] = {}
    elif fault == "deleted":
        backups.documents.pop(name)
    elif fault in {"unequal", "schema", "kind", "source", "utc", "prefix", "canonical"}:
        payload = copy.deepcopy(backups.documents[name])
        key, value = {
            "unequal": ("utc", "2026-12-08T21:23:00Z"), "schema": ("schema", True),
            "kind": ("kind", "trading"), "source": ("release_sha", "0" * 40),
            "utc": ("utc", "2026-12-09T00:00:00Z"), "prefix": ("prefix", "commissioning/other/"),
            "canonical": ("utc", payload["utc"]),
        }[fault]
        payload[key] = value
        backups.payloads[name] = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        if fault == "canonical":
            backups.payloads[name] += b"\n"
        backups.metadata[name]["size"] = len(backups.payloads[name])
    elif fault == "oversize":
        backups.metadata[name]["size"] = 1025
    elif fault in {"created", "modified"}:
        backups.metadata[name]["creation_time" if fault == "created" else "last_modified"] = (
            datetime(2026, 12, 7 if fault == "created" else 9, tzinfo=timezone.utc)
        )
    elif fault == "etag":
        backups.documents[name]["identity"] = "changed"
    elif fault == "denied":
        def denied(**kwargs):
            raise PermissionError("synthetic 403 AuthorizationPermissionMismatch")
        monkeypatch.setattr(backups, "list_blobs", denied)
    elif fault == "during-read":
        original = backups.get_blob_client

        def client(blob_name):
            blob = original(blob_name)
            download = blob.download_blob
            def read(**kwargs):
                result = download(**kwargs)
                backups.metadata[name]["last_modified"] += timedelta(seconds=1)
                return result
            blob.download_blob = read
            return blob
        monkeypatch.setattr(backups, "get_blob_client", client)
    else:
        receipts, backups = Cloud(), Cloud()
        selected = {}
        original = backups.list_blobs
        calls = []

        def changed_inventory(**kwargs):
            calls.append(None)
            if len(calls) == 1:
                receipts.documents["unexpected.json"] = {}
            return original(**kwargs)
        monkeypatch.setattr(backups, "list_blobs", changed_inventory)
    with pytest.raises((LifecycleBlocked, ValueError, PermissionError)):
        rollover.verify_preparation_artifacts(selected, receipts, backups)
    assert receipts.writes == backups.writes == []


@pytest.mark.parametrize("clock,target", [
    ("2026-12-17T13:29:59+00:00", "2026-12-17"),
    ("2026-12-17T13:30:00+00:00", "2026-12-18"),
    ("2026-12-18T13:30:00+00:00", "2026-12-21"),
    ("2026-12-19T17:00:00+00:00", "2026-12-21"),
    ("2026-12-21T13:30:00+00:00", None),
])
def test_future_target_skips_passed_cutoffs_and_closed_calendar_days(clock, target):
    document = selection()
    calendar = document["source_runtime"]["calendar"]
    calendar["last_day"] = "2026-12-21"
    calendar["sessions"].update({
        "2026-12-19": None, "2026-12-20": None,
        "2026-12-21": {"open": "2026-12-21T14:30:00+00:00", "close": "2026-12-21T21:00:00+00:00",
                       "early_close": False},
    })
    manifest = rollover.SessionManifest(calendar, digest(calendar))
    result = rollover.next_preparable_session(manifest, "2026-12-16", datetime.fromisoformat(clock))
    assert (result.day if result else None) == target


@pytest.mark.parametrize("fault", [None, "principal", "tenant", "opaque"])
def test_operator_requires_the_previously_selected_user_token(monkeypatch, fault):
    principal, tenant = "0" * 8 + "-0000-0000-0000-" + "0" * 12, "1" * 8 + "-1111-1111-1111-" + "1" * 12
    claims = {"oid": principal if fault != "principal" else "other", "tid": tenant if fault != "tenant" else "other"}
    encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    token = SimpleNamespace(token="opaque" if fault == "opaque" else "header." + encoded + ".signature")
    monkeypatch.setattr(operator.OperatorIdentity, "get_token", lambda *args, **kwargs: token)
    identity = operator.SelectedRolloverIdentity(principal, tenant, principal)
    if fault:
        with pytest.raises(LifecycleBlocked):
            identity.get_token("https://storage.azure.com/.default")
    else:
        assert identity.get_token("https://storage.azure.com/.default") is token


@pytest.mark.parametrize("signed", [False, True])
@pytest.mark.parametrize("fault", [
    None, "location-only", "lost-post", "lost-result", "wrong-proof", "claim", "already-pending", "invalid-header",
    "invalid-location", "native-envelope", "native-wrong-proof",
    "failed", "cancelled", "unknown", "provisioning", "empty-status", "failed-result", "cli-provisioning", "lost-status",
])
def test_operator_persists_bounded_arm_identity_and_never_replays(fault, signed):
    import urllib.error

    document = selection()
    policy = {"schema": 1, "storage": document["source_runtime"]["storage"],
              "runtime_policy": document["source_runtime"], "job_seconds": 600}
    review = {"selection": document, "controller_policy": policy}
    prefix = "first-session-rollovers/" + document["attempt_id"]
    cloud = Cloud({
        "owner.json": document["source_owner"],
        "controller.json": {"schema": 1, "paused": False, "cost_paused": False, "policy_sha": digest(policy)},
    })
    if fault == "claim":
        cloud.documents["first-installs/real-lineage.json"] = {}
    elif fault == "already-pending":
        cloud.documents[prefix + ".json"] = {}
    calls, scopes, polls = [], [], []
    vm = document["source_runtime"]["vm_id"]

    def operation_url(operation):
        query = "?api-version=2024-11-01"
        if signed:
            query = ("?p=bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb&api-version=2024-11-01&t=639015231234567890"
                     "&c=" + "A" * 2588 + "&s=" + "B" * 342 + "&h=" + "C" * 43)
        return (operator.ARM_ROOT + "/subscriptions/" + vm.split("/")[2]
                + "/providers/Microsoft.Compute/locations/eastus/operations/" + operation + query)

    status_url = operation_url("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    result_url = operation_url("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
    if signed:
        result_url = result_url.replace("&api-version=", "&monitor=true&api-version=")
    if fault == "invalid-location":
        result_url += "&unknown=true"
    arm = operator.ArmClient(vm, SimpleNamespace(get_token=lambda scope: (
        scopes.append(scope) or SimpleNamespace(token="synthetic-arm-only")
    )), sleep=lambda seconds: None)

    def response(status, headers, result):
        return nullcontext(SimpleNamespace(
            status=status, headers=headers, read=lambda limit: json.dumps(result).encode(),
        ))

    class Opener:
        def open(self, request, timeout):
            assert request.get_header("Authorization") == "Bearer synthetic-arm-only"
            if request.full_url.endswith("/instanceView?api-version=2024-11-01"):
                return response(200, {}, {"statuses": [{"code": "PowerState/running"}]})
            if request.method == "POST":
                calls.append(request.full_url)
                assert request.full_url == operator.ARM_ROOT + vm + "/runCommand?api-version=2024-11-01"
                assert cloud.documents[prefix + "/qualify.json"]["request_id"] == request.get_header("X-ms-client-request-id")
                assert cloud.documents["owner.json"]["paused"] and cloud.documents["controller.json"]["paused"]
                script = json.loads(request.data)["script"][0]
                assert document["helper_release"] in script and "Bearer" not in script
                if fault == "lost-post":
                    raise urllib.error.URLError("synthetic accepted command, response unavailable")
                headers = {
                    "Azure-AsyncOperation": status_url + ("&api-version=" if fault == "invalid-header" else ""),
                    "Location": result_url,
                }
                if fault == "location-only":
                    headers = {"Location": result_url}
                return response(202, headers, {})
            polls.append(request.full_url)
            if fault == "lost-status":
                raise urllib.error.URLError("synthetic polling response unavailable")
            if request.full_url == status_url:
                if len(polls) == 1 and fault in {"failed", "cancelled"}:
                    return response(202, {}, {"status": "Failed" if fault == "failed" else "Cancelled"})
                if fault == "unknown":
                    return response(200, {}, {"status": "Unknown"})
                if fault == "provisioning":
                    return response(200, {}, {"properties": {"provisioningState": "Succeeded"}})
                if fault == "empty-status":
                    return response(200, {}, {})
                return response(200, {}, {"status": "Succeeded"})
            assert request.full_url == result_url
            if fault == "lost-result":
                return response(202, {}, {"status": "InProgress"})
            result = {"schema": 1, "review_sha": digest(review), "action": "qualify", "evidence_sha": "5" * 64}
            if fault in {"wrong-proof", "native-wrong-proof"}:
                result["review_sha"] = "0" * 64
            output = {"value": [{
                "code": "ComponentStatus/StdOut/succeeded", "message": "SL_ROLLOVER " + json.dumps(result),
            }]}
            if fault == "failed-result":
                output["status"] = "Failed"
            elif fault in {"native-envelope", "native-wrong-proof"}:
                output["value"] = [{
                    "code": "ProvisioningState/succeeded", "displayStatus": "Provisioning succeeded", "level": "Info",
                    "message": "Enable succeeded: \n[stdout]\n" + azure_commission.COMMISSION_SUCCESS_BANNER
                               + "\nSL_ROLLOVER " + json.dumps(result, sort_keys=True) + "\n\n[stderr]\n",
                }]
            elif fault == "cli-provisioning":
                output["value"] = [{
                    "code": "ProvisioningState/succeeded",
                    "message": "[stdout]\nSL_ROLLOVER " + json.dumps(result) + "\n[stderr]\n",
                }]
            return response(200, {}, output)

    arm.opener = Opener()
    runner = operator.OperatorRollover(review, cloud, arm, clock=lambda: NOW, sleep=lambda seconds: None)
    runner.leases = {name: object() for name in ("owner.json", "controller.json")}
    if fault not in {None, "location-only", "native-envelope"}:
        with pytest.raises(LifecycleBlocked):
            runner.run("qualify")
    else:
        runner.run("qualify")
        phase = cloud.documents[prefix + "/qualify.json"]
        assert phase["state"] == "completed"
        assert phase["operation_url"] == (result_url if fault == "location-only" else status_url)
        assert phase["result_url"] == result_url
        assert polls == ([result_url] if fault == "location-only" else [status_url, result_url])
    if fault not in {"claim", "already-pending"}:
        assert cloud.documents["controller.json"]["paused"] is True
        assert len(calls) == 1
        if fault not in {None, "location-only", "native-envelope"}:
            assert cloud.documents[prefix + "/qualify.json"]["state"] == "pending"
        if fault in {"invalid-header", "invalid-location"}:
            retained = cloud.documents[prefix + "/qualify.json"]
            assert retained["operation_url"] == status_url + ("&api-version=" if fault == "invalid-header" else "")
            assert retained["result_url"] == result_url and retained["accepted_status"] == 202
            assert retained["status_required"] is True and not polls
    before = len(calls)
    with pytest.raises(LifecycleBlocked):
        runner.run("qualify")
    assert len(calls) == before
    assert scopes and set(scopes) == {"https://management.azure.com/.default"}


@pytest.mark.parametrize("action", ["adopt", "release"])
@pytest.mark.parametrize("fault", [None, "action", "review_sha", "target_owner_sha", "controller_policy_sha", "extra"])
def test_native_later_phase_transport_requires_exact_caller_proof_and_never_replays(action, fault):
    document = selection()
    policy = {"schema": 1, "storage": document["source_runtime"]["storage"],
              "runtime_policy": document["source_runtime"], "job_seconds": 600}
    review = {"selection": document, "controller_policy": policy}
    target_owner = rollover.validate_selection(document, NOW)
    target_policy = {**policy, "runtime_policy": document["target_runtime"]}
    source_controller = {"schema": 1, "paused": True, "cost_paused": False, "policy_sha": digest(policy)}
    target_controller = {**source_controller, "policy_sha": digest(target_policy)}
    prefix = "first-session-rollovers/" + document["attempt_id"]
    cloud = Cloud({
        "owner.json": target_owner if action == "release" else {**document["source_owner"], "paused": True},
        "controller.json": target_controller if action == "release" else source_controller,
        prefix + ".json": {"schema": 1, "review_sha": digest(review), "source_owner": document["source_owner"]},
        prefix + "/qualify.json": {"state": "completed", "review_sha": digest(review)},
    })
    if action == "release":
        cloud.documents[prefix + "/adopt.json"] = {"state": "completed", "review_sha": digest(review)}
    original_controls = {name: copy.deepcopy(cloud.documents[name]) for name in ("owner.json", "controller.json")}
    vm = document["source_runtime"]["vm_id"]
    url = (operator.ARM_ROOT + "/subscriptions/" + vm.split("/")[2]
           + "/providers/Microsoft.Compute/locations/eastus/operations/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
           + "?api-version=2024-11-01")
    posts = []
    arm = operator.ArmClient(vm, SimpleNamespace(
        get_token=lambda scope: SimpleNamespace(token="synthetic-arm-only"),
    ))

    def response(status, headers, body):
        return nullcontext(SimpleNamespace(status=status, headers=headers,
                                           read=lambda limit: json.dumps(body).encode()))

    class Opener:
        def open(self, request, timeout):
            assert request.get_header("Authorization") == "Bearer synthetic-arm-only"
            if request.full_url.endswith("/instanceView?api-version=2024-11-01"):
                return response(200, {}, {"statuses": [{"code": "PowerState/running"}]})
            if request.method == "POST":
                posts.append(request.full_url)
                assert request.full_url == operator.ARM_ROOT + vm + "/runCommand?api-version=2024-11-01"
                assert "--first-session-rollover-" + action in json.loads(request.data)["script"][0]
                assert cloud.documents[prefix + "/" + action + ".json"]["state"] == "pending"
                return response(202, {"Location": url}, {})
            assert request.full_url == url
            result = {"schema": 1, "review_sha": digest(review), "action": action,
                      "target_owner_sha": digest(target_owner), "controller_policy_sha": digest(target_policy)}
            if fault == "action":
                result["action"] = "release" if action == "adopt" else "adopt"
            elif fault == "extra":
                result["unexpected"] = True
            elif fault:
                result[fault] = "0" * 64
            return response(200, {}, {"value": [{
                "code": "ProvisioningState/succeeded", "displayStatus": "Provisioning succeeded", "level": "Info",
                "message": "Enable succeeded: \n[stdout]\nSL_ROLLOVER "
                           + json.dumps(result, sort_keys=True) + "\n\n[stderr]\n",
            }]})

    arm.opener = Opener()
    runner = operator.OperatorRollover(review, cloud, arm, clock=lambda: NOW)
    runner.leases = {name: object() for name in original_controls}
    if fault:
        with pytest.raises(LifecycleBlocked, match="root phase proof differs"):
            runner.run(action)
        assert {name: cloud.documents[name] for name in original_controls} == original_controls
        assert cloud.documents[prefix + "/" + action + ".json"]["state"] == "pending"
    else:
        runner.run(action)
        assert cloud.documents[prefix + "/" + action + ".json"]["state"] == "completed"
        assert cloud.documents["owner.json"] == target_owner
        assert cloud.documents["controller.json"] == {**target_controller, "paused": action != "release"}
    with pytest.raises((LifecycleBlocked, AssertionError)):
        runner.run(action)
    assert len(posts) == 1


@pytest.mark.parametrize("fault", [None, "other-key", "ciphertext", "digest"])
def test_complete_sensitive_review_is_encrypted_and_authenticated(tmp_path, fault):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    public = private.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    body = rollover.raw({"source_settings": {"supabase_key": "synthetic-private-value", "webhook": "synthetic-private-url"}})
    envelope = review_builder.seal(body, public.decode())
    assert b"synthetic-private" not in rollover.raw(envelope)
    if fault == "other-key":
        private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    elif fault == "ciphertext":
        encoded = base64.b64decode(envelope["ciphertext"])
        envelope["ciphertext"] = base64.b64encode(bytes([encoded[0] ^ 1]) + encoded[1:]).decode()
    elif fault == "digest":
        envelope["sha256"] = "0" * 64
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    if fault:
        with pytest.raises((ValueError, InvalidTag, LifecycleBlocked)):
            review_builder.unseal(envelope, pem)
    else:
        output = tmp_path / "private-review.json"
        review_builder.write_operator_file(output, review_builder.unseal(envelope, pem))
        assert output.read_bytes() == body
        with pytest.raises(FileExistsError):
            review_builder.write_operator_file(output, b"never replace")


@NATIVE
def test_frozen_model_script_preserves_complete_models_without_observation(tmp_path, monkeypatch, capsys):
    import logging
    import signal
    class Model:
        def __init__(self, body=None):
            self.body = copy.deepcopy(body or selection()["source_settings"])
            self.body.update(supabase_key="synthetic-private-key", webhook="synthetic-private-webhook")

        def model_dump(self, **kwargs):
            return copy.deepcopy(self.body)

        @classmethod
        def model_validate(cls, body):
            return cls(body)
    source = Model()
    runtime = {**selection()["source_runtime"], "settings_sha": digest(source.model_dump(mode="json"))}
    request = tmp_path / "request.json"
    request.write_bytes(rollover.raw({
        "request": {"release_sha": rollover.PREDECESSOR}, "source_runtime": runtime,
        "target_acceptance": {key: value for key, value in
                              selection()["target_settings"]["broker"]["observed_cad_acceptance"].items()
                              if key in {"session_date", "accepted_at", "expires_at"}},
    }))
    calls = []

    def configuration(request, settings):
        calls.append(request["release_sha"])
        return {**runtime, "settings_sha": digest(settings.model_dump(mode="json"))}

    monkeypatch.setitem(sys.modules, "vibe.trading_bot.core.commission_probe",
                        SimpleNamespace(AppSettings=Model, configuration=configuration))
    monkeypatch.setattr(signal, "alarm", lambda *args: None)
    monkeypatch.setattr(signal, "signal", lambda *args: None)
    monkeypatch.setattr(logging, "disable", lambda *args: None)
    output = tmp_path / "models.json"
    script = review_builder.MODEL_SCRIPT.replace('Path("/review-request.json")', f"Path({str(request)!r})").replace(
        'Path("/review-output/models.json")', f"Path({str(output)!r})",
    )
    exec(compile(script, "frozen-configuration-only.py", "exec"), {})
    models = json.loads(output.read_bytes())
    assert calls == [rollover.PREDECESSOR, rollover.PREDECESSOR]
    assert models["source_settings"]["supabase_key"] == models["target_settings"]["supabase_key"] == "synthetic-private-key"
    assert models["target_runtime"]["settings_sha"] == digest(models["target_settings"])
    assert models["source_settings"] != models["target_settings"]
    assert capsys.readouterr().out == ""
    assert output.stat().st_mode & 0o777 == 0o600


@NATIVE
def test_native_actual_compose_keeps_settings_networkless_and_environment_literal(tmp_path, monkeypatch):
    import shutil
    import subprocess

    standalone = os.environ.get("STRATEGY_LAB_TEST_COMPOSE_BINARY")
    docker = shutil.which("docker")
    if not standalone and not docker:
        pytest.skip("Actual Compose parser required")
    command = [standalone] if standalone else [docker, "compose"]
    path = tmp_path / "settings.json"
    literal = "synthetic-$DO_NOT_EXPAND-${DO_NOT_EXPAND}"
    monkeypatch.setenv("DO_NOT_EXPAND", "synthetic-poison")
    environment = tmp_path / "synthetic.env"
    environment.write_text("SYNTHETIC=" + literal + "\n")
    original = tmp_path / "original.json"
    original.write_bytes(rollover.raw({"services": {"trading-bot": {
        "image": "sha256:" + selection()["source_runtime"]["image_sha"],
        "environment": {"EXPLICIT": literal.replace("$", "$$")},
        "env_file": [{"path": str(environment), "format": "raw", "required": True}],
    }}}))

    def parse(file, *options):
        parsed = subprocess.run([*command, "-f", str(file), "config", "--format", "json", *options],
                                check=True, capture_output=True, text=True, timeout=30)
        return json.loads(parsed.stdout)["services"]

    base = parse(original, "--no-env-resolution", "--no-interpolate")["trading-bot"]
    path.write_bytes(rollover.raw(review_builder.settings_compose(
        base, selection()["source_runtime"], tmp_path, "f" * 32,
    )))
    services = parse(path)
    assert set(services) == {"settings"}
    assert services["settings"]["environment"] == parse(original)["trading-bot"]["environment"]
    assert "synthetic-poison" not in str(services["settings"]["environment"])
    assert json.loads(path.read_bytes())["services"]["settings"]["env_file"] == base["env_file"]
    assert services["settings"]["network_mode"] == "none"
    assert services["settings"]["entrypoint"] == ["/app/venv/bin/python", "-c", review_builder.MODEL_SCRIPT]


@NATIVE
@pytest.mark.parametrize("failed", [False, True])
def test_native_derivation_runs_only_networkless_config_container_and_retains_it(tmp_path, monkeypatch, failed):
    import azure_stop

    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    runtime = selection()["source_runtime"]
    attempt = "f" * 32
    name = "sl-first-settings-" + attempt
    calls = []
    row = {"id": "1" * 64, "image": "sha256:" + runtime["image_sha"], "state": {"Running": False}}

    class Host:
        deploy = tmp_path / "deploy"

        def inspect(self, value):
            assert value == name
            return copy.deepcopy(row)

        def run(self, args):
            calls.append(args)
            if args[-5:] == ["config", "--format", "json", "--no-env-resolution", "--no-interpolate"]:
                return json.dumps({"services": {"trading-bot": {
                    "environment": {"SYNTHETIC": "private-value"},
                    "env_file": [{"path": "/synthetic-private.env", "format": "raw"}],
                }}})
            if args[-2:] == ["start", "settings"] and not failed:
                path = directory / "output" / "models.json"
                path.write_bytes(rollover.raw({"source_settings": {"complete": True}, "target_settings": {}}))
                path.chmod(0o600)
                os.chown(path, 1000, 1000)
            if args[0] == "wait":
                return "1" if failed else "0"
            return ""

    host = Host()
    monkeypatch.setattr(azure_stop, "DockerHost", lambda *args: host)
    if failed:
        with pytest.raises(LifecycleBlocked):
            review_builder.derive_models(host, runtime, directory, attempt, {}, {})
    else:
        models, retained = review_builder.derive_models(host, runtime, directory, attempt, {}, {})
        assert models["source_settings"] == {"complete": True} and retained == row
        assert (directory / "output" / "models.json").stat().st_uid == 0
    config = json.loads((directory / "compose.json").read_bytes())
    assert set(config["services"]) == {"settings"}
    service = config["services"]["settings"]
    assert service["network_mode"] == "none" and service["logging"] == {"driver": "none"}
    assert service["read_only"] and not service["privileged"] and service["cap_drop"] == ["ALL"]
    assert service["image"] == "sha256:" + runtime["image_sha"]
    assert ["stop", "--time", "1", name] in calls
    assert not any(args[0] in {"run", "rm", "pull", "build"} for args in calls)
    assert (directory / "compose.json").exists()


def proof(document, manifest, runtime):
    observed = {
        "proof": {"schema": 1, "runtime_policy": runtime, "broker": {
            "account_sha": digest({"account": "DU-SYNTHETIC", "currency": "CAD"}),
            "single_paper_account": True, "flat": True, "working_orders": 0, "server_version": 180,
        }},
        "container_id": "1" * 64, "empty_before": True, "excluded_inventory_sha": "2" * 64,
        "gateway_state": {"Running": False, "OOMKilled": False, "Dead": False, "Restarting": False, "ExitCode": 143},
    }
    return azure_commission.stateless_evidence(
        {"attempt_id": document["attempt_id"], "credentials_manifest_sha": digest(manifest)},
        runtime, "3" * 64, [observed, {**observed, "container_id": "4" * 64}],
        hashlib.sha256(json.dumps({"schema": 1, "mode": azure_commission.MODE, "files": {}},
                                  sort_keys=True).encode()).hexdigest(),
    )


@pytest.fixture
def native_rollover(tmp_path, monkeypatch, request):
    if getattr(request, "param", None) in {"activation", "historical-activation"}:
        temporary = tempfile.TemporaryDirectory(prefix="sl-rollover-activation-")
        request.addfinalizer(temporary.cleanup)
        tmp_path = Path(temporary.name)
        tmp_path.chmod(0o755)
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(rollover, "datetime", Clock)
    monkeypatch.setattr(azure_runtime, "verify_data_mount", lambda *args: None)
    monkeypatch.setattr(azure_runtime, "verify_deploy_links", lambda *args: None)
    for name in ("CONTROL", "PREPARATION", "COMMISSION_BASE"):
        path = tmp_path / name.lower()
        path.mkdir(mode=0o700)
        monkeypatch.setattr(rollover, name, path)
    etc = tmp_path / "etc"
    etc.mkdir()
    for name in ("DAILY", "STOP", "EVIDENCE", "READABLE", "HYDRATION", "APPROVAL", "BOOTSTRAP", "POLICY"):
        monkeypatch.setattr(rollover, name, etc / (name.lower() + ".json"))
    releases = tmp_path / "releases"
    releases.mkdir()
    monkeypatch.setattr(install_azure_host, "DAILY_POLICY", rollover.DAILY)
    monkeypatch.setattr(install_azure_host, "HOST_ACTIVATION", etc / "activation.json")
    monkeypatch.setattr(install_azure_host, "HOST_ACTIVATION_REVIEW", etc / "activation-review.json")
    monkeypatch.setattr(install_azure_host, "HOST_ACTIVATION_STATE", tmp_path / "activation-state")
    old_release = releases / rollover.PREDECESSOR
    old_release.mkdir()
    (old_release / "retained").write_bytes(b"synthetic immutable installed helper")
    monkeypatch.setattr(install_azure_host, "RELEASES", releases)
    for name, body in (
        ("WRAPPER", install_azure_host.wrapper(old_release).encode()),
        ("SUDOERS", b"synthetic exact sudoers"),
    ):
        path = etc / name.lower()
        path.write_bytes(body)
        path.chmod(0o755 if name == "WRAPPER" else 0o440)
        monkeypatch.setattr(install_azure_host, name, path)
    monkeypatch.setattr(install_azure_host, "sudoers", lambda: b"synthetic exact sudoers")
    monkeypatch.setattr(install_azure_host, "check_abort_controls", lambda *args, **kwargs: None)
    document = selection()
    normalized = getattr(request, "param", None) == "normalized"
    if normalized:
        for key in ("source_settings", "target_settings"):
            acceptance = document[key]["broker"]["observed_cad_acceptance"]
            for name in ("accepted_at", "expires_at"):
                acceptance[name] = acceptance[name].replace("+00:00", "Z")
        document["source_runtime"]["settings_sha"] = digest(document["source_settings"])
        document["target_runtime"]["settings_sha"] = digest(document["target_settings"])
        document["source_owner"]["config_sha"] = digest(document["source_runtime"])
        document["source_owner"]["first_install"]["policy_sha"] = digest(document["source_runtime"])
    root = tmp_path / "disk"
    root.mkdir(mode=0o700)
    (root / "commissioning").mkdir(mode=0o700)
    document["source_owner"]["first_install"]["data_root"] = str(root)
    document["previous_tree_sha256"] = install_azure_host.tree_digest(old_release)
    old_acceptance = document["source_settings"]["broker"]["observed_cad_acceptance"]
    manifest = {
        "schema": 1, "vault": "synthetic-vault", "versions": {key: "1" * 32 for key in azure_runtime.SECRET_TARGETS},
        "config": {
            "DASHBOARD__ENABLED": "true", "DASHBOARD__REMOTE_PROVIDER": "supabase",
            "DASHBOARD__SYMBOLS": '["QQQ","AMZN","GOOGL","MSFT","TSLA"]',
            "DASHBOARD__SUPABASE_URL": "https://synthetic.supabase.co",
            "OPERATIONAL_METRICS__REMOTE_ENABLED": "true",
            "OPERATIONAL_METRICS__SUPABASE_URL": "https://synthetic.supabase.co",
            "BROKER__IB_ACCOUNT_BASE_CURRENCY": "CAD",
            azure_runtime.CAD_ACCEPTANCE_KEY: json.dumps({k: v for k, v in old_acceptance.items() if k != "account_id"}),
        },
    }
    target_manifest = copy.deepcopy(manifest)
    if normalized:
        template = json.loads(manifest["config"][azure_runtime.CAD_ACCEPTANCE_KEY])
        for key in ("accepted_at", "expires_at"):
            template[key] = template[key].replace("Z", "+00:00")
        manifest["config"][azure_runtime.CAD_ACCEPTANCE_KEY] = json.dumps(template)
    target_manifest["config"][azure_runtime.CAD_ACCEPTANCE_KEY] = json.dumps({
        k: v for k, v in document["target_settings"]["broker"]["observed_cad_acceptance"].items() if k != "account_id"
    })
    credentials, controller_path = etc / "original-credentials.json", etc / "original-controller.json"
    daily = {
        "schema": 1, "runtime_policy": document["source_runtime"], "credentials_manifest": str(credentials),
        "data_root": str(root), "first_install": document["source_owner"]["first_install"],
    }
    controller = {"schema": 1, "storage": document["source_runtime"]["storage"],
                  "runtime_policy": document["source_runtime"], "job_seconds": 600}
    old_evidence = proof(document, manifest, document["source_runtime"])
    stop = {
        "schema": 2, "binding": "/run/strategy-lab/bootstrap.json", "data_root": str(root),
        "data_uuid": document["source_runtime"]["data_uuid"], "credentials_manifest": str(credentials),
        "gateway_image_sha": azure_commission.GATEWAY_ID, "gateway_nonsecret_files": [],
        "gateway_restore_evidence_sha": digest(old_evidence), "deadline_seconds": 900,
        "gateway_recovery_mode": azure_commission.MODE,
    }
    readable = copy.deepcopy(manifest)
    if getattr(request, "param", None) in {"historical", "historical-activation"}:
        template = json.loads(readable["config"][azure_runtime.CAD_ACCEPTANCE_KEY])
        template.update(session_date="2026-12-14", accepted_at="2026-12-14T02:00:00Z",
                        expires_at="2026-12-15T02:00:00Z")
        readable["config"][azure_runtime.CAD_ACCEPTANCE_KEY] = json.dumps(template)
    files = {rollover.DAILY: daily, rollover.STOP: stop, rollover.EVIDENCE: old_evidence,
             rollover.READABLE: readable, credentials: manifest, controller_path: controller}
    for path, body in files.items():
        padding = b" " * 80000 if getattr(request, "param", None) in {
            "large-intent", "large-intent-activation",
        } and path in (rollover.DAILY, rollover.STOP, rollover.EVIDENCE, rollover.READABLE) else b""
        if getattr(request, "param", None) == "oversized-intent":
            padding = b"\n" * 100000
        path.write_bytes(rollover.raw(body) + padding)
        path.chmod(0o600)
        if getattr(request, "param", None) in {
            "activation", "historical-activation", "large-intent-activation",
        } and path in (
            rollover.DAILY, rollover.STOP, rollover.EVIDENCE, rollover.READABLE,
        ):
            path.chmod(0o640)
            os.chown(path, 0, 1000)
    containers = {
        "sl-commission-" + "7" * 32 + "-initial-probe": {
            "id": "8" * 64, "image": "sha256:" + "b" * 64, "restart": "no",
            "state": {"Running": False, "Restarting": False, "Dead": False, "OOMKilled": False},
            "readonly": True, "command": ["synthetic-readonly-probe"],
            "mounts": [
                {"Type": "bind", "Source": "/synthetic/request", "Destination": "/request",
                 "Mode": "ro", "RW": False, "Propagation": "rprivate"},
                {"Type": "volume", "Source": "/synthetic/volume", "Destination": "/output",
                 "Name": "synthetic-output", "Driver": "local",
                 "Mode": "rw", "RW": True, "Propagation": ""},
            ],
        },
    }
    host = SimpleNamespace(
        run=lambda args: "\n".join(containers) if args[0] == "container" else "",
        inspect=lambda name: copy.deepcopy(containers[name]),
    )
    review = {
        "selection": document, "commission": {
            "schema": 1, "attempt_id": document["attempt_id"], "data_root": str(root),
            "data_uuid": document["source_runtime"]["data_uuid"], "release_sha": rollover.PREDECESSOR,
            "bot_image_sha": document["source_runtime"]["image_sha"],
            "credentials_manifest": str(rollover.DAILY.with_name("credentials-rollover-" + document["attempt_id"] + ".json")),
            "storage": document["source_runtime"]["storage"], "vm_id": document["source_runtime"]["vm_id"],
            "calendar_first": "2026-12-16", "calendar_last": "2026-12-18",
            "expires_at": document["expires_at"], "exclusive_paper_login_reviewed": True,
        },
        "files": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in files},
        "trees": {str(path): azure_commission.commissioning_history_digest(path)
                  for path in (root / "commissioning", rollover.PREPARATION, rollover.COMMISSION_BASE)},
        "containers": copy.deepcopy(containers), "target_credentials": target_manifest,
        "controller_policy_path": str(controller_path),
        "controller_policy": controller,
    }
    rollover.POLICY.write_bytes(rollover.raw(review))
    rollover.POLICY.chmod(0o600)
    cloud = Cloud({
        "owner.json": document["source_owner"],
        "controller.json": {"schema": 1, "paused": False, "cost_paused": False, "policy_sha": digest(controller)},
    })
    receipts, backups = Cloud(), Cloud()
    instance = rollover.Rollover(review, host, cloud, receipts, backups, clock=lambda: NOW)
    originals = {str(path): path.read_bytes() for path in files}
    calls = []
    monkeypatch.setattr(azure_commission, "CONTROL", azure_commission.CONTROL)
    monkeypatch.setattr(azure_commission, "ABORT_CONTROL", azure_commission.ABORT_CONTROL)

    def commission(policy, transition):
        calls.append("readonly-cold-login")
        assert transition.helper_release == document["helper_release"] and policy["release_sha"] == rollover.PREDECESSOR
        assert transition.cloud_read("owner.json")[0]["paused"] is True
        candidate = transition.workspace / document["attempt_id"] / "gateway-restore-evidence.json"
        candidate.parent.mkdir(parents=True)
        candidate.write_bytes(rollover.raw(proof(document, target_manifest, document["target_runtime"])))
        candidate.chmod(0o600)

    monkeypatch.setattr(azure_commission, "_commission", commission)
    monkeypatch.setattr(azure_resume, "deployment_child", lambda *args: (calls.append("uid1000-hydrate") or (0, b"")))
    class Arm:
        def power(self):
            return "running"

        def begin(self, action, request, script):
            assert action == "runCommand"
            assert "--first-session-rollover-" in script
            assert not any(token in script for token in ("Bearer", "accessToken", "az login"))
            phase = script.rsplit("--first-session-rollover-", 1)[1]
            before = list(cloud.writes)
            result = getattr(instance, phase)()
            assert cloud.writes == before, "VM Reader must never write or lease control"
            if getattr(self, "native_transport", False):
                return 200, {}, {"value": [{
                    "code": "ProvisioningState/succeeded", "displayStatus": "Provisioning succeeded", "level": "Info",
                    "message": "Enable succeeded: \n[stdout]\n" + (
                        azure_commission.COMMISSION_SUCCESS_BANNER + "\n" if phase == "qualify" else ""
                    ) + "SL_ROLLOVER " + json.dumps(result, sort_keys=True) + "\n\n[stderr]\n",
                }]}
            return 200, {}, {"value": [{
                "code": "ComponentStatus/StdOut/succeeded", "message": "SL_ROLLOVER " + json.dumps(result),
            }]}

    runner = operator.OperatorRollover(review, cloud, Arm(), clock=lambda: NOW)
    runner.leases = {name: SimpleNamespace(renew=lambda **kwargs: None) for name in ("owner.json", "controller.json")}

    def freeze():
        prefix = runner.prefix
        cloud.documents[prefix + ".json"] = {
            "schema": 1, "review_sha": digest(review), "source_owner": copy.deepcopy(document["source_owner"]),
        }
        cloud.documents[prefix + "/qualify.json"] = {
            "schema": 1, "review_sha": digest(review), "action": "qualify", "state": "pending",
        }
        cloud.documents["owner.json"]["paused"] = True
        cloud.documents["controller.json"]["paused"] = True

    return SimpleNamespace(instance=instance, cloud=cloud, containers=containers, originals=originals,
                           calls=calls, receipts=receipts, backups=backups, manifest=target_manifest,
                           operator=runner, freeze=freeze)


@NATIVE
def test_native_retained_inspects_allow_only_mount_array_reordering(native_rollover):
    fixture = native_rollover
    inspect = fixture.instance.host.inspect

    def reordered(name):
        document = inspect(name)
        document["mounts"].reverse()
        return document

    fixture.instance.host.inspect = reordered
    fixture.instance.check()
    assert fixture.cloud.writes == []
    assert fixture.instance.review["containers"] == fixture.containers


@pytest.fixture
def native_builder(native_rollover, monkeypatch):
    import azure.storage.blob
    import azure_stop
    import vibe.trading_bot.core.azure_coordination as coordination
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    fixture = native_rollover
    previous = fixture.instance
    for name in ("BOOTSTRAP", "COMMISSION_BASE", "CONTROL", "DAILY", "EVIDENCE", "POLICY",
                 "PREPARATION", "READABLE", "STOP"):
        monkeypatch.setattr(review_builder, name, getattr(rollover, name))
    monkeypatch.setattr(review_builder, "datetime", rollover.datetime)
    input_path = rollover.DAILY.parent / "review-input.json"
    monkeypatch.setattr(review_builder, "INPUT", input_path)
    old = install_azure_host.RELEASES / rollover.PREDECESSOR
    lock = old / "requirements.lock"
    lock.write_bytes(b"synthetic-original-lock")
    document = previous.document
    document["previous_tree_sha256"] = install_azure_host.tree_digest(old)
    document["previous_lock_sha256"] = hashlib.sha256(lock.read_bytes()).hexdigest()
    private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    public = private.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    thin = {key: value for key, value in document.items() if key not in {
        "source_runtime", "target_runtime", "source_owner", "source_settings", "target_settings",
    }}
    thin.update(
        operator_public_key=public.decode(), controller_policy_path=previous.review["controller_policy_path"],
        exclusive_paper_login_reviewed=True,
        target_acceptance={key: value for key, value in
                           document["target_settings"]["broker"]["observed_cad_acceptance"].items()
                           if key in {"session_date", "accepted_at", "expires_at"}},
    )
    input_path.write_bytes(rollover.raw(thin))
    input_path.chmod(0o600)
    # This fixture starts before a full root review exists; only its own synthetic input is removed.
    rollover.POLICY.unlink()
    checks = []
    monkeypatch.setattr(install_azure_host, "check_host", lambda sha: checks.append(sha))
    monkeypatch.setattr(coordination, "read_json_url",
                        lambda *args: {"resourceId": document["source_runtime"]["vm_id"]})
    clients = {"control": fixture.cloud, "receipts": fixture.receipts, "backups": fixture.backups}

    class Client:
        def __init__(self, **kwargs):
            self.container = clients[kwargs["container_name"]]

        def __enter__(self):
            return self.container

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(azure.storage.blob, "ContainerClient", Client)
    host = previous.host
    old_run = host.run
    host.deploy = Path("/synthetic/deploy")
    host.run = lambda args: rollover.PREDECESSOR if args[0] == "image" else old_run(args)
    monkeypatch.setattr(azure_stop, "DockerHost", lambda *args: host)
    fixture.builder = SimpleNamespace(input_path=input_path, thin=thin, document=document,
                                      private=private, checks=checks, reordered=False)

    def derive(host, runtime, directory, attempt, request, acceptance):
        assert runtime == document["source_runtime"] and request["release_sha"] == rollover.PREDECESSOR
        assert set(acceptance) == {"session_date", "accepted_at", "expires_at"}
        name = "sl-first-settings-" + attempt
        fixture.containers[name] = copy.deepcopy(next(iter(fixture.containers.values())))
        if fixture.builder.reordered:
            inspect = host.inspect

            def reorder(value):
                result = inspect(value)
                result["mounts"].reverse()
                return result

            host.inspect = reorder
        return ({key: document[key] for key in ("source_settings", "target_settings", "target_runtime")},
                fixture.containers[name])

    monkeypatch.setattr(review_builder, "derive_models", derive)
    return fixture


@NATIVE
@pytest.mark.parametrize("native_rollover", [None, "historical"], indirect=True)
@pytest.mark.parametrize("login_reviewed,prior_attempt,reordered", [
    (True, False, False), (False, False, False), (True, True, False), (True, False, True),
])
def test_native_private_builder_derives_bound_review_without_exporting_settings(
        native_builder, capsys, login_reviewed, prior_attempt, reordered):
    from cryptography.hazmat.primitives import serialization

    fixture = native_builder
    builder = fixture.builder
    document, checks = builder.document, builder.checks
    builder.thin["exclusive_paper_login_reviewed"] = login_reviewed
    builder.input_path.write_bytes(rollover.raw(builder.thin))
    builder.reordered = reordered
    if prior_attempt:
        (rollover.CONTROL / ("review-" + "0" * 32)).mkdir(mode=0o700)
    if not login_reviewed or prior_attempt:
        with pytest.raises(LifecycleBlocked):
            review_builder.build_review()
        assert checks == ([document["helper_release"]] if prior_attempt else [])
        assert fixture.cloud.writes == [] and not rollover.POLICY.exists()
        assert not any(name.startswith("sl-first-settings-") for name in fixture.containers)
        return
    review_builder.build_review()
    full = azure_runtime.read_reviewed_manifest(rollover.POLICY)
    assert checks == [document["helper_release"]]
    assert full["selection"]["source_settings"] == document["source_settings"]
    assert full["selection"]["target_settings"] == document["target_settings"]
    artifact = "first-session-reviews/" + document["attempt_id"] + ".encrypted.json"
    encrypted = fixture.receipts.documents[artifact]
    pem = builder.private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    )
    assert json.loads(review_builder.unseal(encrypted, pem)) == full
    assert OBSERVED_CAD_POLICY.encode() not in rollover.raw(encrypted)
    assert fixture.cloud.writes == [] and fixture.cloud.documents["owner.json"] == document["source_owner"]
    assert rollover.POLICY.stat().st_mode & 0o777 == 0o600
    assert "DU-SYNTHETIC" not in capsys.readouterr().out
    for path, body in fixture.originals.items():
        assert Path(path).read_bytes() == body


@NATIVE
@pytest.mark.parametrize("native_rollover", ["historical"], indirect=True)
def test_native_historical_readable_dates_are_bound_without_rewriting_originals(native_rollover):
    fixture = native_rollover
    credentials = Path(azure_runtime.read_reviewed_manifest(rollover.DAILY)["credentials_manifest"])
    assert rollover.READABLE.read_bytes() != credentials.read_bytes()
    fixture.instance.documents()
    for path, body in fixture.originals.items():
        assert Path(path).read_bytes() == body
    assert fixture.cloud.writes == fixture.receipts.writes == fixture.backups.writes == []


@NATIVE
@pytest.mark.parametrize("stage", ["root", "release", "phase", "capture", "complete"])
@pytest.mark.parametrize("mode", [0o700, 0o750, 0o755])
def test_native_postroot_retains_account_replay_producer_stages(expired_qualified, stage, mode):
    fixture, selected = expired_qualified, expired_qualified.derived
    runtime = fixture.postroot.generation.parent.parent
    runtime.chmod(mode)
    replay = runtime / "account-replay"
    replay.mkdir(mode=0o700)
    paths = [replay]
    if stage != "root":
        release = replay / selected.release
        release.mkdir(mode=0o700)
        paths.append(release)
        if stage != "release":
            initial = release / "initial"
            initial.mkdir(mode=0o700)
            paths.append(initial)
            if stage != "phase":
                capture = initial / "account-capture.json"
                capture.write_bytes(b'{"synthetic_private_capture":"never-export-this-value"}')
                capture.chmod(0o600)
                paths.append(capture)
                if stage == "complete":
                    expected = initial / "expected.json"
                    expected.write_bytes(b'{"synthetic_private_expectation":17}')
                    expected.chmod(0o600)
                    paths.append(expected)
    for path in paths:
        os.chown(path, 1000, 1000)
    before_bytes = {path: path.read_bytes() for path in paths if path.is_file()}
    context = closure.root_context(selected.path, postroot=True)
    before = postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    snapshot = closure.root_snapshot(selected.path, selected.release, context)
    assert snapshot["postroot"]["credentials"] == before
    assert len(before["retained_runtime"]["account-replay"]) == 64
    assert "never-export-this-value" not in repr(snapshot)
    assert all(path.read_bytes() == body for path, body in before_bytes.items())
    postroot.verify_active_selection(before, before, selected.full, runtime.parent, fixture.postroot.deploy)
    if before_bytes:
        changed_path = next(iter(before_bytes))
        changed_path.write_bytes(b'{"synthetic_private_capture":"changed"}')
        changed = postroot.credential_state(runtime.parent, fixture.postroot.deploy)
        with pytest.raises(LifecycleBlocked, match="retained runtime"):
            postroot.verify_active_selection(before, changed, selected.full, runtime.parent, fixture.postroot.deploy)
    assert fixture.calls == []


@NATIVE
@pytest.mark.parametrize("fault", [
    "root-mode", "root-owner", "root-group", "root-symlink", "release-name", "phase-name",
    "unknown-file", "expected-only", "file-symlink", "file-hardlink", "file-mode", "file-group",
    "file-too-large", "too-many-releases", "aggregate-too-large", "changed-during-read", "deadline",
])
def test_native_postroot_refuses_unsafe_retained_account_replay(expired_qualified, monkeypatch, fault):
    fixture = expired_qualified
    runtime = fixture.postroot.generation.parent.parent
    replay = runtime / "account-replay"
    release = replay / fixture.derived.release
    initial = release / "initial"
    for path in (replay, release, initial):
        path.mkdir(mode=0o700)
        os.chown(path, 1000, 1000)
    capture = initial / "account-capture.json"
    capture.write_bytes(b'{"synthetic_private_capture":true}')
    capture.chmod(0o600)
    os.chown(capture, 1000, 1000)
    if fault == "root-mode":
        replay.chmod(0o750)
    elif fault == "root-owner":
        os.chown(replay, 0, 1000)
    elif fault == "root-group":
        os.chown(replay, 1000, 0)
    elif fault == "root-symlink":
        outside = runtime.parent / "outside-replay"
        replay.rename(outside)
        replay.symlink_to(outside, target_is_directory=True)
    elif fault == "release-name":
        release.rename(replay / "unreviewed")
    elif fault == "phase-name":
        initial.rename(release / "unknown")
    elif fault == "unknown-file":
        (initial / "unexpected.json").write_bytes(b"{}")
    elif fault == "expected-only":
        capture.rename(initial / "expected.json")
    elif fault == "file-symlink":
        outside = runtime.parent / "outside-capture"
        capture.rename(outside)
        capture.symlink_to(outside)
    elif fault == "file-hardlink":
        os.link(capture, runtime.parent / "capture-alias")
    elif fault == "file-mode":
        capture.chmod(0o644)
    elif fault == "file-group":
        os.chown(capture, 1000, 0)
    elif fault == "file-too-large":
        capture.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    elif fault == "too-many-releases":
        for value in range(65):
            extra = replay / f"{value:040x}"
            if not extra.exists():
                extra.mkdir(mode=0o700)
                os.chown(extra, 1000, 1000)
    elif fault == "aggregate-too-large":
        capture.write_bytes(b"x" * (2 * 1024 * 1024))
        for value in range(8):
            extra = replay / f"{value:040x}"
            phase = extra / "initial"
            for path in (extra, phase):
                path.mkdir(mode=0o700)
                os.chown(path, 1000, 1000)
            path = phase / capture.name
            path.write_bytes(b"x" * (2 * 1024 * 1024))
            path.chmod(0o600)
            os.chown(path, 1000, 1000)
    elif fault == "changed-during-read":
        original_binding = postroot.binding
        changed = False

        def mutate_after_read(path, **kwargs):
            nonlocal changed
            observed = original_binding(path, **kwargs)
            if path == capture and not changed:
                changed = True
                capture.write_bytes(b'{"synthetic_private_capture":"raced"}')
            return observed

        monkeypatch.setattr(postroot, "binding", mutate_after_read)
    elif fault == "deadline":
        ticks = iter((0, 31))
        monkeypatch.setattr(postroot, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    with pytest.raises(LifecycleBlocked):
        postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    assert replay.exists() and fixture.calls == []


@NATIVE
@pytest.mark.parametrize("legacy", [False, True])
def test_native_postroot_does_not_add_replay_to_retained_credential_history(expired_qualified, legacy):
    fixture = expired_qualified
    runtime = fixture.postroot.generation.parent.parent
    previous = postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    if legacy:
        previous.pop("runtime")
    retained = copy.deepcopy(previous)
    replay = runtime / "account-replay"
    replay.mkdir(mode=0o700)
    os.chown(replay, 1000, 1000)
    current = postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    for before, after in ((previous, current), (current, {**previous, "runtime": current["runtime"]})):
        with pytest.raises(LifecycleBlocked, match="retained runtime"):
            postroot.verify_active_selection(before, after, fixture.derived.full, runtime.parent, fixture.postroot.deploy)
    assert previous == retained and fixture.calls == []


@NATIVE
@pytest.mark.parametrize("mode", [0o700, 0o750, 0o755])
def test_native_postroot_snapshot_accepts_and_binds_nonwritable_runtime_parent(expired_qualified, mode):
    fixture, selected = expired_qualified, expired_qualified.derived
    runtime = fixture.postroot.generation.parent.parent
    runtime.chmod(mode)
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    context = closure.root_context(selected.path, postroot=True)
    before = postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    snapshot = closure.root_snapshot(selected.path, selected.release, context)
    assert snapshot["postroot"]["credentials"] == before
    assert before["runtime"] == {"uid": 1000, "gid": 1000, "mode": mode}
    assert postroot.credential_state(runtime.parent, fixture.postroot.deploy) == before
    assert fixture.cloud.documents == before_cloud and fixture.calls == []


@NATIVE
@pytest.mark.parametrize("mode", [0o770, 0o707, 0o600, 0o1700])
def test_native_postroot_refuses_unsafe_runtime_parent_without_mutation(expired_qualified, mode):
    fixture = expired_qualified
    runtime = fixture.postroot.generation.parent.parent
    runtime.chmod(mode)
    with pytest.raises(LifecycleBlocked, match="owner rwx"):
        postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    assert stat.S_IMODE(runtime.stat().st_mode) == mode
    assert fixture.calls == []


@NATIVE
@pytest.mark.parametrize("legacy", [False, True])
def test_native_postroot_retained_runtime_mode_is_not_silently_normalized(expired_qualified, legacy):
    fixture = expired_qualified
    runtime = fixture.postroot.generation.parent.parent
    previous = postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    if legacy:
        previous.pop("runtime")
    original = copy.deepcopy(previous)
    current = postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    postroot.verify_active_selection(previous, current, fixture.derived.full, runtime.parent, fixture.postroot.deploy)
    runtime.chmod(0o750)
    changed = postroot.credential_state(runtime.parent, fixture.postroot.deploy)
    with pytest.raises(LifecycleBlocked, match="runtime directory permissions"):
        postroot.verify_active_selection(previous, changed, fixture.derived.full, runtime.parent, fixture.postroot.deploy)
    assert previous == original and fixture.calls == []


@NATIVE
@pytest.mark.parametrize("fault", [
    "vault", "version", "config", "currency", "symbols", "extra-root", "missing-acceptance",
    "policy", "shared-policy", "account", "missing-date", "extra-date", "nonstring-date",
    "bad-date", "compact-date", "naive-time", "bad-time", "reversed-time", "equal-time",
    "malformed-json", "duplicate-key",
])
def test_native_readable_metadata_faults_refuse_before_any_derivation(native_builder, fault):
    fixture = native_builder
    metadata = azure_runtime.read_reviewed_manifest(rollover.READABLE)
    template = json.loads(metadata["config"][azure_runtime.CAD_ACCEPTANCE_KEY])
    if fault == "vault":
        metadata["vault"] = "other-vault"
    elif fault == "version":
        metadata["versions"][next(iter(metadata["versions"]))] = "2" * 32
    elif fault == "config":
        metadata["config"]["BROKER__IB_ACCOUNT_DATA_TIMEOUT_SECONDS"] = "5"
    elif fault == "currency":
        metadata["config"]["BROKER__IB_ACCOUNT_BASE_CURRENCY"] = "USD"
    elif fault == "symbols":
        metadata["config"]["DASHBOARD__SYMBOLS"] = '["QQQ"]'
    elif fault == "extra-root":
        metadata["risk"] = "changed"
    elif fault in {"policy", "shared-policy"}:
        template["policy"] = "unreviewed-policy"
    elif fault == "account":
        template["account_id"] = "DU-OTHER"
    elif fault == "missing-date":
        del template["session_date"]
    elif fault == "extra-date":
        template["renewed_at"] = NOW.isoformat()
    elif fault == "nonstring-date":
        template["session_date"] = True
    elif fault == "bad-date":
        template["session_date"] = "2026-02-30"
    elif fault == "compact-date":
        template["session_date"] = "20261216"
    elif fault == "naive-time":
        template["accepted_at"] = "2026-12-16T02:00:00"
    elif fault == "bad-time":
        template["expires_at"] = "tomorrow"
    elif fault == "reversed-time":
        template["accepted_at"], template["expires_at"] = template["expires_at"], template["accepted_at"]
    elif fault == "equal-time":
        template["accepted_at"] = template["expires_at"]
    metadata["config"][azure_runtime.CAD_ACCEPTANCE_KEY] = json.dumps(template)
    if fault == "missing-acceptance":
        del metadata["config"][azure_runtime.CAD_ACCEPTANCE_KEY]
    elif fault == "malformed-json":
        metadata["config"][azure_runtime.CAD_ACCEPTANCE_KEY] = "{"
    elif fault == "duplicate-key":
        metadata["config"][azure_runtime.CAD_ACCEPTANCE_KEY] = json.dumps(template)[:-1] + ', "policy":"other"}'
    rollover.READABLE.write_bytes(rollover.raw(metadata))
    if fault == "shared-policy":
        credentials = Path(azure_runtime.read_reviewed_manifest(rollover.DAILY)["credentials_manifest"])
        credentials.write_bytes(rollover.raw(metadata))
    before = {path: Path(path).read_bytes() for path in fixture.originals}
    with pytest.raises((LifecycleBlocked, azure_runtime.RuntimeBlocked)):
        review_builder.build_review()
    assert not rollover.POLICY.exists() and not list(rollover.CONTROL.iterdir())
    assert not any(name.startswith("sl-first-settings-") for name in fixture.containers)
    assert fixture.cloud.writes == fixture.receipts.writes == fixture.backups.writes == []
    assert all(Path(path).read_bytes() == body for path, body in before.items())


@pytest.fixture
def failed_prederivation(native_builder, monkeypatch):
    fixture = native_builder
    builder = fixture.builder
    monkeypatch.setattr(review_builder, "RETIRE_REVIEW", rollover.DAILY.with_name("retirement-review.json"))
    fixture.cloud.leased = False
    (rollover.CONTROL / "operation.lock").touch(mode=0o600)
    builder.thin["expires_at"] = (NOW - timedelta(minutes=1)).isoformat()
    builder.input_path.write_bytes(rollover.raw(builder.thin) + b"\n")
    builder.original_input = builder.input_path.read_bytes()
    builder.original_owner = copy.deepcopy(fixture.cloud.documents["owner.json"])
    builder.baseline = original_probes(fixture.receipts, fixture.backups)
    return fixture


@NATIVE
def test_native_versioned_input_cannot_replace_unretired_attempt(native_builder):
    builder = native_builder.builder
    before = builder.input_path.read_bytes()
    path = builder.input_path.with_name(
        "azure-first-session-review-input-" + builder.thin["attempt_id"] + ".json",
    )
    path.write_bytes(before)
    path.chmod(0o600)
    with pytest.raises(LifecycleBlocked, match="closed prior retirement"):
        review_builder.build_review(path)
    assert builder.input_path.read_bytes() == before
    assert not rollover.POLICY.exists()
    assert native_builder.cloud.writes == native_builder.receipts.writes == native_builder.backups.writes == []


def approve_retirement(fixture):
    builder = fixture.builder
    snapshot_sha = review_builder.retire_prederivation(
        builder.input_path, observe_release=builder.thin["helper_release"],
    )
    evidence = builder.input_path.parent / (
        "azure-first-session-retirement-evidence-" + builder.thin["attempt_id"] + ".bin"
    )
    evidence.write_bytes(b"synthetic original selection and before-derivation failure evidence\n")
    evidence.chmod(0o600)
    builder.failure_evidence = evidence.read_bytes()
    approval = {
        "schema": 1, "attempt_id": builder.thin["attempt_id"],
        "helper_release": builder.thin["helper_release"],
        "expires_at": (review_builder.datetime.now() + timedelta(minutes=5)).isoformat(),
        "snapshot_sha256": snapshot_sha, "failure_evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
        "failure_observed_before_derivation": True,
    }
    review_builder.RETIRE_REVIEW.write_bytes(rollover.raw(approval))
    review_builder.RETIRE_REVIEW.chmod(0o600)


@pytest.fixture
def expired_derived(failed_prederivation, monkeypatch):
    fixture = failed_prederivation
    builder = fixture.builder
    approve_retirement(fixture)
    original_head = review_builder.retire_prederivation(builder.input_path)
    clock = SimpleNamespace(value=NOW + timedelta(hours=19))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.value

    for module in (closure, rollover, review_builder):
        monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(closure, "require_quiescent_processes", lambda: None)
    thin = copy.deepcopy(builder.thin)
    thin.update(
        attempt_id="6" * 32, target_grant="5" * 32,
        helper_release="975e60348a7d308b4f76e95578100f8bfd7b77f8",
        target_session="2026-12-18", expires_at=(clock.value + timedelta(minutes=14)).isoformat(),
        preparation={"schema": 1, "previous_retirement_sha256": original_head, "artifacts": builder.baseline},
        target_acceptance={"session_date": "2026-12-18", "accepted_at": clock.value.isoformat(),
                           "expires_at": "2026-12-19T02:00:00+00:00"},
    )
    builder.document["target_settings"]["broker"]["observed_cad_acceptance"].update(thin["target_acceptance"])
    for key in ("accepted_at", "expires_at"):
        acceptance = builder.document["target_settings"]["broker"]["observed_cad_acceptance"]
        acceptance[key] = acceptance[key].replace("+00:00", "Z")
    builder.document["target_runtime"]["settings_sha"] = digest(builder.document["target_settings"])
    path = builder.input_path.with_name("azure-first-session-review-input-" + thin["attempt_id"] + ".json")
    path.write_bytes(rollover.raw(thin))
    path.chmod(0o600)
    review_builder.build_review(path)
    full = azure_runtime.read_reviewed_manifest(rollover.POLICY)
    helper = install_azure_host.RELEASES / thin["helper_release"]
    helper.mkdir(mode=0o755)
    (helper / "frozen-sidecar").write_bytes(b"synthetic installed immutable sidecar")
    for prefix, document in (
        ("preparing-", {"schema": 1, "review_sha": digest(full)}),
        ("prepared-", {"schema": 2, "review_sha": digest(full),
                       "tree_sha256": install_azure_host.tree_digest(helper)}),
    ):
        marker = rollover.CONTROL / (prefix + thin["helper_release"] + ".json")
        marker.write_bytes(rollover.raw(document))
        marker.chmod(0o600)
    monkeypatch.setattr(rollover, "ABORT", rollover.DAILY.parent / "sidecar-abort")
    rollover.ABORT.write_bytes(install_azure_host.wrapper(helper).replace(
        "/launcher.py\n", "/launcher.py --first-session-rollover-abort\n").encode())
    rollover.ABORT.chmod(0o755)
    prefix = "first-session-rollovers/" + thin["attempt_id"]
    pending = {"schema": 1, "review_sha": digest(full), "action": "qualify", "state": "pending",
               "request_id": "a" * 32, "operation_url": None, "result_url": None}
    fixture.cloud.documents.update({
        prefix + ".json": {"schema": 1, "review_sha": digest(full), "source_owner": full["selection"]["source_owner"]},
        prefix + "/qualify.json": pending,
    })
    for name in ("owner.json", "controller.json"):
        fixture.cloud.documents[name]["paused"] = True
    clock.value += timedelta(minutes=20)
    witness = {"schema": 1, "phase": "expired-derived-before-root-qualification-quiescent",
               "attempt_id": thin["attempt_id"], "review_sha": digest(full),
               "observed_utc": clock.value.isoformat(), "not_a_trading_shutdown_receipt_or_future_admission": True}
    witness["quiescence_sha"] = digest(witness)
    proof_path = rollover.CONTROL / ("failed-pre-root-quiescence-" + thin["attempt_id"] + ".json")
    proof_path.write_bytes(rollover.raw(witness))
    proof_path.chmod(0o600)
    install_logs = {
        "sidecar-install-975e60348a7d308b4f76e95578100f8bfd7b77f8.log":
            b"synthetic retained pre-intent installer refusal; not actual host evidence\n",
        "sidecar-install-original-python312-975e60348a7d308b4f76e95578100f8bfd7b77f8.log":
            b"synthetic retained original-interpreter installer output; not actual host evidence\n",
    }
    for name, body in install_logs.items():
        log = rollover.CONTROL / name
        log.write_bytes(body)
        log.chmod(0o600)
    fixture.derived = SimpleNamespace(
        path=path, thin=thin, full=full, clock=clock, release="3" * 40, original_head=original_head,
        root_policy=rollover.POLICY.read_bytes(), abort=rollover.ABORT.read_bytes(), witness=proof_path.read_bytes(),
        pending=copy.deepcopy(pending), original_input=path.read_bytes(), prefix=prefix,
        install_logs=install_logs,
    )
    return fixture


@pytest.fixture
def expired_qualified(expired_derived, monkeypatch, request):
    fixture, selected = expired_derived, expired_derived.derived
    variant = getattr(request, "param", None)
    if variant in {"prior-closed", "prior-closed-with-account-replay"}:
        approve_derived(fixture)
        ready = closure.root_close(selected.path, selected.release)
        closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
        closure.root_close(selected.path, selected.release, finalize=True)
        head, records = rollover.retirement_history()
        thin = copy.deepcopy(selected.thin)
        thin.update(attempt_id="9" * 32, target_grant="b" * 32, helper_release="1" * 40,
                    expires_at=(selected.clock.value + timedelta(minutes=14)).isoformat(),
                    preparation={"schema": 2, "previous_retirement_sha256": head,
                                 "artifacts": fixture.builder.baseline,
                                 "history": records[head]["snapshot"]["history"]})
        path = selected.path.with_name("azure-first-session-review-input-" + thin["attempt_id"] + ".json")
        path.write_bytes(rollover.raw(thin))
        path.chmod(0o600)
        review_builder.build_review(path)
        full = azure_runtime.read_reviewed_manifest(rollover.POLICY)
        helper = install_azure_host.RELEASES / thin["helper_release"]
        helper.mkdir(mode=0o755)
        (helper / "frozen-sidecar").write_bytes(b"synthetic later immutable helper")
        for prefix, body in (
            ("preparing-", {"schema": 1, "review_sha": digest(full)}),
            ("prepared-", {"schema": 2, "review_sha": digest(full),
                           "tree_sha256": install_azure_host.tree_digest(helper)}),
        ):
            target = rollover.CONTROL / (prefix + thin["helper_release"] + ".json")
            target.write_bytes(rollover.raw(body))
            target.chmod(0o600)
        rollover.ABORT.write_bytes(install_azure_host.wrapper(helper).replace(
            "/launcher.py\n", "/launcher.py --first-session-rollover-abort\n").encode())
        rollover.ABORT.chmod(0o755)
        prefix = "first-session-rollovers/" + thin["attempt_id"]
        pending = {**selected.pending, "review_sha": digest(full)}
        fixture.cloud.documents.update({
            prefix + ".json": {"schema": 1, "review_sha": digest(full),
                              "source_owner": full["selection"]["source_owner"]},
            prefix + "/qualify.json": pending,
        })
        for name in ("owner.json", "controller.json"):
            fixture.cloud.documents[name]["paused"] = True
        selected.clock.value += timedelta(minutes=20)
        selected = SimpleNamespace(
            path=path, thin=thin, full=full, clock=selected.clock, release=selected.release,
            original_head=head, root_policy=rollover.POLICY.read_bytes(), abort=rollover.ABORT.read_bytes(),
            pending=pending, original_input=path.read_bytes(), prefix=prefix,
        )
        fixture.derived = selected
    monkeypatch.setattr(postroot, "datetime", rollover.datetime)
    monkeypatch.setattr(postroot, "verify_gateway_image", lambda host, config: "sha256:" + config)
    monkeypatch.setattr(postroot, "AUTHORIZATION", selected.path.parent / "retirement-safety.json")
    monkeypatch.setattr(postroot, "ABORT", selected.path.parent / "retirement-safety-abort")
    root = Path(selected.full["commission"]["data_root"])
    deploy = selected.path.parent / "deploy"
    deploy.mkdir()
    monkeypatch.setattr(azure_commission, "DEPLOY", deploy)
    active_generation = root / "runtime" / "credentials" / ("generation-" + "7" * 32)
    active_generation.mkdir(parents=True, mode=0o700)
    for path in (root / "runtime", active_generation.parent, active_generation):
        os.chown(path, 1000, 1000)
        path.chmod(0o700)
    lock = root / "runtime" / ".hydration.lock"
    lock.write_bytes(b"")
    lock.chmod(0o600)
    os.chown(lock, 1000, 1000)
    for name in ("ib-gateway.env", "tws_password", "trading-bot.env"):
        path = active_generation / name
        body = b"synthetic private literal; no actual secret\n"
        if name == "trading-bot.env":
            template = json.loads(selected.full["target_credentials"]["config"][azure_runtime.CAD_ACCEPTANCE_KEY])
            template["account_id"] = selected.full["selection"]["source_settings"]["broker"]["ib_account_id"]
            body += azure_runtime.env_line(azure_runtime.CAD_ACCEPTANCE_KEY, json.dumps(
                template, sort_keys=True, separators=(",", ":"))).encode()
        path.write_bytes(body)
        path.chmod(0o400 if name == "tws_password" else 0o600)
        os.chown(path, 1000, 1000)
    link = deploy / "secrets"
    link.symlink_to(active_generation)
    os.lchown(link, 1000, 1000)
    credentials = rollover.DAILY.with_name("credentials-rollover-" + selected.thin["attempt_id"] + ".json")
    credentials.write_bytes(rollover.raw(selected.full["target_credentials"]))
    credentials.chmod(0o640)
    os.chown(credentials, 0, 1000)
    rollover.HYDRATION.write_bytes(rollover.raw({
        "schema": 1, "data_root": str(root), "data_uuid": selected.full["commission"]["data_uuid"],
        "credentials_manifest": str(credentials),
    }))
    rollover.HYDRATION.chmod(0o640)
    os.chown(rollover.HYDRATION, 0, 1000)
    directory = rollover.CONTROL / selected.thin["attempt_id"]
    directory.mkdir(mode=0o700)
    control = directory / "commission"
    control.mkdir(mode=0o700)
    work = root / "first-session-rollovers" / selected.thin["attempt_id"]
    work.mkdir(parents=True, mode=0o755)
    work.parent.chmod(0o700)
    original_proof = proof(selected.full["selection"], selected.full["target_credentials"],
                           selected.full["selection"]["target_runtime"])
    originals = {name: Path(name).read_bytes().decode() for name in selected.full["files"]}
    documents = {
        directory / "intent.json": {"schema": 1, "review": selected.full, "originals": originals},
        directory / "paused.json": {"schema": 1, "no_automatic_resume": True},
        directory / "qualified.json": {"schema": 1, "evidence_sha": digest(original_proof)},
        work / "gateway-restore-evidence.json": original_proof,
    }
    import docker_identity
    gateway_image = "sha256:" + (docker_identity.GATEWAY_INDEX if variant in {
        "gateway-index", "gateway-index-with-account-replay",
    }
                                 else azure_commission.GATEWAY_ID)
    entries = []
    for index, (phase, service) in enumerate(
        (phase, service) for phase in ("initial", "restored") for service in ("gateway", "probe")
    ):
        name = "sl-commission-" + selected.thin["attempt_id"] + "-" + phase + "-" + service
        row = {
            "name": name, "id": ("1", "a", "4", "b")[index] * 64,
            "image": gateway_image if service == "gateway" else (
                "sha256:" + selected.full["selection"]["target_runtime"]["image_sha"]),
        }
        entries.append(row)
        if phase == "restored":
            model = copy.deepcopy(next(iter(fixture.containers.values())))
            model.update({key: row[key] for key in ("id", "image")})
            fixture.containers[name] = model
    documents[control / "active.json"] = {
        "schema": 1, "attempt_id": selected.thin["attempt_id"], "data_root": str(root),
        "data_uuid": selected.full["commission"]["data_uuid"], "containers": entries,
        "expires_at": selected.thin["expires_at"], "supervisor_pid": 2147483647,
        "supervisor_boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
    }
    for path, document in documents.items():
        path.write_bytes(rollover.raw(document))
        path.chmod(0o600)
    def abort_run(arguments):
        if arguments[0] == "container":
            return "\n".join(fixture.containers)
        assert arguments[:2] == ["inspect", "--format"]
        row = copy.deepcopy(fixture.containers[arguments[-1]])
        row["labels"] = {"strategy-lab.commission": selected.thin["attempt_id"]}
        return json.dumps(row)

    with monkeypatch.context() as native_abort:
        native_abort.setattr(azure_commission, "CONTROL", control)
        native_abort.setattr(azure_commission, "verify_data_mount", lambda path, uuid: None)
        native_abort.setattr(azure_commission, "DockerHost", lambda *args: SimpleNamespace(
            run=abort_run, inspect=lambda identity: copy.deepcopy(next(
                row for row in fixture.containers.values() if row["id"] == identity))))
        azure_commission.abort()
    assert {path.name for path in control.iterdir()} == {"active.json", "aborted.json", "lifecycle.lock"}
    fixture.postroot = SimpleNamespace(directory=directory, workspace=work, deploy=deploy, gateway_image=gateway_image,
                                       entries=entries, generation=active_generation)
    if variant in {
        "with-account-replay", "prior-closed-with-account-replay", "gateway-index-with-account-replay",
    }:
        bootstrap = active_generation.parent / "initial-empty"
        bootstrap.mkdir(mode=0o700)
        os.chown(bootstrap, 1000, 1000)
        for prefix in ("4", "5", "6"):
            retained = active_generation.parent / ("generation-" + prefix * 32)
            retained.mkdir(mode=0o700)
            os.chown(retained, 1000, 1000)
            for original in active_generation.iterdir():
                path = retained / original.name
                path.write_bytes(original.read_bytes())
                path.chmod(stat.S_IMODE(original.stat().st_mode))
                os.chown(path, 1000, 1000)
        runtime = root / "runtime"
        runtime.chmod(0o750)
        replay = runtime / "account-replay"
        release = replay / selected.release
        initial = release / "initial"
        for path in (replay, release, initial):
            path.mkdir(mode=0o700)
            os.chown(path, 1000, 1000)
        for name in ("account-capture.json", "expected.json"):
            path = initial / name
            path.write_bytes(b'{"synthetic_private_offline_diagnostic":true}')
            path.chmod(0o600)
            os.chown(path, 1000, 1000)
    return fixture


@NATIVE
@pytest.mark.parametrize("runtime_mode", [0o700, 0o750, 0o755])
def test_native_postroot_retains_empty_bootstrap_credential_directory(expired_qualified, runtime_mode):
    fixture, selected = expired_qualified, expired_qualified.derived
    generation = fixture.postroot.generation
    placeholder = generation.parent / "initial-empty"
    placeholder.mkdir(mode=0o700)
    os.chown(placeholder, 1000, 1000)
    generation.parent.parent.chmod(runtime_mode)
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    before = postroot.credential_state(generation.parent.parent.parent, fixture.postroot.deploy)
    assert before["generations"]["initial-empty"] == {}
    assert Path(before["selected"]) == generation
    context = closure.root_context(selected.path, postroot=True)
    snapshot = closure.root_snapshot(selected.path, selected.release, context)
    assert snapshot["postroot"]["credentials"] == before
    postroot.verify_active_selection(before, before, selected.full, generation.parent.parent.parent, fixture.postroot.deploy)
    assert not list(placeholder.iterdir()) and placeholder.stat().st_uid == placeholder.stat().st_gid == 1000
    assert stat.S_IMODE(placeholder.stat().st_mode) == 0o700
    assert fixture.cloud.documents == before_cloud and fixture.calls == []


@NATIVE
@pytest.mark.parametrize("fault", [
    "owner", "group", "mode", "special-mode", "file", "fifo", "symlink", "selected",
    "unknown-name", "partial-generation", "nonempty", "wrong-device", "entry-race", "replacement-race",
])
def test_native_postroot_refuses_unsafe_bootstrap_without_writes(expired_qualified, monkeypatch, fault):
    fixture = expired_qualified
    generation = fixture.postroot.generation
    placeholder = generation.parent / "initial-empty"
    placeholder.mkdir(mode=0o700)
    os.chown(placeholder, 1000, 1000)
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    if fault == "owner":
        os.chown(placeholder, 0, 1000)
    elif fault == "group":
        os.chown(placeholder, 1000, 0)
    elif fault in {"mode", "special-mode"}:
        placeholder.chmod(0o750 if fault == "mode" else 0o1700)
    elif fault in {"file", "fifo", "symlink"}:
        placeholder.rmdir()
        if fault == "file":
            placeholder.write_bytes(b"")
        elif fault == "fifo":
            os.mkfifo(placeholder, 0o700)
        else:
            placeholder.symlink_to(generation, target_is_directory=True)
        os.lchown(placeholder, 1000, 1000)
    elif fault == "selected":
        link = fixture.postroot.deploy / "secrets"
        link.unlink()
        link.symlink_to(placeholder, target_is_directory=True)
        os.lchown(link, 1000, 1000)
    elif fault in {"unknown-name", "partial-generation"}:
        placeholder.rename(placeholder.with_name("unreviewed-empty" if fault == "unknown-name" else "generation-" + "8" * 32))
    elif fault == "nonempty":
        (placeholder / "trading-bot.env").write_bytes(b"synthetic unexpected content")
    elif fault == "wrong-device":
        original = Path.lstat

        def foreign_device(path):
            info = original(path)
            if path != placeholder:
                return info
            return SimpleNamespace(**{key: getattr(info, key) for key in (
                "st_ino", "st_mode", "st_uid", "st_gid", "st_size", "st_mtime_ns", "st_ctime_ns")},
                st_dev=info.st_dev + 1)

        monkeypatch.setattr(Path, "lstat", foreign_device)
    else:
        original = Path.iterdir
        changed = False

        def changing_entries(path):
            nonlocal changed
            entries = list(original(path))
            if path == placeholder and not changed:
                changed = True
                if fault == "entry-race":
                    (placeholder / "unexpected").write_bytes(b"synthetic")
                else:
                    placeholder.rename(placeholder.with_name("retained-displaced"))
                    placeholder.mkdir(mode=0o700)
                    os.chown(placeholder, 1000, 1000)
            return iter(entries)

        monkeypatch.setattr(Path, "iterdir", changing_entries)
    with pytest.raises(LifecycleBlocked):
        postroot.credential_state(generation.parent.parent.parent, fixture.postroot.deploy)
    assert fixture.cloud.documents == before_cloud and fixture.calls == []


@NATIVE
@pytest.mark.parametrize("change", ["added", "removed"])
def test_native_postroot_bootstrap_presence_cannot_change_retained_snapshot(expired_qualified, change):
    fixture = expired_qualified
    generation = fixture.postroot.generation
    placeholder = generation.parent / "initial-empty"
    root = generation.parent.parent.parent
    if change == "removed":
        placeholder.mkdir(mode=0o700)
        os.chown(placeholder, 1000, 1000)
    previous = postroot.credential_state(root, fixture.postroot.deploy)
    if change == "removed":
        placeholder.rmdir()
    else:
        placeholder.mkdir(mode=0o700)
        os.chown(placeholder, 1000, 1000)
    current = postroot.credential_state(root, fixture.postroot.deploy)
    with pytest.raises(LifecycleBlocked):
        postroot.verify_active_selection(previous, current, fixture.derived.full, root, fixture.postroot.deploy)
    assert fixture.calls == []


@NATIVE
@pytest.mark.parametrize("native_rollover", [None, "large-intent"], indirect=True)
def test_native_postroot_snapshot_preserves_current_selection_and_exact_missing_initial_pair(expired_qualified):
    fixture, selected = expired_qualified, expired_qualified.derived
    if any(len(body) > 80000 for body in fixture.originals.values()):
        assert (fixture.postroot.directory / "intent.json").stat().st_size > 305495
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    lock = fixture.postroot.directory / "commission" / "lifecycle.lock"
    assert postroot.binding(lock) == {
        "size": 0, "sha256": hashlib.sha256(b"").hexdigest(), "uid": 0, "gid": 0, "mode": 0o600,
    }
    context = closure.root_context(selected.path, postroot=True)
    observed = closure.root_close(selected.path, selected.release, observe=True, postroot=True)
    current = postroot.private_state(context)
    assert set(current["absent"]) == {row["name"] for row in fixture.postroot.entries[:2]}
    assert current["credentials"]["selected"] == str(fixture.postroot.generation)
    assert observed["snapshot_sha256"] == digest(closure.root_snapshot(selected.path, selected.release, context))
    assert fixture.cloud.documents == before_cloud
    assert fixture.calls == []
    assert not (rollover.CONTROL / "retirements" / selected.thin["attempt_id"]).exists()
    with pytest.raises(LifecycleBlocked, match="root qualification"):
        closure.root_context(selected.path)


@NATIVE
@pytest.mark.parametrize("fault", [
    "operation-only", "both-spellings", "extra", "missing", "nonempty", "owner", "group",
    "mode", "symlink", "parent-alias", "hardlink", "fifo", "directory", "control-mode",
])
def test_native_postroot_snapshot_refuses_noncanonical_commission_lifecycle_lock_without_writes(
    expired_qualified, fault,
):
    fixture, selected = expired_qualified, expired_qualified.derived
    control = fixture.postroot.directory / "commission"
    lock = control / "lifecycle.lock"
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    if fault == "operation-only":
        lock.rename(control / "operation.lock")
    elif fault in {"both-spellings", "extra"}:
        (control / ("operation.lock" if fault == "both-spellings" else "foreign.lock")).touch(mode=0o600)
    elif fault == "missing":
        lock.unlink()
    elif fault == "nonempty":
        lock.write_bytes(b"changed")
    elif fault in {"owner", "group"}:
        os.chown(lock, 1000 if fault == "owner" else 0, 1000 if fault == "group" else 0)
    elif fault == "mode":
        lock.chmod(0o640)
    elif fault == "symlink":
        target = selected.path.parent / "retained-lock"
        lock.rename(target)
        lock.symlink_to(target)
    elif fault == "parent-alias":
        target = selected.path.parent / "retained-commission"
        control.rename(target)
        control.symlink_to(target, target_is_directory=True)
    elif fault == "hardlink":
        os.link(lock, selected.path.parent / "lock-alias")
    elif fault == "fifo":
        lock.unlink()
        os.mkfifo(lock, 0o600)
    elif fault == "directory":
        lock.unlink()
        lock.mkdir(mode=0o600)
    else:
        control.chmod(0o750)
    with pytest.raises((LifecycleBlocked, install_azure_host.PreparationBlocked)):
        closure.root_close(selected.path, selected.release, observe=True, postroot=True)
    assert fixture.cloud.documents == before_cloud and fixture.calls == []
    assert not (rollover.CONTROL / "retirements" / selected.thin["attempt_id"]).exists()


@NATIVE
def test_native_root_intent_bound_does_not_change_credential_reader_limit(expired_qualified):
    fixture, selected = expired_qualified, expired_qualified.derived
    path = fixture.postroot.directory / "intent.json"
    original = path.read_bytes()
    path.write_bytes(original + b" " * (rollover.ROOT_INTENT_MAX_BYTES - len(original)))
    assert closure.root_context(selected.path, postroot=True)["review"] == selected.full
    with pytest.raises(azure_runtime.RuntimeBlocked, match="Bounded regular"):
        azure_runtime.read_reviewed_manifest(path)
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(LifecycleBlocked, match="intent exceeds its bound"):
        closure.root_context(selected.path, postroot=True)
    assert fixture.calls == [] and rollover.HYDRATION.exists()


@NATIVE
@pytest.mark.parametrize("fault", [
    "symlink", "parent-alias", "hardlink", "owner", "mode", "fifo",
    "duplicate", "nonfinite", "truncated", "nonobject", "schema", "originals", "review",
])
def test_native_root_intent_refuses_unsafe_or_changed_records_without_writes(
    expired_qualified, fault,
):
    fixture, selected = expired_qualified, expired_qualified.derived
    path = fixture.postroot.directory / "intent.json"
    original = path.read_bytes()
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    if fault == "parent-alias":
        alias = path.parent.parent.with_name("control-alias")
        alias.symlink_to(path.parent.parent, target_is_directory=True)
        with pytest.raises(install_azure_host.PreparationBlocked):
            rollover.read_root_intent(alias / path.parent.name / path.name, review_sha=digest(selected.full))
        return
    if fault in {"symlink", "hardlink", "fifo"}:
        retained = selected.path.parent / "retained-root-intent.json"
        path.replace(retained)
        if fault == "symlink":
            path.symlink_to(retained)
        elif fault == "hardlink":
            os.link(retained, path)
        else:
            os.mkfifo(path, 0o600)
    elif fault == "owner":
        os.chown(path, 1000, 1000)
    elif fault == "mode":
        path.chmod(0o640)
    elif fault in {"duplicate", "nonfinite", "truncated", "nonobject"}:
        path.write_bytes({
            "duplicate": b'{"schema":1,"schema":1,"review":{},"originals":{}}',
            "nonfinite": b'{"schema":1,"review":{"value":NaN},"originals":{}}',
            "truncated": original[:-1], "nonobject": b"[]",
        }[fault])
    else:
        document = json.loads(original)
        if fault == "schema":
            document["schema"] = True
        elif fault == "originals":
            document["originals"][next(iter(document["originals"]))] += "changed"
        else:
            document["review"]["controller_policy"]["job_seconds"] += 1
        path.write_bytes(rollover.raw(document))
    with pytest.raises((LifecycleBlocked, azure_runtime.RuntimeBlocked, install_azure_host.PreparationBlocked)):
        closure.root_close(selected.path, selected.release, observe=True, postroot=True)
    assert fixture.cloud.documents == before_cloud and fixture.calls == []
    assert rollover.POLICY.exists() and rollover.ABORT.exists() and rollover.HYDRATION.exists()
    assert not (rollover.CONTROL / "retirements" / selected.thin["attempt_id"]).exists()


@NATIVE
@pytest.mark.parametrize("fault", ["bytes", "snapshot-bytes", "replacement", "hardlink", "mode"])
def test_native_root_intent_refuses_changes_during_descriptor_read(expired_qualified, monkeypatch, fault):
    path = expired_qualified.postroot.directory / "intent.json"
    original = path.read_bytes()
    opened = os.open

    def changing_open(selected, flags, *args, **kwargs):
        descriptor = opened(selected, flags, *args, **kwargs)
        assert selected == path
        if fault == "bytes":
            changed = original.replace(b'"schema": 1', b'"schema": 2', 1)
            assert changed != original and len(changed) == len(original)
            path.write_bytes(changed)
        elif fault == "snapshot-bytes":
            document = json.loads(original)
            name = next(iter(document["originals"]))
            document["originals"][name] = " " + document["originals"][name][1:]
            changed = rollover.raw(document)
            assert changed != original and len(changed) == len(original)
            path.write_bytes(changed)
        elif fault == "replacement":
            path.replace(path.with_name("displaced.json"))
            path.write_bytes(original)
            path.chmod(0o600)
        elif fault == "hardlink":
            os.link(path, path.with_name("alias.json"))
        else:
            path.chmod(0o640)
        return descriptor

    monkeypatch.setattr(rollover.os, "open", changing_open)
    with pytest.raises(LifecycleBlocked, match="qualification intent"):
        rollover.read_root_intent(path, review_sha=digest(expired_qualified.derived.full))
    assert expired_qualified.calls == []


@NATIVE
@pytest.mark.parametrize("native_rollover", ["oversized-intent"], indirect=True)
def test_native_root_intent_writer_refuses_oversize_before_local_intent_or_hydration(native_rollover):
    fixture, instance = native_rollover, native_rollover.instance
    fixture.freeze()
    before = copy.deepcopy(fixture.cloud.documents)
    with pytest.raises(LifecycleBlocked, match="intent exceeds its bound"):
        instance.qualify()
    assert not instance.directory.exists() and not rollover.HYDRATION.exists()
    assert fixture.calls == [] and fixture.cloud.documents == before
    assert all(Path(path).read_bytes() == body for path, body in fixture.originals.items())


@NATIVE
@pytest.mark.parametrize("fault", [
    "initial-recreated", "restored-missing", "original-changed", "adoption", "unaborted",
    "extra-control", "runtime-unknown", "credential-byte-change", "credential-group", "runtime-group",
])
def test_native_postroot_snapshot_refuses_unsafe_or_changed_state_without_writes(expired_qualified, fault):
    fixture, selected = expired_qualified, expired_qualified.derived
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    if fault == "initial-recreated":
        fixture.containers[fixture.postroot.entries[0]["name"]] = copy.deepcopy(next(iter(fixture.containers.values())))
    elif fault == "restored-missing":
        fixture.containers.pop(fixture.postroot.entries[2]["name"])
    elif fault == "original-changed":
        original = next(iter(selected.full["containers"]))
        fixture.containers[original]["id"] = "0" * 64
    elif fault == "adoption":
        (fixture.postroot.directory / "adopting.json").write_bytes(b"{}")
    elif fault == "unaborted":
        (fixture.postroot.directory / "commission" / "aborted.json").unlink()
    elif fault == "extra-control":
        (fixture.postroot.directory / "unknown.json").write_bytes(b"{}")
    elif fault == "runtime-unknown":
        (fixture.postroot.generation.parent.parent / "runtime-cache.json").write_bytes(b"{}")
    elif fault == "credential-group":
        os.chown(fixture.postroot.generation / "ib-gateway.env", 1000, 0)
    elif fault == "runtime-group":
        os.chown(fixture.postroot.generation.parent.parent, 1000, 0)
    else:
        # A writer adding another hard link is not a valid immutable private generation.
        os.link(fixture.postroot.generation / "trading-bot.env", selected.path.parent / "literal-alias")
    with pytest.raises((LifecycleBlocked, install_azure_host.PreparationBlocked)):
        closure.root_close(selected.path, selected.release, observe=True, postroot=True)
    assert fixture.cloud.documents == before_cloud and fixture.calls == []


def authorize_postroot_observation(fixture, *, install=True):
    selected = fixture.derived
    observed = closure.root_close(selected.path, selected.release, observe=True, postroot=True)
    evidence = postroot.AUTHORIZATION.with_name(
        "azure-first-session-retirement-terminal-" + selected.thin["attempt_id"] + ".bin")
    evidence.write_bytes(b"synthetic original successful terminal packet; not actual operational evidence\n")
    evidence.chmod(0o600)
    script = (closure.guest_script(selected.full["selection"], "qualify") + "\n").encode()
    terminal = {
        "schema": 1, "attempt_id": selected.thin["attempt_id"], "review_sha": digest(selected.full),
        "request_id": selected.pending["request_id"], "sequence": 150,
        "vm_sha256": digest(selected.full["selection"]["source_runtime"]["vm_id"]),
        "helper_release": selected.full["selection"]["helper_release"],
        "script_sha256": hashlib.sha256(script).hexdigest(), "script_bytes": len(script),
        "started_at": (selected.clock.value - timedelta(minutes=19)).isoformat(),
        "completed_at": (selected.clock.value - timedelta(minutes=18)).isoformat(), "exit_code": 0,
        "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(), "independently_reviewed": True,
    }
    value = {
        "schema": 1, "purpose": postroot.PURPOSE, "attempt_id": selected.thin["attempt_id"],
        "observation_id": "8" * 32, "helper_release": selected.release,
        "issued_at": selected.clock.value.isoformat(),
        "expires_at": (selected.clock.value + timedelta(minutes=10)).isoformat(),
        "snapshot_sha256": observed["snapshot_sha256"], "terminal": terminal,
        "terminal_evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
        "exclusive_paper_login_reviewed": True,
    }
    postroot.AUTHORIZATION.write_bytes(rollover.raw(value))
    postroot.AUTHORIZATION.chmod(0o600)
    directory = rollover.CONTROL / ("safety-" + selected.thin["attempt_id"])
    result = SimpleNamespace(value=value, directory=directory, terminal_evidence=evidence)
    if not install:
        return result
    release = install_azure_host.RELEASES / selected.release
    release.mkdir()
    (release / "synthetic-sidecar").write_bytes(b"synthetic immutable read-only sidecar")
    directory.mkdir(mode=0o700)
    for name, body in (
        ("installing.json", {"schema": 1, "authorization_sha256": digest(value),
                             "snapshot_sha256": observed["snapshot_sha256"]}),
        ("installed.json", {"schema": 1, "authorization_sha256": digest(value),
                            "tree_sha256": install_azure_host.tree_digest(release)}),
    ):
        (directory / name).write_bytes(rollover.raw(body))
        (directory / name).chmod(0o600)
    postroot.ABORT.write_bytes(install_azure_host.wrapper(release).replace(
        "/launcher.py\n", "/launcher.py --first-session-retirement-abort\n").encode())
    postroot.ABORT.chmod(0o755)
    return result


@NATIVE
@pytest.mark.parametrize("native_rollover", [None, "large-intent"], indirect=True)
@pytest.mark.parametrize("fault", [None, "frozen-interpreter", "build-failure", "expired-during-build"])
def test_native_retirement_prepare_keeps_frozen_controls_and_refuses_partial_replay(
    expired_qualified, monkeypatch, tmp_path, fault,
):
    fixture, selected = expired_qualified, expired_qualified.derived
    observation = authorize_postroot_observation(fixture, install=False)
    bundle, manifest = tmp_path / "synthetic-reviewed-bundle", {"schema": "synthetic-bundle-boundary"}
    calls = []

    def previous(sha, lock, root):
        assert sha == rollover.PREDECESSOR and lock == selected.full["selection"]["previous_lock_sha256"]
        assert root == install_azure_host.RELEASES.parent
        calls.append("frozen-original-interpreter-verification")
        return "0" * 64 if fault == "frozen-interpreter" else selected.full["selection"]["previous_tree_sha256"]

    def build(path, release, document):
        assert (path, release, document) == (bundle, selected.release, manifest)
        calls.append("existing-canonical-bundle-builder")
        destination = install_azure_host.RELEASES / release
        destination.mkdir(mode=0o755)
        (destination / "synthetic-sidecar").write_bytes(b"synthetic bundle-builder boundary")
        if fault == "build-failure":
            raise install_azure_host.PreparationBlocked("synthetic failed canonical build")
        if fault == "expired-during-build":
            selected.clock.value += timedelta(minutes=11)

    monkeypatch.setattr(install_azure_host, "verify_bundle", lambda path, sha: manifest)
    monkeypatch.setattr(install_azure_host, "verify_previous", previous)
    monkeypatch.setattr(install_azure_host, "build_release", build)
    original = {path: path.read_bytes() for path in (rollover.POLICY, rollover.ABORT, rollover.DAILY,
                                                     rollover.HYDRATION)}
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    if fault:
        with pytest.raises((LifecycleBlocked, install_azure_host.PreparationBlocked)):
            postroot.prepare(bundle, selected.release, selected.path)
        assert not postroot.ABORT.exists()
        assert not (observation.directory / "installed.json").exists()
    else:
        postroot.prepare(bundle, selected.release, selected.path)
        assert postroot.read(observation.directory / "installed.json") == {
            "schema": 1, "authorization_sha256": digest(observation.value),
            "tree_sha256": install_azure_host.tree_digest(install_azure_host.RELEASES / selected.release),
        }
        assert postroot.ABORT.read_bytes() == install_azure_host.wrapper(
            install_azure_host.RELEASES / selected.release).replace(
                "/launcher.py\n", "/launcher.py --first-session-retirement-abort\n").encode()
    assert all(path.read_bytes() == body for path, body in original.items())
    assert fixture.cloud.documents == before_cloud
    calls_before = list(calls)
    with pytest.raises((LifecycleBlocked, install_azure_host.PreparationBlocked)):
        postroot.prepare(bundle, selected.release, selected.path)
    assert calls.count("existing-canonical-bundle-builder") == calls_before.count("existing-canonical-bundle-builder")


@NATIVE
def test_installed_launcher_distinguishes_retirement_and_daily_activation(tmp_path):
    import shutil
    import subprocess

    release = tmp_path / "releases" / ("f" * 40)
    for name in install_azure_host.SOURCES:
        target = release / "source" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DIRECTORY.parents[1] / name, target)
    (release / "launcher.py").write_text(install_azure_host.launcher(release))
    policy = {"runtime_policy": {"release_sha": rollover.PREDECESSOR}}
    install_azure_host.write_new(release / "daily.json", rollover.raw(policy), 0o600)
    setup = """
import runpy, sys
from pathlib import Path
release = Path.cwd()
modules = release / 'source' / 'deploy' / 'ibkr-docker'
sys.path[:0] = [str(modules), str(release / 'source')]
import first_session_postroot as observer, install_azure_host as host, missed_first_session as rollover
assert all(Path(m.__file__).parent == modules for m in (observer, host))
host.RELEASES = release.parent
host.DAILY_POLICY = release / 'daily.json'
host.HOST_ACTIVATION = release / 'activation.json'
host.HOST_ACTIVATION_REVIEW = release / 'review.json'
host.HOST_ACTIVATION_STATE = release / 'state'
rollover.APPROVAL = release / 'approval.json'
observer.AUTHORIZATION = release / 'authority.json'
assert host.host_activation_required()
observer.require_unactivated()
runpy.run_path(str(release / 'launcher.py'), run_name='__main__')
"""
    command = [sys.executable, "-I", "-B", "-c", setup]
    observe = subprocess.run([*command, "--first-session-retirement-observe"],
                             capture_output=True, text=True, timeout=30, cwd=release)
    assert observe.returncode == 1 and not observe.stdout
    assert observe.stderr.startswith("Finite retirement observation failed (FileNotFoundError at install_azure_host.py:")
    plain = subprocess.run(command, capture_output=True, text=True, timeout=30, cwd=release)
    assert plain.returncode == 1 and not plain.stdout
    assert plain.stderr == "Installed host activation is incomplete or changed (FileNotFoundError); no daily action performed.\n"


def installed_observer(monkeypatch, release):
    source = install_azure_host.RELEASES / release / "source" / "deploy" / "ibkr-docker"
    monkeypatch.setattr(install_azure_host, "__file__", str(source / "install_azure_host.py"))
    monkeypatch.setattr(postroot, "__file__", str(source / "first_session_postroot.py"))
    assert install_azure_host.host_activation_required()


def retain_preintent(fixture, monkeypatch):
    selected = fixture.derived
    previous = authorize_postroot_observation(fixture)
    paths = [postroot.AUTHORIZATION, postroot.ABORT, previous.terminal_evidence, *previous.directory.iterdir()]
    original = {p: (p.stat().st_ino, p.read_bytes()) for p in paths}
    monkeypatch.setattr(postroot, "PREINTENT_ATTEMPT", selected.thin["attempt_id"])
    monkeypatch.setattr(postroot, "PREINTENT_AUTHORITY_SHA256", digest(previous.value))
    monkeypatch.setattr(postroot, "PREINTENT_ABORT_SHA256", hashlib.sha256(postroot.ABORT.read_bytes()).hexdigest())
    selected.clock.value += timedelta(minutes=11)
    selected.release = "6" * 40
    previous.original = original
    return previous


def stage_successor(fixture, previous, monkeypatch):
    selected = fixture.derived
    observed = closure.root_close(selected.path, selected.release, observe=True, postroot=True)
    value = {**previous.value, "observation_id": "70" * 16, "helper_release": selected.release,
             "issued_at": selected.clock.value.isoformat(),
             "expires_at": (selected.clock.value + timedelta(minutes=10)).isoformat(),
             "snapshot_sha256": observed["snapshot_sha256"]}
    install_azure_host.write_new(postroot.authorization_path(value["attempt_id"]), rollover.raw(value), 0o600)
    monkeypatch.setattr(install_azure_host, "verify_bundle", lambda path, sha: {})
    monkeypatch.setattr(install_azure_host, "verify_previous",
                        lambda *args: selected.full["selection"]["previous_tree_sha256"])

    def build(path, release, document):
        destination = install_azure_host.RELEASES / release
        destination.mkdir(mode=0o755)
        (destination / "synthetic-sidecar").write_bytes(b"independent new observer")

    monkeypatch.setattr(install_azure_host, "build_release", build)
    return SimpleNamespace(value=value, directory=postroot.safety_directory(value["attempt_id"]),
                           terminal_evidence=previous.terminal_evidence, previous=previous)


def prepare_observer(fixture, monkeypatch, *, preintent):
    selected = fixture.derived
    if preintent:
        previous = retain_preintent(fixture, monkeypatch)
        fixture.observation = stage_successor(fixture, previous, monkeypatch)
        postroot.prepare(selected.path.parent / "bundle", selected.release, selected.path)
    else:
        fixture.observation = authorize_postroot_observation(fixture)
    installed_observer(monkeypatch, selected.release)
    fixture.observation.failure = None


@pytest.fixture
def retirement_observation(expired_qualified, monkeypatch, request):
    from test_azure_commission import controlled_witness, NOW as WITNESS_NOW

    fixture, selected = expired_qualified, expired_qualified.derived
    prepare_observer(fixture, monkeypatch, preintent=getattr(request, "param", None) == "preintent")

    def commission(policy, transition):
        fixture.calls.append("retirement-readonly-canonical-pipeline")
        transition.check()
        original = selected.full["commission"]
        assert {k: v for k, v in policy.items() if k not in ("attempt_id", "expires_at")} == {
            k: v for k, v in original.items() if k not in ("attempt_id", "expires_at")}
        assert policy["attempt_id"] != original["attempt_id"]
        assert policy["credentials_manifest"] == original["credentials_manifest"]
        assert transition.abort_argument == postroot.abort_argument(selected.thin["attempt_id"])
        assert azure_commission.ABORT_CONTROL == postroot.abort_path(selected.thin["attempt_id"])
        control = azure_commission.CONTROL
        control.mkdir(mode=0o700)
        work = transition.workspace / policy["attempt_id"]
        work.mkdir(parents=True, mode=0o755)
        transition.workspace.chmod(0o700)
        entries = []
        fresh_document = {**selected.full["selection"], "attempt_id": policy["attempt_id"]}
        fresh_proof = proof(fresh_document, selected.full["target_credentials"],
                            selected.full["selection"]["target_runtime"])
        fresh_proof.update(schema=3, shutdown_profile=azure_commission.CONTROLLED_STOP_PROFILE)
        for index, (phase, service) in enumerate(
            (phase, service) for phase in ("initial", "restored") for service in ("gateway", "probe")
        ):
            name = f"sl-commission-{policy['attempt_id']}-{phase}-{service}"
            model = copy.deepcopy(next(iter(fixture.containers.values())))
            model["id"] = ("c", "d", "e", "f")[index] * 64
            model["image"] = (fixture.postroot.gateway_image if service == "gateway" else
                              "sha256:" + selected.full["selection"]["target_runtime"]["image_sha"])
            entries.append({"name": name, "id": model["id"], "image": model["image"]})
            fixture.containers[name] = model
            if service == "gateway":
                row = fresh_proof["observations"][index // 2]
                row.update(container_id=model["id"])
                row["gateway_state"]["ExitCode"] = 1
                offset = int((selected.clock.value - WITNESS_NOW).total_seconds() * 10**9)
                row["shutdown_witness"] = controlled_witness(
                    row, policy["attempt_id"], phase, offset + (1 + index * 10) * 10**9)
        active = {
            "schema": 1, "attempt_id": policy["attempt_id"], "data_root": policy["data_root"],
            "data_uuid": policy["data_uuid"], "containers": entries, "expires_at": policy["expires_at"],
            "supervisor_pid": 2147483647,
            "supervisor_boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        }
        (control / "active.json").write_bytes(rollover.raw(active))
        (control / "active.json").chmod(0o600)
        with azure_commission.lifecycle_lock():
            pass
        if fixture.observation.failure == "old-proof":
            fresh_proof = proof(selected.full["selection"], selected.full["target_credentials"],
                                selected.full["selection"]["target_runtime"])
        elif fixture.observation.failure == "missing-identity":
            fixture.containers.pop(entries[0]["name"])
        elif fixture.observation.failure == "expired":
            selected.clock.value += timedelta(minutes=11)
        elif fixture.observation.failure == "cloud-writer":
            fixture.cloud.documents["owner.json"]["armed"] = True
        selected.clock.value += timedelta(minutes=1)
        (work / "gateway-restore-evidence.json").write_bytes(rollover.raw(fresh_proof))
        (work / "gateway-restore-evidence.json").chmod(0o600)
        transition.require_target(fresh_proof)

    monkeypatch.setattr(azure_commission, "_commission", commission)
    return fixture


@NATIVE
@pytest.mark.parametrize("preintent", [False, True])
@pytest.mark.parametrize("fault", [None, "orders", "expired"])
def test_native_retirement_observer_runs_real_two_stop_producer_without_hydration(
    expired_qualified, monkeypatch, tmp_path, capsys, preintent, fault,
):
    from test_azure_commission import disposable_host, controlled_witness, stamp, NOW as WITNESS_NOW
    import azure_stop

    fixture, selected = expired_qualified, expired_qualified.derived
    harness_root = tmp_path / "synthetic-docker-boundary"
    harness_root.mkdir()
    with monkeypatch.context() as boundaries:
        harness = disposable_host(harness_root, boundaries, SimpleNamespace(param="classic"))
        fetch, controls, control_run = (azure_commission.fetch_versions,
                                       dict(azure_commission.PINNED_CONTROLS), azure_commission.checked_run)
        image, config_sha = azure_commission.verify_gateway_image, azure_commission.gateway_config_sha
        fake_source = azure_commission.__file__
    harness.policy.update(copy.deepcopy(selected.full["commission"]))
    harness.values["ib-account"] = "DU-SYNTHETIC"
    harness.proof.clear()
    harness.proof.update(proof(selected.full["selection"], selected.full["target_credentials"],
                               selected.full["selection"]["target_runtime"])["observations"][0]["proof"])
    if fault == "orders":
        harness.proof["broker"]["working_orders"] = 1
    manifest = selected.full["target_credentials"]
    expected = {"ib-gateway.env": "", "tws_password": "", "trading-bot.env": ""}
    for key, (filename, environment_key) in azure_runtime.SECRET_TARGETS.items():
        expected[filename] += (harness.values[key] if environment_key is None else
                               azure_runtime.env_line(environment_key, harness.values[key]))
    for key, value in manifest["config"].items():
        if key == azure_runtime.CAD_ACCEPTANCE_KEY:
            value = json.dumps({**json.loads(value), "account_id": harness.values["ib-account"]},
                               sort_keys=True, separators=(",", ":"))
        expected["trading-bot.env"] += azure_runtime.env_line(key, value)
    for name, body in expected.items():
        (fixture.postroot.generation / name).write_bytes(body.encode())
    prepare_observer(fixture, monkeypatch, preintent=preintent)
    value = fixture.observation.value
    actual_release = install_azure_host.RELEASES / selected.release
    fake_source = actual_release / "source" / "deploy" / "ibkr-docker" / "azure_commission.py"
    fake_source.parent.mkdir(parents=True)
    (actual_release / "manifest.json").write_bytes(rollover.raw({
        "release_sha": selected.release, "candidate_only": False,
    }))
    (actual_release / "manifest.json").chmod(0o600)
    (fixture.observation.directory / "installed.json").write_bytes(rollover.raw({
        "schema": 1, "authorization_sha256": digest(value),
        "tree_sha256": install_azure_host.tree_digest(actual_release),
    }))
    harness.containers.clear()
    harness.containers.update(fixture.containers)
    base = int(selected.clock.value.timestamp()) * 10**9 + 10 * 10**9
    real_subprocess = azure_commission.subprocess.run

    def row_and_phase(identity):
        name = next(name for name, row in harness.containers.items()
                    if name.endswith("-gateway") and row["id"] == identity)
        return harness.containers[name], name, "restored" if "-restored-" in name else "initial"

    class Transport(harness.host_type):
        def run(self, args):
            if args[:2] == ["container", "ls"]:
                return "\n".join(name for name in harness.containers if len(name) != 64)
            if args[0] == "events":
                identity = next(item.removeprefix("container=") for item in args if item.startswith("container="))
                state, name, phase = row_and_phase(identity)
                offset = base - int(WITNESS_NOW.timestamp()) * 10**9 + (
                    20 * 10**9 if phase == "restored" else 0)
                witness = controlled_witness({"container_id": identity, "proof": harness.proof,
                                              "gateway_state": state["state"]},
                                             value["observation_id"], phase, offset)
                return "\n".join(json.dumps({
                    "Type": "container", "Action": item["action"], "timeNano": item["time_ns"],
                    "Actor": {"ID": identity, "Attributes": {
                        "image": azure_commission.GATEWAY_IMAGE, "name": name,
                        **({"signal": "15"} if item["action"] == "kill" else
                           {"exitCode": "1"} if item["action"] == "die" else {}),
                    }},
                }) for item in witness["events"])
            result = super().run(args)
            if args[0] == "compose" and "create" in args:
                for spec in json.loads(Path(args[2]).read_bytes())["services"].values():
                    harness.containers[spec["container_name"]].update(
                        readonly=spec.get("read_only", False), command=spec.get("command"))
            elif args[0] == "compose" and args[-2:] in (["start", "gateway"], ["start", "probe"]):
                service = args[-1]
                name = json.loads(Path(args[2]).read_bytes())["services"][service]["container_name"]
                offset = 20 * 10**9 if "-restored-" in name else 0
                harness.containers[name]["state"].update(
                    StartedAt=stamp(base + offset - 10**9), FinishedAt=stamp(base + offset + 10**9))
                if fault == "expired":
                    selected.clock.value += timedelta(minutes=11)
            elif args[0] == "stop" and args[-1] in harness.containers:
                state, _, phase = row_and_phase(args[-1])
                state["state"].update(ExitCode=1, FinishedAt=stamp(
                    base + (20 * 10**9 if phase == "restored" else 0) + 2_350_000_000))
            return result

    def commands(args, **options):
        if args[0] == "git" and "branch" not in args and "status" not in args:
            return selected.release.encode()
        if args[0] == "systemd-run":
            assert args[-1] == ("--first-session-retirement-successor-abort" if preintent
                                else "--first-session-retirement-abort")
            harness.calls.append(args)
            return b""
        if args[:2] == ["systemctl", "stop"]:
            selected.clock.value += timedelta(minutes=1)
        return control_run(args, **options)

    def subprocess_boundary(args, **options):
        if args[0] == "systemctl":
            return SimpleNamespace(returncode=0, stdout=b"LoadState=not-found\nActiveState=inactive\n")
        if args[:2] == ["docker", "exec"]:
            return SimpleNamespace(returncode=0)
        if args[:2] == ["docker", "logs"]:
            _, _, phase = row_and_phase(args[-1])
            offset = 20 * 10**9 if phase == "restored" else 0
            body = "\n".join(stamp(base + offset + 2_110_000_000 + i * 10_000_000) + " " + line
                             for i, line in enumerate(azure_commission.SHUTDOWN_LINES)).encode()
            return SimpleNamespace(returncode=0, stdout=body, stderr=b"")
        return real_subprocess(args, **options)

    wall = iter(base + offset + point for offset in (0, 20 * 10**9)
                for point in (2 * 10**9, 3 * 10**9, 3_100_000_000, 5_200_000_000))
    mono = iter((100 * 10**9, 103_200_000_000, 120 * 10**9, 123_200_000_000))
    for name, replacement in (
        ("__file__", str(fake_source)), ("DockerHost", Transport), ("fetch_versions", fetch),
        ("_commission", NATIVE_COMMISSION),
        ("checked_run", commands), ("verify_gateway_image", image), ("gateway_config_sha", config_sha),
        ("PINNED_CONTROLS", controls), ("CONTROLLED_STOP_CONTROLS", controls),
        ("datetime", rollover.datetime),
    ):
        monkeypatch.setattr(azure_commission, name, replacement)
    monkeypatch.setattr(azure_stop, "DockerHost", Transport)
    monkeypatch.setattr(azure_commission.subprocess, "run", subprocess_boundary)
    monkeypatch.setattr(azure_commission.time, "time_ns", lambda: next(wall))
    monkeypatch.setattr(azure_commission.time, "monotonic_ns", lambda: next(mono))
    monkeypatch.setattr(azure_commission.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(azure_commission, "read_json_url",
                        lambda *args: {"resourceId": selected.full["commission"]["vm_id"]})
    monkeypatch.setattr(azure_commission, "verify_data_mount", lambda *args: None)
    monkeypatch.setattr(azure_commission, "verify_deploy_links", lambda *args: None)
    before = postroot.credential_state(fixture.instance.root, fixture.postroot.deploy)
    if fault:
        with pytest.raises(LifecycleBlocked):
            postroot.observe(selected.path, selected.release)
        assert not (fixture.observation.directory / "completed.json").exists()
    else:
        result = postroot.observe(selected.path, selected.release)
        assert result["admission_created"] is False
        evidence = postroot.read(fixture.observation.directory / "workspace" / value["observation_id"]
                                 / "gateway-restore-evidence.json")
        assert evidence["schema"] == 3 and all("shutdown_witness" in row for row in evidence["observations"])
        assert len(postroot.read(fixture.observation.directory / "completed.json")["containers"]) == 4
        assert install_azure_host.host_activation_required()
    assert postroot.credential_state(fixture.instance.root, fixture.postroot.deploy) == before
    assert all(not row["state"]["Running"] for row in harness.containers.values())
    assert fixture.cloud.documents["owner.json"]["paused"] is True
    assert fixture.cloud.documents["controller.json"]["paused"] is True
    assert not rollover.APPROVAL.exists() and not rollover.BOOTSTRAP.exists()
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)
    assert "DU-SYNTHETIC" not in capsys.readouterr().out


@NATIVE
@pytest.mark.parametrize("fault", [
    "intent", "authorization", "workspace", "old-authority", "old-tree", "old-abort", "old-packet",
    "installed", "alias", "missing", "old-id", "old-release", "overlap", "stale-snapshot", "occupied",
])
def test_retained_preintent_requires_exact_expired_install_and_distinct_authority(expired_qualified, monkeypatch, fault):
    fixture, selected = expired_qualified, expired_qualified.derived
    previous = retain_preintent(fixture, monkeypatch)
    before = copy.deepcopy(fixture.cloud.documents)
    assert not postroot.safety_directory(selected.thin["attempt_id"]).exists()
    with pytest.raises(LifecycleBlocked):
        postroot.selected_authority(successor=False)
    if fault in {"old-id", "old-release", "overlap", "stale-snapshot", "occupied"}:
        new = stage_successor(fixture, previous, monkeypatch)
        if fault == "old-id":
            new.value["observation_id"] = previous.value["observation_id"]
        elif fault == "old-release":
            new.value["helper_release"] = previous.value["helper_release"]
        elif fault == "overlap":
            new.value["issued_at"] = (selected.clock.value - timedelta(minutes=2)).isoformat()
        elif fault == "stale-snapshot":
            new.value["snapshot_sha256"] = previous.value["snapshot_sha256"]
        else:
            postroot.abort_path(selected.thin["attempt_id"]).symlink_to("missing")
        postroot.authorization_path(selected.thin["attempt_id"]).write_bytes(rollover.raw(new.value))
        with pytest.raises(LifecycleBlocked):
            postroot.prepare(selected.path.parent / "bundle", selected.release, selected.path)
    else:
        if fault in {"intent", "authorization"}:
            (previous.directory / (fault + ".json")).write_bytes(b"{}")
        elif fault == "workspace":
            (previous.directory / "workspace").mkdir()
        elif fault == "old-authority":
            changed = {**previous.value, "observation_id": "4" * 32}
            postroot.AUTHORIZATION.write_bytes(rollover.raw(changed))
        elif fault == "old-tree":
            (install_azure_host.RELEASES / previous.value["helper_release"] / "extra").touch()
        elif fault == "old-abort":
            postroot.ABORT.write_bytes(b"wrong selector")
        elif fault == "old-packet":
            previous.terminal_evidence.write_bytes(b"changed")
        elif fault == "installed":
            (previous.directory / "installed.json").write_bytes(b"{}")
        elif fault == "alias":
            os.link(previous.directory / "installed.json", selected.path.parent / "alias")
        elif fault == "missing":
            (previous.directory / "installing.json").unlink()
        with pytest.raises((LifecycleBlocked, install_azure_host.PreparationBlocked)):
            closure.root_close(selected.path, selected.release, observe=True, postroot=True)
    assert not postroot.safety_directory(selected.thin["attempt_id"]).exists()
    assert not (install_azure_host.RELEASES / selected.release).exists()
    assert fixture.calls == [] and fixture.cloud.documents == before


@NATIVE
@pytest.mark.parametrize("expired_qualified,fault", [
    (None, "expired"), (None, "replaced"), ("prior-closed", "replaced-during-history"),
], indirect=["expired_qualified"])
def test_successor_rechecks_authority_after_frozen_verification_before_install(expired_qualified, monkeypatch, fault):
    fixture, selected = expired_qualified, expired_qualified.derived
    previous = retain_preintent(fixture, monkeypatch)
    new = stage_successor(fixture, previous, monkeypatch)
    before = copy.deepcopy(fixture.cloud.documents)

    path = postroot.authorization_path(new.value["attempt_id"])
    replacement = rollover.raw({**new.value, "observation_id": "71" * 16})
    read = postroot.read

    def replace_during_history(item):
        value = read(item)
        if item.name == "input.json" and item.parent.parent == rollover.CONTROL / "retirements":
            path.write_bytes(replacement)
        return value

    def verify_previous(*args):
        if fault == "expired":
            selected.clock.value = datetime.fromisoformat(new.value["expires_at"])
        elif fault == "replaced":
            path.write_bytes(replacement)
        else:
            monkeypatch.setattr(postroot, "read", replace_during_history)
        return selected.full["selection"]["previous_tree_sha256"]

    monkeypatch.setattr(install_azure_host, "verify_previous", verify_previous)
    with pytest.raises(LifecycleBlocked, match="authority"):
        postroot.prepare(selected.path.parent / "bundle", selected.release, selected.path)
    if fault == "replaced-during-history":
        assert path.read_bytes() == replacement
    assert not new.directory.exists() and not postroot.abort_path(new.value["attempt_id"]).exists()
    assert not (install_azure_host.RELEASES / selected.release).exists()
    assert all((p.stat().st_ino, p.read_bytes()) == item for p, item in previous.original.items())
    assert fixture.cloud.documents == before


@NATIVE
@pytest.mark.parametrize("fault", ["predecessor", "activation"])
def test_successor_rechecks_sealed_state_after_frozen_verification(expired_qualified, monkeypatch, fault):
    fixture, selected = expired_qualified, expired_qualified.derived
    previous = retain_preintent(fixture, monkeypatch)
    new = stage_successor(fixture, previous, monkeypatch)

    def verify_previous(*args):
        if fault == "predecessor":
            marker = previous.directory / "installed.json"
            marker.write_bytes(marker.read_bytes() + b"\n")
        else:
            install_azure_host.HOST_ACTIVATION_REVIEW.touch()
        return selected.full["selection"]["previous_tree_sha256"]

    monkeypatch.setattr(install_azure_host, "verify_previous", verify_previous)
    with pytest.raises(LifecycleBlocked, match="Pre-intent|activation"):
        postroot.prepare(selected.path.parent / "bundle", selected.release, selected.path)
    assert not new.directory.exists() and not postroot.abort_path(new.value["attempt_id"]).exists()
    assert not (install_azure_host.RELEASES / selected.release).exists()


@NATIVE
@pytest.mark.parametrize("retirement_observation", ["preintent"], indirect=True)
def test_retained_preintent_survives_new_observer_closure_and_history(retirement_observation, monkeypatch, capsys):
    fixture, selected = retirement_observation, retirement_observation.derived
    new = fixture.observation
    previous = new.previous
    assert new.directory != previous.directory
    assert postroot.selected_authority(successor=True) == new.value
    assert postroot.abort_path(selected.thin["attempt_id"]).read_bytes() == postroot.abort_body(
        selected.release, selected.thin["attempt_id"])
    monkeypatch.setattr(review_builder, "INPUT", selected.path.parent / "review-input.json")
    with pytest.raises(LifecycleBlocked):
        postroot.main("--first-session-retirement-observe")
    monkeypatch.setattr(sys, "argv", ["launcher.py", "--first-session-retirement-successor-observe"])
    assert azure_resume.main() == 0
    assert "SL_RETIREMENT_SAFETY " in capsys.readouterr().out
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)
    with pytest.raises(LifecycleBlocked):
        postroot.prepare(selected.path.parent / "bundle", selected.release, selected.path)
    assert fixture.calls == ["retirement-readonly-canonical-pipeline"]
    approve_postroot_closure(fixture)
    ready = closure.root_close(selected.path, selected.release, postroot=True)
    completed = closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    result = closure.root_close(selected.path, selected.release, finalize=True, postroot=True)
    assert completed["ready_sha256"] == digest(ready)
    assert result["retired_head"] == rollover.retirement_history()[0]
    assert {new.directory.name, previous.directory.name} <= set(result["history"]["local"])
    closure.verify_local(result["history"])
    assert {p.name for p in previous.directory.iterdir()} == {"installing.json", "installed.json"}
    assert all((p.stat().st_ino, p.read_bytes()) == item for p, item in previous.original.items())
    incomplete = copy.deepcopy(result["history"])
    del incomplete["local"][previous.directory.name]
    with pytest.raises(LifecycleBlocked):
        closure.validate_history(incomplete)
    postroot.AUTHORIZATION.write_bytes(postroot.AUTHORIZATION.read_bytes() + b"\n")
    with pytest.raises(LifecycleBlocked):
        rollover.retirement_history()


@NATIVE
@pytest.mark.parametrize("marker", ["approval", "review", "state", "new", "activation", "committed"])
def test_installed_retirement_refuses_even_partial_activation_before_intent(retirement_observation, marker):
    fixture, selected = retirement_observation, retirement_observation.derived
    activation = install_azure_host.HOST_ACTIVATION
    path = {
        "approval": rollover.APPROVAL, "review": install_azure_host.HOST_ACTIVATION_REVIEW,
        "state": install_azure_host.HOST_ACTIVATION_STATE, "new": activation.with_suffix(".new"),
        "activation": activation, "committed": activation.with_suffix(".committed.json"),
    }[marker]
    path.symlink_to("missing")
    before = copy.deepcopy(fixture.cloud.documents)
    with pytest.raises(LifecycleBlocked, match="adoption/activation"):
        postroot.observe(selected.path, selected.release)
    assert {p.name for p in fixture.observation.directory.iterdir()} == {"installing.json", "installed.json"}
    assert fixture.calls == [] and fixture.cloud.documents == before


@NATIVE
@pytest.mark.parametrize("change", ["installer", "observer", "tree", "daily", "wrapper"])
def test_installed_retirement_requires_bound_helper_and_frozen_daily_controls(retirement_observation, monkeypatch, change):
    fixture, selected = retirement_observation, retirement_observation.derived
    if change in {"installer", "observer"}:
        module = install_azure_host if change == "installer" else postroot
        monkeypatch.setattr(module, "__file__", str(DIRECTORY / Path(module.__file__).name))
    elif change == "tree":
        (install_azure_host.RELEASES / selected.release / "extra").write_bytes(b"changed")
    elif change == "daily":
        daily = azure_runtime.read_reviewed_manifest(rollover.DAILY)
        daily["runtime_policy"]["release_sha"] = selected.release
        rollover.DAILY.write_bytes(rollover.raw(daily))
    else:
        install_azure_host.WRAPPER.write_text(install_azure_host.wrapper(install_azure_host.RELEASES / selected.release))
    before = copy.deepcopy(fixture.cloud.documents)
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)
    assert {p.name for p in fixture.observation.directory.iterdir()} == {"installing.json", "installed.json"}
    assert fixture.calls == [] and fixture.cloud.documents == before


@NATIVE
@pytest.mark.parametrize("expired_qualified", [
    None, "gateway-index", "with-account-replay", "gateway-index-with-account-replay",
], indirect=True)
def test_native_postroot_observation_is_separately_finite_readonly_one_use_and_not_independent_review(
    retirement_observation,
):
    fixture, selected = retirement_observation, retirement_observation.derived
    before_cloud, before_originals = copy.deepcopy(fixture.cloud.documents), copy.deepcopy(fixture.originals)
    before_selection = os.readlink(fixture.postroot.deploy / "secrets")
    result = postroot.observe(selected.path, selected.release)
    assert result == {
        "schema": 1, "purpose": postroot.PURPOSE, "observation_id": fixture.observation.value["observation_id"],
        "evidence_sha256": azure_runtime.read_reviewed_manifest(
            fixture.observation.directory / "completed.json")["evidence_sha256"], "admission_created": False,
    }
    assert fixture.cloud.documents == before_cloud
    assert os.readlink(fixture.postroot.deploy / "secrets") == before_selection
    assert all(Path(path).read_bytes() == value for path, value in before_originals.items())
    context = closure.root_context(selected.path, postroot=True)
    assert len(context["containers"]) == len(selected.full["containers"]) + 6
    with pytest.raises(LifecycleBlocked, match="independent root review"):
        postroot.approve_retirement(
            context, fixture.observation.value["terminal"], fixture.observation.terminal_evidence.read_bytes(),
            selected.clock.value, {})
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)
    assert fixture.calls == ["retirement-readonly-canonical-pipeline"]


@NATIVE
@pytest.mark.parametrize("fault", ["old-proof", "missing-identity", "expired", "cloud-writer"])
def test_native_postroot_observation_retains_partial_failure_and_refuses_replay(retirement_observation, fault):
    fixture, selected = retirement_observation, retirement_observation.derived
    fixture.observation.failure = fault
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)
    assert (fixture.observation.directory / "intent.json").exists()
    assert not (fixture.observation.directory / "completed.json").exists()
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)
    assert fixture.calls == ["retirement-readonly-canonical-pipeline"]


@NATIVE
@pytest.mark.parametrize("fault", [
    "expired", "excessive-deadline", "purpose", "missing-exclusive", "original-id", "original-grant",
    "lineage", "retired-id", "snapshot", "failed-terminal", "unreviewed-terminal", "wrong-script",
    "wrong-original-packet", "source-helper", "retained-container-id",
])
def test_native_postroot_readonly_authority_is_new_finite_original_bound_and_refuses_before_intent(
    retirement_observation, fault,
):
    fixture, selected = retirement_observation, retirement_observation.derived
    value = copy.deepcopy(fixture.observation.value)
    if fault == "expired":
        selected.clock.value += timedelta(minutes=11)
    elif fault == "excessive-deadline":
        value["expires_at"] = (selected.clock.value + timedelta(minutes=16)).isoformat()
    elif fault == "purpose":
        value["purpose"] = "resume"
    elif fault == "missing-exclusive":
        del value["exclusive_paper_login_reviewed"]
    elif fault == "original-id":
        value["observation_id"] = selected.thin["attempt_id"]
    elif fault == "original-grant":
        value["observation_id"] = selected.full["selection"]["source_owner"]["admission"]["grant_id"]
    elif fault == "lineage":
        value["observation_id"] = selected.full["selection"]["source_owner"]["first_install"]["lineage_id"]
    elif fault == "retired-id":
        value["observation_id"] = next((rollover.CONTROL / "retirements").iterdir()).name
    elif fault == "retained-container-id":
        value["observation_id"] = "7" * 32
    elif fault == "snapshot":
        value["snapshot_sha256"] = "0" * 64
    elif fault == "failed-terminal":
        value["terminal"]["exit_code"] = 1
    elif fault == "unreviewed-terminal":
        value["terminal"]["independently_reviewed"] = False
    elif fault == "wrong-script":
        value["terminal"]["script_sha256"] = "0" * 64
    elif fault == "wrong-original-packet":
        fixture.observation.terminal_evidence.write_bytes(b"synthetic unrelated packet\n")
    else:
        value["helper_release"] = "2" * 40
    postroot.AUTHORIZATION.write_bytes(rollover.raw(value))
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)
    assert not (fixture.observation.directory / "intent.json").exists()
    assert fixture.cloud.documents == before_cloud and fixture.calls == []


@NATIVE
@pytest.mark.parametrize("native_rollover", [None, "large-intent"], indirect=True)
@pytest.mark.parametrize("expired_qualified", [None, "gateway-index"], indirect=True)
@pytest.mark.parametrize("retirement_observation", [None, "preintent"], indirect=True)
def test_native_postroot_abort_is_independent_of_expired_authority_and_stops_only_its_exact_new_identity(
    retirement_observation, monkeypatch,
):
    fixture, selected = retirement_observation, retirement_observation.derived
    fixture.observation.failure = "expired"
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    state = azure_runtime.read_reviewed_manifest(fixture.observation.directory / "commission" / "active.json")
    selected_name = state["containers"][0]["name"]
    fixture.containers[selected_name]["state"]["Running"] = True
    real_host = fixture.instance.host
    real_inspect, real_run = real_host.inspect, real_host.run
    stopped = []

    def inspect(name):
        if name not in fixture.containers:
            name = next(key for key, row in fixture.containers.items() if row["id"] == name)
        return real_inspect(name)

    def run(args):
        if args[0] == "inspect":
            model = inspect(args[-1])
            return json.dumps({**model, "labels": {"strategy-lab.commission": state["attempt_id"]}})
        if args[0] == "stop":
            assert args == ["stop", "--timeout", "60", fixture.containers[selected_name]["id"]]
            fixture.containers[selected_name]["state"]["Running"] = False
            stopped.append(selected_name)
            return ""
        return real_run(args)

    real_host.run, real_host.inspect = run, inspect
    monkeypatch.setattr(azure_commission, "DockerHost", lambda *args: real_host)
    mount_calls = []
    monkeypatch.setattr(azure_commission, "verify_data_mount",
                        lambda root, uuid: mount_calls.append((root, uuid)))
    if hasattr(fixture.observation, "previous"):
        with pytest.raises(LifecycleBlocked):
            postroot.abort()
        assert not stopped
        postroot.ABORT.write_bytes(b"changed old selector must not strand the new observer")
        monkeypatch.setattr(sys, "argv", ["launcher.py", "--first-session-retirement-successor-abort"])
        assert azure_resume.main() == 0
        with pytest.raises(LifecycleBlocked, match="Retained pre-intent"):
            postroot.retained_preintent(selected.thin["attempt_id"])
    else:
        postroot.abort()
    assert mount_calls == [(Path(state["data_root"]), state["data_uuid"])]
    assert stopped == [selected_name]
    assert azure_runtime.read_reviewed_manifest(
        fixture.observation.directory / "commission" / "aborted.json") == {
            "schema": 1, "automatic_resume": False}
    assert fixture.cloud.documents == before_cloud
    assert not (fixture.observation.directory / "completed.json").exists()
    assert all(fixture.containers[row["name"]]["state"]["Running"] is False for row in fixture.postroot.entries[2:])
    with pytest.raises(LifecycleBlocked):
        postroot.observe(selected.path, selected.release)


def approve_postroot_closure(fixture):
    selected, observation = fixture.derived, fixture.observation
    observed = closure.root_close(selected.path, selected.release, observe=True, postroot=True)
    completed = azure_runtime.read_reviewed_manifest(observation.directory / "completed.json")
    approval = {
        "schema": 1, "attempt_id": selected.thin["attempt_id"], "helper_release": selected.release,
        "expires_at": (selected.clock.value + timedelta(minutes=4)).isoformat(),
        "snapshot_sha256": observed["snapshot_sha256"], "terminal": observation.value["terminal"],
        "safety_review": {"schema": 1, "authorization_sha256": digest(observation.value),
                          "completed_sha256": digest(completed), "evidence_sha256": completed["evidence_sha256"],
                          "independently_reviewed": True},
    }
    evidence = selected.path.parent / (
        "azure-first-session-qualified-closure-evidence-" + selected.thin["attempt_id"] + ".bin")
    evidence.write_bytes(observation.terminal_evidence.read_bytes())
    evidence.chmod(0o600)
    path = selected.path.parent / "azure-first-session-qualified-closure-review.json"
    path.write_bytes(rollover.raw(approval))
    path.chmod(0o600)
    return approval, path


@NATIVE
@pytest.mark.parametrize("native_rollover", [None, "large-intent"], indirect=True)
@pytest.mark.parametrize("expired_qualified", [
    None, "prior-closed", "gateway-index", "with-account-replay",
    "prior-closed-with-account-replay", "gateway-index-with-account-replay",
], indirect=True)
def test_native_postroot_closure_preserves_originals_safety_and_selected_literals_without_admission(
    retirement_observation,
):
    fixture, selected = retirement_observation, retirement_observation.derived
    previous_count = len(rollover.retirement_history()[1])
    postroot.observe(selected.path, selected.release)
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    before_selection = os.readlink(fixture.postroot.deploy / "secrets")
    original_hydration = rollover.HYDRATION.read_bytes()
    before_containers = copy.deepcopy(fixture.containers)
    approve_postroot_closure(fixture)
    ready = closure.root_close(selected.path, selected.release, postroot=True)
    assert ready["kind"] == postroot.KIND
    assert not any(path.exists() for path in (rollover.POLICY, rollover.ABORT, rollover.HYDRATION))
    completed = closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    result = closure.root_close(selected.path, selected.release, finalize=True, postroot=True)
    head, records = rollover.retirement_history()
    assert result["retired_head"] == head != selected.original_head and len(records) == previous_count + 1
    assert completed["ready_sha256"] == digest(ready)
    history = records[head]["snapshot"]["history"]
    assert set(history["postroot"]) == {selected.thin["attempt_id"]}
    assert {selected.thin["attempt_id"], fixture.observation.directory.name} <= set(history["local"])
    archived = rollover.CONTROL / "retirements" / selected.thin["attempt_id"] / "retained"
    assert (archived / "hydration.json").read_bytes() == original_hydration
    assert (archived / "policy.json").read_bytes() == selected.root_policy
    assert os.readlink(fixture.postroot.deploy / "secrets") == before_selection
    assert fixture.containers == before_containers and fixture.calls == ["retirement-readonly-canonical-pipeline"]
    assert fixture.cloud.documents[selected.prefix + "/qualify.json"] == before_cloud[selected.prefix + "/qualify.json"]
    assert fixture.cloud.documents["owner.json"] == selected.full["selection"]["source_owner"]
    assert fixture.cloud.documents["controller.json"]["paused"] is False
    assert not any("adopt" in name or "release" in name for name in fixture.cloud.documents)
    assert not rollover.BOOTSTRAP.exists() and not rollover.APPROVAL.exists()
    for path, body in fixture.originals.items():
        assert Path(path).read_bytes() == body
    with pytest.raises(LifecycleBlocked):
        closure.root_close(selected.path, selected.release, postroot=True)


@NATIVE
@pytest.mark.parametrize("fault", ["not-reviewed", "wrong-proof", "stale", "outlives-proof", "changed-credentials"])
def test_native_postroot_closure_requires_fresh_independently_reviewed_exact_account_observation(
    retirement_observation, fault,
):
    fixture, selected = retirement_observation, retirement_observation.derived
    postroot.observe(selected.path, selected.release)
    if fault == "stale":
        selected.clock.value += timedelta(minutes=6)
    approval, path = approve_postroot_closure(fixture)
    if fault == "not-reviewed":
        approval["safety_review"]["independently_reviewed"] = False
    elif fault == "wrong-proof":
        approval["safety_review"]["evidence_sha256"] = "0" * 64
    elif fault == "outlives-proof":
        approval["expires_at"] = (selected.clock.value + timedelta(minutes=5, seconds=1)).isoformat()
    elif fault == "changed-credentials":
        (fixture.postroot.generation / "ib-gateway.env").write_bytes(b"synthetic changed literal\n")
    path.write_bytes(rollover.raw(approval))
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    with pytest.raises(LifecycleBlocked):
        closure.root_close(selected.path, selected.release, postroot=True)
    assert fixture.cloud.documents == before_cloud
    assert not (rollover.CONTROL / "retirements" / selected.thin["attempt_id"]).exists()
    assert rollover.POLICY.exists() and rollover.ABORT.exists() and rollover.HYDRATION.exists()


@NATIVE
@pytest.mark.parametrize("retirement_observation", ["preintent"], indirect=True)
@pytest.mark.parametrize("fault", ["tree", "installing", "installed", "schema"])
def test_successor_requires_unchanged_installation_before_closure_archive(retirement_observation, fault):
    fixture, selected = retirement_observation, retirement_observation.derived
    postroot.observe(selected.path, selected.release)
    before = copy.deepcopy(fixture.cloud.documents)
    if fault == "tree":
        approve_postroot_closure(fixture)
        (install_azure_host.RELEASES / selected.release / "synthetic-sidecar").write_bytes(b"changed")
    else:
        path = fixture.observation.directory / ("installed.json" if fault == "installed" else "installing.json")
        marker = postroot.read(path)
        if fault == "schema":
            marker["schema"] = True
        else:
            marker["authorization_sha256"] = "0" * 64
        path.write_bytes(rollover.raw(marker))
    with pytest.raises(LifecycleBlocked, match="sidecar installation"):
        closure.root_close(selected.path, selected.release, observe=fault != "tree", postroot=True)
    assert not (rollover.CONTROL / "retirements" / selected.thin["attempt_id"]).exists()
    assert rollover.POLICY.exists() and rollover.ABORT.exists() and rollover.HYDRATION.exists()
    assert fixture.cloud.documents == before


@NATIVE
@pytest.mark.parametrize("retirement_observation", ["preintent"], indirect=True)
@pytest.mark.parametrize("stage", ["during-observation", "before-review"])
def test_successor_binds_installation_before_first_closure_snapshot(retirement_observation, monkeypatch, stage):
    fixture, selected = retirement_observation, retirement_observation.derived
    directory = fixture.observation.directory
    release = install_azure_host.RELEASES / selected.release

    def replace_installation():
        (release / "unexpected").touch()
        marker = directory / "installed.json"
        marker.write_bytes(rollover.raw({
            **postroot.read(marker), "tree_sha256": install_azure_host.tree_digest(release),
        }))

    if stage == "during-observation":
        def changed_observer(policy, transition):
            replace_installation()
            transition.check()
            pytest.fail("A replaced installation passed the pre-start check")

        monkeypatch.setattr(azure_commission, "_commission", changed_observer)
        with pytest.raises(LifecycleBlocked, match="sidecar installation"):
            postroot.observe(selected.path, selected.release)
        assert not (directory / "completed.json").exists()
    else:
        postroot.observe(selected.path, selected.release)
        replace_installation()
        with pytest.raises(LifecycleBlocked, match="sidecar installation"):
            closure.root_close(selected.path, selected.release, postroot=True, observe=True)
    assert not (rollover.CONTROL / "retirements" / selected.thin["attempt_id"]).exists()


@NATIVE
@pytest.mark.parametrize("retirement_observation", ["preintent"], indirect=True)
@pytest.mark.parametrize("fault", ["aborted", "activation"])
def test_successor_rechecks_current_qualification_at_final_commit(retirement_observation, monkeypatch, fault):
    fixture, selected = retirement_observation, retirement_observation.derived
    postroot.observe(selected.path, selected.release)
    approve_postroot_closure(fixture)
    ready = closure.root_close(selected.path, selected.release, postroot=True)
    closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    before = copy.deepcopy(fixture.cloud.documents)
    original = review_builder.retirement_snapshot
    calls = 0

    def delayed_snapshot(*args, **kwargs):
        nonlocal calls
        result = original(*args, **kwargs)
        calls += 1
        if calls == 2:
            if fault == "activation":
                install_azure_host.HOST_ACTIVATION_REVIEW.touch()
            else:
                path = fixture.postroot.directory / "commission" / "aborted.json"
                path.write_bytes(path.read_bytes() + b"\n")
        return result

    monkeypatch.setattr(review_builder, "retirement_snapshot", delayed_snapshot)
    with pytest.raises(LifecycleBlocked, match="history changed|activation"):
        closure.root_close(selected.path, selected.release, finalize=True, postroot=True)
    archive = rollover.CONTROL / "retirements" / selected.thin["attempt_id"]
    assert calls == 2 and (archive / "ready.json").exists() and not (archive / "closed.json").exists()
    assert fixture.cloud.documents == before


@NATIVE
@pytest.mark.parametrize("retirement_observation", ["preintent"], indirect=True)
@pytest.mark.parametrize("fault", ["tree", "tree-and-marker", "marker-bytes"])
def test_successor_tree_drift_during_archive_cannot_issue_ready_packet(retirement_observation, monkeypatch, fault):
    fixture, selected = retirement_observation, retirement_observation.derived
    postroot.observe(selected.path, selected.release)
    approve_postroot_closure(fixture)
    before = copy.deepcopy(fixture.cloud.documents)
    original = review_builder.retirement_snapshot

    def delayed_snapshot(*args, **kwargs):
        result = original(*args, **kwargs)
        if kwargs["derived"]["archived"]:
            release = install_azure_host.RELEASES / selected.release
            marker = fixture.observation.directory / "installed.json"
            if fault == "marker-bytes":
                marker.write_bytes(marker.read_bytes() + b"\n")
            else:
                (release / "unexpected").touch()
                if fault == "tree-and-marker":
                    updated = {**postroot.read(marker), "tree_sha256": install_azure_host.tree_digest(release)}
                    marker.write_bytes(rollover.raw(updated))
        return result

    monkeypatch.setattr(review_builder, "retirement_snapshot", delayed_snapshot)
    with pytest.raises(LifecycleBlocked, match="sidecar installation|derived history changed"):
        closure.root_close(selected.path, selected.release, postroot=True)
    archive = rollover.CONTROL / "retirements" / selected.thin["attempt_id"]
    assert (archive / "intent.json").exists() and (archive / "retained" / "policy.json").exists()
    assert not (archive / "ready.json").exists() and not (archive / "closed.json").exists()
    assert fixture.cloud.documents == before
    with pytest.raises(LifecycleBlocked, match="no replay"):
        closure.root_close(selected.path, selected.release, postroot=True)


@NATIVE
@pytest.mark.parametrize("retirement_observation", ["preintent"], indirect=True)
def test_successor_operator_uses_only_reviewed_bytes_across_storage_login(
    retirement_observation, tmp_path, monkeypatch, capsys,
):
    import azure.storage.blob

    fixture, selected = retirement_observation, retirement_observation.derived
    postroot.observe(selected.path, selected.release)
    approve_postroot_closure(fixture)
    ready = closure.root_close(selected.path, selected.release, postroot=True)
    review_path, ready_path = tmp_path / "operator-review.json", tmp_path / "operator-ready.json"
    review_path.write_bytes(rollover.raw(selected.full))
    approved = rollover.raw(ready)
    ready_path.write_bytes(approved + b"\n")
    subscription = selected.full["selection"]["source_runtime"]["vm_id"].split("/")[2]
    guid = "00000000-0000-0000-0000-000000000002"
    monkeypatch.setattr(sys, "argv", [
        "azure_first_session_operator.py", "--review", str(review_path), "--subscription", subscription,
        "--tenant", guid, "--principal-id", guid, "--action", "close-expired-qualified",
        "--closure", str(ready_path), "--closure-sha256", hashlib.sha256(approved).hexdigest(),
    ])
    scopes = []

    def authenticate(identity, scope):
        scopes.append(scope)
        ready_path.write_bytes(rollover.raw({**ready, "snapshot_sha256": "0" * 64}))

    def client(**kwargs):
        assert kwargs["container_name"] == "control" and kwargs["retry_total"] == 0
        return nullcontext(fixture.cloud)

    before = copy.deepcopy(fixture.cloud.documents)
    with monkeypatch.context() as patch:
        patch.setattr(operator.SelectedRolloverIdentity, "get_token", authenticate)
        patch.setattr(operator, "ArmClient", lambda *args: pytest.fail("No ARM calls for closure"))
        patch.setattr(azure.storage.blob, "ContainerClient", client)
        assert operator.main() == 1
        assert scopes == [] and fixture.cloud.documents == before
        assert "SL_FAILURE " in capsys.readouterr().out
        ready_path.write_bytes(approved)
        assert operator.main() == 0
    assert scopes == ["https://storage.azure.com/.default"]
    completed = json.loads(capsys.readouterr().out.removeprefix("SL_ROLLOVER_OPERATOR "))
    assert completed["ready_sha256"] == digest(ready)
    closed = closure.root_close(selected.path, selected.release, finalize=True, postroot=True)
    assert closed["retired_head"] == rollover.retirement_history()[0]


@NATIVE
@pytest.mark.parametrize("retirement_observation", ["preintent"], indirect=True)
@pytest.mark.parametrize("stage", ["intent", "owner"])
def test_successor_storage_closure_rechecks_expiry_after_remote_reads(retirement_observation, monkeypatch, stage):
    fixture, selected = retirement_observation, retirement_observation.derived
    postroot.observe(selected.path, selected.release)
    approve_postroot_closure(fixture)
    ready = closure.root_close(selected.path, selected.release, postroot=True)
    before = copy.deepcopy(fixture.cloud.documents)
    original = closure.read_bound
    prefix = "first-session-closures/" + selected.thin["attempt_id"] + "/"

    def delayed_read(client, name, *args, **kwargs):
        result = original(client, name, *args, **kwargs)
        if ((stage == "intent" and name == selected.prefix + "/qualify.json")
                or (stage == "owner" and name == "owner.json" and prefix + "controller.json" in client.documents)):
            selected.clock.value = datetime.fromisoformat(ready["expires_at"])
        return result

    monkeypatch.setattr(closure, "read_bound", delayed_read)
    with pytest.raises(LifecycleBlocked, match="approval expired"):
        closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    assert all(fixture.cloud.documents[name] == value for name, value in before.items())
    added = set(fixture.cloud.documents) - set(before)
    assert added == (set() if stage == "intent" else {
        prefix + name for name in ("intent.json", "owner.json", "controller.json")
    })


@NATIVE
@pytest.mark.parametrize("native_rollover", [None, "large-intent"], indirect=True)
@pytest.mark.parametrize("expired_qualified", [
    "prior-closed", "prior-closed-with-account-replay",
], indirect=True)
@pytest.mark.parametrize("retirement_observation", [None, "preintent"], indirect=True)
def test_native_postroot_successor_derives_historical_source_honestly_and_preserves_literal_provenance(
    retirement_observation, monkeypatch,
):
    fixture, selected = retirement_observation, retirement_observation.derived
    postroot.observe(selected.path, selected.release)
    approve_postroot_closure(fixture)
    ready = closure.root_close(selected.path, selected.release, postroot=True)
    closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    retired = closure.root_close(selected.path, selected.release, finalize=True, postroot=True)
    old_literal = {path.name: path.read_bytes() for path in fixture.postroot.generation.iterdir()}
    fresh = copy.deepcopy(selected.thin)
    fresh.update(attempt_id="c" * 32, target_grant="0" * 32, helper_release=selected.release,
                 expires_at=(selected.clock.value + timedelta(minutes=14)).isoformat(),
                 preparation={"schema": 2, "previous_retirement_sha256": retired["retired_head"],
                              "artifacts": fixture.builder.baseline, "history": retired["history"]})
    fresh["target_acceptance"]["accepted_at"] = selected.clock.value.isoformat()
    fixture.builder.document["target_settings"]["broker"]["observed_cad_acceptance"].update(fresh["target_acceptance"])
    fixture.builder.document["target_runtime"]["settings_sha"] = digest(fixture.builder.document["target_settings"])
    derive = review_builder.derive_models
    derivations = []

    def historical_model(*args, retired):
        assert retired == {
            "selected_settings": selected.full["selection"]["target_settings"],
            "selected_runtime": selected.full["selection"]["target_runtime"],
            "source_settings": selected.full["selection"]["source_settings"],
        }
        derivations.append(retired)
        return derive(*args)

    monkeypatch.setattr(review_builder, "derive_models", historical_model)
    path = selected.path.with_name("azure-first-session-review-input-" + fresh["attempt_id"] + ".json")
    path.write_bytes(rollover.raw(fresh))
    path.chmod(0o600)
    review_builder.build_review(path)
    current = azure_runtime.read_reviewed_manifest(rollover.POLICY)
    assert len(derivations) == 1
    assert os.readlink(fixture.postroot.deploy / "secrets") == str(fixture.postroot.generation)
    assert current["selection"]["source_settings"] != selected.full["selection"]["target_settings"]
    assert current["selection"]["source_settings"] == selected.full["selection"]["source_settings"]
    assert current["selection"]["preparation"]["history"] == retired["history"]
    candidate = rollover.Rollover(
        current, fixture.instance.host, fixture.cloud, fixture.receipts, fixture.backups,
        clock=lambda: selected.clock.value)

    def hydrate(*args):
        assert args[1] == "--hydrate"
        generation = fixture.postroot.generation.with_name("generation-" + "f" * 32)
        generation.mkdir(mode=0o700)
        os.chown(generation, 1000, 1000)
        templates = []
        for manifest in (selected.full["target_credentials"], current["target_credentials"]):
            template = json.loads(manifest["config"][azure_runtime.CAD_ACCEPTANCE_KEY])
            template["account_id"] = selected.full["selection"]["source_settings"]["broker"]["ib_account_id"]
            templates.append(azure_runtime.env_line(azure_runtime.CAD_ACCEPTANCE_KEY, json.dumps(
                template, sort_keys=True, separators=(",", ":"))).encode())
        for name, body in old_literal.items():
            path = generation / name
            path.write_bytes(body.replace(*templates) if name == "trading-bot.env" else body)
            path.chmod(0o400 if name == "tws_password" else 0o600)
            os.chown(path, 1000, 1000)
        link = fixture.postroot.deploy / "secrets"
        temporary = link.with_name("secrets-test-next")
        temporary.symlink_to(generation)
        os.lchown(temporary, 1000, 1000)
        temporary.replace(link)
        return 0, b""

    def commission(policy, transition):
        transition.check()
        work = transition.workspace / fresh["attempt_id"]
        work.mkdir(mode=0o755)
        evidence = proof(current["selection"], current["target_credentials"], current["selection"]["target_runtime"])
        (work / "gateway-restore-evidence.json").write_bytes(rollover.raw(evidence))
        (work / "gateway-restore-evidence.json").chmod(0o600)

    monkeypatch.setattr(azure_resume, "deployment_child", hydrate)
    monkeypatch.setattr(azure_commission, "_commission", commission)

    class Arm:
        def power(self):
            return "running"

        def begin(self, action, request, script):
            result = candidate.qualify()
            return 200, {}, {"value": [{
                "code": "ComponentStatus/StdOut/succeeded", "message": "SL_ROLLOVER " + json.dumps(result),
            }]}

    runner = operator.OperatorRollover(current, fixture.cloud, Arm(), clock=lambda: selected.clock.value)
    runner.leases = {name: SimpleNamespace(renew=lambda **kwargs: None) for name in ("owner.json", "controller.json")}
    fixture.cloud.leased = True
    runner.run("qualify")
    assert all((fixture.postroot.generation / name).read_bytes() == body for name, body in old_literal.items())
    assert os.readlink(fixture.postroot.deploy / "secrets") != str(fixture.postroot.generation)
    rollover.verify_retirement_link(current["selection"])
    (fixture.postroot.generation / "ib-gateway.env").write_bytes(b"changed retained literal\n")
    with pytest.raises(LifecycleBlocked, match="credential generations"):
        rollover.verify_retirement_link(current["selection"])


def approve_derived(fixture):
    selected = fixture.derived
    observed = closure.root_close(selected.path, selected.release, observe=True)
    evidence = selected.path.parent / ("azure-first-session-derived-closure-evidence-"
                                      + selected.thin["attempt_id"] + ".bin")
    evidence.write_bytes(b"synthetic ORIGINAL terminal guest-agent packet, not actual operational evidence\n")
    evidence.chmod(0o600)
    script = (closure.guest_script(selected.full["selection"], "qualify") + "\n").encode()
    terminal = {
        "schema": 1, "attempt_id": selected.thin["attempt_id"], "review_sha": digest(selected.full),
        "request_id": selected.pending["request_id"], "sequence": 132,
        "vm_sha256": digest(selected.full["selection"]["source_runtime"]["vm_id"]),
        "helper_release": selected.full["selection"]["helper_release"],
        "script_sha256": hashlib.sha256(script).hexdigest(), "script_bytes": len(script),
        "started_at": (selected.clock.value - timedelta(minutes=19)).isoformat(),
        "completed_at": (selected.clock.value - timedelta(minutes=1)).isoformat(), "exit_code": 1,
        "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(), "independently_reviewed": True,
    }
    approval = {
        "schema": 1, "attempt_id": selected.thin["attempt_id"], "helper_release": selected.release,
        "expires_at": (selected.clock.value + timedelta(minutes=5)).isoformat(),
        "snapshot_sha256": observed["snapshot_sha256"], "terminal": terminal,
    }
    target = selected.path.parent / "azure-first-session-derived-closure-review.json"
    target.write_bytes(rollover.raw(approval))
    target.chmod(0o600)
    selected.approval, selected.evidence, selected.approval_path = approval, evidence, target


@NATIVE
@pytest.mark.parametrize("native_rollover", [None, "historical"], indirect=True)
@pytest.mark.parametrize("log_state", ["present", "absent"])
def test_native_expired_derived_closure_preserves_full_history_and_enables_only_fresh_review(
    expired_derived, monkeypatch, log_state,
):
    fixture, selected = expired_derived, expired_derived.derived
    if log_state == "absent":
        for name in selected.install_logs:
            (rollover.CONTROL / name).unlink()
        selected.install_logs = {}
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    before_receipts = copy.deepcopy(fixture.receipts.documents)
    before_containers = copy.deepcopy(fixture.containers)
    approve_derived(fixture)
    ready = closure.root_close(selected.path, selected.release)
    assert not rollover.POLICY.exists() and not rollover.ABORT.exists()
    with pytest.raises(LifecycleBlocked, match="Partial derived"):
        rollover.retirement_history()
    completed = closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    result = closure.root_close(selected.path, selected.release, finalize=True)
    assert completed["ready_sha256"] == digest(ready)
    head, records = rollover.retirement_history()
    assert result["retired_head"] == head != selected.original_head and len(records) == 2
    directory = rollover.CONTROL / "retirements" / selected.thin["attempt_id"]
    assert (directory / "retained" / "policy.json").read_bytes() == selected.root_policy
    assert (directory / "retained" / "abort").read_bytes() == selected.abort
    assert selected.path.read_bytes() == selected.original_input
    assert fixture.receipts.documents == before_receipts and fixture.containers == before_containers
    for name, body in before_cloud.items():
        assert fixture.cloud.documents[name] == ({**body, "paused": False} if name in {
            "owner.json", "controller.json"} else body)
    assert fixture.cloud.documents[selected.prefix + "/qualify.json"] == selected.pending
    assert (rollover.CONTROL / ("failed-pre-root-quiescence-" + selected.thin["attempt_id"] + ".json")).read_bytes() \
        == selected.witness
    for name, body in selected.install_logs.items():
        assert (rollover.CONTROL / name).read_bytes() == body
        assert result["history"]["local"][name] == hashlib.sha256(body).hexdigest()
    with pytest.raises(LifecycleBlocked):
        closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    with pytest.raises(LifecycleBlocked):
        review_builder.build_review(selected.path)
    fresh = copy.deepcopy(selected.thin)
    fresh.update(attempt_id="7" * 32, target_grant="8" * 32, helper_release=selected.release,
                 expires_at=(selected.clock.value + timedelta(minutes=14)).isoformat(),
                 preparation={"schema": 2, "previous_retirement_sha256": head,
                              "artifacts": fixture.builder.baseline, "history": result["history"]})
    fresh["target_acceptance"]["accepted_at"] = selected.clock.value.isoformat()
    fixture.builder.document["target_settings"]["broker"]["observed_cad_acceptance"].update(fresh["target_acceptance"])
    fixture.builder.document["target_runtime"]["settings_sha"] = digest(fixture.builder.document["target_settings"])
    target = selected.path.with_name("azure-first-session-review-input-" + fresh["attempt_id"] + ".json")
    target.write_bytes(rollover.raw(fresh))
    target.chmod(0o600)
    review_builder.build_review(target)
    actual = azure_runtime.read_reviewed_manifest(rollover.POLICY)
    assert actual["selection"]["preparation"]["history"] == result["history"]
    assert set(actual["containers"]) == {*before_containers, "sl-first-settings-" + fresh["attempt_id"]}
    assert all(Path(path).read_bytes() == body for path, body in fixture.originals.items())
    assert fixture.calls == []
    candidate = rollover.Rollover(
        actual, fixture.instance.host, fixture.cloud, fixture.receipts, fixture.backups,
        clock=lambda: selected.clock.value)

    def commission(policy, transition):
        fixture.calls.append("fresh-synthetic-readonly-qualification")
        evidence = transition.workspace / fresh["attempt_id"] / "gateway-restore-evidence.json"
        evidence.parent.mkdir(parents=True)
        evidence.write_bytes(rollover.raw(proof(actual["selection"], actual["target_credentials"],
                                                actual["selection"]["target_runtime"])))
        evidence.chmod(0o600)

    monkeypatch.setattr(azure_commission, "_commission", commission)

    class Arm:
        def power(self):
            return "running"

        def begin(self, action, request, script):
            assert action == "runCommand" and script == closure.guest_script(actual["selection"], "qualify")
            return 200, {}, {"value": [{
                "code": "ComponentStatus/StdOut/succeeded",
                "message": "SL_ROLLOVER " + json.dumps(candidate.qualify()),
            }]}

    fixture.cloud.leased = True
    runner = operator.OperatorRollover(actual, fixture.cloud, Arm(), clock=lambda: selected.clock.value)
    runner.leases = {name: SimpleNamespace(renew=lambda **kwargs: None) for name in ("owner.json", "controller.json")}
    assert runner.run("qualify")["review_sha"] == digest(actual)
    assert fixture.cloud.documents[selected.prefix + "/qualify.json"] == selected.pending
    assert fixture.cloud.documents["first-session-rollovers/" + fresh["attempt_id"] + "/qualify.json"]["state"] \
        == "completed"
    assert fixture.calls == ["uid1000-hydrate", "fresh-synthetic-readonly-qualification"]


@NATIVE
@pytest.mark.parametrize("log_index", [0, 1])
@pytest.mark.parametrize("fault", ["bytes", "mode", "owner", "symlink", "directory", "missing"])
def test_native_derived_installer_logs_refuse_changes_after_root_review(expired_derived, log_index, fault):
    fixture, selected = expired_derived, expired_derived.derived
    approve_derived(fixture)
    log = rollover.CONTROL / list(selected.install_logs)[log_index]
    if fault == "bytes":
        log.write_bytes(log.read_bytes() + b"changed after independent review\n")
    elif fault == "mode":
        log.chmod(0o644)
    elif fault == "owner":
        os.chown(log, 1000, 1000)
    else:
        body = log.read_bytes()
        log.unlink()
        if fault == "symlink":
            target = selected.path.parent / "foreign-installer.log"
            target.write_bytes(body)
            target.chmod(0o600)
            log.symlink_to(target)
        elif fault == "directory":
            log.mkdir(mode=0o700)
    before = copy.deepcopy(fixture.cloud.documents)
    with pytest.raises((LifecycleBlocked, install_azure_host.PreparationBlocked)):
        closure.root_close(selected.path, selected.release)
    assert fixture.cloud.documents == before
    assert rollover.POLICY.read_bytes() == selected.root_policy and rollover.ABORT.read_bytes() == selected.abort
    assert not (rollover.CONTROL / "retirements" / selected.thin["attempt_id"]).exists()


@NATIVE
@pytest.mark.parametrize("name", [
    "sidecar-install-3333333333333333333333333333333333333333.log",
    "sidecar-install-original-python312-3333333333333333333333333333333333333333.log",
    "sidecar-install-975e60348a7d308b4f76e95578100f8bfd7b77f8.log.extra",
])
def test_native_derived_closure_refuses_unbound_installer_logs(expired_derived, name):
    selected = expired_derived.derived
    target = rollover.CONTROL / name
    target.write_bytes(b"synthetic unknown/future installer output")
    target.chmod(0o600)
    before = copy.deepcopy(expired_derived.cloud.documents)
    with pytest.raises(LifecycleBlocked):
        closure.root_close(selected.path, selected.release, observe=True)
    assert expired_derived.cloud.documents == before and rollover.POLICY.read_bytes() == selected.root_policy


@NATIVE
@pytest.mark.parametrize("log_index", [0, 1])
@pytest.mark.parametrize("phase", ["archived", "closed", "successor"])
def test_native_derived_installer_logs_remain_bound_after_archive_and_closure(expired_derived, log_index, phase):
    fixture, selected = expired_derived, expired_derived.derived
    approve_derived(fixture)
    ready = closure.root_close(selected.path, selected.release)
    closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    if phase != "archived":
        closed = closure.root_close(selected.path, selected.release, finalize=True)
    log = rollover.CONTROL / list(selected.install_logs)[log_index]
    log.write_bytes(log.read_bytes() + b"changed immutable retained history\n")
    before = copy.deepcopy(fixture.cloud.documents)
    with pytest.raises(LifecycleBlocked):
        if phase == "archived":
            closure.root_close(selected.path, selected.release, finalize=True)
        elif phase == "closed":
            rollover.retirement_history()
        else:
            fresh = copy.deepcopy(selected.thin)
            fresh.update(attempt_id="7" * 32, target_grant="8" * 32, helper_release=selected.release,
                         preparation={"schema": 2, "previous_retirement_sha256": closed["retired_head"],
                                      "artifacts": fixture.builder.baseline, "history": closed["history"]})
            rollover.verify_retirement_link(fresh)
    assert fixture.cloud.documents == before


@NATIVE
@pytest.mark.parametrize("fault", [
    "no-terminal", "wrong-request", "wrong-script", "wrong-vm", "wrong-helper", "wrong-evidence", "unreviewed", "future-terminal",
    "root-intent", "hydration", "owner", "foreign-cloud", "container", "changed-original", "active-process",
])
def test_native_derived_closure_refuses_before_archival_or_control_mutation(expired_derived, monkeypatch, fault):
    fixture, selected = expired_derived, expired_derived.derived
    approve_derived(fixture)
    if fault == "no-terminal":
        del selected.approval["terminal"]
    elif fault == "wrong-request":
        selected.approval["terminal"]["request_id"] = "b" * 32
    elif fault == "wrong-script":
        selected.approval["terminal"]["script_sha256"] = "0" * 64
    elif fault == "wrong-vm":
        selected.approval["terminal"]["vm_sha256"] = "0" * 64
    elif fault == "wrong-helper":
        selected.approval["terminal"]["helper_release"] = selected.release
    elif fault == "wrong-evidence":
        selected.evidence.write_bytes(b"later noop, not original terminal packet")
    elif fault == "unreviewed":
        selected.approval["terminal"]["independently_reviewed"] = False
    elif fault == "future-terminal":
        selected.approval["terminal"]["completed_at"] = (selected.clock.value + timedelta(minutes=1)).isoformat()
    elif fault == "root-intent":
        (rollover.CONTROL / selected.thin["attempt_id"]).mkdir(mode=0o700)
    elif fault == "hydration":
        rollover.HYDRATION.touch(mode=0o600)
    elif fault == "owner":
        fixture.cloud.documents["owner.json"]["armed"] = True
    elif fault == "foreign-cloud":
        fixture.cloud.documents["dispatch.json"] = {}
    elif fault == "container":
        next(iter(fixture.containers.values()))["state"]["Running"] = True
    elif fault == "changed-original":
        rollover.STOP.write_bytes(rollover.STOP.read_bytes() + b"\n")
    elif fault == "active-process":
        def active():
            raise LifecycleBlocked("synthetic broker process")
        monkeypatch.setattr(closure, "require_quiescent_processes", active)
    selected.approval_path.write_bytes(rollover.raw(selected.approval))
    before = copy.deepcopy(fixture.cloud.documents)
    with pytest.raises((LifecycleBlocked, ValueError)):
        closure.root_close(selected.path, selected.release)
    assert rollover.POLICY.read_bytes() == selected.root_policy and rollover.ABORT.read_bytes() == selected.abort
    assert fixture.cloud.documents == before
    assert not (rollover.CONTROL / "retirements" / selected.thin["attempt_id"]).exists()


@NATIVE
@pytest.mark.parametrize("fault", ["lost-owner", "lost-controller", "expired", "changed-pending", "lost-ready"])
def test_native_derived_closure_partial_progress_is_sticky_and_never_replayed(expired_derived, fault):
    fixture, selected = expired_derived, expired_derived.derived
    approve_derived(fixture)
    ready = closure.root_close(selected.path, selected.release)
    if fault.startswith("lost-") and fault != "lost-ready":
        fixture.cloud.fail_after = fault.removeprefix("lost-") + ".json"
    elif fault == "expired":
        selected.clock.value += timedelta(minutes=6)
    elif fault == "changed-pending":
        fixture.cloud.documents[selected.prefix + "/qualify.json"]["request_id"] = "b" * 32
    else:
        closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
        (rollover.CONTROL / "retirements" / selected.thin["attempt_id"] / "ready.json").unlink()
    if fault != "lost-ready":
        with pytest.raises((LifecycleBlocked, OSError)):
            closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    with pytest.raises((LifecycleBlocked, FileNotFoundError)):
        closure.root_close(selected.path, selected.release, finalize=True)
    before = list(fixture.cloud.writes)
    with pytest.raises((LifecycleBlocked, OSError)):
        closure.operator_close(selected.full, ready, fixture.cloud, clock=lambda: selected.clock.value)
    assert fixture.cloud.writes == before
    with pytest.raises(LifecycleBlocked):
        rollover.retirement_history()


@pytest.mark.parametrize("fault", [None, "java", "probe", "slash-bot", "active-qualifier", "active-watchdog", "enabled-timer"])
def test_derived_closure_native_process_and_unit_observer_is_read_only(tmp_path, monkeypatch, fault):
    proc = tmp_path / "proc"
    process = proc / "123"
    process.mkdir(parents=True)
    (process / "comm").write_text("java\n" if fault == "java" else "python\n")
    (process / "cmdline").write_bytes({
        "probe": b"python\0-m\0commission_probe", "slash-bot": b"python\0/app/vibe/trading_bot/main.py",
        "active-qualifier": b"python\0launcher.py\0--first-session-rollover-qualify",
    }.get(fault, b"python\0safe.py"))
    monkeypatch.setattr(closure, "Path", lambda path: proc if path == "/proc" else Path(path))
    calls = []

    def observe(arguments, **kwargs):
        calls.append(arguments)
        if arguments[1] == "list-units":
            return b"strategy-lab-commission-synthetic.timer loaded inactive dead synthetic\n"
        active = "active" if fault == "active-watchdog" and "commission-" in arguments[2] else "inactive"
        enabled = "enabled" if fault == "enabled-timer" and arguments[2].endswith(".timer") else "disabled"
        return f"LoadState=loaded\nActiveState={active}\nUnitFileState={enabled}\n".encode()

    monkeypatch.setattr(azure_commission, "checked_run", observe)
    if fault:
        with pytest.raises(LifecycleBlocked):
            closure.require_quiescent_processes()
    else:
        closure.require_quiescent_processes()
    assert all(arguments[1] in {"list-units", "show"} for arguments in calls)


@NATIVE
@pytest.mark.parametrize("native_rollover", [None, "historical"], indirect=True)
@pytest.mark.parametrize("fresh_fault", [
    None, "missing-link", "old-id", "old-grant", "changed-file", "changed-container",
    "deleted-probe", "partial-retirement", "changed-evidence", "changed-tree",
])
def test_native_expired_thin_input_retirement_and_explicit_next_day_builder(
    failed_prederivation, monkeypatch, capsys, fresh_fault,
):
    fixture = failed_prederivation
    builder = fixture.builder
    later = NOW + timedelta(hours=19)

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return later

    monkeypatch.setattr(rollover, "datetime", Later)
    monkeypatch.setattr(review_builder, "datetime", Later)
    monkeypatch.setattr(sys, "argv", ["first_session_review.py", "--observe-probes",
                                    "--helper-release", builder.thin["helper_release"]])
    assert review_builder.main() == 0
    assert json.loads(capsys.readouterr().out.removeprefix("SL_PROBE_BASELINE ")) == builder.baseline
    approve_retirement(fixture)
    monkeypatch.setattr(sys, "argv", ["first_session_review.py", "--retire-prederivation"])
    assert review_builder.main() == 0
    head, records = rollover.retirement_history()
    assert json.loads(capsys.readouterr().out.removeprefix("SL_PREPARATION "))["sha256"] == head
    saved = rollover.CONTROL / "retirements" / builder.thin["attempt_id"] / "input.json"
    assert saved.read_bytes() == builder.input_path.read_bytes() == builder.original_input
    assert saved.with_name("failure-evidence.bin").read_bytes() == builder.failure_evidence
    assert records[head]["intent"]["snapshot"]["artifacts"] == builder.baseline
    with pytest.raises(LifecycleBlocked):
        review_builder.retire_prederivation(builder.input_path)
    with pytest.raises(LifecycleBlocked):
        review_builder.build_review()
    later += timedelta(minutes=20)
    fresh = copy.deepcopy(builder.thin)
    fresh.update(
        attempt_id="6" * 32, target_grant="5" * 32, target_session="2026-12-18",
        expires_at=(later + timedelta(minutes=14)).isoformat(),
        preparation={"schema": 1, "previous_retirement_sha256": head, "artifacts": builder.baseline},
        target_acceptance={
            "session_date": "2026-12-18", "accepted_at": later.isoformat(),
            "expires_at": "2026-12-19T02:00:00+00:00",
        },
    )
    acceptance = builder.document["target_settings"]["broker"]["observed_cad_acceptance"]
    acceptance.update(fresh["target_acceptance"])
    builder.document["target_runtime"]["settings_sha"] = digest(builder.document["target_settings"])
    if fresh_fault == "missing-link":
        fresh["preparation"]["previous_retirement_sha256"] = None
    elif fresh_fault == "old-id":
        fresh["attempt_id"] = builder.thin["attempt_id"]
    elif fresh_fault == "old-grant":
        fresh["target_grant"] = builder.thin["target_grant"]
    elif fresh_fault == "changed-file":
        rollover.STOP.write_bytes(rollover.STOP.read_bytes() + b"\n")
    elif fresh_fault == "changed-container":
        next(iter(fixture.containers.values()))["mounts"][0]["RW"] = True
    elif fresh_fault == "deleted-probe":
        fixture.backups.documents.pop(rollover.PROBE_PREFIX + "probe.json")
    elif fresh_fault == "partial-retirement":
        saved.with_name("closed.json").unlink()
    elif fresh_fault == "changed-evidence":
        saved.with_name("failure-evidence.bin").write_bytes(b"changed")
    elif fresh_fault == "changed-tree":
        (fixture.instance.root / "commissioning" / "unknown").write_bytes(b"new")
    path = builder.input_path.with_name("azure-first-session-review-input-" + fresh["attempt_id"] + ".json")
    path.write_bytes(rollover.raw(fresh))
    path.chmod(0o600)
    monkeypatch.setattr(sys, "argv", ["first_session_review.py", "--build", "--input", str(path)])
    assert review_builder.main() == (1 if fresh_fault else 0)
    if fresh_fault:
        assert not rollover.POLICY.exists()
        assert fixture.cloud.documents["owner.json"] == builder.original_owner
        assert fixture.cloud.writes == fixture.receipts.writes == fixture.backups.writes == []
        assert not any(name.startswith("sl-first-settings-") for name in fixture.containers)
        return
    full = azure_runtime.read_reviewed_manifest(rollover.POLICY)
    assert full["selection"]["target_session"] == "2026-12-18"
    assert full["selection"]["preparation"]["previous_retirement_sha256"] == head
    assert rollover.verify_retirement_link(full["selection"]) == records[head]["intent"]["snapshot"]
    assert fixture.cloud.documents["owner.json"] == builder.original_owner
    assert fixture.cloud.writes == [] and fixture.backups.writes == []
    assert fixture.calls == []
    assert builder.input_path.read_bytes() == builder.original_input
    assert not any(row["state"]["Running"] for row in fixture.containers.values())
    for path, body in fixture.originals.items():
        assert Path(path).read_bytes() == body


@NATIVE
@pytest.mark.parametrize("fault", [
    "policy", "bootstrap", "workspace", "review-directory", "settings", "writer", "owner",
    "new-artifact", "approval-expired", "snapshot", "failure-unknown", "not-expired", "failure-evidence",
])
def test_native_retirement_refuses_derived_changed_active_or_uncertain_state(failed_prederivation, fault):
    fixture = failed_prederivation
    builder = fixture.builder
    approve_retirement(fixture)
    if fault in {"policy", "bootstrap"}:
        getattr(rollover, fault.upper()).write_bytes(b"retained partial operation")
    elif fault == "workspace":
        (fixture.instance.root / "first-session-rollovers").mkdir()
    elif fault == "review-directory":
        (rollover.CONTROL / ("review-" + builder.thin["attempt_id"])).mkdir(mode=0o700)
    elif fault == "settings":
        fixture.containers["sl-first-settings-" + builder.thin["attempt_id"]] = copy.deepcopy(
            next(iter(fixture.containers.values())),
        )
    elif fault == "writer":
        fixture.cloud.leased = True
    elif fault == "owner":
        fixture.cloud.documents["owner.json"]["armed"] = True
    elif fault == "new-artifact":
        fixture.backups.documents["commissioning/unknown/probe.json"] = {}
    elif fault == "not-expired":
        builder.thin["expires_at"] = (NOW + timedelta(minutes=1)).isoformat()
        builder.input_path.write_bytes(rollover.raw(builder.thin))
    elif fault == "failure-evidence":
        evidence = builder.input_path.parent / (
            "azure-first-session-retirement-evidence-" + builder.thin["attempt_id"] + ".bin"
        )
        evidence.write_bytes(b"changed")
    else:
        approval = azure_runtime.read_reviewed_manifest(review_builder.RETIRE_REVIEW)
        key, value = {
            "approval-expired": ("expires_at", NOW.isoformat()),
            "snapshot": ("snapshot_sha256", "0" * 64),
            "failure-unknown": ("failure_observed_before_derivation", False),
        }[fault]
        approval[key] = value
        review_builder.RETIRE_REVIEW.write_bytes(rollover.raw(approval))
    with pytest.raises((LifecycleBlocked, ValueError)):
        review_builder.retire_prederivation(builder.input_path)
    assert not (rollover.CONTROL / "retirements").exists()
    assert fixture.cloud.writes == fixture.receipts.writes == fixture.backups.writes == []
    assert fixture.calls == []


@NATIVE
@pytest.mark.parametrize("fault", ["input.json", "failure-evidence.bin", "intent.json", "closed.json", "lost-close"])
def test_native_retirement_interruption_is_durable_and_original_attempt_never_replays(
    failed_prederivation, monkeypatch, fault,
):
    fixture = failed_prederivation
    builder = fixture.builder
    approve_retirement(fixture)
    create = review_builder.create_once

    def interrupted(path, body):
        if fault == "lost-close" and path.name == "closed.json":
            create(path, body)
            raise OSError("synthetic response lost after durable closure")
        if path.name == fault:
            raise OSError("synthetic unavailable durable file")
        create(path, body)

    monkeypatch.setattr(review_builder, "create_once", interrupted)
    with pytest.raises(OSError):
        review_builder.retire_prederivation(builder.input_path)
    with pytest.raises(LifecycleBlocked):
        review_builder.retire_prederivation(builder.input_path)
    if fault != "lost-close":
        with pytest.raises(LifecycleBlocked, match="Partial"):
            rollover.retirement_history()
    else:
        assert rollover.retirement_history()[0] is not None
    assert builder.input_path.read_bytes() == builder.original_input
    assert fixture.cloud.documents["owner.json"] == builder.original_owner
    assert fixture.cloud.writes == fixture.receipts.writes == fixture.backups.writes == []


@NATIVE
@pytest.mark.parametrize("native_rollover", ["normalized"], indirect=True)
def test_native_manifest_dates_match_real_model_normalization_without_hash_exclusions(native_rollover):
    fixture = native_rollover
    document = fixture.instance.document
    assert document["source_settings"]["broker"]["observed_cad_acceptance"]["accepted_at"].endswith("Z")
    source_manifest = azure_runtime.read_reviewed_manifest(
        Path(azure_runtime.read_reviewed_manifest(rollover.DAILY)["credentials_manifest"]),
    )
    assert json.loads(source_manifest["config"][azure_runtime.CAD_ACCEPTANCE_KEY])["accepted_at"].endswith("+00:00")
    assert document["source_runtime"]["settings_sha"] == digest(document["source_settings"])
    fixture.operator.run("qualify")
    assert fixture.calls == ["uid1000-hydrate", "readonly-cold-login"]


@NATIVE
@pytest.mark.parametrize("native_transport", [False, True])
@pytest.mark.parametrize("native_rollover,probes", [(None, False), ("historical", True), ("large-intent", False)],
                         indirect=["native_rollover"])
def test_native_qualify_independent_adoption_and_release_preserve_predecessor(native_rollover, probes, native_transport):
    fixture = native_rollover
    fixture.operator.arm.native_transport = native_transport
    instance = fixture.instance
    if probes:
        instance.document["preparation"] = {
            "schema": 1, "previous_retirement_sha256": None,
            "artifacts": original_probes(fixture.receipts, fixture.backups),
        }
        rollover.POLICY.write_bytes(rollover.raw(instance.review))
    fixture.operator.run("qualify")
    assert fixture.calls == ["uid1000-hydrate", "readonly-cold-login"]
    assert fixture.cloud.documents["owner.json"]["paused"] is True
    assert fixture.cloud.documents["controller.json"]["paused"] is True
    for path, body in fixture.originals.items():
        assert Path(path).read_bytes() == body
    qualified = azure_runtime.read_reviewed_manifest(instance.directory / "qualified.json")
    rollover.APPROVAL.write_bytes(rollover.raw({
        "schema": 1, "review_sha": digest(instance.review), "evidence_sha": qualified["evidence_sha"],
        "independently_reviewed": True,
    }))
    rollover.APPROVAL.chmod(0o600)
    fixture.operator.run("adopt")
    assert fixture.cloud.documents["owner.json"] == instance.target_owner
    assert fixture.cloud.documents["controller.json"]["paused"] is True
    assert (instance.directory / "staged.json").is_file()
    intent = json.loads((instance.directory / "intent.json").read_bytes())
    assert {path: text.encode() for path, text in intent["originals"].items()} == fixture.originals
    assert azure_runtime.read_reviewed_manifest(rollover.DAILY)["runtime_policy"] == instance.document["target_runtime"]
    assert azure_runtime.read_reviewed_manifest(rollover.STOP)["schema"] == 2
    fixture.operator.run("release")
    assert fixture.cloud.documents["controller.json"]["paused"] is False
    assert fixture.cloud.documents["owner.json"]["armed"] is False
    with pytest.raises((LifecycleBlocked, AssertionError)):
        fixture.operator.run("release")
    assert not (instance.root / "deployment").exists()
    assert not (instance.root / "history").exists()


@NATIVE
@pytest.mark.parametrize("fault", [None, "foreign-receipt", "tampered-artifact", "wrong-attempt", "wrong-record"])
def test_native_derivation_artifact_is_exact_not_a_receipt_prefix_bypass(native_rollover, fault):
    fixture = native_rollover
    original = fixture.instance
    name = "sl-first-settings-" + original.document["attempt_id"]
    fixture.containers[name] = copy.deepcopy(next(iter(fixture.containers.values())))
    original.review["containers"] = copy.deepcopy(fixture.containers)
    rollover.POLICY.write_bytes(rollover.raw(original.review))
    artifact = "first-session-reviews/" + original.document["attempt_id"] + ".encrypted.json"
    fixture.receipts.documents[artifact] = {"schema": 1, "ciphertext": "synthetic-encrypted-only"}
    directory = rollover.CONTROL / ("review-" + original.document["attempt_id"])
    directory.mkdir(mode=0o700)
    derived = {
        "schema": 1, "review_sha": digest(original.review),
        "encrypted_sha256": hashlib.sha256(rollover.raw(fixture.receipts.documents[artifact])).hexdigest(),
    }
    if fault == "wrong-record":
        derived["review_sha"] = "0" * 64
    path = directory / "derived.json"
    path.write_bytes(rollover.raw(derived))
    path.chmod(0o600)
    if fault == "foreign-receipt":
        fixture.receipts.documents["first-session-reviews/another.encrypted.json"] = {}
    elif fault == "tampered-artifact":
        fixture.receipts.documents[artifact]["ciphertext"] = "changed"
    elif fault == "wrong-attempt":
        fixture.receipts.documents[artifact.replace("f" * 32, "0" * 32)] = fixture.receipts.documents.pop(artifact)
    fixture.freeze()

    def qualify():
        instance = rollover.Rollover(
            original.review, original.host, fixture.cloud, fixture.receipts, fixture.backups, clock=lambda: NOW,
        )
        instance.qualify()

    if fault:
        with pytest.raises((LifecycleBlocked, KeyError)):
            qualify()
        assert fixture.calls == []
    else:
        qualify()
        assert fixture.calls == ["uid1000-hydrate", "readonly-cold-login"]


@NATIVE
@pytest.mark.parametrize("fault", ["claim", "dispatch", "pending", "receipt", "backup", "owner",
                                  "container", "policy", "readable-dates", "history", "bootstrap", "lost-lease"])
def test_native_preflight_faults_refuse_before_mutation(native_rollover, fault):
    fixture = native_rollover
    instance = fixture.instance
    fixture.freeze()
    if fault in {"claim", "dispatch", "pending"}:
        fixture.cloud.documents[{"claim": "first-installs/lineage.json", "dispatch": "dispatch.json",
                                 "pending": "attempts/uncertain.json"}[fault]] = {}
    elif fault == "receipt":
        fixture.receipts.documents["retained.json"] = {}
    elif fault == "backup":
        fixture.backups.documents["sets/retained/manifest.json"] = {}
    elif fault == "owner":
        fixture.cloud.documents["owner.json"]["image_sha"] = "9" * 64
    elif fault == "container":
        next(iter(fixture.containers.values()))["state"]["Running"] = True
    elif fault == "policy":
        rollover.DAILY.write_bytes(b'{"changed":true}')
    elif fault == "readable-dates":
        metadata = azure_runtime.read_reviewed_manifest(rollover.READABLE)
        template = json.loads(metadata["config"][azure_runtime.CAD_ACCEPTANCE_KEY])
        template["session_date"] = "2026-12-14"
        metadata["config"][azure_runtime.CAD_ACCEPTANCE_KEY] = json.dumps(template)
        rollover.READABLE.write_bytes(rollover.raw(metadata))
    elif fault == "history":
        (instance.root / "data" / "trading-bot").mkdir(parents=True)
        (instance.root / "data" / "trading-bot" / "journal.db").write_bytes(b"history")
    elif fault == "lost-lease":
        fixture.cloud.leased = False
    else:
        rollover.BOOTSTRAP.write_bytes(b"partial")
    with pytest.raises((LifecycleBlocked, KeyError)):
        instance.qualify()
    assert fixture.calls == [] and fixture.cloud.writes == []
    assert not instance.directory.exists()


@NATIVE
@pytest.mark.parametrize("fault", [
    "missing-review", "changed-proof", "changed-owner", "lost-cas", "lost-cas-after-write", "policy-write",
])
def test_native_partial_adoption_remains_paused_and_nonreplayable(native_rollover, monkeypatch, fault):
    fixture = native_rollover
    instance = fixture.instance
    fixture.operator.run("qualify")
    qualified = azure_runtime.read_reviewed_manifest(instance.directory / "qualified.json")
    rollover.APPROVAL.write_bytes(rollover.raw({
        "schema": 1, "review_sha": digest(instance.review), "evidence_sha": qualified["evidence_sha"],
        "independently_reviewed": fault != "missing-review",
    }))
    rollover.APPROVAL.chmod(0o600)
    if fault == "changed-proof":
        path = instance.workspace / instance.document["attempt_id"] / "gateway-restore-evidence.json"
        path.write_bytes(b'{"changed":true}')
    elif fault == "changed-owner":
        fixture.cloud.documents["owner.json"]["image_sha"] = "9" * 64
    elif fault == "lost-cas":
        fixture.cloud.fail = "owner.json"
    elif fault == "lost-cas-after-write":
        fixture.cloud.fail_after = "owner.json"
    elif fault == "policy-write":
        original = rollover.os.replace

        def replace(source, target):
            if target == rollover.STOP:
                raise OSError("synthetic interrupted policy publication")
            return original(source, target)

        monkeypatch.setattr(rollover.os, "replace", replace)
    with pytest.raises((LifecycleBlocked, OSError, KeyError)):
        fixture.operator.run("adopt")
    assert fixture.cloud.documents["owner.json"]["armed"] is False
    assert fixture.cloud.documents["owner.json"]["paused"] is (fault != "lost-cas-after-write")
    assert fixture.cloud.documents["controller.json"]["paused"] is True
    assert (instance.directory / "staged.json").exists() is (fault in {"lost-cas", "lost-cas-after-write"})
    if fault != "changed-owner":
        assert fixture.cloud.documents[fixture.operator.prefix + "/adopt.json"]["state"] == "pending"
    with pytest.raises((LifecycleBlocked, FileExistsError, AssertionError)):
        fixture.operator.run("qualify")
