"""Finite preserving-history closure of an expired derived, pre-root attempt."""

import hashlib
import os
import re
import time
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, aware, digest
from vibe.trading_bot.core.first_install import create_once
from vibe.trading_bot.core.shutdown_receipt import strict_document


HISTORICAL_INSTALL_RELEASE = "975e60348a7d308b4f76e95578100f8bfd7b77f8"
HISTORICAL_INSTALL_LOGS = (
    "sidecar-install-" + HISTORICAL_INSTALL_RELEASE + ".log",
    "sidecar-install-original-python312-" + HISTORICAL_INSTALL_RELEASE + ".log",
)


def guest_script(selection, action):
    launcher = f"/opt/strategy-lab-host/releases/{selection['helper_release']}"
    return (
        "set -eu\nexec /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin PYTHONDONTWRITEBYTECODE=1 "
        f"{launcher}/venv/bin/python -I -B {launcher}/launcher.py --first-session-rollover-{action}"
    )


def history(selection):
    return (selection.get("preparation") or {}).get("history") or {
        "control": {}, "receipts": {}, "local": {}, "settings": [],
    }


def validate_history(value):
    from first_session_postroot import PREINTENT_ATTEMPT

    patterns = {
        "control": r"(?:first-session-rollovers/[0-9a-f]{32}(?:\.json|/qualify\.json)"
                   r"|first-session-closures/[0-9a-f]{32}/(?:intent|owner|controller|completed)\.json)",
        "receipts": r"first-session-reviews/[0-9a-f]{32}\.encrypted\.json",
        "local": r"(?:review-[0-9a-f]{32}|prepar(?:ed|ing)-[0-9a-f]{40}\.json"
                 r"|failed-pre-root-quiescence-[0-9a-f]{32}\.json|"
                 + "|".join(re.escape(name) for name in HISTORICAL_INSTALL_LOGS) + ")",
    }
    if not isinstance(value, dict) or set(value) not in (
        {*patterns, "settings"}, {*patterns, "settings", "postroot"},
    ):
        raise LifecycleBlocked("Exact closed-history inventory required")
    postroot = value.get("postroot", {})
    if (not isinstance(postroot, dict) or len(postroot) > 1
            or any(not isinstance(key, str) or re.fullmatch("[0-9a-f]{32}", key) is None
                   or not isinstance(checksum, str) or re.fullmatch("[0-9a-f]{64}", checksum) is None
                   for key, checksum in postroot.items())):
        raise LifecycleBlocked("Only one exact typed postqualification retirement is supported")
    typed_paths = {name for key in postroot for name in (key, "safety-" + key)}
    if PREINTENT_ATTEMPT in postroot:
        typed_paths.add("safety-successor-" + PREINTENT_ATTEMPT)
    for kind, pattern in patterns.items():
        rows = value[kind]
        if not isinstance(rows, dict) or len(rows) > 256:
            raise LifecycleBlocked("Bounded exact closed-history inventory required")
        for name, binding in rows.items():
            typed_local = kind == "local" and name in typed_paths
            if not isinstance(name, str) or (re.fullmatch(pattern, name) is None and not typed_local):
                raise LifecycleBlocked("Unknown retained-history object")
            if kind == "local":
                if not isinstance(binding, str) or re.fullmatch("[0-9a-f]{64}", binding) is None:
                    raise LifecycleBlocked("Exact retained local digest required")
            elif (not isinstance(binding, dict)
                  or set(binding) != {"etag", "version_id", "size", "sha256"}
                  or not isinstance(binding["etag"], str) or not 1 <= len(binding["etag"]) <= 128
                  or (binding["version_id"] is not None and (
                      not isinstance(binding["version_id"], str) or not 1 <= len(binding["version_id"]) <= 128))
                  or type(binding["size"]) is not int or not 1 <= binding["size"] <= 1048576
                  or not isinstance(binding["sha256"], str)
                  or re.fullmatch("[0-9a-f]{64}", binding["sha256"]) is None):
                raise LifecycleBlocked("Exact retained cloud version/bytes required")
    if PREINTENT_ATTEMPT in postroot and not typed_paths <= set(value["local"]):
        raise LifecycleBlocked("Both sealed and successful safety namespaces must be retained")
    logs = set(value["local"]) & set(HISTORICAL_INSTALL_LOGS)
    if logs and logs != set(HISTORICAL_INSTALL_LOGS):
        raise LifecycleBlocked("Exact paired historical installer evidence required")
    settings = value["settings"]
    if (not isinstance(settings, list) or len(settings) > 64
            or any(not isinstance(name, str)
                   or re.fullmatch("sl-first-settings-[0-9a-f]{32}", name) is None for name in settings)
            or len(set(settings)) != len(settings)):
        raise LifecycleBlocked("Exact retained stopped settings containers required")


def read_bound(client, name, expected=None, *, unlocked=False):
    from azure.core import MatchConditions

    blob = client.get_blob_client(name)
    before = blob.get_blob_properties(timeout=10)
    if type(before.size) is not int or not 1 <= before.size <= 1048576:
        raise LifecycleBlocked("Bounded immutable closure evidence required")
    body = blob.download_blob(offset=0, length=1048577, timeout=10,
                              etag=before.etag, match_condition=MatchConditions.IfNotModified).readall()
    after = blob.get_blob_properties(timeout=10)
    binding = {"etag": before.etag, "version_id": before.version_id, "size": before.size,
               "sha256": hashlib.sha256(body).hexdigest()}
    if (len(body) != before.size or (after.etag, after.version_id, after.size)
            != (before.etag, before.version_id, before.size)
            or (unlocked and (before.lease.status != "unlocked" or after.lease.status != "unlocked"))
            or (expected is not None and binding != expected)):
        raise LifecycleBlocked("Retained exact cloud object changed")
    return body, binding


def verify_bound(client, bindings):
    for name, binding in bindings.items():
        read_bound(client, name, binding, unlocked=True)
    return set(bindings)


def local_binding(path):
    from azure_commission import commissioning_history_digest
    from install_azure_host import root_path

    if path.name not in HISTORICAL_INSTALL_LOGS and path.is_dir():
        return commissioning_history_digest(path)
    root_path(path, mode=0o600)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_local(value):
    validate_history(value)
    if value.get("postroot"):
        from first_session_postroot import verify_retained

        for attempt, checksum in value["postroot"].items():
            verify_retained(attempt, checksum)
    verify_local_bindings(value["local"])


def verify_local_bindings(bindings):
    from missed_first_session import CONTROL

    for name, checksum in bindings.items():
        if local_binding(CONTROL / name) != checksum:
            raise LifecycleBlocked("Retained private derived history changed")


def validate_terminal(document, selection, pending, evidence, now):
    fields = {"schema", "attempt_id", "review_sha", "request_id", "sequence", "script_sha256",
              "script_bytes", "started_at", "completed_at", "exit_code", "evidence_sha256",
              "independently_reviewed", "vm_sha256", "helper_release"}
    from missed_first_session import raw
    script = (guest_script(selection, "qualify") + "\n").encode()
    if (not isinstance(document, dict) or set(document) != fields
            or type(document["schema"]) is not int or document["schema"] != 1
            or document["attempt_id"] != selection["attempt_id"]
            or document["review_sha"] != pending.get("review_sha")
            or document["vm_sha256"] != digest(selection["source_runtime"]["vm_id"])
            or document["helper_release"] != selection["helper_release"]
            or document["request_id"] != pending.get("request_id")
            or not isinstance(document["request_id"], str)
            or re.fullmatch("[0-9a-f]{32}", document["request_id"]) is None
            or type(document["sequence"]) is not int or document["sequence"] < 0
            or document["independently_reviewed"] is not True
            or type(document["exit_code"]) is not int or not 0 <= document["exit_code"] <= 255
            or not isinstance(evidence, bytes) or not 1 <= len(evidence) <= 262144
            or document["evidence_sha256"] != hashlib.sha256(evidence).hexdigest()
            or document["script_bytes"] != len(script)
            or document["script_sha256"] != hashlib.sha256(script).hexdigest()):
        raise LifecycleBlocked("Original completed guest execution and independent root review required")
    started, completed = (aware(datetime.fromisoformat(document[key])) for key in ("started_at", "completed_at"))
    expires = aware(datetime.fromisoformat(selection["expires_at"]))
    if not expires - timedelta(minutes=15) <= started <= completed <= now or now < expires:
        raise LifecycleBlocked("Original terminal execution, not expiry/noop/quiescence, required")
    # Force canonical serializability before any journal or control mutation.
    raw(document)


def require_quiescent_processes():
    from azure_commission import checked_run

    deadline, count = time.monotonic() + 30, 0
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        count += 1
        if count > 4096 or time.monotonic() >= deadline:
            raise LifecycleBlocked("Bounded complete native process observation required")
        try:
            comm = (entry / "comm").read_text().strip()
            with (entry / "cmdline").open("rb") as stream:
                command = stream.read(131073).replace(b"\0", b" ")
        except FileNotFoundError:
            continue
        if len(command) > 131072:
            raise LifecycleBlocked("Bounded complete native command observation required")
        if (comm in {"java", "Xvfb", "xvfb-run", "ibgateway"}
                or any(value in command for value in (
                    b"vibe.trading_bot", b"vibe/trading_bot", b"commission_probe", b"ibgateway", b"ibcalpha",
                    b"/ibc/", b"azure_daily.py", b"azure_commission.py", b"azure_resume.py", b"azure_stop.py",
                    b"--first-session-rollover-qualify", b"--first-session-rollover-adopt",
                    b"--first-session-rollover-release",
                ))):
            raise LifecycleBlocked("Any native broker/trading/probe process excludes closure")
    output = checked_run(["systemctl", "list-units", "--all", "--plain", "--no-legend", "--no-pager"])
    if len(output) > 262144:
        raise LifecycleBlocked("Bounded complete native unit observation required")
    units = {"trading-bot-phase2.service", "trading-bot-phase2-start.timer", "ibc-gateway.service"}
    for line in output.decode().splitlines():
        if not line.strip():
            continue
        name = line.split()[0]
        if name.startswith(("strategy-lab-commission-", "strategy-lab-first-session-")):
            units.add(name)
    for name in sorted(units):
        if len(units) > 256 or time.monotonic() >= deadline:
            raise LifecycleBlocked("Bounded complete native watchdog observation required")
        body = checked_run(["systemctl", "show", name,
                            "--property=LoadState,ActiveState,UnitFileState"], timeout=5).decode()
        properties = dict(line.split("=", 1) for line in body.splitlines() if "=" in line)
        if (properties.get("LoadState") not in {"loaded", "not-found"}
                or properties.get("ActiveState") != "inactive"
                or properties.get("UnitFileState", "") not in {"", "disabled", "masked", "static"}):
            raise LifecycleBlocked("Inactive unscheduled legacy/watchdog units required")


def operator_close(review, ready, control, *, clock=lambda: datetime.now(timezone.utc)):
    """Selected-user only; no ARM POST, replay, deadline extension or new authority."""
    from azure.core import MatchConditions
    from missed_first_session import raw, validate_selection

    selection = review["selection"]
    validate_selection(selection, aware(datetime.fromisoformat(selection["expires_at"])) - timedelta(microseconds=1))
    fields = {"schema", "kind", "attempt_id", "review_sha", "helper_release", "expires_at",
              "intent_sha256", "snapshot_sha256", "control"}
    if (set(ready) != fields or type(ready["schema"]) is not int or ready["schema"] != 1
            or ready["kind"] not in ("expired-derived-before-root", "expired-qualified-aborted-before-adoption")
            or ready["attempt_id"] != selection["attempt_id"] or ready["review_sha"] != digest(review)
            or any(not isinstance(ready[key], str) or re.fullmatch("[0-9a-f]{64}", ready[key]) is None
                   for key in ("intent_sha256", "snapshot_sha256"))
            or re.fullmatch("[0-9a-f]{40}", ready["helper_release"]) is None):
        raise LifecycleBlocked("Exact independently root-reviewed closure selection required")
    existing = history(selection)
    validate_history(existing)
    prefix = "first-session-rollovers/" + selection["attempt_id"]
    before_names = {"owner.json", "controller.json", prefix + ".json", prefix + "/qualify.json"}
    if set(ready["control"]) != before_names:
        raise LifecycleBlocked("Only the exact derived pre-root phase may close")
    expected_owner = selection["source_owner"]
    expected_controller = {"schema": 1, "paused": False, "cost_paused": False,
                           "policy_sha": digest(review["controller_policy"])}
    targets = {"owner.json": expected_owner, "controller.json": expected_controller}
    closure = "first-session-closures/" + selection["attempt_id"] + "/"

    def check():
        now = clock()
        if not (aware(datetime.fromisoformat(selection["expires_at"])) <= now
                < aware(datetime.fromisoformat(ready["expires_at"])) <= now + timedelta(minutes=10)):
            raise LifecycleBlocked("Finite original closure approval expired; never replay")
        return now

    check()
    if {row.name for row in control.list_blobs(timeout=10)} != before_names | set(existing["control"]):
        raise LifecycleBlocked("Any foreign/partial closure excludes another attempt")
    verify_bound(control, existing["control"])
    with ExitStack() as stack:
        leases = {name: stack.enter_context(control.get_blob_client(name).acquire_lease(
            lease_duration=60, timeout=10)) for name in targets}
        before = {name: read_bound(control, name, binding)[0] for name, binding in ready["control"].items()}
        for name, target in targets.items():
            if strict_document(before[name]) != {**target, "paused": True}:
                raise LifecycleBlocked("Exact unused paused original authority required")
        if strict_document(before[prefix + ".json"]) != {
            "schema": 1, "review_sha": digest(review), "source_owner": expected_owner,
        }:
            raise LifecycleBlocked("Original create-only rollover intent differs")
        phase = strict_document(before[prefix + "/qualify.json"])
        if (phase.get("state") != "pending" or phase.get("action") != "qualify"
                or phase.get("review_sha") != digest(review)):
            raise LifecycleBlocked("Only original pending qualification can close")
        check()
        control.get_blob_client(closure + "intent.json").upload_blob(
            raw({"schema": 1, "ready": ready}), overwrite=False, timeout=10)
        for name in targets:
            check()
            control.get_blob_client(closure + name).upload_blob(before[name], overwrite=False, timeout=10)
        after = {}
        for name, target in targets.items():
            check()
            for lease in leases.values():
                lease.renew(timeout=10)
            read_bound(control, name, ready["control"][name])
            check()
            control.get_blob_client(name).upload_blob(
                raw(target), overwrite=True, etag=ready["control"][name]["etag"],
                match_condition=MatchConditions.IfNotModified, lease=leases[name], timeout=10)
            body, binding = read_bound(control, name)
            if strict_document(body) != target:
                raise LifecycleBlocked("Closure CAS uncertain; preserve partial history, no replay")
            after[name] = binding
        completed = {"schema": 1, "ready_sha256": digest(ready), "authority": after,
                     "completed_at": check().isoformat()}
        control.get_blob_client(closure + "completed.json").upload_blob(
            raw(completed), overwrite=False, timeout=10)
        if strict_document(read_bound(control, closure + "completed.json")[0]) != completed:
            raise LifecycleBlocked("Closure completion readback unavailable; no replay")
    return completed


def root_context(path, *, archive=None, unpaused=False, postroot=False):
    import install_azure_host as installation
    import missed_first_session as rollover
    from azure_runtime import read_reviewed_manifest
    from first_session_review import read_input

    now = datetime.now(timezone.utc)
    selected = read_input(path, now, fresh=False)
    policy = rollover.POLICY if archive is None else archive / "retained" / "policy.json"
    installation.root_path(policy, mode=0o600)
    review = read_reviewed_manifest(policy)
    selection = review["selection"]
    rollover.validate_selection(selection, aware(datetime.fromisoformat(selection["expires_at"]))
                                - timedelta(microseconds=1))
    if (any(selected[key] != selection[key] for key in selected if key not in {
        "operator_public_key", "controller_policy_path", "target_acceptance", "exclusive_paper_login_reviewed",
    }) or rollover.acceptance_template(selected["target_acceptance"]) != {
        key: rollover.acceptance_template(selection["target_settings"]["broker"]["observed_cad_acceptance"])[key]
        for key in ("session_date", "accepted_at", "expires_at")
    } or selected["controller_policy_path"] != review["controller_policy_path"]):
        raise LifecycleBlocked("Original versioned input and derived selection differ")
    original_input = rollover.CONTROL / ("review-" + selected["attempt_id"]) / "input.json"
    installation.root_path(original_input, mode=0o600)
    if read_reviewed_manifest(original_input) != selected:
        raise LifecycleBlocked("Original saved derivation input changed")
    if now < aware(datetime.fromisoformat(selection["expires_at"])):
        raise LifecycleBlocked("Only an expired original attempt can close")
    local = dict(history(selection)["local"])
    names = {"review-" + selection["attempt_id"],
             "prepared-" + selection["helper_release"] + ".json",
             "preparing-" + selection["helper_release"] + ".json"}
    optional = "failed-pre-root-quiescence-" + selection["attempt_id"] + ".json"
    if os.path.lexists(rollover.CONTROL / optional):
        names.add(optional)
    logs = {name for name in HISTORICAL_INSTALL_LOGS
            if name not in local and os.path.lexists(rollover.CONTROL / name)}
    if logs:
        if (selection["helper_release"] != HISTORICAL_INSTALL_RELEASE
                or logs != set(HISTORICAL_INSTALL_LOGS)):
            raise LifecycleBlocked("Only the exact paired historical975e installer logs may be enrolled")
        names.update(logs)
    for name in names:
        local[name] = local_binding(rollover.CONTROL / name)
    prepared = read_reviewed_manifest(rollover.CONTROL / ("prepared-" + selection["helper_release"] + ".json"))
    if (prepared != {"schema": 2, "review_sha": digest(review),
                     "tree_sha256": installation.tree_digest(installation.RELEASES / selection["helper_release"])}
            or read_reviewed_manifest(rollover.CONTROL / ("preparing-" + selection["helper_release"] + ".json"))
            != {"schema": 1, "review_sha": digest(review)}):
        raise LifecycleBlocked("Exact original installed sidecar/preparation required")
    abort = rollover.ABORT if archive is None else archive / "retained" / "abort"
    installation.root_path(abort, mode=0o755)
    expected_abort = installation.wrapper(installation.RELEASES / selection["helper_release"]).replace(
        "/launcher.py\n", "/launcher.py --first-session-rollover-abort\n").encode()
    if abort.read_bytes() != expected_abort:
        raise LifecycleBlocked("Exact original installed sidecar abort required")
    if archive is not None and (os.path.lexists(rollover.POLICY) or os.path.lexists(rollover.ABORT)):
        raise LifecycleBlocked("Archived fixed selections must not be recreated")
    directory = rollover.CONTROL / selection["attempt_id"]
    root = Path(selection["source_owner"]["first_install"]["data_root"])
    if not postroot and (os.path.lexists(directory) or os.path.lexists(root / "first-session-rollovers")
            or any(os.path.lexists(value) for value in (rollover.HYDRATION, rollover.APPROVAL))
            or installation.host_activation_required()
            or any(os.path.lexists(rollover.DAILY.parent / (prefix + selection["attempt_id"] + suffix))
                   for prefix, suffix in (("credentials-rollover-", ".json"), ("azure-rollover-", ".json")))):
        raise LifecycleBlocked("Any root qualification/hydration/workspace excludes pre-root closure")
    prefix = "first-session-rollovers/" + selection["attempt_id"]
    control = set(history(selection)["control"]) | {
        "owner.json", "controller.json", prefix + ".json", prefix + "/qualify.json",
    }
    if unpaused:
        control.update("first-session-closures/" + selection["attempt_id"] + "/" + name + ".json"
                       for name in ("intent", "owner", "controller", "completed"))
    receipts = dict(history(selection)["receipts"])
    from azure.storage.blob import ContainerClient
    from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity

    with ExitStack() as stack:
        clients = {name: stack.enter_context(ContainerClient(
            account_url=f"https://{selection['source_runtime']['storage']}.blob.core.windows.net",
            container_name=name, credential=StorageManagedIdentity(), retry_total=0,
            connection_timeout=5, read_timeout=10, logging_enable=False, use_env_settings=False,
        )) for name in ("control", "receipts", "backups")}
        artifact = "first-session-reviews/" + selection["attempt_id"] + ".encrypted.json"
        _, receipts[artifact] = read_bound(clients["receipts"], artifact)
        candidate = rollover.Rollover(
            review, None, clients["control"], clients["receipts"], clients["backups"],
            clock=lambda: aware(datetime.fromisoformat(selection["expires_at"])) - timedelta(microseconds=1))
        candidate.documents()
        pending = strict_document(read_bound(clients["control"], prefix + "/qualify.json")[0])
        if (strict_document(read_bound(clients["control"], prefix + ".json")[0]) != {
                "schema": 1, "review_sha": digest(review), "source_owner": selection["source_owner"],
            } or pending.get("schema") != 1 or pending.get("review_sha") != digest(review)
                or pending.get("action") != "qualify" or pending.get("state") != "pending"):
            raise LifecycleBlocked("Exact preserved pending original qualification required")
        verify_bound(clients["control"], history(selection)["control"])
        verify_bound(clients["receipts"], history(selection)["receipts"])
    context = {"review": review, "local": local, "control": control, "receipts": receipts,
               "pending": pending, "archived": archive is not None, "unpaused": unpaused}
    if postroot:
        from first_session_postroot import original_state

        context.update(original_state(context, archive=archive))
    return context


def root_snapshot(path, release, context):
    from first_session_review import retirement_snapshot

    require_quiescent_processes()
    snapshot = retirement_snapshot(path, release, datetime.now(timezone.utc), derived=context)
    if (snapshot["files"] != context["review"]["files"]
            or snapshot["trees"] != context["review"]["trees"]):
        raise LifecycleBlocked("Original full root review bytes/trees changed")
    if context.get("postroot"):
        from first_session_postroot import private_state, read, require_unactivated, verify_installation

        snapshot["postroot"] = private_state(context)
        prior = history(context["review"]["selection"])
        verify_local(prior)
        safety = context["safety_directory"]
        if safety.name in context["local"]:
            # Do not issue a ready packet from a tree checked only before the remote reads.
            authority = read(safety / "authorization.json")
            if authority["helper_release"] != release:
                raise LifecycleBlocked("Closure requires the exact retirement observation release")
            verify_installation(safety, authority)
        # Current qualification evidence isn't in the prior closed history yet.
        verify_local_bindings({name: value for name, value in context["local"].items()
                               if name not in prior["local"]})
        require_unactivated()
    else:
        verify_local({**history(context["review"]["selection"]), "local": context["local"]})
    snapshot["derived_local"] = dict(context["local"])
    return snapshot


def root_close(path, release, *, observe=False, finalize=False, postroot=False):
    import fcntl
    import install_azure_host as installation
    import missed_first_session as rollover
    from azure_runtime import read_reviewed_manifest
    from first_session_review import preparation_lock, read_input

    installation.check_host(release)
    descriptor = os.open(installation.RELEASES.parent / "install.lock",
                         os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        installation.root_path(installation.RELEASES.parent / "install.lock", mode=0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with preparation_lock():
            now = datetime.now(timezone.utc)
            selected = read_input(path, now, fresh=False)
            directory = rollover.CONTROL / "retirements" / selected["attempt_id"]
            if postroot and not finalize and os.path.lexists(directory):
                raise LifecycleBlocked("Original qualified closure intent exists; no replay")
            context = root_context(path, archive=directory if finalize else None, unpaused=finalize, postroot=postroot)
            snapshot = root_snapshot(path, release, context)
            if observe:
                rollover.verify_retirement_link(selected)
                return {"schema": 1, "snapshot_sha256": digest(snapshot),
                        "review_sha": digest(context["review"])}
            if finalize:
                return finalize_root(path, release, directory, context, snapshot)
            rollover.verify_retirement_link(selected)
            approval_path = path.parent / (
                "azure-first-session-qualified-closure-review.json" if postroot
                else "azure-first-session-derived-closure-review.json")
            installation.root_path(approval_path, mode=0o600)
            approval = read_reviewed_manifest(approval_path)
            approval_fields = {"schema", "attempt_id", "helper_release", "expires_at", "snapshot_sha256", "terminal"}
            if postroot:
                approval_fields.add("safety_review")
            if (set(approval) != approval_fields
                    or type(approval["schema"]) is not int or approval["schema"] != 1
                    or approval["attempt_id"] != selected["attempt_id"]
                    or approval["helper_release"] != release or approval["snapshot_sha256"] != digest(snapshot)
                    or not now < aware(datetime.fromisoformat(approval["expires_at"])) <= now + timedelta(minutes=10)):
                raise LifecycleBlocked("Fresh independently root-reviewed exact derived closure required")
            evidence_path = path.parent / (("azure-first-session-qualified-closure-evidence-" if postroot
                                           else "azure-first-session-derived-closure-evidence-")
                                           + selected["attempt_id"] + ".bin")
            installation.root_path(evidence_path, mode=0o600)
            if not 1 <= evidence_path.stat().st_size <= 262144:
                raise LifecycleBlocked("Bounded original terminal evidence required")
            evidence = evidence_path.read_bytes()
            validate_terminal(approval["terminal"], context["review"]["selection"],
                              context["pending"], evidence, now)
            if postroot:
                from first_session_postroot import approve_retirement

                deadline = approve_retirement(context, approval["terminal"], evidence, now, approval["safety_review"])
                if aware(datetime.fromisoformat(approval["expires_at"])) > deadline:
                    raise LifecycleBlocked("Closure approval outlives the finite retirement safety evidence")
            before = root_snapshot(path, release, context)
            if before != snapshot:
                raise LifecycleBlocked("Derived host changed before closure intent")
            now = datetime.now(timezone.utc)
            if now >= aware(datetime.fromisoformat(approval["expires_at"])):
                raise LifecycleBlocked("Closure approval expired before intent; no mutation")
            directory.mkdir(mode=0o700)
            installation.sync_directory(directory.parent)
            create_once(directory / "input.json", path.read_bytes())
            create_once(directory / "failure-evidence.bin", evidence)
            intent = {"schema": 3 if postroot else 2, "review": approval, "input_sha256": snapshot["input_sha256"],
                      "snapshot": snapshot, "started_at": now.isoformat()}
            create_once(directory / "intent.json", rollover.raw(intent))
            retained = directory / "retained"
            retained.mkdir(mode=0o700)
            installation.sync_directory(directory)
            selectors = [(rollover.POLICY, retained / "policy.json"), (rollover.ABORT, retained / "abort")]
            if postroot:
                selectors.append((rollover.HYDRATION, retained / "hydration.json"))
            for source, target in selectors:
                if os.path.lexists(target):
                    raise LifecycleBlocked("Closure archive already exists; no replay")
                source.rename(target)
                installation.sync_directory(source.parent)
                installation.sync_directory(target.parent)
            archived = root_context(path, archive=directory, postroot=postroot)
            if root_snapshot(path, release, archived) != snapshot:
                raise LifecycleBlocked("Derived archive changed; preserve sticky partial closure")
            ready = {"schema": 1, "kind": (
                         "expired-qualified-aborted-before-adoption" if postroot else "expired-derived-before-root"),
                     "attempt_id": selected["attempt_id"],
                     "review_sha": digest(context["review"]), "helper_release": release,
                     "expires_at": approval["expires_at"], "intent_sha256": digest(intent),
                     "snapshot_sha256": digest(snapshot),
                     "control": {name: snapshot["cloud_bindings"][name] for name in (
                         "owner.json", "controller.json", "first-session-rollovers/" + selected["attempt_id"] + ".json",
                         "first-session-rollovers/" + selected["attempt_id"] + "/qualify.json")}}
            if datetime.now(timezone.utc) >= aware(datetime.fromisoformat(ready["expires_at"])):
                raise LifecycleBlocked("Closure approval expired during archive; no replay")
            create_once(directory / "ready.json", rollover.raw(ready))
            return ready
    finally:
        os.close(descriptor)


def finalize_root(path, release, directory, context, snapshot):
    from azure.storage.blob import ContainerClient
    from azure_runtime import read_reviewed_manifest
    from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity
    from missed_first_session import raw, retirement_history

    intent, ready = (read_reviewed_manifest(directory / name) for name in ("intent.json", "ready.json"))
    now = datetime.now(timezone.utc)
    if (ready["helper_release"] != release or ready["intent_sha256"] != digest(intent)
            or ready["snapshot_sha256"] != digest(intent["snapshot"])
            or not aware(datetime.fromisoformat(intent["started_at"])) <= now
            < aware(datetime.fromisoformat(ready["expires_at"]))):
        raise LifecycleBlocked("Exact finite archived closure required; no deadline extension")
    review, selection = context["review"], context["review"]["selection"]
    validate_terminal(intent["review"]["terminal"], selection, context["pending"],
                      (directory / "failure-evidence.bin").read_bytes(), now)
    prefix = "first-session-closures/" + selection["attempt_id"] + "/"
    with ContainerClient(
        account_url=f"https://{selection['source_runtime']['storage']}.blob.core.windows.net",
        container_name="control", credential=StorageManagedIdentity(), retry_total=0,
        connection_timeout=5, read_timeout=10, logging_enable=False, use_env_settings=False,
    ) as client:
        if strict_document(read_bound(client, prefix + "intent.json")[0]) != {"schema": 1, "ready": ready}:
            raise LifecycleBlocked("Exact selected-user closure intent required")
        for name in ("owner.json", "controller.json"):
            body, _ = read_bound(client, prefix + name)
            if hashlib.sha256(body).hexdigest() != ready["control"][name]["sha256"]:
                raise LifecycleBlocked("Original paused authority bytes were not retained")
        completed = strict_document(read_bound(client, prefix + "completed.json")[0])
        if (set(completed) != {"schema", "ready_sha256", "authority", "completed_at"}
                or type(completed["schema"]) is not int or completed["schema"] != 1
                or completed["ready_sha256"] != digest(ready)
                or set(completed["authority"]) != {"owner.json", "controller.json"}
                or not aware(datetime.fromisoformat(intent["started_at"]))
                <= aware(datetime.fromisoformat(completed["completed_at"])) <= now):
            raise LifecycleBlocked("Exact completed selected-user closure required")
        verify_bound(client, completed["authority"])
    baseline = intent["snapshot"]
    if ({key: value for key, value in snapshot.items() if key not in {"cloud_bindings", "authority_metadata"}}
            != {key: value for key, value in baseline.items() if key not in {"cloud_bindings", "authority_metadata"}}):
        raise LifecycleBlocked("Original host/input/history changed after closure intent")
    for name, binding in baseline["cloud_bindings"].items():
        if name not in {"owner.json", "controller.json"} and snapshot["cloud_bindings"][name] != binding:
            raise LifecycleBlocked("Original pending cloud evidence changed")
    postroot = bool(context.get("postroot"))
    if postroot:
        from first_session_postroot import approve_retirement

        deadline = approve_retirement(
            context, intent["review"]["terminal"], (directory / "failure-evidence.bin").read_bytes(),
            now, intent["review"]["safety_review"],
        )
        if aware(datetime.fromisoformat(ready["expires_at"])) > deadline:
            raise LifecycleBlocked("Closure approval outlives the finite retirement safety evidence")
    retained = {
        "control": {name: binding for name, binding in snapshot["cloud_bindings"].items()
                    if name not in {"owner.json", "controller.json"}},
        "receipts": context["receipts"], "local": context["local"],
        "settings": sorted(set(history(selection)["settings"]) | {"sl-first-settings-" + selection["attempt_id"]}),
    }
    if postroot:
        retained["postroot"] = {selection["attempt_id"]: digest(snapshot["postroot"])}
    validate_history(retained)
    if root_snapshot(path, release, root_context(
        path, archive=directory, unpaused=True, postroot=postroot,
    )) != snapshot:
        raise LifecycleBlocked("Original host or cloud history changed before closure commit")
    now = datetime.now(timezone.utc)
    if now >= aware(datetime.fromisoformat(ready["expires_at"])):
        raise LifecycleBlocked("Closure approval expired before commit; retain partial history")
    snapshot["history"] = retained
    create_once(directory / "closed.json", raw({
        "schema": 3 if postroot else 2, "intent_sha256": digest(intent),
        "closed_at": now.isoformat(), "snapshot": snapshot,
    }))
    head, _ = retirement_history()
    return {"schema": 1, "retired_head": head, "history": retained}


def read_closed(path):
    """Validate schema2 without treating a retained pending phase as replayable."""
    from azure_runtime import read_reviewed_manifest
    from install_azure_host import root_path
    from missed_first_session import CONTROL, validate_preparation
    from install_azure_host import RELEASES, wrapper

    if read_reviewed_manifest(path / "intent.json").get("schema") == 3:
        from first_session_postroot import read_closed as read_postroot_closed

        return read_postroot_closed(path)
    expected = {"input.json", "failure-evidence.bin", "intent.json", "ready.json", "retained", "closed.json"}
    if {entry.name for entry in path.iterdir()} != expected:
        raise LifecycleBlocked("Partial derived closure; no successor or replay")
    for name in expected - {"retained"}:
        root_path(path / name, mode=0o600)
    root_path(path / "retained", directory=True, mode=0o700)
    if {entry.name for entry in (path / "retained").iterdir()} != {"policy.json", "abort"}:
        raise LifecycleBlocked("Exact original policy/abort archive required")
    root_path(path / "retained" / "policy.json", mode=0o600)
    root_path(path / "retained" / "abort", mode=0o755)
    original, intent, ready, closed = (read_reviewed_manifest(path / name) for name in (
        "input.json", "intent.json", "ready.json", "closed.json"))
    review = read_reviewed_manifest(path / "retained" / "policy.json")
    if (path / "retained" / "abort").read_bytes() != wrapper(RELEASES / review["selection"]["helper_release"]).replace(
        "/launcher.py\n", "/launcher.py --first-session-rollover-abort\n").encode():
        raise LifecycleBlocked("Retained original sidecar abort changed")
    if (set(intent) != {"schema", "review", "input_sha256", "snapshot", "started_at"}
            or type(intent["schema"]) is not int or intent["schema"] != 2 or original["attempt_id"] != path.name
            or intent["input_sha256"] != hashlib.sha256((path / "input.json").read_bytes()).hexdigest()
            or set(closed) != {"schema", "intent_sha256", "closed_at", "snapshot"}
            or type(closed["schema"]) is not int or closed["schema"] != 2
            or closed["intent_sha256"] != digest(intent)
            or ready["intent_sha256"] != digest(intent) or ready["review_sha"] != digest(review)
            or ready["snapshot_sha256"] != digest(intent["snapshot"])
            or intent["review"]["snapshot_sha256"] != digest(intent["snapshot"])
            or intent["review"]["attempt_id"] != path.name
            or intent["snapshot"]["input_sha256"] != intent["input_sha256"]
            or intent["snapshot"]["release"] != intent["review"]["helper_release"]
            or intent["snapshot"].get("derived_local") != closed["snapshot"]["history"]["local"]
            or closed["snapshot"].get("derived_local") != closed["snapshot"]["history"]["local"]
            or closed["snapshot"]["history"]["local"] != {
                name: local_binding(CONTROL / name)
                for name in closed["snapshot"]["history"]["local"]
            }):
        raise LifecycleBlocked("Authenticated original derived closure changed")
    started = aware(datetime.fromisoformat(intent["started_at"]))
    expires = aware(datetime.fromisoformat(intent["review"]["expires_at"]))
    closed_at = aware(datetime.fromisoformat(closed["closed_at"]))
    if (not aware(datetime.fromisoformat(original["expires_at"])) <= started <= closed_at < expires
            or not started < expires <= started + timedelta(minutes=10)):
        raise LifecycleBlocked("Exact finite historical derived closure required")
    pending = {"request_id": intent["review"]["terminal"]["request_id"], "review_sha": digest(review)}
    validate_terminal(intent["review"]["terminal"], review["selection"], pending,
                      (path / "failure-evidence.bin").read_bytes(), closed_at)
    validate_preparation(original.get("preparation"))
    validate_history(closed["snapshot"]["history"])
    checksum = digest({"input_sha256": intent["input_sha256"], "intent": intent, "closed": closed})
    return checksum, {"input": original, "intent": intent, "snapshot": closed["snapshot"]}
