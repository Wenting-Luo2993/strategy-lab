"""Synthetic unused-genesis rollover; never contacts Docker, Azure or IB."""

import copy
import base64
import hashlib
import json
import os
import sys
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
finally:
    sys.path.remove(str(DIRECTORY))

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, digest

NOW = datetime(2026, 12, 17, 3, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def host_modules(monkeypatch):
    monkeypatch.syspath_prepend(str(DIRECTORY))


def selection():
    old_acceptance = {
        "account_id": "DU-SYNTHETIC", "policy": "synthetic-unchanged-policy",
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

    def list_blobs(self, **kwargs):
        prefix = kwargs.get("name_starts_with", "")
        return iter(SimpleNamespace(name=name) for name in self.documents if name.startswith(prefix))

    def get_blob_client(self, name):
        cloud = self

        class Blob:
            def get_blob_properties(self, **kwargs):
                return SimpleNamespace(lease=SimpleNamespace(
                    status="locked" if cloud.leased else "unlocked",
                    state="leased" if cloud.leased else "available",
                ))

            def download_blob(self, **kwargs):
                return SimpleNamespace(readall=lambda: rollover.raw(cloud.documents[name]),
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


@pytest.mark.parametrize("fault", [None, "lost-post", "lost-result", "wrong-proof", "claim", "already-pending"])
def test_operator_persists_bounded_arm_identity_and_never_replays(fault):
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
    calls = []

    class Arm:
        def power(self):
            return "running"

        def status_url(self, url):
            assert url in {"bounded-status", "bounded-result"}
            return url

        def begin(self, action, request, script):
            calls.append(action)
            assert cloud.documents[prefix + "/qualify.json"]["request_id"] == request
            assert cloud.documents["owner.json"]["paused"] and cloud.documents["controller.json"]["paused"]
            assert document["helper_release"] in script and "Bearer" not in script
            if fault == "lost-post":
                raise TimeoutError("synthetic response unavailable")
            return 202, {"Azure-AsyncOperation": "bounded-status", "Location": "bounded-result"}, {}

        def poll(self, url):
            if url == "bounded-status":
                return 200, {}, {"status": "Succeeded"}
            if fault == "lost-result":
                return 202, {}, {"status": "InProgress"}
            result = {"schema": 1, "review_sha": digest(review), "action": "qualify", "evidence_sha": "5" * 64}
            if fault == "wrong-proof":
                result["review_sha"] = "0" * 64
            return 200, {}, {"value": [{
                "code": "ComponentStatus/StdOut/succeeded", "message": "SL_ROLLOVER " + json.dumps(result),
            }]}

    runner = operator.OperatorRollover(review, cloud, Arm(), clock=lambda: NOW)
    runner.leases = {name: object() for name in ("owner.json", "controller.json")}
    if fault:
        with pytest.raises((LifecycleBlocked, TimeoutError)):
            runner.run("qualify")
    else:
        runner.run("qualify")
        phase = cloud.documents[prefix + "/qualify.json"]
        assert phase["state"] == "completed" and phase["operation_url"] == "bounded-status"
    if fault not in {"claim", "already-pending"}:
        assert cloud.documents["controller.json"]["paused"] is True
        assert len(calls) == 1
        if fault:
            assert cloud.documents[prefix + "/qualify.json"]["state"] == "pending"
    before = len(calls)
    with pytest.raises(LifecycleBlocked):
        runner.run("qualify")
    assert len(calls) == before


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
def native_rollover(tmp_path, monkeypatch):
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
    files = {rollover.DAILY: daily, rollover.STOP: stop, rollover.EVIDENCE: old_evidence,
             rollover.READABLE: manifest, credentials: manifest, controller_path: controller}
    for path, body in files.items():
        path.write_bytes(rollover.raw(body))
        path.chmod(0o600)
    containers = {
        "sl-commission-" + "7" * 32 + "-initial-probe": {
            "id": "8" * 64, "image": "sha256:" + "b" * 64, "restart": "no",
            "state": {"Running": False, "Restarting": False, "Dead": False, "OOMKilled": False},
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
        assert transition.helper_release == "1" * 40 and policy["release_sha"] == rollover.PREDECESSOR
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
def test_native_qualify_independent_adoption_and_release_preserve_predecessor(native_rollover):
    fixture = native_rollover
    instance = fixture.instance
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
    intent = azure_runtime.read_reviewed_manifest(instance.directory / "intent.json")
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
@pytest.mark.parametrize("fault", ["claim", "dispatch", "pending", "receipt", "backup", "owner",
                                  "container", "policy", "history", "bootstrap", "lost-lease"])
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
