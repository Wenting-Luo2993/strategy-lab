"""Operator preparation and synthetic publication only; never obtains real tokens or contacts Azure."""

import base64
import hashlib
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "ibkr-docker"))
try:
    import publish_azure_functions as publication
finally:
    sys.path.remove(str(ROOT / "deploy" / "ibkr-docker"))

SECRET = "SYNTHETIC_BEARER_SECRET_NOT_FOR_OUTPUT"
DEPLOYMENT = "00000000-0000-0000-0000-000000000003"


@pytest.fixture
def package(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    git("init", "-q", "-b", "main")
    (repo / "source").write_text("synthetic reviewed source")
    git("add", ".")
    git("-c", "user.name=Offline", "-c", "user.email=offline@example.invalid", "commit", "-qm", "fixture")
    sha = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/main", sha)
    path = tmp_path / "released-package.zip"
    policy = b'{"synthetic":true}'
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("policy.json", policy)
        archive.writestr("manifest.json", json.dumps({
            "release_sha": sha, "candidate_only": False,
            "policy_sha": hashlib.sha256(policy).hexdigest(),
        }))
    plan = {
        "schema": 1, "publication_id": "a" * 32, "release_sha": sha,
        "package_sha": hashlib.sha256(path.read_bytes()).hexdigest(),
        "app_id": "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/"
                  "rg-strategylab-paper-eus/providers/Microsoft.Web/sites/func-strategylab-paper-abcd1234",
        "storage": "stslfuncabcd1234",
    }
    return repo, path, plan


def test_offline_preparation_binds_reviewed_zip_and_main_without_constructing_azure(package, tmp_path, monkeypatch):
    repo, path, plan = package
    monkeypatch.setattr(publication, "OperatorAzure", lambda *args: pytest.fail("No cloud identity in preparation"))
    output = tmp_path / "publication.json"
    actual = publication.prepare(repo, path, plan["package_sha"], plan["release_sha"],
                                 plan["app_id"], plan["storage"], output)
    assert actual["package_sha"] == plan["package_sha"]
    assert json.loads(output.read_text()) == actual
    with pytest.raises(FileExistsError):
        publication.prepare(repo, path, plan["package_sha"], plan["release_sha"],
                            plan["app_id"], plan["storage"], output)


@pytest.mark.parametrize("fault", ["bytes", "filename", "candidate", "main", "storage", "app"])
def test_preparation_refuses_mismatched_reviewed_package_or_target(package, fault):
    repo, path, plan = package
    if fault == "bytes":
        plan["package_sha"] = "0" * 64
    elif fault == "filename":
        path = path.rename(path.with_name("another.zip"))
    elif fault == "candidate":
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"candidate_only": True}))
        plan["package_sha"] = publication.checksum(path.read_bytes())
    elif fault == "main":
        (repo / "source").write_text("unreviewed")
    elif fault == "storage":
        plan["storage"] = "stslpaperabcd1234"
    else:
        plan["app_id"] = plan["app_id"].replace("func-strategylab-paper", "another")
    with pytest.raises(publication.PreparationBlocked):
        publication.verify_package(repo, path, plan)


class Clock:
    def __init__(self):
        self.wall = datetime(2026, 12, 8, 1, tzinfo=timezone.utc)
        self.elapsed = 0

    def advance(self, seconds):
        self.wall += timedelta(seconds=seconds)
        self.elapsed += seconds


class Azure:
    def __init__(self, clock, fault=None, statuses=("RuntimeSuccessful",)):
        self.clock, self.fault, self.statuses = clock, fault, iter(statuses)
        self.calls = []
        self.check = lambda: None

    def action(self, name):
        self.calls.append(name)
        if name == self.fault:
            raise ValueError(SECRET)

    def preflight(self):
        self.action("preflight")

    def upload(self, raw, check):
        self.action("upload")
        check()
        return "2026-12-08T01:00:00.0000000Z"

    def sign(self, start, expiry):
        self.action("sign")
        assert timedelta(0) < expiry - start <= timedelta(minutes=15)
        self.expiry = expiry
        return "https://synthetic.invalid/?" + SECRET

    def submit(self, url):
        self.action("submit")
        assert SECRET in url
        return 200, {"properties": {"deploymentId": DEPLOYMENT, "provisioningState": "Succeeded"}}

    def status(self, deployment_id):
        self.action("status")
        assert deployment_id == DEPLOYMENT
        status = next(self.statuses)
        return 200, {"properties": {
            "deploymentId": deployment_id, "status": status, "errors": None,
            "numberOfInstancesSuccessful": 1, "numberOfInstancesInProgress": 0,
            "numberOfInstancesFailed": 0,
        }}


def run(package, tmp_path, azure, clock):
    _, path, plan = package
    journal = tmp_path / "publication.attempt.jsonl"
    return publication.publish(plan, path.read_bytes(), journal, azure,
                               clock=lambda: clock.wall, monotonic=lambda: clock.elapsed,
                               sleep=clock.advance)


def test_supported_publication_requires_exact_runtime_terminal_not_upload_or_arm_200(package, tmp_path):
    clock = Clock()
    azure = Azure(clock, statuses=("BuildSuccessful", "RuntimeStarting", "RuntimeSuccessful"))
    assert run(package, tmp_path, azure, clock) == "activation_reported"
    assert azure.calls == ["preflight", "upload", "sign", "submit", "status", "status", "status"]
    journal = (tmp_path / "publication.attempt.jsonl").read_text()
    assert SECRET not in journal and "packageUri" not in journal
    state = json.loads(journal.splitlines()[-1])
    assert state["deployment_id"] == DEPLOYMENT and state["source_snapshot"]
    assert datetime.fromisoformat(state["expires_at"]) - datetime.fromisoformat(state["started_at"]) == timedelta(minutes=15)
    with pytest.raises(FileExistsError):
        run(package, tmp_path, azure, clock)
    assert azure.calls.count("submit") == 1


@pytest.mark.parametrize("fault", ["preflight", "upload", "sign", "submit", "status"])
def test_failed_stages_never_repeat_mutation_renew_or_leak_secret(package, tmp_path, fault, capsys):
    clock = Clock()
    azure = Azure(clock, fault=fault)
    with pytest.raises(publication.PreparationBlocked, match="reconcile") as error:
        run(package, tmp_path, azure, clock)
    assert SECRET not in str(error.value)
    assert azure.calls.count("submit") <= 1 and azure.calls.count("sign") <= 1
    journal = (tmp_path / "publication.attempt.jsonl").read_text()
    assert SECRET not in journal and "unknown_requires_read_only_reconciliation" in journal
    assert SECRET not in str(capsys.readouterr())


@pytest.mark.parametrize("fault", ["deadline", "rollback", "monotonic", "lost_id"])
def test_original_window_and_missing_id_refuse_nominal_success(package, tmp_path, fault):
    clock = Clock()
    azure = Azure(clock)
    original = azure.submit

    def submit(url):
        result = original(url)
        if fault == "deadline":
            clock.advance(900)
        elif fault == "rollback":
            clock.wall -= timedelta(seconds=1)
        elif fault == "monotonic":
            clock.elapsed = 900
        else:
            return 200, {"properties": {"provisioningState": "Succeeded"}}
        return result

    azure.submit = submit
    with pytest.raises(publication.PreparationBlocked):
        run(package, tmp_path, azure, clock)
    assert "status" not in azure.calls and azure.calls.count("submit") == 1


@pytest.mark.parametrize("state", ["BuildFailed", "RuntimeFailed", "TimedOut", "BuildAborted", "Unexpected"])
def test_terminal_failures_or_unknown_schema_are_not_activation(package, tmp_path, state):
    clock = Clock()
    azure = Azure(clock, statuses=(state,))
    if state == "Unexpected":
        with pytest.raises(publication.PreparationBlocked):
            run(package, tmp_path, azure, clock)
    else:
        assert run(package, tmp_path, azure, clock) == "activation_failed"


def test_timeout_reconciliation_is_exact_read_only_and_cannot_extend_original_authority(package, tmp_path):
    clock = Clock()
    azure = Azure(clock, fault="status")
    with pytest.raises(publication.PreparationBlocked):
        run(package, tmp_path, azure, clock)
    journal = tmp_path / "publication.attempt.jsonl"
    before = json.loads(journal.read_text().splitlines()[-1])
    clock.advance(901)
    azure = Azure(clock)
    assert publication.reconcile(package[2], journal, azure, clock=lambda: clock.wall) == (
        "late_activation_observed_not_authorized_success"
    )
    after = json.loads(journal.read_text().splitlines()[-1])
    assert before["expires_at"] == after["expires_at"] and azure.calls == ["status"]


def test_missing_id_reconciliation_never_uses_latest_or_resubmits(package, tmp_path):
    clock = Clock()
    azure = Azure(clock, fault="submit")
    with pytest.raises(publication.PreparationBlocked):
        run(package, tmp_path, azure, clock)
    azure.calls.clear()
    with pytest.raises(publication.PreparationBlocked, match="never latest"):
        publication.reconcile(package[2], tmp_path / "publication.attempt.jsonl", azure)
    assert not azure.calls


def test_actual_sdk_signs_only_exact_snapshot_https_read_and_bounded_delegation_key(package):
    from azure.storage.blob import BlobClient, UserDelegationKey

    clock = Clock()
    start, expiry = clock.wall, clock.wall + timedelta(minutes=15)
    key = UserDelegationKey()
    key.signed_oid, key.signed_tid = "synthetic-operator", "synthetic-tenant"
    key.signed_start, key.signed_expiry = start.isoformat(), expiry.isoformat()
    key.signed_service, key.signed_version = "b", "2025-11-05"
    key.value = base64.b64encode(b"synthetic-only-not-an-azure-key").decode()
    azure = object.__new__(publication.OperatorAzure)
    azure.plan, azure.snapshot = package[2], start.strftime("%Y-%m-%dT%H:%M:%S.0000000Z")
    azure.blob = BlobClient(
        account_url="https://stslfuncabcd1234.blob.core.windows.net",
        container_name="packages",
        blob_name="operator/" + package[2]["publication_id"] + "/released-package.zip",
        snapshot=azure.snapshot,
    )
    calls = []
    azure.service = SimpleNamespace(get_user_delegation_key=lambda *args, **kwargs: calls.append(args) or key)
    query = parse_qs(urlsplit(azure.sign(start, expiry)).query)
    assert query["sp"] == ["r"] and query["spr"] == ["https"] and query["sr"] == ["bs"]
    assert query["se"] == [expiry.strftime("%Y-%m-%dT%H:%M:%SZ")]
    assert query["snapshot"] == [azure.snapshot]
    assert "sig" in query and calls == [(start, expiry)] and "si" not in query
    key.signed_expiry = (expiry + timedelta(seconds=1)).isoformat()
    with pytest.raises(publication.PreparationBlocked):
        azure.sign(start, expiry)
    azure.blob.close()


def test_arm_checks_deadline_after_token_lookup_before_any_submission(package):
    azure = object.__new__(publication.OperatorAzure)
    azure.plan = package[2]
    expired = False

    def token(*args):
        nonlocal expired
        expired = True
        return SimpleNamespace(token=SECRET)

    def check():
        if expired:
            raise publication.PreparationBlocked("Expired")

    azure.check, azure.get_token = check, token
    azure.opener = SimpleNamespace(open=lambda *args, **kwargs: pytest.fail("Late PUT forbidden"))
    with pytest.raises(publication.PreparationBlocked, match="Expired"):
        azure.submit("https://synthetic.invalid/?" + SECRET)


def test_noninteractive_publish_refuses_before_identity_or_cloud(package, tmp_path, monkeypatch, capsys):
    repo, path, plan = package
    plan_path = tmp_path / "publication.json"
    plan_path.write_text(json.dumps(plan))
    monkeypatch.setattr(publication, "verify_package", lambda *args: path.read_bytes())
    monkeypatch.setattr(publication.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    monkeypatch.setattr(publication, "OperatorAzure", lambda *args: pytest.fail("No unattended identity"))
    assert publication.main(["--publish-after-approval", "--plan", str(plan_path), "--package", str(path)]) == 1
    assert SECRET not in str(capsys.readouterr())


@pytest.mark.parametrize(("fault", "authentication"), [
    (fault, None) for fault in [
        None, "ingress", "destination", "identity", "sharedkey", "anonymous",
        "https", "tls", "container", "storage_type", "storage_url", "storage_unknown",
        "principal",
    ]
] + [
    pytest.param(None, {
        "type": "SystemAssignedIdentity",
        "userAssignedIdentityResourceId": None,
        "storageAccountConnectionStringName": None,
        "usernameSettingName": None,
        "passwordSettingName": None,
    }, id="actual-azure-null-authentication"),
] + [
    pytest.param(None, {"type": "SystemAssignedIdentity", field: None}, id=f"absent-or-null-{field}")
    for field in [
        "userAssignedIdentityResourceId", "storageAccountConnectionStringName",
        "usernameSettingName", "passwordSettingName",
    ]
] + [
    pytest.param("authentication", {"type": "SystemAssignedIdentity", field: value},
                 id=f"reject-{field}-{value!r}")
    for field in [
        "userAssignedIdentityResourceId", "storageAccountConnectionStringName",
        "usernameSettingName", "passwordSettingName", "unknown",
    ]
    for value in ["alternative", "", False, 0]
] + [
    pytest.param("authentication", {"type": "SystemAssignedIdentity", "unknown": None},
                 id="reject-unknown-null"),
    pytest.param("authentication", {"userAssignedIdentityResourceId": None},
                 id="reject-missing-authentication-type"),
    pytest.param("authentication", {"type": "UserAssignedIdentity"},
                 id="reject-user-assigned-authentication"),
    pytest.param("authentication", [], id="reject-nonobject-authentication"),
])
def test_actual_preflight_uses_only_selected_app_storage_and_private_container(package, fault, authentication):
    azure = object.__new__(publication.OperatorAzure)
    azure.plan = package[2]
    site = {
        "identity": {"type": "SystemAssigned", "principalId": "synthetic-principal"},
        "properties": {
            "publicNetworkAccess": "Disabled",
            "functionAppConfig": {"deployment": {"storage": {
                "type": "blobContainer",
                "value": "https://stslfuncabcd1234.blob.core.windows.net/packages",
                "authentication": {"type": "SystemAssignedIdentity"},
            }}},
        },
    }
    storage = site["properties"]["functionAppConfig"]["deployment"]["storage"]
    if authentication is not None:
        storage["authentication"] = authentication
    account = {"properties": {"allowSharedKeyAccess": False, "allowBlobPublicAccess": False,
                              "supportsHttpsTrafficOnly": True, "minimumTlsVersion": "TLS1_2"}}
    if fault == "ingress":
        site["properties"]["publicNetworkAccess"] = "Enabled"
    elif fault == "destination":
        site["properties"]["functionAppConfig"]["deployment"]["storage"]["authentication"]["type"] = "StorageAccountConnectionString"
    elif fault == "identity":
        site["identity"]["type"] = "UserAssigned"
    elif fault == "principal":
        site["identity"]["principalId"] = None
    elif fault == "storage_type":
        storage["type"] = "another"
    elif fault == "storage_url":
        storage["value"] = "https://another.blob.core.windows.net/packages"
    elif fault == "storage_unknown":
        storage["unknown"] = None
    elif fault in {"sharedkey", "anonymous", "https", "tls"}:
        key, value = {
            "sharedkey": ("allowSharedKeyAccess", True),
            "anonymous": ("allowBlobPublicAccess", True),
            "https": ("supportsHttpsTrafficOnly", False), "tls": ("minimumTlsVersion", "TLS1_0"),
        }[fault]
        account["properties"][key] = value
    calls = []

    def request(method, path):
        calls.append((method, path))
        return 200, site if path == azure.plan["app_id"] else account

    azure.request = request
    azure.container = SimpleNamespace(get_container_properties=lambda **kwargs: {
        "public_access": "blob" if fault == "container" else None,
    })
    if fault:
        with pytest.raises(publication.PreparationBlocked):
            azure.preflight()
        if fault not in {"sharedkey", "anonymous", "https", "tls", "container"}:
            assert calls == [("GET", azure.plan["app_id"])]
    else:
        azure.preflight()
        assert calls == [
            ("GET", azure.plan["app_id"]),
            ("GET", azure.plan["app_id"].split("/providers/")[0]
             + "/providers/Microsoft.Storage/storageAccounts/" + azure.plan["storage"]),
        ]


@pytest.mark.parametrize("changed", [False, True])
def test_upload_is_nonoverwriting_and_signable_only_after_exact_snapshot_readback(package, changed):
    azure = object.__new__(publication.OperatorAzure)
    azure.plan, azure.snapshot = package[2], None
    raw, calls = package[1].read_bytes(), []
    blob = SimpleNamespace(
        blob_name="operator/one/released-package.zip",
        upload_blob=lambda data, **kwargs: calls.append(("upload", data, kwargs["overwrite"])),
        create_snapshot=lambda **kwargs: calls.append(("snapshot",)) or {"snapshot": "2026-12-08T01:00:00.0000000Z"},
    )
    azure.blob = blob

    def snapshot(name, **kwargs):
        calls.append(("bind", name, kwargs))
        return SimpleNamespace(
            download_blob=lambda **kwargs: SimpleNamespace(chunks=lambda: [b"changed" if changed else raw]),
        )

    azure.container = SimpleNamespace(get_blob_client=snapshot)
    if changed:
        with pytest.raises(publication.PreparationBlocked):
            azure.upload(raw, lambda: None)
    else:
        assert azure.upload(raw, lambda: None) == "2026-12-08T01:00:00.0000000Z"
    assert calls == [
        ("upload", raw, False), ("snapshot",),
        ("bind", blob.blob_name, {"snapshot": "2026-12-08T01:00:00.0000000Z"}),
    ]


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_cli_redacts_request_errors_and_cleanup_without_leaking_or_disabling_later_logs(
    package, tmp_path, monkeypatch, capsys, cleanup_fails,
):
    import logging

    path, plan = package[1:]
    plan_path = tmp_path / "publication.json"
    plan_path.write_text(json.dumps(plan))
    monkeypatch.setattr(publication, "verify_package", lambda *args: path.read_bytes())
    monkeypatch.setattr(publication.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda *args: "PUBLISH DISABLED TIMER REVIEWED MAIN")

    def fail(*args, **kwargs):
        raise ValueError(SECRET)

    fake = SimpleNamespace(close=fail if cleanup_fails else lambda: None)
    monkeypatch.setattr(publication, "OperatorAzure", lambda *args: fake)
    monkeypatch.setattr(publication, "publish", fail)
    before = logging.root.manager.disable
    assert publication.main(["--publish-after-approval", "--plan", str(plan_path), "--package", str(path)]) == 1
    assert logging.root.manager.disable == before
    assert SECRET not in str(capsys.readouterr())


@pytest.mark.parametrize("fault", ["wrong_id", "partial", "errors", "accepted"])
def test_activation_cannot_use_another_deployment_or_partial_runtime_status(package, fault):
    azure = Azure(Clock())
    _, document = azure.status(DEPLOYMENT)
    if fault == "wrong_id":
        document["properties"]["deploymentId"] = "b" * 32
    elif fault == "partial":
        document["properties"]["numberOfInstancesInProgress"] = 1
    elif fault == "errors":
        document["properties"]["errors"] = [{"message": SECRET}]
    azure.status = lambda *args: (202 if fault == "accepted" else 200, document)
    with pytest.raises(publication.PreparationBlocked) as error:
        publication.observe(azure, {"deployment_id": DEPLOYMENT})
    assert SECRET not in str(error.value)


def test_actual_arm_request_keeps_sas_in_body_only_and_never_uses_cli_or_redirect(package):
    azure = object.__new__(publication.OperatorAzure)
    azure.plan, azure.check = package[2], lambda: None
    azure.get_token = lambda *args: SimpleNamespace(token="synthetic-oauth")
    calls = []

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            return json.dumps({"properties": {"deploymentId": DEPLOYMENT}}).encode()

    azure.opener = SimpleNamespace(open=lambda request, **kwargs: calls.append(request) or Response())
    azure.submit("https://synthetic.invalid/?" + SECRET)
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "PUT" and SECRET not in request.full_url
    assert request.full_url == publication.ARM + package[2]["app_id"] + "/extensions/onedeploy" + publication.API
    assert json.loads(request.data) == {
        "properties": {"packageUri": "https://synthetic.invalid/?" + SECRET, "remoteBuild": False},
    }
    with pytest.raises(RuntimeError, match="redirects are forbidden"):
        publication.NoRedirect().redirect_request(request, None, 307, "redirect", {}, "https://external.invalid")
