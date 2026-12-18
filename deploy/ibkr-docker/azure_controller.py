"""External Automation dispatcher. No credentials, orders, permission escalation or forced stop."""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibe.trading_bot.core.azure_coordination import NoRedirect, read_json_url
from vibe.trading_bot.core.daily_lifecycle import (
    Identity, LifecycleBlocked, SessionManifest, aware, digest, verify_owner,
)
from vibe.trading_bot.core.shutdown_receipt import claim_receipt, strict_document, verify_receipt
from vibe.trading_bot.core.first_install import validate_first_install

API_VERSION = "2024-11-01"
ARM_ROOT = "https://management.azure.com"
MAX_RESPONSE = 1048576
COMMISSION_SUCCESS_BANNER = (
    "Commissioning candidate captured; independently review private evidence before daily policy binding. "
    "No trading session, grant, backup receipt or unattended authority created."
)
REPO = "/opt/strategy-lab"
VM_PATTERN = re.compile(
    r"/subscriptions/([0-9a-f-]{36})/resourceGroups/rg-strategylab-paper-eus"
    r"/providers/Microsoft.Compute/virtualMachines/vm-strategylab-paper-eus"
)


def validate_policy(document):
    if (
        set(document) != {"schema", "storage", "runtime_policy", "job_seconds"}
        or type(document["schema"]) is not int or document["schema"] != 1
        or type(document["job_seconds"]) is not int or not 60 <= document["job_seconds"] <= 600
        or not isinstance(document["storage"], str)
        or re.fullmatch("[a-z0-9]{3,24}", document["storage"]) is None
    ):
        raise LifecycleBlocked("Reviewed bounded controller policy required")
    policy = document["runtime_policy"]
    if (
        set(policy) != {
            "schema", "storage", "vm_id", "data_uuid", "release_sha",
            "image_sha", "settings_sha", "ruleset_sha", "calendar",
        }
        or type(policy["schema"]) is not int or policy["schema"] != 1
        or policy["storage"] != document["storage"] or VM_PATTERN.fullmatch(policy["vm_id"]) is None
    ):
        raise LifecycleBlocked("Controller must target only the reviewed Strategy Lab VM")
    SessionManifest(policy["calendar"], digest(policy["calendar"]))
    Identity(
        policy["calendar"]["first_day"], policy["vm_id"], "policy-validation",
        policy["release_sha"], digest(policy), digest(policy["calendar"]), 1, policy["image_sha"],
    )


class AutomationIdentity:
    """Only the Automation system-assigned endpoint; never developer/environment credentials."""

    api_version = None

    def get_token(self, *scopes, **kwargs):
        from azure.core.credentials import AccessToken

        if scopes not in {("https://storage.azure.com/.default",), ("https://management.azure.com/.default",)}:
            raise LifecycleBlocked("Controller identity scope is unsupported")
        endpoint, header = os.environ.get("IDENTITY_ENDPOINT"), os.environ.get("IDENTITY_HEADER")
        if not endpoint or not header or any(c in header for c in "\r\n\x00"):
            raise LifecycleBlocked("Automation managed identity is unavailable")
        parsed = urllib.parse.urlsplit(endpoint)
        try:
            address = ipaddress.ip_address(parsed.hostname) if parsed.hostname != "localhost" else None
            local = parsed.hostname == "localhost" or address.is_loopback or (
                self.api_version is not None and address.is_link_local and parsed.path == "/msi/token"
            )
        except ValueError:
            local = False
        if parsed.scheme != "http" or not local or parsed.query or parsed.fragment or parsed.username:
            raise LifecycleBlocked("Unsupported Automation identity endpoint")
        resource = scopes[0].removesuffix(".default")
        parameters = {"resource": resource}
        if self.api_version is not None:
            parameters["api-version"] = self.api_version
        token = read_json_url(endpoint + "?" + urllib.parse.urlencode(parameters), {
            "X-IDENTITY-HEADER": header, "Metadata": "True",
        })
        value, expires = token.get("access_token"), token.get("expires_on")
        if (
            not isinstance(value, str) or not value or any(c in value for c in "\r\n\x00")
            or type(expires) not in {int, str} or not str(expires).isdigit()
            or int(expires) <= datetime.now(timezone.utc).timestamp() + 30
        ):
            raise LifecycleBlocked("Automation token activation is unavailable")
        return AccessToken(value, int(expires))


class FunctionsIdentity(AutomationIdentity):
    """Only the App Service/Functions identity endpoint, with its required API version."""

    api_version = "2019-08-01"


class ArmClient:
    """Fixed VM mutations and authenticated, pinned Compute operation-status reads."""

    def __init__(self, vm_id, credential, check=lambda: None, sleep=time.sleep):
        match = VM_PATTERN.fullmatch(vm_id)
        if match is None:
            raise LifecycleBlocked("Reviewed single VM ARM identity required")
        self.vm_id, self.subscription = vm_id, match[1]
        self.credential, self.check, self.sleep = credential, check, sleep
        self.before_post = lambda action: None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def status_url(self, url):
        if (not isinstance(url, str) or len(url) > 8192
                or any(ord(char) <= 32 or ord(char) >= 127 for char in url)):
            raise LifecycleBlocked("ARM polling URL is missing or unbounded")
        try:
            parsed = urllib.parse.urlsplit(url)
            query = urllib.parse.parse_qs(
                parsed.query, strict_parsing=True, keep_blank_values=True, max_num_fields=7,
            )
        except ValueError:
            raise LifecycleBlocked("ARM polling URL has an invalid operation query") from None
        guid = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
        legacy = set(query) in ({"api-version"}, {"api-version", "monitor"}) and (
            "monitor" not in query or query["monitor"] == ["true"]
        )
        signed = set(query) in (
            {"api-version", "p", "t", "c", "s", "h"},
            {"api-version", "p", "t", "c", "s", "h", "monitor"},
        ) and (
            all(len(values) == 1 for values in query.values())
            and ("monitor" not in query or query["monitor"] == ["true"])
            and re.fullmatch(guid, query["p"][0]) is not None
            and re.fullmatch(r"[0-9]{1,19}", query["t"][0]) is not None
            and all(re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", query[key][0]) is not None
                    for key in ("c", "s", "h"))
            and re.fullmatch(guid, parsed.path.rsplit("/", 1)[-1]) is not None
        )
        if (
            not url.startswith(ARM_ROOT + "/") or parsed.netloc != "management.azure.com"
            or "#" in url or "%" in parsed.query
            or re.fullmatch(
                rf"/subscriptions/{re.escape(self.subscription)}/providers/Microsoft\.Compute/"
                rf"locations/eastus/operations/(?:[0-9a-fA-F]{{32}}|{guid})", parsed.path,
            ) is None
            or not (legacy or signed)
            or query.get("api-version") != [API_VERSION]
        ):
            raise LifecycleBlocked("ARM polling URL is outside the pinned operation endpoint")
        return url

    def request(self, method, url, body=None, request_id=None):
        if url != ARM_ROOT + self.vm_id + f"/instanceView?api-version={API_VERSION}":
            if method == "GET":
                self.status_url(url)
            elif url not in {
                ARM_ROOT + self.vm_id + f"/{action}?api-version={API_VERSION}"
                for action in ("start", "runCommand", "deallocate")
            }:
                raise LifecycleBlocked("Unsupported ARM mutation")
        for attempt in range(3 if method == "GET" else 1):
            self.check()
            token = self.credential.get_token("https://management.azure.com/.default").token
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
            if request_id:
                headers["x-ms-client-request-id"] = request_id
            request = urllib.request.Request(
                url, method=method, headers=headers,
                data=None if body is None else json.dumps(body, separators=(",", ":")).encode(),
            )
            self.check()
            if method == "POST":
                self.before_post(urllib.parse.urlsplit(url).path.rsplit("/", 1)[1])
            try:
                with self.opener.open(request, timeout=10) as response:
                    raw = response.read(MAX_RESPONSE + 1)
                    if len(raw) > MAX_RESPONSE or response.status not in {200, 202, 204}:
                        raise LifecycleBlocked("ARM result is unsupported or unbounded")
                    result = (response.status, dict(response.headers), strict_document(raw) if raw else {})
                self.check()
                return result
            except urllib.error.HTTPError as error:
                if method == "GET" and error.code in {408, 429, 500, 502, 503, 504} and attempt < 2:
                    self.sleep(1 + attempt)
                    continue
                raise LifecycleBlocked("ARM request failed; no retry or permission escalation authorized") from None
            except (urllib.error.URLError, OSError):
                if method == "GET" and attempt < 2:
                    self.sleep(1 + attempt)
                    continue
                raise LifecycleBlocked("ARM response was lost; reconcile without repeating the mutation") from None

    def power(self):
        _, _, document = self.request("GET", ARM_ROOT + self.vm_id + f"/instanceView?api-version={API_VERSION}")
        states = [row["code"].removeprefix("PowerState/") for row in document["statuses"]
                  if row["code"].startswith("PowerState/")]
        if len(states) != 1 or states[0] not in {"running", "starting", "stopping", "stopped", "deallocating", "deallocated"}:
            raise LifecycleBlocked("Fresh unambiguous ARM power state required")
        return states[0]

    def begin(self, action, request_id, script=None):
        body = {"commandId": "RunShellScript", "script": [script]} if action == "runCommand" else None
        return self.request("POST", ARM_ROOT + self.vm_id + f"/{action}?api-version={API_VERSION}", body, request_id)

    def poll(self, url):
        return self.request("GET", self.status_url(url))


def guest_script(action, receipt=None):
    if action not in {"azure-resume", "azure-session-check", "azure-stop", "azure-stop-check"}:
        raise LifecycleBlocked("Unreviewed guest command")
    argument = ""
    if action == "azure-stop-check":
        if not isinstance(receipt, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}/[0-9a-f]{32}\.json", receipt) is None:
            raise LifecycleBlocked("Exact guest receipt required")
        argument = " " + receipt
    return f"set -eu\ncd {REPO}\nrunuser -u ubuntu -- bash deploy/ibkr-docker/deploy.sh {action}{argument} --yes"


def native_daily_result(stdout, stderr, marker):
    git = r"main, clean, (?:0|[1-9][0-9]{0,8}) commit\(s\) behind origin/main"
    if marker == "SL_STOP_RECEIPT":
        git += r"|exact clean locally bound activated source; no remote fetch"
    preflight = (
        r"\n==> Preflight\n"
        r"  ok   tools and Docker access\n"
        r"  ok   git: (?:" + git + r")\n"
        r"(?:  ok   no legacy systemd units active, no legacy timers enabled\n)?"
        r"  ok   no foreign containers\n"
        r"  ok   secrets present \(values not read\)\n"
        r"  ok   compose config valid\n"
        r"  ok   (?:[2-9]|[1-9][0-9]{1,8})G free on /\n"
        r"  ok   outside market hours\n"
    )
    profiles = {
        "SL_RESUMED": (preflight, "", {"identity", "grant_id"}),
        "SL_SESSION_INITIALIZED": ("", "", {"identity_sha", "entry_admission_verified"}),
        "SL_STOP_RECEIPT": (
            preflight,
            "Guarded stop and final backup verified; ARM deallocation is separate.\n"
            "Receipt publication includes its durable stop barrier; ARM remains separate.\n",
            {"name"},
        ),
        "SL_STOP_CONFIRMED": (
            "", "Guarded Azure stop confirmation verified. No ARM operation requested.\n",
            {"identity_sha", "backup", "gateway_sha"},
        ),
    }
    if marker not in profiles:
        raise LifecycleBlocked("Unsupported native daily guest protocol")
    prefix, trailer, fields = profiles[marker]
    warning = "WARN: running ib-gateway differs from compose; apply with: deploy.sh gateway\n"
    if stderr and (not prefix or stderr != warning):
        raise LifecycleBlocked("Unexpected native daily stderr; preserve accepted operation")
    match = re.fullmatch(prefix + re.escape(marker + " ") + r"([^\r\n]+)\n" + re.escape(trailer), stdout)
    if match is None:
        raise LifecycleBlocked("Exact complete daily shell transcript required")
    result = strict_document(match.group(1).encode())
    if set(result) != fields or (
        marker == "SL_SESSION_INITIALIZED" and result["entry_admission_verified"] is not False
    ):
        raise LifecycleBlocked("Exact per-action daily guest evidence required")
    return result


def guest_result(document, marker):
    if not isinstance(document, dict):
        raise LifecycleBlocked("Successful completed guest command required")
    rows = document.get("value")
    if (
        document.get("status") not in (None, "Succeeded")
        or not isinstance(rows, list) or not 1 <= len(rows) <= 2
        or any(not isinstance(row, dict) or not isinstance(row.get("code"), str)
               or not isinstance(row.get("message", ""), str) for row in rows)
        or sum(len(row.get("message", "").encode()) for row in rows) > 65536
    ):
        raise LifecycleBlocked("Successful completed guest command required")
    if len(rows) == 1 and rows[0]["code"] == "ProvisioningState/succeeded":
        row = rows[0]
        match = re.fullmatch(r"Enable succeeded: \n\[stdout\]\n(.*)\n\[stderr\]\n(.*)",
                             row.get("message", ""), re.DOTALL)
        if (set(document) not in ({"value"}, {"value", "status"})
                or ("status" in document and document["status"] != "Succeeded")
                or set(row) != {"code", "displayStatus", "level", "message"}
                or row["displayStatus"] != "Provisioning succeeded" or row["level"] != "Info"
                or match is None):
            raise LifecycleBlocked("Exact completed native guest envelope required")
        stdout, stderr = match.groups()
        if any(token in stream for stream in (stdout, stderr) for token in ("[stdout]", "[stderr]")):
            raise LifecycleBlocked("Unmixed complete native guest frame required")
        if marker != "SL_ROLLOVER":
            return native_daily_result(stdout, stderr, marker)
        frame = (r"(" + re.escape(COMMISSION_SUCCESS_BANNER + "\n") + ")?"
                 + re.escape("SL_ROLLOVER ") + r"([^\r\n]+)\n")
        match = re.fullmatch(frame, stdout)
        if match is None or stderr:
            raise LifecycleBlocked("Exact completed native rollover envelope required")
        result = strict_document(match.group(2).encode())
        action = result.get("action")
        if action not in ("qualify", "adopt", "release") or bool(match.group(1)) != (action == "qualify"):
            raise LifecycleBlocked("Exact per-action root rollover output required")
        return result
    codes = [row["code"] for row in rows]
    if (len(set(codes)) != len(codes)
            or any(code not in {"ComponentStatus/StdOut/succeeded", "ComponentStatus/StdErr/succeeded"}
                   for code in codes)
            or any(row.get("level") not in (None, "Info") for row in rows)
            or any(row.get("message", "") for row in rows if "/StdErr/" in row["code"])
            or any(token in row.get("message", "") for row in rows for token in ("[stdout]", "[stderr]"))):
        raise LifecycleBlocked("Unmixed successful guest component output required")
    lines = [line[len(marker) + 1:] for row in rows if "/StdOut/" in row["code"]
             for line in row.get("message", "").splitlines() if line.startswith(marker + " ")]
    if len(lines) != 1:
        raise LifecycleBlocked("Completed guest result lacks its exact bounded evidence")
    return strict_document(lines[0].encode())


class Controller:
    def __init__(self, policy, control, receipts, arm, *, clock=lambda: datetime.now(timezone.utc), sleep=time.sleep):
        validate_policy(policy)
        self.policy, self.runtime = policy, policy["runtime_policy"]
        self.control, self.receipts, self.arm = control, receipts, arm
        self.clock, self.sleep = clock, sleep
        self.calendar = SessionManifest(self.runtime["calendar"], digest(self.runtime["calendar"]))
        self.deadline = time.monotonic() + policy["job_seconds"]
        self.lease = None
        self.renewed = 0.0
        self.tracking_renew = None
        self.state = None
        self.state_blob = None
        self._last_clock = aware(clock())
        self.arm.check = self.check
        self.arm.before_post = self.before_post
        self.active_identity = None
        self.transmitting_receipt = None
        self.resume_command = False
        self.claim_in_flight = False
        self.confirming_row = None
        self.confirming_stop_result = None

    def before_post(self, action):
        self.check()
        if self.active_identity is not None:
            current = self.owner()
            verify_owner(current, self.active_identity, self.clock())
            if action == "deallocate":
                if self.transmitting_receipt is None:
                    raise LifecycleBlocked("Deallocation lacks a claimed exact stop receipt")
                verify_receipt(self.transmitting_receipt, self.active_identity, current, self.clock())
                self.claim_in_flight = True
            if self.resume_command:
                settings = self.read("controller.json")
                if settings["paused"] or settings["cost_paused"]:
                    raise LifecycleBlocked("Future admission was paused before resume transmission")
                session = self.calendar.session_at(self.clock())
                if session is None:
                    raise LifecycleBlocked("Resume calendar changed or expired")
                session.check_resume_window(self.clock())

    def check(self):
        now = aware(self.clock())
        if now < self._last_clock or time.monotonic() >= self.deadline:
            raise LifecycleBlocked("Controller clock retreated or bounded job deadline expired")
        self._last_clock = now
        if self.lease is not None and time.monotonic() - self.renewed >= 15:
            self.lease.renew(timeout=10)
            self.renewed = time.monotonic()
            if self.tracking_renew is not None:
                self.tracking_renew(in_flight=self.claim_in_flight)

    def read(self, name):
        self.check()
        return strict_document(self.control.get_blob_client(name).download_blob(
            offset=0, length=MAX_RESPONSE + 1, timeout=10,
        ).readall())

    def owner(self):
        owner = self.read("owner.json")
        owner["observed_at"] = self.clock().isoformat()
        return owner

    def persist(self):
        self.check()
        self.state_blob.upload_blob(json.dumps(self.state, sort_keys=True).encode(),
                                    overwrite=True, lease=self.lease, timeout=10)
        self.check()

    def change_owner(self, original, updates):
        from azure.core import MatchConditions

        blob = self.control.get_blob_client("owner.json")
        downloaded = blob.download_blob(timeout=10)
        current = strict_document(downloaded.readall())
        expected = {key: value for key, value in original.items() if key != "observed_at"}
        if current != expected:
            raise LifecycleBlocked("Owner changed before the conditional grant/adoption update")
        current.update(updates)
        self.check()
        blob.upload_blob(json.dumps(current, sort_keys=True).encode(), overwrite=True,
                         etag=downloaded.properties.etag, match_condition=MatchConditions.IfNotModified, timeout=10)
        self.check()

    def operation(self, row, action, script=None, *, poll_seconds=None):
        if row.get("pending"):
            raise LifecycleBlocked("Existing operation requires exact acknowledgement, never replacement")
        request_id = uuid.uuid4().hex
        self.last_request_id = request_id
        intent = {"action": action, "request_id": request_id, "requested_at": self.clock().isoformat()}
        self.control.get_blob_client(f"attempts/{request_id}.json").upload_blob(
            json.dumps(intent, sort_keys=True).encode(), overwrite=False, timeout=10,
        )
        row["pending"] = {**intent, "url": None, "uncertain": True}
        if action == "deallocate":
            row["deallocate_id"] = request_id
        self.persist()
        if getattr(self, "active_identity", None) is not None:
            verify_owner(self.owner(), self.active_identity, self.clock())
        self.resume_command = script is not None and "deploy.sh azure-resume " in script
        try:
            status, headers, result = self.arm.begin(action, request_id, script)
        finally:
            self.resume_command = False
        if status == 202:
            headers = {name.lower(): value for name, value in headers.items()}
            url = headers.get("azure-asyncoperation") or headers.get("location")
            row["pending"].update(url=url, uncertain=False, accepted_status=status,
                                  status_required=bool(headers.get("azure-asyncoperation")))
            if action == "runCommand" and headers.get("location"):
                row["pending"]["result_url"] = headers["location"]
            self.persist()
            self.arm.status_url(url)
            if row["pending"].get("result_url"):
                self.arm.status_url(row["pending"]["result_url"])
            result = self.wait(row, poll_seconds=poll_seconds)
            if result is None:
                return None
        else:
            row["pending"].update(uncertain=False, accepted_status=status, completion_sha256=digest(result))
            self.persist()
        return result

    def acknowledge(self, row, result):
        pending = row.get("pending")
        if not pending or pending.get("completion_sha256") != digest(result):
            raise LifecycleBlocked("Exact completed operation required before acknowledgement")
        row["pending"] = None
        self.persist()

    def wait(self, row, *, poll_seconds=None):
        pending = row["pending"]
        if pending.get("completion_sha256") is not None:
            raise LifecycleBlocked("Completed operation awaits caller acknowledgement; no repoll or replay")
        if pending["uncertain"] or not pending["url"]:
            raise LifecycleBlocked("Lost mutation response requires operator reconciliation, never replay")
        status_required = pending.get("status_required", True)
        if type(status_required) is not bool:
            raise LifecycleBlocked("ARM pending operation completion contract is malformed")
        until = min(self.deadline, time.monotonic() + (poll_seconds if poll_seconds is not None else self.policy["job_seconds"]))
        while time.monotonic() < until:
            self.check()
            status, _, document = self.arm.poll(pending["url"])
            phase = document.get("status")
            if phase in {"Failed", "Canceled", "Cancelled"}:
                raise LifecycleBlocked("ARM asynchronous operation failed")
            if phase is None and (status_required or (
                document and (pending["action"] != "runCommand" or "value" not in document)
            )):
                raise LifecycleBlocked("Resource provisioning is not ARM operation completion")
            if status in {200, 204} and phase in {None, "Succeeded"}:
                if pending["action"] == "runCommand" and "value" not in document:
                    if not pending.get("result_url"):
                        raise LifecycleBlocked("Completed ARM status lacks the actual guest command result")
                    result_status, _, document = self.arm.poll(pending["result_url"])
                    if result_status != 200 or "value" not in document:
                        raise LifecycleBlocked("Completed guest result is not available at its pinned Location")
                pending["completion_sha256"] = digest(document)
                self.persist()
                return document
            if status != 202 and phase not in {"InProgress", "Running", "Accepted"}:
                raise LifecycleBlocked("Unknown ARM completion state")
            self.sleep(2)
        return None

    def confirm(self, receipt):
        # claim_receipt has verified and leased the published stop receipt.
        if self.confirming_stop_result is not None:
            self.confirming_row["stop_receipt"] = f"{receipt['identity']['session']}/{receipt['nonce']}.json"
            self.acknowledge(self.confirming_row, self.confirming_stop_result)
            self.confirming_stop_result = None
        result = self.operation(self.confirming_row, "runCommand", guest_script(
            "azure-stop-check", f"{receipt['identity']['session']}/{receipt['nonce']}.json",
        ))
        evidence = guest_result(result, "SL_STOP_CONFIRMED")
        identity = Identity(**receipt["identity"])
        if (
            evidence.get("identity_sha") != identity.sha or evidence.get("backup") != receipt["backup"]
            or re.fullmatch("[0-9a-f]{64}", evidence.get("gateway_sha", "")) is None
        ):
            raise LifecycleBlocked("Guest confirmation conflicts with the exact receipt")
        self.acknowledge(self.confirming_row, result)
        self.confirmed_gateway = evidence["gateway_sha"]
        return True

    def finish_deallocation(self, row, result):
        if self.arm.power() != "deallocated":
            raise LifecycleBlocked("Completed deallocation lacks actual deallocated state")
        original = self.owner()
        identity = Identity(**row["identity"])
        verify_owner(original, identity, self.clock())
        updates = {"recovery": row["backup"], "gateway_sha": row["gateway_sha"]}
        if original.get("first_install") is not None:
            updates["first_install"] = None
        self.change_owner(original, updates)
        row["phase"] = "deallocated"
        self.control.get_blob_client(f"outcomes/{row['deallocate_id']}.json").upload_blob(
            json.dumps({"identity": row["identity"], "backup": row["backup"],
                        "completed_at": self.clock().isoformat()}, sort_keys=True).encode(),
            overwrite=False, timeout=10,
        )
        self.acknowledge(row, result)

    def dispatch(self):
        from azure.core.exceptions import AzureError, ResourceExistsError

        self.state_blob = self.control.get_blob_client("dispatch.json")
        try:
            self.state_blob.upload_blob(b'{"schema":1,"blocked":false,"sessions":{}}', overwrite=False, timeout=10)
        except ResourceExistsError:
            pass
        try:
            with self.state_blob.acquire_lease(lease_duration=60, timeout=10) as lease:
                self.lease, self.renewed = lease, time.monotonic()
                self.state = strict_document(self.state_blob.download_blob(lease=lease, timeout=10).readall())
                if (
                    set(self.state) != {"schema", "blocked", "sessions"}
                    or self.state["schema"] != 1 or type(self.state["blocked"]) is not bool
                    or not isinstance(self.state["sessions"], dict) or len(self.state["sessions"]) > 400
                ):
                    raise LifecycleBlocked("Persistent dispatcher state is malformed")
                try:
                    outcome = self._dispatch()
                except Exception:
                    self.state["blocked"] = True
                    self.persist()
                    original = self.owner()
                    self.change_owner(original, {"paused": True})
                    raise
                finally:
                    self.lease = None
                return outcome
        except AzureError as error:
            if getattr(error, "error_code", None) == "LeaseAlreadyPresent":
                return "duplicate_in_flight"
            raise LifecycleBlocked("Controller lease/storage unavailable; no action authorized") from None

    def _dispatch(self):
        settings = self.read("controller.json")
        if (
            set(settings) != {"schema", "paused", "cost_paused", "policy_sha"}
            or settings["schema"] != 1 or type(settings["paused"]) is not bool
            or type(settings["cost_paused"]) is not bool or settings["policy_sha"] != digest(self.policy)
        ):
            raise LifecycleBlocked("Reviewed persistent pause/cost/controller policy required")
        if self.state["blocked"]:
            for row in self.state["sessions"].values():
                if row.get("phase") == "deallocating" and (row.get("pending") or {}).get("uncertain"):
                    row["observed_power"] = self.arm.power()
                    self.persist()
            raise LifecycleBlocked("Prior failure requires operator reconciliation; automatic resume refused")
        for row in self.state["sessions"].values():
            if row.get("pending"):
                result = self.wait(row, poll_seconds=20)
                if result is None:
                    return "pending"
                if row["phase"] == "deallocating":
                    self.finish_deallocation(row, result)
                    return "deallocated"
                # A lost/late start or guest result never makes yesterday's or
                # an out-of-window admission actionable.
                raise LifecycleBlocked("Pending start/guest completion requires operator reconciliation")
        session = self.calendar.session_at(self.clock())
        if session is None or not session.eligible:
            return "closed_or_early"
        row = self.state["sessions"].get(session.day)
        if row is None:
            if settings["paused"] or settings["cost_paused"]:
                return "paused"
            now = aware(self.clock())
            if not session.opens - timedelta(hours=1) <= now < session.opens - timedelta(minutes=15):
                return "outside_boot_window"
            owner = self.owner()
            now = aware(self.clock())
            if not session.opens - timedelta(hours=1) <= now < session.opens - timedelta(minutes=15):
                return "outside_boot_window"
            grant = owner.get("admission")
            if owner.get("armed") is False and (
                not isinstance(grant, dict) or grant.get("mode") != "operator_session"
                or grant.get("session") != session.day
            ):
                return "unarmed"
            if owner.get("armed") is True:
                grant = {"session": session.day, "mode": "scheduled", "grant_id": uuid.uuid4().hex}
            identity = Identity(session.day, self.runtime["vm_id"], "pre-boot",
                                self.runtime["release_sha"], digest(self.runtime), self.calendar.hash,
                                owner["generation"], self.runtime["image_sha"])
            candidate = {**owner, "admission": grant}
            verify_owner(candidate, identity, now)
            self.active_identity = identity
            first_install = owner.get("first_install")
            if first_install is not None:
                validate_first_install(first_install, self.runtime, candidate, identity, now)
            elif not isinstance(owner.get("recovery"), dict) or not re.fullmatch("[0-9a-f]{64}", owner.get("gateway_sha", "")):
                raise LifecycleBlocked("Explicit exact recovery/Gateway adoption required")
            if self.arm.power() != "deallocated":
                raise LifecycleBlocked("Unexpected allocated host; no automatic boot or restart")
            if first_install is not None:
                # Create-only cloud claim survives lost hosts, changed grants and ambiguous starts.
                self.control.get_blob_client(
                    f"first-installs/{first_install['lineage_id']}.json",
                ).upload_blob(json.dumps(first_install, sort_keys=True).encode(), overwrite=False, timeout=10)
            row = {"phase": "starting", "pending": None, "grant_id": grant["grant_id"]}
            self.state["sessions"][session.day] = row
            self.persist()
            self.change_owner(owner, {
                "admission": grant,
                "operation_deadline": (self.clock() + timedelta(
                    seconds=max(0, self.deadline - time.monotonic()),
                )).isoformat(),
            })
            result = self.operation(row, "start")
            if result is None:
                return "pending"
            if self.arm.power() != "running":
                raise LifecycleBlocked("Start completion lacks running VM state")
            session.check_resume_window(self.clock())
            self.acknowledge(row, result)
            result = self.operation(row, "runCommand", guest_script("azure-resume"))
            if result is None:
                return "pending"
            initialized = guest_result(result, "SL_RESUMED")
            identity = Identity(**initialized["identity"])
            if identity.session != session.day or initialized.get("grant_id") != grant["grant_id"]:
                raise LifecycleBlocked("Host initialized another session/grant")
            verify_owner(self.owner(), identity, self.clock())
            row.update(phase="initialized", identity=asdict(identity), readiness_checked=False)
            self.acknowledge(row, result)
            return "initialized_not_entry_admitted"
        if row["phase"] == "deallocated":
            return "already_completed"
        if row["phase"] != "initialized":
            raise LifecycleBlocked("Incomplete session cannot automatically resume")
        if row.get("stop_receipt") is not None:
            raise LifecycleBlocked("Claimed stop receipt requires reconciliation; never repeat the guest stop")
        identity = Identity(**row["identity"])
        self.active_identity = identity
        verify_owner(self.owner(), identity, self.clock())
        if self.clock() < session.closes + timedelta(minutes=30):
            if self.clock() >= session.opens - timedelta(minutes=15) and not row["readiness_checked"]:
                result = self.operation(row, "runCommand", guest_script("azure-session-check"))
                evidence = guest_result(result, "SL_SESSION_INITIALIZED")
                if evidence.get("identity_sha") != identity.sha:
                    raise LifecycleBlocked("Missing same-session host initialization checkpoint")
                row["readiness_checked"] = True
                self.acknowledge(row, result)
            return "session_running"
        result = self.operation(row, "runCommand", guest_script("azure-stop"))
        stop_result = guest_result(result, "SL_STOP_RECEIPT")
        name = stop_result.get("name")
        if not isinstance(name, str) or re.fullmatch(
            re.escape(identity.session) + r"/[0-9a-f]{32}\.json", name,
        ) is None:
            raise LifecycleBlocked("Stop command lacks its exact same-session receipt name")
        receipt = strict_document(self.receipts.get_blob_client(name).download_blob(timeout=10).readall())
        if Identity(**receipt["identity"]) != identity:
            raise LifecycleBlocked("Stop command returned another session receipt")
        self.confirming_row = row
        self.confirming_stop_result = result
        def track_lease(keepalive):
            self.tracking_renew = keepalive

        try:
            with claim_receipt(
                self.control, self.receipts, name, identity, self.clock(), self.confirm,
                lease_acquired=track_lease,
            ) as (document, renew):
                row.update(phase="deallocating", backup=document["backup"], gateway_sha=self.confirmed_gateway)
                self.persist()
                renew()
                self.transmitting_receipt = document
                result = self.operation(row, "deallocate", poll_seconds=20)
                self.persist()
        finally:
            self.confirming_row = None
            self.confirming_stop_result = None
            self.tracking_renew = None
            self.transmitting_receipt = None
            self.claim_in_flight = False
        if result is None:
            return "pending"
        self.finish_deallocation(row, result)
        return "deallocated"


def run_policy(policy, credential, emit=print):
    clients, outcome, exit_code = [], "failed", 1
    try:
        from azure.storage.blob import ContainerClient

        validate_policy(policy)
        for name in ("control", "receipts"):
            clients.append(ContainerClient(
                account_url=f"https://{policy['storage']}.blob.core.windows.net", container_name=name,
                credential=credential, retry_total=0, connection_timeout=5, read_timeout=10,
                logging_enable=False, use_env_settings=False,
            ))
        controller = Controller(policy, clients[0], clients[1], ArmClient(policy["runtime_policy"]["vm_id"], credential))
        outcome = controller.dispatch()
        exit_code = 0
    except Exception as error:
        emit("SL_FAILURE " + json.dumps({"schema": 1, "error_type": type(error).__name__,
                                         "action": "preserve_history_no_automatic_resume"}))
    finally:
        for client in clients:
            client.close()
        emit("SL_HEARTBEAT " + json.dumps({"schema": 1, "at": datetime.now(timezone.utc).isoformat(),
                                           "outcome": outcome}, sort_keys=True))
    return exit_code


def main():
    parser = argparse.ArgumentParser(description="Unarmed-by-default external paper lifecycle dispatcher")
    parser.add_argument("--policy", type=Path, required=True)
    args = parser.parse_args()
    try:
        policy = strict_document(args.policy.read_bytes())
    except (OSError, ValueError) as error:
        print("SL_FAILURE " + json.dumps({"schema": 1, "error_type": type(error).__name__,
                                         "action": "preserve_history_no_automatic_resume"}))
        return 1
    return run_policy(policy, AutomationIdentity())


if __name__ == "__main__":
    raise SystemExit(main())
