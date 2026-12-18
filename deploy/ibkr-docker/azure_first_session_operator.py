"""Selected-user control authority for the finite83 root-only rollover sidecar."""

import argparse
import base64
import hashlib
import json
import re
import time
import uuid
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path

from azure_operator import OperatorIdentity
from azure_controller import ARM_ROOT, ArmClient, guest_result
from missed_first_session import raw, validate_selection
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, digest
from vibe.trading_bot.core.shutdown_receipt import strict_document
from first_session_closure import guest_script, history, verify_bound


class SelectedRolloverIdentity(OperatorIdentity):
    def __init__(self, subscription, tenant, principal):
        super().__init__(subscription, tenant)
        if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", principal) is None:
            raise LifecycleBlocked("Explicit previously selected user object ID required")
        self.principal = principal

    def get_token(self, *scopes, **kwargs):
        token = super().get_token(*scopes, **kwargs)
        try:
            part = token.token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        except (IndexError, ValueError):
            raise LifecycleBlocked("Selected operator token identity is unavailable") from None
        if claims.get("oid") != self.principal or claims.get("tid") != self.tenant:
            raise LifecycleBlocked("Token is not the previously selected operator/tenant")
        return token


class OperatorRollover:
    def __init__(self, review, control, arm, *, clock=lambda: datetime.now(timezone.utc), sleep=time.sleep):
        self.review, self.document = review, review["selection"]
        self.target_owner = validate_selection(self.document, clock())
        self.control, self.arm, self.clock, self.sleep = control, arm, clock, sleep
        self.leases, self.renewed = {}, time.monotonic()
        self.prefix = "first-session-rollovers/" + self.document["attempt_id"]
        self.arm.check = self.check

    def check(self):
        validate_selection(self.document, self.clock())
        if time.monotonic() - self.renewed >= 15:
            for lease in self.leases.values():
                lease.renew(timeout=10)
            self.renewed = time.monotonic()

    def read(self, name):
        self.check()
        downloaded = self.control.get_blob_client(name).download_blob(offset=0, length=1048577, timeout=10)
        return strict_document(downloaded.readall()), downloaded.properties.etag

    def cas(self, name, expected, target):
        from azure.core import MatchConditions

        current, etag = self.read(name)
        if current != expected:
            raise LifecycleBlocked("Exact predecessor changed before operator CAS")
        self.control.get_blob_client(name).upload_blob(
            raw(target), overwrite=True, etag=etag, match_condition=MatchConditions.IfNotModified,
            lease=self.leases[name], timeout=10,
        )
        if self.read(name)[0] != target:
            raise LifecycleBlocked("Exact operator CAS readback failed; do not replay")

    def guest(self, action, pending):
        script = guest_script(self.document, action)
        status, headers, result = self.arm.begin("runCommand", pending["request_id"], script)
        if status == 202:
            headers = {key.lower(): value for key, value in headers.items()}
            url = headers.get("azure-asyncoperation") or headers.get("location")
            status_required = bool(headers.get("azure-asyncoperation"))
            previous = dict(pending)
            pending.update(operation_url=url, result_url=headers.get("location"),
                           accepted_status=status, status_required=status_required)
            self.save_phase(previous, pending)
            self.arm.status_url(url)
            if pending["result_url"]:
                self.arm.status_url(pending["result_url"])
            while True:
                self.check()
                status, _, result = self.arm.poll(url)
                state = result.get("status")
                if state in {"Failed", "Canceled", "Cancelled"}:
                    raise LifecycleBlocked("Root rollover command failed; no replay")
                if state is None and (status_required or (result and "value" not in result)):
                    raise LifecycleBlocked("Resource provisioning is not root command completion")
                if status in {200, 204} and state in {None, "Succeeded"}:
                    if "value" not in result:
                        if not headers.get("location"):
                            raise LifecycleBlocked("Completed ARM status lacks actual guest result; no replay")
                        status, _, result = self.arm.poll(self.arm.status_url(headers["location"]))
                    break
                if status != 202 and state not in {"InProgress", "Running", "Accepted"}:
                    raise LifecycleBlocked("Root rollover command failed or is uncertain; no replay")
                self.sleep(2)
        if status != 200:
            raise LifecycleBlocked("Exact successful root command result required")
        return guest_result(result, "SL_ROLLOVER")

    def save_phase(self, expected, target):
        from azure.core import MatchConditions

        name = self.prefix + "/" + target["action"] + ".json"
        current, etag = self.read(name)
        if current != expected:
            raise LifecycleBlocked("One-use pending operator phase changed; do not replay")
        self.control.get_blob_client(name).upload_blob(
            raw(target), overwrite=True, etag=etag, match_condition=MatchConditions.IfNotModified, timeout=10,
        )
        if self.read(name)[0] != target:
            raise LifecycleBlocked("Operator phase readback unavailable; reconcile without replay")

    def run(self, action):
        self.check()
        if action not in {"qualify", "adopt", "release"}:
            raise LifecycleBlocked("Explicit bounded operator phase required")
        if self.arm.power() != "running":
            raise LifecycleBlocked("Original VM must already be in separately approved maintenance; no boot authorized")
        source_policy = self.review["controller_policy"]
        from azure_controller import validate_policy

        validate_policy(source_policy)
        if source_policy["runtime_policy"] != self.document["source_runtime"]:
            raise LifecycleBlocked("Original supervised controller policy differs from review")
        source_controller = {"schema": 1, "paused": False, "cost_paused": False, "policy_sha": digest(source_policy)}
        target_policy = {**source_policy, "runtime_policy": self.document["target_runtime"]}
        target_controller = {**source_controller, "paused": True, "policy_sha": digest(target_policy)}
        owner = self.document["source_owner"]
        allowed = {"owner.json", "controller.json", self.prefix + ".json"}
        allowed.update(self.prefix + "/" + phase + ".json" for phase in ("qualify", "adopt", "release"))
        retained = history(self.document)["control"]
        allowed.update(verify_bound(self.control, retained))
        names = {row.name for row in self.control.list_blobs(timeout=10)}
        if names - allowed or not {"owner.json", "controller.json", *retained} <= names:
            raise LifecycleBlocked("Any claim/dispatcher/foreign operation excludes unused-first-session rollover")
        if action == "qualify":
            if names != {"owner.json", "controller.json", *retained}:
                raise LifecycleBlocked("Rollover already attempted; retain uncertain/partial history")
            if self.read("owner.json")[0] != owner or self.read("controller.json")[0] != source_controller:
                raise LifecycleBlocked("Exact original unused authority required")
            self.control.get_blob_client(self.prefix + ".json").upload_blob(raw({
                "schema": 1, "review_sha": digest(self.review), "source_owner": owner,
            }), overwrite=False, timeout=10)
        else:
            if self.read(self.prefix + ".json")[0] != {
                "schema": 1, "review_sha": digest(self.review), "source_owner": owner,
            }:
                raise LifecycleBlocked("Original immutable rollover review differs")
            previous = "qualify" if action == "adopt" else "adopt"
            prior = self.read(self.prefix + "/" + previous + ".json")[0]
            if prior.get("state") != "completed" or prior.get("review_sha") != digest(self.review):
                raise LifecycleBlocked("Previous operator phase must have exact completed readback")
            expected_owner = self.target_owner if action == "release" else {**owner, "paused": True}
            expected_controller = target_controller if action == "release" else {**source_controller, "paused": True}
            if self.read("owner.json")[0] != expected_owner or self.read("controller.json")[0] != expected_controller:
                raise LifecycleBlocked("Exact paused predecessor/target authority required")
        phase = {
            "schema": 1, "review_sha": digest(self.review), "action": action, "state": "pending",
            "request_id": uuid.uuid4().hex, "operation_url": None, "result_url": None,
        }
        blob = self.control.get_blob_client(self.prefix + "/" + action + ".json")
        blob.upload_blob(raw(phase), overwrite=False, timeout=10)
        if action == "qualify":
            self.cas("controller.json", source_controller, {**source_controller, "paused": True})
            self.cas("owner.json", owner, {**owner, "paused": True})
        result = self.guest(action, phase)
        if action == "qualify":
            if (set(result) != {"schema", "review_sha", "action", "evidence_sha"}
                    or re.fullmatch("[0-9a-f]{64}", result["evidence_sha"]) is None):
                raise LifecycleBlocked("Exact fresh target qualification digest required")
            expected = {**result, "schema": 1, "review_sha": digest(self.review), "action": action}
        else:
            expected = {
                "schema": 1, "review_sha": digest(self.review), "action": action,
                "target_owner_sha": digest(self.target_owner), "controller_policy_sha": digest(target_policy),
            }
        if result != expected:
            raise LifecycleBlocked("Actual root phase proof differs from complete operator review")
        if action == "adopt":
            self.cas("controller.json", {**source_controller, "paused": True}, target_controller)
            self.cas("owner.json", {**owner, "paused": True}, self.target_owner)
        elif action == "release":
            if self.read("owner.json")[0] != self.target_owner:
                raise LifecycleBlocked("Exact target owner changed before operator release")
            self.cas("controller.json", target_controller, {**target_controller, "paused": False})
        # Completion is recorded only after the actual root result and exact CAS readbacks.
        completed = {**phase, "state": "completed", "result": result}
        self.save_phase(phase, completed)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--subscription", required=True)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--principal-id", required=True)
    parser.add_argument("--action", choices=(
        "qualify", "adopt", "release", "close-expired-derived", "close-expired-qualified",
    ), required=True)
    parser.add_argument("--closure", type=Path)
    parser.add_argument("--closure-sha256")
    args = parser.parse_args()
    try:
        review = strict_document(args.review.read_bytes())
        closure = args.action in {"close-expired-derived", "close-expired-qualified"}
        selected_at = datetime.now(timezone.utc)
        if closure:
            selected_at = datetime.fromisoformat(review["selection"]["expires_at"]) - timedelta(microseconds=1)
        target = validate_selection(review["selection"], selected_at)
        if closure and (not args.closure or not args.closure_sha256
                        or hashlib.sha256(args.closure.read_bytes()).hexdigest() != args.closure_sha256):
            raise LifecycleBlocked("Explicit independently reviewed root closure file and exact byte SHA required")
        if not closure and (args.closure or args.closure_sha256):
            raise LifecycleBlocked("Closure evidence cannot extend a live phase")
        credential = SelectedRolloverIdentity(args.subscription, args.tenant, args.principal_id)
        if args.subscription != target["owner_vm"].split("/")[2]:
            raise LifecycleBlocked("Selected operator subscription differs from original VM")
        for scope in (("https://storage.azure.com/.default",) if closure else
                      ("https://storage.azure.com/.default", ARM_ROOT + "/.default")):
            credential.get_token(scope)
        from azure.storage.blob import ContainerClient

        with ExitStack() as stack:
            control = stack.enter_context(ContainerClient(
                account_url=f"https://{review['selection']['source_runtime']['storage']}.blob.core.windows.net",
                container_name="control", credential=credential, retry_total=0,
                connection_timeout=5, read_timeout=10, logging_enable=False, use_env_settings=False,
            ))
            if closure:
                from first_session_closure import operator_close

                ready = strict_document(args.closure.read_bytes())
                expected_kind = ("expired-qualified-aborted-before-adoption" if args.action == "close-expired-qualified"
                                 else "expired-derived-before-root")
                if ready.get("kind") != expected_kind:
                    raise LifecycleBlocked("Selected closure purpose differs from exact reviewed root readiness")
                result = operator_close(review, ready, control)
            else:
                operator = OperatorRollover(review, control, ArmClient(target["owner_vm"], credential))
                for name in ("owner.json", "controller.json"):
                    operator.leases[name] = stack.enter_context(
                        control.get_blob_client(name).acquire_lease(lease_duration=60, timeout=10),
                    )
                result = operator.run(args.action)
            print("SL_ROLLOVER_OPERATOR " + json.dumps(result, sort_keys=True))
        return 0
    except Exception as error:
        print("SL_FAILURE " + json.dumps({
            "schema": 1, "error_type": type(error).__name__, "action": "preserve_paused_history_no_replay",
        }))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
