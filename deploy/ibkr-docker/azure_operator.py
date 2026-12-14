"""Explicit supervised operator adapter; never logs in, arms or repairs authority."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azure_controller import (
    ARM_ROOT, ArmClient, Controller, Identity, LifecycleBlocked, digest,
    strict_document, validate_policy, verify_owner,
)


class OperatorIdentity:
    """Only an explicitly selected, already logged-in Azure CLI user context."""

    def __init__(self, subscription, tenant):
        if any(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value) is None
               for value in (subscription, tenant)):
            raise LifecycleBlocked("Explicit subscription and tenant required")
        self.subscription, self.tenant = subscription, tenant
        self.tokens = {}

    def get_token(self, *scopes, **kwargs):
        from azure.core.credentials import AccessToken

        if scopes not in {("https://storage.azure.com/.default",), (ARM_ROOT + "/.default",)}:
            raise LifecycleBlocked("Unsupported operator token audience")
        cached = self.tokens.get(scopes[0])
        if cached is not None and cached.expires_on > time.time() + 60:
            return cached
        executable = shutil.which("az")
        if executable is None:
            raise LifecycleBlocked("Existing operator Azure CLI login required; no fallback")
        env = dict(os.environ, AZURE_CORE_COLLECT_TELEMETRY="no")

        def read(arguments):
            result = subprocess.run(
                [executable, "account", *arguments, "--subscription", self.subscription,
                 "--only-show-errors", "--output", "json"],
                capture_output=True, check=True, timeout=20, env=env,
            )
            return strict_document(result.stdout)

        account = read(["show"])
        if (
            account.get("id") != self.subscription or account.get("tenantId") != self.tenant
            or account.get("state") != "Enabled" or account.get("user", {}).get("type") != "user"
            or account.get("environmentName") != "AzureCloud"
        ):
            raise LifecycleBlocked("Selected public-cloud operator user context differs from approval")
        token = read(["get-access-token", "--tenant", self.tenant,
                      "--resource", scopes[0].removesuffix(".default")])
        value, expiry = token.get("accessToken"), token.get("expires_on")
        if (
            token.get("subscription") != self.subscription or token.get("tenant") != self.tenant
            or not isinstance(value, str) or not value or any(c in value for c in "\r\n\x00")
            or type(expiry) not in {int, str} or not str(expiry).isdigit()
            or int(expiry) <= time.time() + 60
        ):
            raise LifecycleBlocked("Selected operator OAuth token unavailable")
        self.tokens[scopes[0]] = AccessToken(value, int(expiry))
        return self.tokens[scopes[0]]


class OperatorController(Controller):
    def __init__(self, *args, session, grant_id, **kwargs):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", session) is None or re.fullmatch("[0-9a-f]{32}", grant_id) is None:
            raise LifecycleBlocked("Exact approved session and grant required")
        self.operator_session, self.operator_grant = session, grant_id
        super().__init__(*args, **kwargs)

    def owner(self):
        owner = super().owner()
        self.verify_operator_owner(owner)
        return owner

    def verify_operator_owner(self, owner, *, observation=False):
        session = self.calendar.session_at(self.clock())
        if session is None or not session.eligible or session.day != self.operator_session:
            raise LifecycleBlocked("Approved operator session is not the current eligible session")
        if owner.get("armed") is not False or owner.get("admission") != {
            "session": self.operator_session, "mode": "operator_session", "grant_id": self.operator_grant,
        }:
            raise LifecycleBlocked("Existing unarmed exact operator grant required")
        identity = Identity(
            self.operator_session, self.runtime["vm_id"], "pre-boot",
            self.runtime["release_sha"], digest(self.runtime), self.calendar.hash,
            owner.get("generation"), self.runtime["image_sha"],
        )
        if observation:
            if type(owner.get("paused")) is not bool:
                raise LifecycleBlocked("Explicit owner pause state required")
            # A paused owner may be inspected, never used to authorize dispatch.
            verify_owner({**owner, "paused": False}, identity, self.clock())
        else:
            verify_owner(owner, identity, self.clock())

    def dispatch(self):
        # Reject mismatched authority before even creating dispatcher state.
        self.owner()
        return super().dispatch()

    def observe(self):
        owner = super().owner()
        self.verify_operator_owner(owner, observation=True)
        state = self.read("dispatch.json")
        if (
            set(state) != {"schema", "blocked", "sessions"}
            or type(state["schema"]) is not int or state["schema"] != 1
            or type(state["blocked"]) is not bool or not isinstance(state["sessions"], dict)
            or len(state["sessions"]) > 400
        ):
            raise LifecycleBlocked("Persistent dispatcher state is malformed")
        row = state["sessions"].get(self.operator_session, {})
        pending = row.get("pending") or {}
        if (
            row.get("phase") not in {None, "starting", "initialized", "deallocating", "deallocated"}
            or pending.get("action") not in {None, "start", "runCommand", "deallocate"}
            or (pending.get("uncertain") is not None and type(pending["uncertain"]) is not bool)
            or (row and row.get("grant_id") != self.operator_grant)
        ):
            raise LifecycleBlocked("Dispatcher observation differs from the approved operation")
        if "identity" in row:
            identity = Identity(**row["identity"])
            if identity.session != self.operator_session:
                raise LifecycleBlocked("Dispatcher recorded another operator session")
            verify_owner({**owner, "paused": False}, identity, self.clock())
        power = self.arm.power()
        self.verify_operator_owner(super().owner(), observation=True)
        return {
            "blocked": state["blocked"], "phase": row.get("phase"),
            "pending_action": pending.get("action"), "uncertain": pending.get("uncertain"),
            "power": power,
        }


def run_operator(policy, credential, session, grant_id, action, emit=print):
    clients = []
    try:
        from azure.storage.blob import ContainerClient

        validate_policy(policy)
        if credential.subscription != policy["runtime_policy"]["vm_id"].split("/")[2]:
            raise LifecycleBlocked("Operator subscription differs from the reviewed VM")
        # Authenticate both fixed audiences before any storage mutation.
        for scope in ("https://storage.azure.com/.default", ARM_ROOT + "/.default"):
            credential.get_token(scope)
        for name in ("control", "receipts"):
            clients.append(ContainerClient(
                account_url=f"https://{policy['storage']}.blob.core.windows.net", container_name=name,
                credential=credential, retry_total=0, connection_timeout=5, read_timeout=10,
                logging_enable=False, use_env_settings=False,
            ))
        controller = OperatorController(
            policy, clients[0], clients[1], ArmClient(policy["runtime_policy"]["vm_id"], credential),
            session=session, grant_id=grant_id,
        )
        if action == "dispatch":
            outcome = controller.dispatch()
        elif action == "observe":
            outcome = controller.observe()
        else:
            raise LifecycleBlocked("Unsupported explicit operator action")
        emit("SL_OPERATOR " + json.dumps({"schema": 1, "action": action, "outcome": outcome}, sort_keys=True))
        return 0
    except Exception as error:
        emit("SL_FAILURE " + json.dumps({
            "schema": 1, "error_type": type(error).__name__,
            "action": "preserve_history_no_automatic_resume",
        }))
        return 1
    finally:
        for client in clients:
            client.close()


def main():
    parser = argparse.ArgumentParser(description="Explicit supervised paper lifecycle; no automatic login or arming")
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--subscription", required=True)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--grant-id", required=True)
    parser.add_argument("--action", choices=("dispatch", "observe"), required=True)
    args = parser.parse_args()
    try:
        policy = strict_document(args.policy.read_bytes())
        credential = OperatorIdentity(args.subscription, args.tenant)
    except (OSError, ValueError) as error:
        print("SL_FAILURE " + json.dumps({
            "schema": 1, "error_type": type(error).__name__,
            "action": "preserve_history_no_automatic_resume",
        }))
        return 1
    return run_operator(policy, credential, args.session, args.grant_id, args.action)


if __name__ == "__main__":
    raise SystemExit(main())
