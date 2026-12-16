"""Operator-only OneDeploy preparation; default mode is entirely offline."""

import argparse
import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from prepare_azure_host import PreparationBlocked
from vibe.trading_bot.core.azure_coordination import NoRedirect
from vibe.trading_bot.core.shutdown_receipt import strict_document

ARM = "https://management.azure.com"
API = "?api-version=2024-11-01"
SITE = re.compile(
    r"/subscriptions/([0-9a-f-]{36})/resourceGroups/rg-strategylab-paper-eus"
    r"/providers/Microsoft.Web/sites/func-strategylab-paper-([a-z0-9]{8})"
)
PENDING = {
    "BuildRequestReceived", "BuildPending", "BuildInProgress", "BuildSuccessful",
    "PostBuildRestartRequired", "StartPolling", "StartPollingWithRestart", "RuntimeStarting",
}
FAILED = {"TimedOut", "RuntimeFailed", "BuildAborted", "BuildFailed"}


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_plan(plan):
    if set(plan) != {"schema", "publication_id", "release_sha", "package_sha", "app_id", "storage"}:
        raise PreparationBlocked("Exact non-secret publication plan required")
    if (
        type(plan["schema"]) is not int or plan["schema"] != 1
        or not re.fullmatch("[0-9a-f]{32}", plan["publication_id"])
        or not re.fullmatch("[0-9a-f]{40}", plan["release_sha"])
        or not re.fullmatch("[0-9a-f]{64}", plan["package_sha"])
    ):
        raise PreparationBlocked("Publication identities are invalid")
    match = SITE.fullmatch(plan["app_id"])
    if match is None or plan["storage"] != "stslfunc" + match[2]:
        raise PreparationBlocked("Only the selected app and dedicated Functions storage are supported")
    return match[1]


def verify_package(repo, package, plan):
    validate_plan(plan)
    if package.name != "released-package.zip" or package.is_symlink():
        raise PreparationBlocked("Exact reviewed released-package.zip required")
    raw = package.read_bytes()
    if checksum(raw) != plan["package_sha"]:
        raise PreparationBlocked("Package differs from the independently reviewed ZIP hash")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        manifest = strict_document(archive.read("manifest.json"))
        if (
            manifest.get("candidate_only") is not False
            or manifest.get("release_sha") != plan["release_sha"]
            or checksum(archive.read("policy.json")) != manifest.get("policy_sha")
        ):
            raise PreparationBlocked("Noncandidate reviewed-main package and exact policy required")
    for args, expected in (
        (("status", "--porcelain"), ""),
        (("branch", "--show-current"), "main"),
        (("rev-parse", "HEAD"), plan["release_sha"]),
        (("rev-parse", "origin/main"), plan["release_sha"]),
    ):
        actual = subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
        if actual != expected:
            raise PreparationBlocked("Publication requires a clean exact reviewed main checkout")
    return raw


def prepare(repo, package, package_sha, release_sha, app_id, storage, output):
    plan = {
        "schema": 1, "publication_id": uuid.uuid4().hex,
        "release_sha": release_sha, "package_sha": package_sha,
        "app_id": app_id, "storage": storage,
    }
    verify_package(repo, package, plan)
    with output.open("x", encoding="ascii") as target:
        json.dump(plan, target, sort_keys=True, indent=2)
        target.flush()
        os.fsync(target.fileno())
    return plan


def record(path, state, *, first=False):
    with path.open("x" if first else "a", encoding="ascii") as target:
        target.write(json.dumps(state, sort_keys=True) + "\n")
        target.flush()
        os.fsync(target.fileno())


class OperatorAzure:
    """Only captured operator CLI OAuth, Blob OAuth and fixed ARM endpoints; no identity fallback."""

    def __init__(self, plan):
        from azure.core.pipeline.policies import RedirectPolicy
        from azure.storage.blob import BlobServiceClient

        self.plan, self.subscription = plan, validate_plan(plan)
        self.tokens = {}
        self.check = lambda: None
        self.snapshot = None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.service = BlobServiceClient(
            f"https://{plan['storage']}.blob.core.windows.net", credential=self,
            retry_total=0, connection_timeout=10, read_timeout=10,
            redirect_policy=RedirectPolicy(permit_redirects=False), logging_enable=False,
        )
        self.container = self.service.get_container_client("packages")
        self.blob = self.container.get_blob_client(
            f"operator/{plan['publication_id']}/released-package.zip",
        )

    def close(self):
        self.service.close()
        self.tokens.clear()

    def get_token(self, *scopes, **kwargs):
        from azure.core.credentials import AccessToken

        if scopes not in {("https://storage.azure.com/.default",), (ARM + "/.default",)}:
            raise PreparationBlocked("Unsupported operator token audience")
        resource = scopes[0].removesuffix(".default")
        cached = self.tokens.get(resource)
        if cached and cached.expires_on > time.time() + 60:
            return cached
        env = dict(os.environ, AZURE_CORE_COLLECT_TELEMETRY="no")
        executable = shutil.which("az")
        if executable is None:
            raise PreparationBlocked("Operator Azure CLI login is required; no login or fallback is attempted")
        result = subprocess.run(
            [executable, "account", "get-access-token", "--subscription", self.subscription,
             "--resource", resource, "--only-show-errors", "--output", "json"],
            capture_output=True, check=True, timeout=20, env=env,
        )
        document = strict_document(result.stdout)
        token, expiry = document.get("accessToken"), document.get("expires_on")
        if (
            not isinstance(token, str) or not token or any(c in token for c in "\r\n\x00")
            or type(expiry) not in {str, int} or not str(expiry).isdigit()
            or int(expiry) <= time.time() + 60
        ):
            raise PreparationBlocked("Operator OAuth token is unavailable")
        self.tokens[resource] = AccessToken(token, int(expiry))
        return self.tokens[resource]

    def request(self, method, path, body=None):
        account = (
            self.plan["app_id"].split("/providers/")[0]
            + "/providers/Microsoft.Storage/storageAccounts/" + self.plan["storage"]
        )
        if not (
            (method == "GET" and path in {self.plan["app_id"], account})
            or (method in {"GET", "PUT"} and path == self.plan["app_id"] + "/extensions/onedeploy")
            or (method == "GET" and path.startswith(self.plan["app_id"] + "/deploymentStatus/")
                and re.fullmatch("[0-9a-f-]{32,36}", path.rsplit("/", 1)[1]))
        ):
            raise PreparationBlocked("Unreviewed operator endpoint")
        api = "?api-version=2025-01-01" if path == account else API
        self.check()
        token = self.get_token(ARM + "/.default").token
        request = urllib.request.Request(
            ARM + path + api, method=method,
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                     "x-ms-client-request-id": self.plan["publication_id"]},
            data=None if body is None else json.dumps(body).encode(),
        )
        self.check()
        with self.opener.open(request, timeout=10) as response:
            raw = response.read(1048577)
            if response.status not in {200, 202} or len(raw) > 1048576:
                raise PreparationBlocked("Unbounded or unsupported operator response")
            return response.status, strict_document(raw)

    def preflight(self):
        _, site = self.request("GET", self.plan["app_id"])
        properties = site["properties"]
        storage = properties["functionAppConfig"]["deployment"]["storage"]
        authentication = storage.get("authentication")
        optional_auth_fields = {
            "userAssignedIdentityResourceId", "storageAccountConnectionStringName",
            "usernameSettingName", "passwordSettingName",
        }
        if (
            properties.get("publicNetworkAccess") != "Disabled"
            or not isinstance(authentication, dict)
            or authentication.get("type") != "SystemAssignedIdentity"
            or set(authentication) - ({"type"} | optional_auth_fields)
            or any(authentication.get(field) is not None for field in optional_auth_fields)
            or storage != {
                "type": "blobContainer",
                "value": f"https://{self.plan['storage']}.blob.core.windows.net/packages",
                "authentication": authentication,
            }
            or site.get("identity", {}).get("type") != "SystemAssigned"
            or not site.get("identity", {}).get("principalId")
        ):
            raise PreparationBlocked("App ingress or destination MI differs from approved preparation")
        account = self.plan["app_id"].split("/providers/")[0]
        _, account = self.request(
            "GET", account + "/providers/Microsoft.Storage/storageAccounts/" + self.plan["storage"],
        )
        properties = account["properties"]
        if (
            properties.get("allowSharedKeyAccess") is not False
            or properties.get("allowBlobPublicAccess") is not False
            or properties.get("supportsHttpsTrafficOnly") is not True
            or properties.get("minimumTlsVersion") != "TLS1_2"
            or self.container.get_container_properties(logging_enable=False).get("public_access") is not None
        ):
            raise PreparationBlocked("Private HTTPS source with shared keys disabled is required")

    def upload(self, raw, check):
        check()
        self.blob.upload_blob(raw, overwrite=False, logging_enable=False, timeout=10,
                              progress_hook=lambda *args: check())
        check()
        self.snapshot = self.blob.create_snapshot(logging_enable=False, timeout=10)["snapshot"]
        if not isinstance(self.snapshot, str) or re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{7}Z", self.snapshot,
        ) is None:
            raise PreparationBlocked("Source snapshot identity is unsupported")
        self.blob = self.container.get_blob_client(self.blob.blob_name, snapshot=self.snapshot)
        check()
        digest = hashlib.sha256()
        for chunk in self.blob.download_blob(logging_enable=False, timeout=10).chunks():
            check()
            digest.update(chunk)
        check()
        if digest.hexdigest() != self.plan["package_sha"]:
            raise PreparationBlocked("Uploaded source readback differs from the reviewed package")
        return self.snapshot

    def sign(self, start, expiry):
        from azure.storage.blob import BlobSasPermissions, generate_blob_sas

        key = self.service.get_user_delegation_key(start, expiry, logging_enable=False, timeout=10)
        if (
            datetime.fromisoformat(key.signed_expiry.replace("Z", "+00:00")) > expiry
            or datetime.fromisoformat(key.signed_start.replace("Z", "+00:00")) < start
        ):
            raise PreparationBlocked("Delegation key exceeds the original short publication window")
        sas = generate_blob_sas(
            account_name=self.plan["storage"], container_name="packages",
            blob_name=self.blob.blob_name, snapshot=self.snapshot, user_delegation_key=key,
            permission=BlobSasPermissions(read=True), start=start, expiry=expiry, protocol="https",
        )
        return self.blob.url + ("&" if "?" in self.blob.url else "?") + sas

    def submit(self, url):
        return self.request("PUT", self.plan["app_id"] + "/extensions/onedeploy",
                            {"properties": {"packageUri": url, "remoteBuild": False}})

    def status(self, deployment_id):
        return self.request("GET", self.plan["app_id"] + "/deploymentStatus/" + deployment_id)


def deployment_id(document):
    value = document.get("properties", {}).get("deploymentId") or document.get("id")
    if not isinstance(value, str) or re.fullmatch("[0-9a-f-]{32,36}", value) is None:
        raise PreparationBlocked("Response lacks an exact deployment ID; operator reconciliation required")
    return value


def observe(azure, state):
    status, document = azure.status(state["deployment_id"])
    properties = document["properties"]
    if properties.get("deploymentId") != state["deployment_id"]:
        raise PreparationBlocked("Deployment status identity differs")
    outcome = properties.get("status")
    if outcome in FAILED:
        return "activation_failed"
    if outcome == "RuntimeSuccessful":
        if (
            status != 200 or properties.get("numberOfInstancesInProgress") != 0
            or properties.get("numberOfInstancesFailed") != 0
            or properties.get("numberOfInstancesSuccessful") != 1
            or properties.get("errors") not in (None, [])
        ):
            raise PreparationBlocked("Activation has not completed cleanly")
        return "activation_reported"
    if outcome not in PENDING:
        raise PreparationBlocked("Unknown deployment status; no success inferred")
    return "pending"


def publish(plan, raw, path, azure, *, clock=lambda: datetime.now(timezone.utc),
            monotonic=time.monotonic, sleep=time.sleep):
    validate_plan(plan)
    if checksum(raw) != plan["package_sha"]:
        raise PreparationBlocked("Publication bytes differ from the reviewed package")
    started = clock().replace(microsecond=0)
    expiry, deadline = started + timedelta(minutes=15), monotonic() + 900
    state = {
        "plan_sha": checksum(json.dumps(plan, sort_keys=True).encode()),
        "started_at": started.isoformat(), "expires_at": expiry.isoformat(),
        "deployment_id": None, "source_snapshot": None, "outcome": "preparing",
    }
    record(path, state, first=True)
    last = started

    def check():
        nonlocal last
        now = clock()
        if now < last or now >= expiry or monotonic() >= deadline:
            raise PreparationBlocked("Original publication window ended; no renewal or resubmission")
        last = now

    azure.check = check
    try:
        check()
        azure.preflight()
        check()
        state["source_snapshot"] = azure.upload(raw, check)
        record(path, state)
        check()
        url = azure.sign(clock().replace(microsecond=0), expiry)
        check()
        state["outcome"] = "submission_unknown"
        record(path, state)
        _, response = azure.submit(url)
        del url
        state["deployment_id"] = deployment_id(response)
        record(path, state)
        check()
        while True:
            check()
            outcome = observe(azure, state)
            check()
            if outcome != "pending":
                state["outcome"] = outcome
                record(path, state)
                return outcome
            sleep(2)
    except (Exception, KeyboardInterrupt):
        # Service/transport errors can contain the SAS, delegation key or request body.
        state["outcome"] = "unknown_requires_read_only_reconciliation"
        record(path, state)
        raise PreparationBlocked("Publication incomplete; retain history and reconcile without retry") from None


def reconcile(plan, path, azure, *, clock=lambda: datetime.now(timezone.utc)):
    state = strict_document(path.read_bytes().splitlines()[-1])
    if state["plan_sha"] != checksum(json.dumps(plan, sort_keys=True).encode()):
        raise PreparationBlocked("Reconciliation must use the exact original plan")
    if state["deployment_id"] is None:
        raise PreparationBlocked("No exact ID recorded; private operator correlation required, never latest")
    outcome = observe(azure, state)
    if outcome == "activation_reported":
        if clock() < datetime.fromisoformat(state["started_at"]):
            raise PreparationBlocked("Reconciliation clock precedes the original attempt")
        if clock() >= datetime.fromisoformat(state["expires_at"]):
            outcome = "late_activation_observed_not_authorized_success"
    state["outcome"] = outcome
    record(path, state)
    return outcome


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish-after-approval", action="store_true")
    mode.add_argument("--reconcile", action="store_true")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--package-sha")
    parser.add_argument("--release-sha")
    parser.add_argument("--app-id")
    parser.add_argument("--storage")
    args = parser.parse_args(argv)
    previous_logging = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    azure = None
    try:
        repo = Path(__file__).resolve().parents[2]
        if not args.publish_after_approval and not args.reconcile:
            prepare(repo, args.package, args.package_sha, args.release_sha,
                    args.app_id, args.storage, args.plan)
            print("Offline publication plan prepared; no token, upload or activation.")
            return 0
        plan = strict_document(args.plan.read_bytes())
        validate_plan(plan)
        path = args.plan.with_suffix(".attempt.jsonl")
        if args.reconcile:
            azure = OperatorAzure(plan)
            outcome = reconcile(plan, path, azure)
        else:
            raw = verify_package(repo, args.package, plan)
            if (
                not sys.stdin.isatty()
                or input("Separate approval, disabled timer and private unrecorded terminal required. "
                         "Type PUBLISH DISABLED TIMER REVIEWED MAIN: ")
                != "PUBLISH DISABLED TIMER REVIEWED MAIN"
            ):
                raise PreparationBlocked("Operator-only publication confirmation required")
            azure = OperatorAzure(plan)
            outcome = publish(plan, raw, path, azure)
        print(outcome)
        return 0 if outcome == "activation_reported" else 2
    except (Exception, KeyboardInterrupt):
        print("Publication not confirmed. Retain the non-secret attempt journal; no retry, "
              "renewal, fallback or arming. Reconcile read-only with the operator.", file=sys.stderr)
        return 1
    finally:
        try:
            if azure is not None:
                azure.close()
        except Exception:
            print("Operator transport cleanup failed; private review required.", file=sys.stderr)
            return 1
        finally:
            logging.disable(previous_logging)


if __name__ == "__main__":
    raise SystemExit(main())
