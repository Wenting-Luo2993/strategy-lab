"""Finite retirement of one qualified, aborted, never-adopted first session."""

import copy
import hashlib
import json
import os
import re
import stat
import time
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path

from docker_identity import gateway_image_ids, verify_gateway_image
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, aware, digest
from vibe.trading_bot.core.first_install import create_once
from vibe.trading_bot.core.shutdown_receipt import strict_document

AUTHORIZATION = Path("/etc/strategy-lab/azure-first-session-retirement-safety.json")
ABORT = Path("/usr/local/sbin/strategy-lab-retirement-safety-abort")
KIND = "expired-qualified-aborted-before-adoption"
PURPOSE = "retirement_safety_readonly_no_admission"

# Only the attested d433 failure preceded observation intent. Its selectors
# and installed release stay in place; no other partial attempt can advance.
PREINTENT_ATTEMPT = "e96c51b597bb484f8911f79712b3e960"
PREINTENT_AUTHORITY_SHA256 = "87bd646cdddd16ec4aae664fa43247eefbdb411d1bc4dadb8cbfecacfb733e14"
PREINTENT_ABORT_SHA256 = "eb352ced02bfe09b63104f778fc3bf40522f11a99e002d251d3ed5b9226e12f0"


def safety_directory(attempt):
    from missed_first_session import CONTROL

    prefix = "safety-successor-" if attempt == PREINTENT_ATTEMPT else "safety-"
    return CONTROL / (prefix + attempt)


def authorization_path(attempt):
    if attempt == PREINTENT_ATTEMPT:
        return AUTHORIZATION.with_name("azure-first-session-retirement-successor.json")
    return AUTHORIZATION


def abort_path(attempt):
    if attempt == PREINTENT_ATTEMPT:
        return ABORT.with_name("strategy-lab-retirement-successor-abort")
    return ABORT


def selected_authority(*, successor):
    path = authorization_path(PREINTENT_ATTEMPT) if successor else AUTHORIZATION
    value = read(path)
    if path != authorization_path(value.get("attempt_id")):
        raise LifecycleBlocked("Retirement authority does not match its fixed selector")
    return value


def abort_argument(attempt):
    if attempt == PREINTENT_ATTEMPT:
        return "--first-session-retirement-successor-abort"
    return "--first-session-retirement-abort"


def abort_body(release, attempt):
    from install_azure_host import RELEASES, wrapper

    return wrapper(RELEASES / release).replace(
        "/launcher.py\n", f"/launcher.py {abort_argument(attempt)}\n").encode()


def read(path, mode=0o600):
    from azure_runtime import read_reviewed_manifest
    from install_azure_host import root_path

    root_path(path, mode=mode)
    return read_reviewed_manifest(path)


def binding(path, *, owner=0, group=None, mode=0o600, max_bytes=1048576):
    before = path.lstat()
    if (path.resolve() != path or not stat.S_ISREG(before.st_mode) or before.st_uid != owner
            or before.st_gid != (owner if group is None else group)
            or stat.S_IMODE(before.st_mode) != mode or before.st_nlink != 1
            or not 0 <= before.st_size <= max_bytes):
        raise LifecycleBlocked("Exact private regular file ownership/type/size required")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        body = stream.read(max_bytes + 1)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    if any((row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns)
           != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
           for row in (opened, after, current)) or len(body) != before.st_size:
        raise LifecycleBlocked("Private file changed during observation")
    return {"size": len(body), "sha256": hashlib.sha256(body).hexdigest(),
            "uid": before.st_uid, "gid": before.st_gid, "mode": stat.S_IMODE(before.st_mode)}


def retained_account_replay(path, device):
    """Bind the private offline diagnostic's complete or interrupted producer layout."""
    deadline = time.monotonic() + 30

    def observe():
        rows, identities, total = {}, {}, 0

        def metadata(entry):
            if time.monotonic() >= deadline:
                raise LifecycleBlocked("Retained account replay observation timed out")
            row = entry.lstat()
            if (entry.resolve() != entry or row.st_dev != device
                    or (row.st_uid, row.st_gid) != (1000, 1000)):
                raise LifecycleBlocked("Literal private retained account replay required")
            key = entry.relative_to(path).as_posix()
            identities[key] = (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns,
                               row.st_ctime_ns, row.st_mode, row.st_uid, row.st_gid, row.st_nlink)
            return key, row

        def directory(entry):
            key, row = metadata(entry)
            if not stat.S_ISDIR(row.st_mode) or stat.S_IMODE(row.st_mode) != 0o700:
                raise LifecycleBlocked("Private retained account replay directory required")
            names = []
            for child in entry.iterdir():
                if len(names) >= 64 or time.monotonic() >= deadline:
                    raise LifecycleBlocked("Retained account replay directory exceeds its observation bound")
                names.append(child.name)
            names.sort()
            rows[key] = {"directory": True, "entries": names, "uid": 1000, "gid": 1000, "mode": 0o700}
            return names

        releases = directory(path)
        if len(releases) > 64 or any(re.fullmatch("[0-9a-f]{40}", name) is None for name in releases):
            raise LifecycleBlocked("Bounded release-qualified retained account replay required")
        for release in releases:
            phases = directory(path / release)
            if set(phases) - {"initial"}:
                raise LifecycleBlocked("Unknown retained account replay phase")
            for phase in phases:
                initial = path / release / phase
                names = directory(initial)
                if (set(names) - {"account-capture.json", "expected.json"}
                        or ("expected.json" in names and "account-capture.json" not in names)):
                    raise LifecycleBlocked("Unknown retained account replay files")
                for name in names:
                    entry = initial / name
                    key, _ = metadata(entry)
                    rows[key] = binding(entry, owner=1000, max_bytes=2 * 1024 * 1024)
                    total += rows[key]["size"]
                    if total > 16 * 1024 * 1024:
                        raise LifecycleBlocked("Retained account replay exceeds its private observation bound")
        return rows, identities

    before = observe()
    if observe() != before:
        raise LifecycleBlocked("Retained account replay changed during observation")
    return digest(before[0])


def credential_state(root, deploy):
    """Observe actual selection without fetching, hydrating or restoring anything."""
    runtime = root / "runtime"
    runtime_info = runtime.lstat()
    if (runtime.resolve() != runtime or not stat.S_ISDIR(runtime_info.st_mode)
            or (runtime_info.st_uid, runtime_info.st_gid) != (1000, 1000)):
        raise LifecycleBlocked("Literal UID1000:GID1000 runtime directory required")
    mode = stat.S_IMODE(runtime_info.st_mode)
    if mode & 0o700 != 0o700 or mode & 0o7022:
        raise LifecycleBlocked("Runtime requires owner rwx without special or group/world write bits")
    names = {p.name for p in runtime.iterdir()}
    if not {"credentials", ".hydration.lock"} <= names or names - {
        "credentials", ".hydration.lock", "account-replay",
    }:
        raise LifecycleBlocked("Missing or unexpected runtime credential namespace entries")
    retained = {}
    if "account-replay" in names:
        retained["retained_runtime"] = {
            "account-replay": retained_account_replay(runtime / "account-replay", runtime_info.st_dev),
        }
    lock = binding(runtime / ".hydration.lock", owner=1000)
    if lock["size"] != 0:
        raise LifecycleBlocked("Original empty credential hydration lock required")
    generations = root / "runtime" / "credentials"
    row = generations.lstat()
    if (generations.resolve() != generations or not stat.S_ISDIR(row.st_mode)
            or (row.st_uid, row.st_gid) != (1000, 1000) or stat.S_IMODE(row.st_mode) != 0o700):
        raise LifecycleBlocked("Original private credential generations required")
    link = deploy / "secrets"
    if not link.is_symlink() or (link.lstat().st_uid, link.lstat().st_gid) != (1000, 1000):
        raise LifecycleBlocked("Actual UID1000 credential selection required")
    selected = os.readlink(link)
    if Path(selected).parent != generations or re.fullmatch("generation-[0-9a-f]{32}", Path(selected).name) is None:
        raise LifecycleBlocked("Literal unaliased credential generation selection required")
    rows = {}
    for path in generations.iterdir():
        info = path.lstat()
        bootstrap = path.name == "initial-empty"
        if (len(rows) >= 64 or (not bootstrap and re.fullmatch("generation-[0-9a-f]{32}", path.name) is None)
                or path.resolve() != path or not stat.S_ISDIR(info.st_mode)
                or (info.st_uid, info.st_gid) != (1000, 1000) or stat.S_IMODE(info.st_mode) != 0o700
                or {p.name for p in path.iterdir()} != (
                    set() if bootstrap else {"trading-bot.env", "ib-gateway.env", "tws_password"})):
            raise LifecycleBlocked("Unknown or partial credential generation cannot be retired")
        if bootstrap:
            nonempty = any(path.iterdir())
            after = path.lstat()
            fields = ("st_dev", "st_ino", "st_mode", "st_uid", "st_gid", "st_size", "st_mtime_ns", "st_ctime_ns")
            if (info.st_dev != runtime_info.st_dev or nonempty
                    or tuple(getattr(after, key) for key in fields) != tuple(getattr(info, key) for key in fields)):
                raise LifecycleBlocked("Empty private bootstrap credential directory changed")
            rows[path.name] = {}
            continue
        rows[path.name] = {name: binding(path / name, owner=1000, mode=(
            0o400 if name == "tws_password" else 0o600
        )) for name in ("trading-bot.env", "ib-gateway.env", "tws_password")}
    if Path(selected).name not in rows or os.readlink(link) != selected:
        raise LifecycleBlocked("Selected literal generation changed")
    return {"runtime": {"uid": runtime_info.st_uid, "gid": runtime_info.st_gid, "mode": mode},
            "selected": selected, "generations": rows, "lock": lock, **retained}


def stopped(host):
    from docker_identity import canonical_container_inspect

    names = host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines()
    if len(names) != len(set(names)) or len(names) > 256 or host.run(["ps", "-q"]).strip():
        raise LifecycleBlocked("Complete stopped container inventory required")
    result = {}
    for name in names:
        row = strict_document(canonical_container_inspect(host.inspect(name)))
        if row["restart"] != "no" or any(row["state"].get(key) is not False
                                        for key in ("Running", "Restarting", "Dead", "OOMKilled")):
            raise LifecycleBlocked("Any running/restarting/dead container excludes retirement")
        result[name] = row
    return result


def require_unactivated():
    import install_azure_host as installation
    import missed_first_session as rollover

    # A newer installed observer is not the daily launcher. The retirement
    # snapshot independently authenticates the frozen daily wrapper and policy.
    if (installation.host_activation_started() or any(os.path.lexists(path) for path in (
            rollover.APPROVAL, rollover.BOOTSTRAP, installation.HOST_ACTIVATION_REVIEW,
            installation.HOST_ACTIVATION.with_suffix(".new"),
    ))):
        raise LifecycleBlocked("Any adoption/activation excludes finite retirement")


def verify_installation(directory, authority):
    from install_azure_host import RELEASES, root_path, tree_digest

    root_path(directory, directory=True, mode=0o700)
    markers = (directory / "installing.json", directory / "installed.json")
    before = {path.name: binding(path) for path in markers}
    installing, installed = (read(path) for path in markers)
    release = authority["helper_release"]
    checksum = digest(authority)
    if (re.fullmatch("[0-9a-f]{40}", release) is None
            or type(installing.get("schema")) is not int or type(installed.get("schema")) is not int
            or installing != {"schema": 1, "authorization_sha256": checksum,
                              "snapshot_sha256": authority["snapshot_sha256"]}
            or installed != {"schema": 1, "authorization_sha256": checksum,
                             "tree_sha256": tree_digest(RELEASES / release)}
            or any(binding(path) != before[path.name] for path in markers)):
        raise LifecycleBlocked("Retirement sidecar installation differs from its authorized snapshot or tree")
    return digest(before)


def retained_preintent(attempt):
    import install_azure_host as installation
    import missed_first_session as rollover
    from azure_commission import commissioning_history_digest

    if attempt != PREINTENT_ATTEMPT:
        return {}
    previous = read(AUTHORIZATION)
    directory = rollover.CONTROL / ("safety-" + attempt)
    installation.root_path(directory, directory=True, mode=0o700)
    if (digest(previous) != PREINTENT_AUTHORITY_SHA256 or previous["attempt_id"] != attempt
            or previous["purpose"] != PURPOSE
            or aware(datetime.fromisoformat(previous["expires_at"])) > datetime.now(timezone.utc)
            or {p.name for p in directory.iterdir()} != {"installing.json", "installed.json"}):
        raise LifecycleBlocked("Exact expired pre-intent retirement installation required")
    verify_installation(directory, previous)
    evidence = AUTHORIZATION.with_name("azure-first-session-retirement-terminal-" + attempt + ".bin")
    terminal = binding(evidence, max_bytes=262144)
    abort = binding(ABORT, mode=0o755)
    if (abort["sha256"] != PREINTENT_ABORT_SHA256
            or terminal["sha256"] != previous["terminal_evidence_sha256"]):
        raise LifecycleBlocked("Retained pre-intent sidecar or original terminal changed")
    return {"preintent": {"installation": commissioning_history_digest(directory),
                          "authority": binding(AUTHORIZATION), "abort": abort, "terminal": terminal}}


def original_state(context, *, archive=None):
    import azure_commission as commission
    import install_azure_host as installation
    import missed_first_session as rollover
    from azure_stop import DockerHost
    from docker_identity import canonical_container_inspect

    review, selection = context["review"], context["review"]["selection"]
    attempt = selection["attempt_id"]
    if selection.get("preparation", {}).get("history", {}).get("postroot"):
        raise LifecycleBlocked("A second postqualification retirement is unsupported")
    directory = rollover.CONTROL / attempt
    if {p.name for p in directory.iterdir()} != {"intent.json", "paused.json", "qualified.json", "commission"}:
        raise LifecycleBlocked("Only qualified paused never-adopted root state may retire")
    intent = rollover.read_root_intent(directory / "intent.json", review_sha=digest(review))
    qualified = read(directory / "qualified.json")
    if (intent != {"schema": 1, "review": review, "originals": {
            name: Path(name).read_bytes().decode("utf-8") for name in review["files"]}}
            or read(directory / "paused.json") != {"schema": 1, "no_automatic_resume": True}
            or set(qualified) != {"schema", "evidence_sha"} or qualified["schema"] != 1):
        raise LifecycleBlocked("Exact original root qualification intent/evidence required")
    root = Path(selection["source_owner"]["first_install"]["data_root"])
    workspace = root / "first-session-rollovers"
    if {p.name for p in workspace.iterdir()} != {attempt}:
        raise LifecycleBlocked("Foreign or partial postqualification workspace")
    proof = read(workspace / attempt / "gateway-restore-evidence.json")
    credentials = rollover.DAILY.with_name("credentials-rollover-" + attempt + ".json")
    if read(credentials, 0o640) != review["target_credentials"] or credentials.stat().st_gid != 1000:
        raise LifecycleBlocked("Original target credential metadata changed")
    hydration = rollover.HYDRATION if archive is None else archive / "retained" / "hydration.json"
    if read(hydration, 0o640) != {
        "schema": 1, "data_root": str(root), "data_uuid": selection["source_runtime"]["data_uuid"],
        "credentials_manifest": str(credentials),
    } or hydration.stat().st_gid != 1000:
        raise LifecycleBlocked("Actual target hydration selection required")
    require_unactivated()
    control = directory / "commission"
    installation.root_path(control, directory=True, mode=0o700)
    if {p.name for p in control.iterdir()} != {"active.json", "aborted.json", "lifecycle.lock"}:
        raise LifecycleBlocked("Exact original completed native abort journal required")
    if binding(control / "lifecycle.lock")["size"] != 0:
        raise LifecycleBlocked("Original empty commissioning lifecycle lock required")
    active = read(control / "active.json")
    if (read(control / "aborted.json") != {"schema": 1, "automatic_resume": False}
            or set(active) != {"schema", "attempt_id", "data_root", "data_uuid", "containers",
                               "expires_at", "supervisor_pid", "supervisor_boot_id"}
            or active.get("schema") != 1 or active.get("attempt_id") != attempt
            or type(active["supervisor_pid"]) is not int or active["supervisor_pid"] <= 1
            or any(active.get(key) != review["commission"][key]
                   for key in ("data_root", "data_uuid", "expires_at"))
            or (active.get("supervisor_boot_id") == Path("/proc/sys/kernel/random/boot_id").read_text().strip()
                and Path("/proc/" + str(active.get("supervisor_pid"))).exists())
            or qualified["evidence_sha"] != digest(proof)
            or proof["runtime_policy"] != selection["target_runtime"]):
        raise LifecycleBlocked("Original terminal qualification/abort identity differs")
    commission.validate_stateless_evidence(proof, selection["target_runtime"], review["target_credentials"],
                                          proof["gateway_config_sha"], {
        "gateway_image_sha": proof["image_sha"], "gateway_restore_evidence_sha": digest(proof),
    })
    host = DockerHost(commission.DEPLOY, time.monotonic() + 90)
    containers = stopped(host)
    originals = {name: strict_document(canonical_container_inspect(row))
                 for name, row in review["containers"].items()}
    if any(containers.get(name) != row for name, row in originals.items()):
        raise LifecycleBlocked("Every original reviewed complete container must remain unchanged")
    entries = active.get("containers")
    expected = [f"sl-commission-{attempt}-{phase}-{service}"
                for phase in ("initial", "restored") for service in ("gateway", "probe")]
    if not isinstance(entries, list) or [row.get("name") for row in entries] != expected:
        raise LifecycleBlocked("Original four recorded commissioning identities required")
    gateway_images = gateway_image_ids(commission.GATEWAY_ID)
    verify_gateway_image(host, commission.GATEWAY_ID)
    absent = {}
    for index, entry in enumerate(entries):
        if (set(entry) != {"name", "image", "id"} or re.fullmatch("[0-9a-f]{64}", entry["id"]) is None
                or entry["image"] not in ({"sha256:" + selection["source_runtime"]["image_sha"]} if index % 2
                                          else gateway_images)
                or re.fullmatch("sha256:[0-9a-f]{64}", entry["image"]) is None):
            raise LifecycleBlocked("Exact retained historical image/container identity required")
        if index < 2:
            if entry["name"] in containers:
                raise LifecycleBlocked("This finite route requires the honestly absent initial pair")
            absent[entry["name"]] = dict(entry)
        elif any(containers.get(entry["name"], {}).get(key) != entry[key] for key in ("id", "image")):
            raise LifecycleBlocked("Actual retained restored pair differs")
    if (len({entry["id"] for entry in entries}) != 4
            or len({entry["image"] for entry in entries[::2]}) != 1
            or any(row["container_id"] != entries[index * 2]["id"]
                   for index, row in enumerate(proof["observations"]))):
        raise LifecycleBlocked("Both historical Gateway identities must match genuine qualification witnesses")
    previous = retained_preintent(attempt)
    if previous:
        context["local"]["safety-" + attempt] = previous["preintent"]["installation"]
    safety = safety_directory(attempt)
    allowed = set(originals) | set(expected[2:])
    if os.path.lexists(safety):
        installation.root_path(safety, directory=True, mode=0o700)
        stages = {p.name for p in safety.iterdir()}
        if stages not in (
            {"installing.json"},
            {"installing.json", "installed.json"},
            {"installing.json", "installed.json", "authorization.json", "intent.json"},
            {"installing.json", "installed.json", "authorization.json", "intent.json", "commission", "workspace"},
            {"installing.json", "installed.json", "authorization.json", "intent.json", "commission", "workspace", "completed.json"},
        ):
            raise LifecycleBlocked("Unknown or partial retirement observation namespace")
    if safety.exists() and (safety / "completed.json").exists():
        completed = completed_observation(safety, review)
        allowed.update(completed["containers"])
        if any(containers.get(name) != row for name, row in completed["containers"].items()):
            raise LifecycleBlocked("Retirement observation containers changed")
        context["local"][safety.name] = commission.commissioning_history_digest(safety)
    if set(containers) != allowed:
        raise LifecycleBlocked("Foreign or missing container in exact postqualification state")
    context["local"][attempt] = commission.commissioning_history_digest(directory)
    return {"postroot": True, "containers": containers, "absent": absent, "safety_directory": safety,
            "hydration": hydration, "credentials": credentials, **previous}


def require_preintent(context):
    previous = retained_preintent(context["review"]["selection"]["attempt_id"])
    if previous.get("preintent") != context.get("preintent"):
        raise LifecycleBlocked("Pre-intent retirement history changed during observation")
    return previous


def private_state(context):
    import azure_commission as commission
    import missed_first_session as rollover

    selection = context["review"]["selection"]
    root = Path(selection["source_owner"]["first_install"]["data_root"])
    return {
        "kind": KIND, "attempt_id": selection["attempt_id"],
        **require_preintent(context),
        "workspace_sha256": commission.commissioning_history_digest(
            root / "first-session-rollovers" / selection["attempt_id"], attempt=True),
        "credentials_manifest": binding(context["credentials"], group=1000, mode=0o640),
        "hydration": binding(context["hydration"], group=1000, mode=0o640),
        "credentials": credential_state(root, commission.DEPLOY),
        "absent": context["absent"],
    }


def authorization(context, *, now=None):
    import missed_first_session as rollover

    attempt = context["review"]["selection"]["attempt_id"]
    value = selected_authority(successor=attempt == PREINTENT_ATTEMPT)
    evidence_path = AUTHORIZATION.with_name("azure-first-session-retirement-terminal-" + attempt + ".bin")
    binding(evidence_path)
    evidence = evidence_path.read_bytes()
    validate_authorization(value, context, evidence, now or datetime.now(timezone.utc))
    retired = rollover.CONTROL / "retirements"
    if retired.exists():
        for directory in retired.iterdir():
            previous = read(directory / "input.json")
            if value["observation_id"] in {previous["attempt_id"], previous["target_grant"]}:
                raise LifecycleBlocked("Retirement observation cannot reuse a historical attempt or grant")
    return value


def require_current_authority(context, expected, *, installation_sha256=None):
    from azure_commission import outside_market

    current = authorization(context)
    if installation_sha256 is None:
        require_preintent(context)
    elif verify_installation(context["safety_directory"], expected) != installation_sha256:
        raise LifecycleBlocked("Retirement sidecar installation changed during observation")
    require_unactivated()
    # Terminal and history reads can outlast the selected authorization.
    selected = selected_authority(successor=expected["attempt_id"] == PREINTENT_ATTEMPT)
    if current != expected or digest(selected) != digest(expected):
        raise LifecycleBlocked("Original finite retirement observation authority changed")
    now = datetime.now(timezone.utc)
    outside_market(now)
    if not (aware(datetime.fromisoformat(expected["issued_at"])) <= now
            < aware(datetime.fromisoformat(expected["expires_at"]))):
        raise LifecycleBlocked("Retirement observation authority expired or not yet active")


def validate_authorization(value, context, evidence, now):
    fields = {"schema", "purpose", "attempt_id", "observation_id", "helper_release", "issued_at", "expires_at",
              "snapshot_sha256", "terminal", "terminal_evidence_sha256", "exclusive_paper_login_reviewed"}
    selected = context["review"]["selection"]
    if (not isinstance(value, dict) or set(value) != fields
            or type(value["schema"]) is not int or value["schema"] != 1
            or value["purpose"] != PURPOSE or value["attempt_id"] != selected["attempt_id"]
            or value["exclusive_paper_login_reviewed"] is not True
            or re.fullmatch("[0-9a-f]{32}", value["observation_id"]) is None
            or value["observation_id"] in {selected["attempt_id"], selected["target_grant"],
                                           selected["source_owner"]["admission"]["grant_id"],
                                           selected["source_owner"]["first_install"]["lineage_id"]}
            or value["observation_id"] in context["local"]
            or any(name.startswith("sl-commission-" + value["observation_id"] + "-")
                   for name in context["review"]["containers"])
            or re.fullmatch("[0-9a-f]{40}", value["helper_release"]) is None
            or any(re.fullmatch("[0-9a-f]{64}", value[key]) is None
                   for key in ("snapshot_sha256", "terminal_evidence_sha256"))
            or not aware(datetime.fromisoformat(value["issued_at"])) <= now
            < aware(datetime.fromisoformat(value["expires_at"]))
            <= aware(datetime.fromisoformat(value["issued_at"])) + timedelta(minutes=15)):
        raise LifecycleBlocked("New finite root-reviewed retirement-purpose observation authority required")
    from first_session_closure import validate_terminal

    validate_terminal(value["terminal"], selected, context["pending"], evidence, now)
    if (value["terminal"]["exit_code"] != 0
            or hashlib.sha256(evidence).hexdigest() != value["terminal_evidence_sha256"]):
        raise LifecycleBlocked("Original successful independently reviewed terminal packet required")
    if selected["attempt_id"] == PREINTENT_ATTEMPT:
        previous = read(AUTHORIZATION)
        if (digest(previous) != PREINTENT_AUTHORITY_SHA256
                or value["observation_id"] == previous["observation_id"]
                or value["helper_release"] == previous["helper_release"]
                or value["terminal"] != previous["terminal"]
                or aware(datetime.fromisoformat(value["issued_at"]))
                < aware(datetime.fromisoformat(previous["expires_at"]))):
            raise LifecycleBlocked("Distinct reviewed authority after the sealed pre-intent failure required")


def approve_retirement(context, terminal, evidence, now, review):
    """Verify both proofs and return the last permissible closure deadline."""
    from first_session_closure import validate_terminal

    selected = context["review"]["selection"]
    validate_terminal(terminal, selected, context["pending"], evidence, now)
    directory = context["safety_directory"]
    completed, auth = read(directory / "completed.json"), read(directory / "authorization.json")
    if review != {
        "schema": 1, "authorization_sha256": digest(auth), "completed_sha256": digest(completed),
        "evidence_sha256": completed["evidence_sha256"], "independently_reviewed": True,
    }:
        raise LifecycleBlocked("Separate independent root review of fresh retirement observation required")
    completed_at = aware(datetime.fromisoformat(completed["completed_at"]))
    deadline = min(aware(datetime.fromisoformat(auth["expires_at"])), completed_at + timedelta(minutes=5))
    if (terminal != auth["terminal"] or terminal["exit_code"] != 0
            or hashlib.sha256(evidence).hexdigest() != auth["terminal_evidence_sha256"]
            or completed["authorization_sha256"] != digest(auth)
            or completed["original_review_sha256"] != digest(context["review"])
            or not aware(datetime.fromisoformat(auth["issued_at"])) <= completed_at <= now < deadline
            or completed["postroot"] != private_state(context)):
        raise LifecycleBlocked("Separately reviewed fresh stopped retirement-safety observation required")
    proof = read(directory / "workspace" / auth["observation_id"] / "gateway-restore-evidence.json")
    validate_safety_proof(proof, auth, context["review"], completed["completed_at"])
    if digest(proof) != completed["evidence_sha256"]:
        raise LifecycleBlocked("Completed retirement observation evidence changed")
    return deadline


def validate_safety_proof(proof, auth, review, completed_at):
    import azure_commission as commission

    selected = review["selection"]
    commission.validate_stateless_evidence(
        proof, selected["target_runtime"], review["target_credentials"],
        proof["gateway_config_sha"], {
            "gateway_image_sha": proof["image_sha"], "gateway_restore_evidence_sha": digest(proof),
        })
    if proof["schema"] != 3 or proof["attempt_id"] != auth["observation_id"]:
        raise LifecycleBlocked("Controlled fresh proof, never the old qualification, required")
    issued = aware(datetime.fromisoformat(auth["issued_at"]))
    completed = aware(datetime.fromisoformat(completed_at))
    expiry = aware(datetime.fromisoformat(auth["expires_at"]))
    if not issued <= completed < expiry <= issued + timedelta(minutes=15):
        raise LifecycleBlocked("Read-only evidence must complete within its genuinely new finite authority")
    for row in proof["observations"]:
        if ("shutdown_witness" not in row or row["proof"]["broker"]["account_sha"] != digest({
            "account": selected["source_settings"]["broker"]["ib_account_id"], "currency": "CAD",
        })):
            raise LifecycleBlocked("Both fresh controlled stops must prove the original CAD account")
        observed_ns = row["shutdown_witness"]["proof_completed_ns"]
        witness = row["shutdown_witness"]
        if not (int(issued.timestamp() * 1_000_000_000) <= observed_ns
                <= witness["observed_ns"] <= int(completed.timestamp() * 1_000_000_000)
                and issued <= aware(datetime.fromisoformat(witness["pre_state"]["StartedAt"]))):
            raise LifecycleBlocked("Fresh account/positions/orders proof lies outside its new finite purpose")


def completed_observation(directory, review):
    auth, value = read(directory / "authorization.json"), read(directory / "completed.json")
    installation_sha256 = verify_installation(directory, auth)
    intent = read(directory / "intent.json")
    if (set(intent) != {"schema", "snapshot", "installation_sha256"}
            or type(intent["schema"]) is not int or intent["schema"] != 2
            or intent["installation_sha256"] != installation_sha256
            or value.get("installation_sha256") != installation_sha256):
        raise LifecycleBlocked("Retirement sidecar installation changed since observation intent")
    snapshot = intent["snapshot"]
    entries = observation_entries(read(directory / "commission" / "active.json"), auth, review)
    if (set(value) != {"schema", "authorization_sha256", "original_review_sha256", "evidence_sha256",
                      "completed_at", "postroot", "containers", "installation_sha256"}
            or type(value["schema"]) is not int or value["schema"] != 2
            or value["authorization_sha256"] != digest(auth)
            or value["original_review_sha256"] != digest(review)
            or snapshot.get("postroot") != value["postroot"] or snapshot["release"] != auth["helper_release"]
            or digest(snapshot) != auth["snapshot_sha256"]
            or not isinstance(value["containers"], dict) or set(value["containers"]) != set(entries)
            or len({row.get("id") for row in value["containers"].values()}) != 4
            or any(row.get("image") != entries[name]["image"] or row.get("id") != entries[name].get("id")
                   or not isinstance(row.get("id"), str) or re.fullmatch("[0-9a-f]{64}", row["id"]) is None
                   for name, row in value["containers"].items())):
        raise LifecycleBlocked("Exact completed finite observation identity and unchanged snapshot required")
    proof = read(directory / "workspace" / auth["observation_id"] / "gateway-restore-evidence.json")
    validate_safety_proof(proof, auth, review, value["completed_at"])
    if (digest(proof) != value["evidence_sha256"]
            or any(row["container_id"] != value["containers"][
                f"sl-commission-{auth['observation_id']}-{phase}-gateway"]["id"]
                   for phase, row in zip(("initial", "restored"), proof["observations"], strict=True))):
        raise LifecycleBlocked("Completed finite proof must bind both retained Gateway identities")
    return value


def verify_retained(attempt, checksum):
    import azure_commission as commission
    import install_azure_host as installation
    import missed_first_session as rollover

    directory = rollover.CONTROL / "retirements" / attempt
    closed = read(directory / "closed.json")
    snapshot = closed["snapshot"]
    value = snapshot["postroot"]
    review = read(directory / "retained" / "policy.json")
    selection = review["selection"]
    prepared = read(rollover.CONTROL / ("prepared-" + selection["helper_release"] + ".json"))
    safety = safety_directory(attempt)
    verify_installation(safety, read(safety / "authorization.json"))
    previous = retained_preintent(attempt)
    if previous and (value.get("preintent") != previous["preintent"]
                     or snapshot["history"]["local"].get("safety-" + attempt) != previous["preintent"]["installation"]):
        raise LifecycleBlocked("Closed pre-intent retirement evidence changed")
    if prepared != {"schema": 2, "review_sha": digest(review), "tree_sha256":
                    installation.tree_digest(installation.RELEASES / selection["helper_release"])}:
        raise LifecycleBlocked("Original qualification sidecar must remain unchanged")
    root = Path(selection["source_owner"]["first_install"]["data_root"])
    if (closed.get("schema") != 3 or value.get("kind") != KIND or value.get("attempt_id") != attempt
            or digest(value) != checksum or selection["attempt_id"] != attempt
            or value["workspace_sha256"] != commission.commissioning_history_digest(
                root / "first-session-rollovers" / attempt, attempt=True)
            or value["hydration"] != binding(directory / "retained" / "hydration.json", group=1000, mode=0o640)
            or value["credentials_manifest"] != binding(
                rollover.DAILY.with_name("credentials-rollover-" + attempt + ".json"), group=1000, mode=0o640)):
        raise LifecycleBlocked("Exact typed postqualification private history changed")
    current = credential_state(root, commission.DEPLOY)
    workspaces = root / "first-session-rollovers"
    allowed = {attempt}
    if os.path.lexists(rollover.POLICY):
        current_review = read(rollover.POLICY)
        selected = current_review["selection"]
        candidate = rollover.CONTROL / selected["attempt_id"] / "intent.json"
        if candidate.exists() and rollover.read_root_intent(
            candidate, review_sha=digest(current_review),
        )["review"]["selection"] == selected:
            allowed.add(selected["attempt_id"])
    if {p.name for p in workspaces.iterdir()} - allowed:
        raise LifecycleBlocked("Unknown retained/current rollover workspace")
    if any(current["generations"].get(name) != row for name, row in value["credentials"]["generations"].items()):
        raise LifecycleBlocked("Retained literal credential generations changed")
    verify_active_selection(value["credentials"], current, review, root, commission.DEPLOY)
    from azure_stop import DockerHost

    host = DockerHost(commission.DEPLOY, time.monotonic() + 30)
    names = host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines()
    if any(name in names for name in value["absent"]):
        raise LifecycleBlocked("Historically absent initial identity was recreated")


def verify_active_selection(previous, current, original, root, deploy):
    import missed_first_session as rollover
    from azure_runtime import CAD_ACCEPTANCE_KEY, env_line, strict_json

    if set(previous) not in (
        {"selected", "generations", "lock"}, {"runtime", "selected", "generations", "lock"},
        {"runtime", "selected", "generations", "lock", "retained_runtime"},
    ):
        raise LifecycleBlocked("Unknown retained credential snapshot fields")
    if "retained_runtime" in previous and (
        not isinstance(previous["retained_runtime"], dict)
        or set(previous["retained_runtime"]) != {"account-replay"}
        or not isinstance(previous["retained_runtime"]["account-replay"], str)
        or re.fullmatch("[0-9a-f]{64}", previous["retained_runtime"]["account-replay"]) is None
    ):
        raise LifecycleBlocked("Unknown retained runtime snapshot fields")
    if current.get("retained_runtime", {}) != previous.get("retained_runtime", {}):
        raise LifecycleBlocked("Original retained runtime evidence changed")
    # Older snapshots could only be produced under the exact 0700 requirement.
    expected_runtime = previous.get("runtime", {"uid": 1000, "gid": 1000, "mode": 0o700})
    if current["runtime"] != expected_runtime:
        raise LifecycleBlocked("Retained runtime directory permissions or ownership changed")
    if current == {**previous, "runtime": expected_runtime}:
        return
    if current["lock"] != previous["lock"]:
        raise LifecycleBlocked("Original credential hydration lock changed")
    if not os.path.lexists(rollover.POLICY):
        raise LifecycleBlocked("Retired active credential selection changed before a fresh review")
    review = read(rollover.POLICY)
    selected = review["selection"]
    attempt = selected["attempt_id"]
    old = original["selection"]
    if (attempt == old["attempt_id"] or selected["source_owner"] != old["source_owner"]
            or selected["source_runtime"] != old["source_runtime"]
            or set(current["generations"]) != set(previous["generations"]) | {Path(current["selected"]).name}
            or current["selected"] == previous["selected"]
            or rollover.read_root_intent(
                rollover.CONTROL / attempt / "intent.json", review_sha=digest(review),
            )["review"] != review):
        raise LifecycleBlocked("Only an exact new reviewed target may supersede retained literal selection")
    manifest_path = rollover.DAILY.with_name("credentials-rollover-" + attempt + ".json")
    target = read(manifest_path, 0o640)
    if (target != review["target_credentials"] or read(rollover.HYDRATION, 0o640) != {
        "schema": 1, "data_root": str(root), "data_uuid": selected["target_runtime"]["data_uuid"],
        "credentials_manifest": str(manifest_path),
    }):
        raise LifecycleBlocked("Exact new root hydration provenance required")
    before, after = copy.deepcopy(original["target_credentials"]), copy.deepcopy(target)
    old_template, new_template = (strict_json(row["config"].pop(CAD_ACCEPTANCE_KEY)) for row in (before, after))
    if before != after:
        raise LifecycleBlocked("Retirement cannot authorize changed credential versions or unrelated config")
    account = old["source_settings"]["broker"]["ib_account_id"]
    lines = [env_line(CAD_ACCEPTANCE_KEY, json.dumps(
        {**template, "account_id": account}, sort_keys=True, separators=(",", ":"),
    )).encode() for template in (old_template, new_template)]
    for name in ("trading-bot.env", "ib-gateway.env", "tws_password"):
        previous_body = (Path(previous["selected"]) / name).read_bytes()
        if name == "trading-bot.env":
            if previous_body.splitlines(keepends=True).count(lines[0]) != 1:
                raise LifecycleBlocked("Original literal CAD template is not canonical")
            previous_body = previous_body.replace(lines[0], lines[1])
        if (deploy / "secrets" / name).read_bytes() != previous_body:
            raise LifecycleBlocked("Active literal credentials differ outside the exact new dated template")


def verify_reusable_sidecar(selection, release, manifest):
    """Only the fully closed finite producer may have preinstalled this exact helper."""
    import install_azure_host as installation
    from first_session_closure import history

    retired = history(selection).get("postroot", {})
    if len(retired) != 1:
        raise LifecycleBlocked("An existing helper cannot be adopted without exact closed retirement provenance")
    attempt, checksum = next(iter(retired.items()))
    verify_retained(attempt, checksum)
    directory = safety_directory(attempt)
    auth, installed = read(directory / "authorization.json"), read(directory / "installed.json")
    target = installation.RELEASES / release
    if (auth["helper_release"] != release or installed != {
        "schema": 1, "authorization_sha256": digest(auth), "tree_sha256": installation.tree_digest(target),
    } or read(target / "manifest.json", 0o644) != manifest):
        raise LifecycleBlocked("Only the unchanged complete finite producer helper may be reused")
    installation.verify_bundle(target, release)


def read_closed(path):
    from missed_first_session import raw, validate_preparation
    from install_azure_host import RELEASES, root_path, wrapper

    expected = {"input.json", "failure-evidence.bin", "intent.json", "ready.json", "retained", "closed.json"}
    if {p.name for p in path.iterdir()} != expected or {
        p.name for p in (path / "retained").iterdir()
    } != {"policy.json", "abort", "hydration.json"}:
        raise LifecycleBlocked("Partial typed postqualification retirement; no replay or successor")
    original, intent, ready, closed = (read(path / name) for name in (
        "input.json", "intent.json", "ready.json", "closed.json"))
    review = read(path / "retained" / "policy.json")
    root_path(path, directory=True, mode=0o700)
    root_path(path / "retained", directory=True, mode=0o700)
    binding(path / "failure-evidence.bin")
    binding(path / "retained" / "abort", mode=0o755)
    value = closed["snapshot"]["postroot"]
    checksum = digest(value)
    if ((path / "retained" / "abort").read_bytes() != wrapper(
        RELEASES / review["selection"]["helper_release"]).replace(
            "/launcher.py\n", "/launcher.py --first-session-rollover-abort\n").encode()):
        raise LifecycleBlocked("Retained original qualified-sidecar abort changed")
    if (set(intent) != {"schema", "review", "input_sha256", "snapshot", "started_at"}
            or type(intent["schema"]) is not int or intent["schema"] != 3
            or set(closed) != {"schema", "intent_sha256", "closed_at", "snapshot"}
            or type(closed["schema"]) is not int or closed["schema"] != 3
            or set(ready) != {"schema", "kind", "attempt_id", "review_sha", "helper_release",
                              "expires_at", "intent_sha256", "snapshot_sha256", "control"}
            or type(ready["schema"]) is not int or ready["schema"] != 1 or ready["kind"] != KIND
            or path.name != original["attempt_id"] or review["selection"]["attempt_id"] != path.name
            or ready["attempt_id"] != path.name or intent["review"]["attempt_id"] != path.name
            or ready["helper_release"] != intent["review"]["helper_release"]
            or ready["expires_at"] != intent["review"]["expires_at"]
            or intent["snapshot"]["release"] != ready["helper_release"]
            or intent["input_sha256"] != hashlib.sha256((path / "input.json").read_bytes()).hexdigest()
            or closed["intent_sha256"] != digest(intent) or ready["intent_sha256"] != digest(intent)
            or ready["snapshot_sha256"] != digest(intent["snapshot"])
            or intent["review"]["snapshot_sha256"] != digest(intent["snapshot"])
            or intent["snapshot"]["input_sha256"] != intent["input_sha256"]
            or ready["review_sha"] != digest(review)
            or intent["snapshot"]["postroot"] != value
            or closed["snapshot"]["history"]["postroot"] != {path.name: checksum}
            or intent["snapshot"]["derived_local"] != closed["snapshot"]["history"]["local"]
            or closed["snapshot"]["derived_local"] != closed["snapshot"]["history"]["local"]):
        raise LifecycleBlocked("Authenticated finite postqualification retirement changed")
    started, ended, expiry = (aware(datetime.fromisoformat(text)) for text in (
        intent["started_at"], closed["closed_at"], ready["expires_at"]))
    if not aware(datetime.fromisoformat(original["expires_at"])) <= started <= ended < expiry <= started + timedelta(minutes=10):
        raise LifecycleBlocked("Historical retirement deadline changed")
    verify_retained(path.name, checksum)
    from first_session_closure import validate_terminal, validate_history

    validate_terminal(intent["review"]["terminal"], review["selection"], {
        "request_id": intent["review"]["terminal"]["request_id"], "review_sha": digest(review),
    }, (path / "failure-evidence.bin").read_bytes(), ended)
    if intent["review"]["terminal"]["exit_code"] != 0:
        raise LifecycleBlocked("Historical original successful terminal required")
    safety = safety_directory(path.name)
    auth, completed = read(safety / "authorization.json"), completed_observation(safety, review)
    validate_authorization(auth, {
        "review": review, "local": closed["snapshot"]["history"]["local"],
        "pending": {"request_id": intent["review"]["terminal"]["request_id"], "review_sha": digest(review)},
    }, (path / "failure-evidence.bin").read_bytes(),
        aware(datetime.fromisoformat(completed["completed_at"])))
    if (intent["review"]["terminal"] != auth["terminal"] or completed["postroot"] != value
            or completed["original_review_sha256"] != digest(review)
            or completed["authorization_sha256"] != digest(auth)
            or auth["purpose"] != PURPOSE or auth["attempt_id"] != path.name
            or intent["review"]["safety_review"] != {
                "schema": 1, "authorization_sha256": digest(auth), "completed_sha256": digest(completed),
                "evidence_sha256": completed["evidence_sha256"], "independently_reviewed": True,
            }
            or not aware(datetime.fromisoformat(completed["completed_at"])) <= started <= ended
            <= aware(datetime.fromisoformat(completed["completed_at"])) + timedelta(minutes=5)):
        raise LifecycleBlocked("Historical independently reviewed fresh retirement observation changed")
    proof = read(safety / "workspace" / auth["observation_id"] / "gateway-restore-evidence.json")
    validate_safety_proof(proof, auth, review, completed["completed_at"])
    if digest(proof) != completed["evidence_sha256"]:
        raise LifecycleBlocked("Historical fresh retirement proof changed")
    validate_history(closed["snapshot"]["history"])
    validate_preparation(original.get("preparation"))
    raw(closed)
    return digest({"input_sha256": intent["input_sha256"], "intent": intent, "closed": closed}), {
        "input": original, "intent": intent, "snapshot": closed["snapshot"],
    }


def observation_entries(state, value, review):
    import azure_commission as commission

    selected = review["selection"]
    gateway_images = gateway_image_ids(commission.GATEWAY_ID)
    expected = {
        f"sl-commission-{value['observation_id']}-{phase}-{service}": (
            gateway_images if service == "gateway" else {"sha256:" + selected["source_runtime"]["image_sha"]})
        for phase in ("initial", "restored") for service in ("gateway", "probe")
    }
    if (set(state) != {"schema", "attempt_id", "data_root", "data_uuid", "containers",
                       "expires_at", "supervisor_pid", "supervisor_boot_id"}
            or type(state["schema"]) is not int or state["schema"] != 1
            or state["attempt_id"] != value["observation_id"] or state["expires_at"] != value["expires_at"]
            or state["data_root"] != selected["source_owner"]["first_install"]["data_root"]
            or state["data_uuid"] != selected["source_runtime"]["data_uuid"]
            or type(state["supervisor_pid"]) is not int or state["supervisor_pid"] <= 1
            or re.fullmatch("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", state["supervisor_boot_id"]) is None
            or not isinstance(state["containers"], list) or len(state["containers"]) != 4):
        raise LifecycleBlocked("Exact finite read-only commissioning control identity required")
    entries = {}
    for row in state["containers"]:
        if (set(row) not in ({"name", "image"}, {"name", "image", "id"})
                or row["name"] in entries or row["image"] not in expected.get(row["name"], ())
                or ("id" in row and re.fullmatch("[0-9a-f]{64}", row["id"]) is None)):
            raise LifecycleBlocked("Only four exact new retirement observation selectors permitted")
        entries[row["name"]] = row
    if (set(entries) != set(expected)
            or len({entries[f"sl-commission-{value['observation_id']}-{phase}-gateway"]["image"]
                    for phase in ("initial", "restored")}) != 1):
        raise LifecycleBlocked("Incomplete new read-only observation identity set")
    return entries


def abort(*, successor=False):
    """Stop only the selected observation, even if expired or prior history has drifted."""
    import azure_commission as commission
    import missed_first_session as rollover

    value = selected_authority(successor=successor)
    if (value.get("purpose") != PURPOSE
            or value.get("helper_release") != Path(__file__).resolve().parents[3].name
            or re.fullmatch("[0-9a-f]{32}", value.get("attempt_id", "")) is None
            or re.fullmatch("[0-9a-f]{32}", value.get("observation_id", "")) is None):
        raise LifecycleBlocked("Exact original retirement observation identity required")
    directory = safety_directory(value["attempt_id"])
    if read(directory / "authorization.json") != value:
        raise LifecycleBlocked("Original finite observation authorization changed")
    commission.CONTROL = directory / "commission"
    original = rollover.read_root_intent(
        rollover.CONTROL / value["attempt_id"] / "intent.json", review_sha=value["terminal"]["review_sha"],
    )["review"]
    if value["terminal"]["review_sha"] != digest(original):
        raise LifecycleBlocked("Abort requires the unchanged original reviewed identity")
    observation_entries(read(commission.CONTROL / "active.json"), value, original)
    commission.abort()


class Observation:
    def __init__(self, context, value, snapshot, clients, host, installation_sha256):
        self.context, self.value, self.snapshot = context, value, snapshot
        self.clients, self.host = clients, host
        self.helper_release = value["helper_release"]
        self.abort_argument = abort_argument(value["attempt_id"])
        self.directory = context["safety_directory"]
        self.installation_sha256 = installation_sha256
        self.workspace = self.directory / "workspace"
        self.initial_private = private_state(context)

    def check(self):
        import azure_commission as commission
        import missed_first_session as rollover
        from docker_identity import canonical_container_inspect
        from first_session_closure import read_bound, verify_bound

        if authorization(self.context) != self.value or read(self.directory / "authorization.json") != self.value:
            raise LifecycleBlocked("Original finite retirement observation authority changed")
        if private_state(self.context) != self.initial_private:
            raise LifecycleBlocked("Retirement observation must not hydrate or change original private selection")
        commission.virgin(Path(self.value_root))
        for path, checksum in self.snapshot["files"].items():
            if hashlib.sha256(Path(path).read_bytes()).hexdigest() != checksum:
                raise LifecycleBlocked("Original source metadata changed during retirement observation")
        for path, checksum in self.snapshot["trees"].items():
            if commission.commissioning_history_digest(Path(path)) != checksum:
                raise LifecycleBlocked("Original commissioning/preparation history changed")
        from install_azure_host import RELEASES, tree_digest

        selection = self.context["review"]["selection"]
        if tree_digest(RELEASES / rollover.PREDECESSOR) != selection["previous_tree_sha256"]:
            raise LifecycleBlocked("Frozen83 changed during retirement observation")
        control = self.clients["control"]
        if {row.name for row in control.list_blobs(timeout=10)} != set(self.snapshot["cloud_bindings"]):
            raise LifecycleBlocked("Any cloud writer/new phase excludes read-only retirement observation")
        for name, expected in self.snapshot["cloud_bindings"].items():
            read_bound(control, name, expected, unlocked=True)
        verify_bound(self.clients["receipts"], self.context["receipts"])
        from missed_first_session import observe_probe_pair

        observe_probe_pair(self.clients["receipts"], self.clients["backups"], retained=self.context["receipts"])
        names = set(self.host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines())
        expected = set(self.snapshot["containers"])
        active = self.directory / "commission" / "active.json"
        allowed = {}
        if active.exists():
            state = read(active)
            allowed = observation_entries(state, self.value, self.context["review"])
        if not expected <= names or names - expected - set(allowed):
            raise LifecycleBlocked("Foreign/missing containers during isolated read-only observation")
        for name, original in self.snapshot["containers"].items():
            if strict_document(canonical_container_inspect(self.host.inspect(name))) != original:
                raise LifecycleBlocked("Original stopped container model changed")
        for name in names - expected:
            actual, selected = self.host.inspect(name), allowed[name]
            if (actual["image"] != selected["image"]
                    or (selected.get("id") is not None and actual["id"] != selected["id"])):
                raise LifecycleBlocked("Retirement observation container identity changed")
        if read(self.directory / "authorization.json") != self.value:
            raise LifecycleBlocked("Original finite retirement observation authority changed")
        require_current_authority(self.context, self.value, installation_sha256=self.installation_sha256)

    @property
    def value_root(self):
        return self.context["review"]["selection"]["source_owner"]["first_install"]["data_root"]

    def require_target(self, evidence):
        self.check()
        selection = self.context["review"]["selection"]
        account = selection["source_owner"]["first_install"]["account_id"]
        if evidence["runtime_policy"] != selection["target_runtime"] or any(
            row["proof"]["broker"] != {
                **row["proof"]["broker"], "account_sha": digest({"account": account, "currency": "CAD"}),
                "single_paper_account": True, "flat": True, "working_orders": 0,
            } for row in evidence["observations"]
        ):
            raise LifecycleBlocked("Fresh same-account CAD flat/no-orders read-only proof required")


def observe(path, release):
    import fcntl
    import azure_commission as commission
    import install_azure_host as installation
    from azure.storage.blob import ContainerClient
    from azure_stop import DockerHost
    from first_session_closure import root_context, root_snapshot
    from first_session_review import preparation_lock
    from missed_first_session import raw
    from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity

    installation.check_host(release)
    source = installation.RELEASES / release / "source" / "deploy" / "ibkr-docker"
    if (Path(__file__).resolve() != source / "first_session_postroot.py"
            or Path(installation.__file__).resolve() != source / "install_azure_host.py"):
        raise LifecycleBlocked("Exact installed retirement observer and installer required")
    with ExitStack() as stack:
        descriptor = os.open(installation.RELEASES.parent / "install.lock",
                             os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        stack.callback(os.close, descriptor)
        installation.root_path(installation.RELEASES.parent / "install.lock", mode=0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stack.enter_context(preparation_lock())
        context = root_context(path, postroot=True)
        value = authorization(context)
        snapshot = root_snapshot(path, release, context)
        directory = context["safety_directory"]
        if (value["helper_release"] != release or value["snapshot_sha256"] != digest(snapshot)
                or not directory.is_dir()
                or {p.name for p in directory.iterdir()} != {"installing.json", "installed.json"}):
            raise LifecycleBlocked("Exact supported one-use installed retirement sidecar required")
        installation_sha256 = verify_installation(directory, value)
        abort_control = abort_path(value["attempt_id"])
        expected_abort = abort_body(release, value["attempt_id"])
        if binding(abort_control, mode=0o755)["sha256"] != hashlib.sha256(expected_abort).hexdigest():
            raise LifecycleBlocked("Independent exact retirement-only abort control required")
        require_current_authority(context, value, installation_sha256=installation_sha256)
        create_once(directory / "authorization.json", raw(value))
        create_once(directory / "intent.json", raw({
            "schema": 2, "snapshot": snapshot, "installation_sha256": installation_sha256,
        }))
        runtime = context["review"]["selection"]["source_runtime"]
        clients = {name: stack.enter_context(ContainerClient(
            account_url=f"https://{runtime['storage']}.blob.core.windows.net",
            container_name=name, credential=StorageManagedIdentity(), retry_total=0,
            connection_timeout=5, read_timeout=10, logging_enable=False, use_env_settings=False,
        )) for name in ("control", "receipts", "backups")}
        observation = Observation(context, value, snapshot, clients,
                                  DockerHost(commission.DEPLOY, time.monotonic() + 900), installation_sha256)
        policy = copy.deepcopy(context["review"]["commission"])
        policy.update(attempt_id=value["observation_id"], expires_at=value["expires_at"],
                      exclusive_paper_login_reviewed=value["exclusive_paper_login_reviewed"])
        commission.CONTROL, commission.ABORT_CONTROL = directory / "commission", abort_control
        observation.check()
        commission._commission(policy, observation)
        observation.check()
        from first_session_closure import require_quiescent_processes

        require_quiescent_processes()
        containers = stopped(observation.host)
        fresh = {name: row for name, row in containers.items() if name not in snapshot["containers"]}
        expected = {f"sl-commission-{value['observation_id']}-{phase}-{service}"
                    for phase in ("initial", "restored") for service in ("gateway", "probe")}
        if set(fresh) != expected:
            raise LifecycleBlocked("All four new stopped retirement observation identities must remain")
        proof = read(directory / "workspace" / value["observation_id"] / "gateway-restore-evidence.json")
        completed_at = datetime.now(timezone.utc).isoformat()
        validate_safety_proof(proof, value, context["review"], completed_at)
        entries = observation_entries(read(directory / "commission" / "active.json"), value, context["review"])
        if (any(row.get("id") != fresh[name]["id"] for name, row in entries.items())
                or any(proof["observations"][index]["container_id"] != fresh[
                    f"sl-commission-{value['observation_id']}-{phase}-gateway"]["id"]
                       for index, phase in enumerate(("initial", "restored")))):
            raise LifecycleBlocked("Completed fresh proofs must match all retained new native identities")
        completed = {
            "schema": 2, "installation_sha256": installation_sha256,
            "authorization_sha256": digest(value), "original_review_sha256": digest(context["review"]),
            "evidence_sha256": digest(proof), "completed_at": completed_at,
            "postroot": private_state(context), "containers": fresh,
        }
        require_current_authority(context, value, installation_sha256=installation_sha256)
        create_once(directory / "completed.json", raw(completed))
        return {"schema": 1, "purpose": PURPOSE, "observation_id": value["observation_id"],
                "evidence_sha256": digest(proof), "admission_created": False}


def prepare(bundle, release, path):
    import fcntl
    import install_azure_host as installation
    import missed_first_session as rollover
    from first_session_closure import root_context, root_snapshot
    from first_session_review import preparation_lock

    installation.check_host(release)
    manifest = installation.verify_bundle(bundle, release)
    with ExitStack() as stack:
        descriptor = os.open(installation.RELEASES.parent / "install.lock",
                             os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        stack.callback(os.close, descriptor)
        installation.root_path(installation.RELEASES.parent / "install.lock", mode=0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stack.enter_context(preparation_lock())
        context = root_context(path, postroot=True)
        value = authorization(context)
        snapshot = root_snapshot(path, release, context)
        if value["helper_release"] != release or value["snapshot_sha256"] != digest(snapshot):
            raise LifecycleBlocked("Exact independent postqualification install/observation snapshot required")
        selected = context["review"]["selection"]
        original = installation.verify_previous(rollover.PREDECESSOR, selected["previous_lock_sha256"],
                                                installation.RELEASES.parent)
        if original != selected["previous_tree_sha256"]:
            raise LifecycleBlocked("Original native interpreter/frozen83 tree differs")
        directory = context["safety_directory"]
        abort_control = abort_path(value["attempt_id"])
        if os.path.lexists(directory) or os.path.lexists(abort_control):
            raise LifecycleBlocked("Earlier finite retirement preparation is retained; no replay")
        require_current_authority(context, value)
        directory.mkdir(mode=0o700)
        installation.sync_directory(directory.parent)
        create_once(directory / "installing.json", rollover.raw({
            "schema": 1, "authorization_sha256": digest(value), "snapshot_sha256": digest(snapshot),
        }))
        installation.build_release(bundle, release, manifest)
        if installation.tree_digest(installation.RELEASES / rollover.PREDECESSOR) != original:
            raise LifecycleBlocked("Frozen83 changed during retirement helper installation")
        require_current_authority(context, value)
        installation.write_new(abort_control, abort_body(release, value["attempt_id"]), 0o755)
        installed_tree = installation.tree_digest(installation.RELEASES / release)
        require_current_authority(context, value)
        create_once(directory / "installed.json", rollover.raw({
            "schema": 1, "authorization_sha256": digest(value),
            "tree_sha256": installed_tree,
        }))


def main(action):
    from first_session_review import INPUT

    if action in {"--first-session-retirement-abort", "--first-session-retirement-successor-abort"}:
        abort(successor=action == "--first-session-retirement-successor-abort")
        return
    if action not in {"--first-session-retirement-observe", "--first-session-retirement-successor-observe"}:
        raise LifecycleBlocked("Explicit finite retirement observation required")
    value = selected_authority(successor=action == "--first-session-retirement-successor-observe")
    attempt = value.get("attempt_id", "")
    if (re.fullmatch("[0-9a-f]{32}", attempt) is None
            or value.get("helper_release") != Path(__file__).resolve().parents[3].name):
        raise LifecycleBlocked("Exact original versioned input required")
    result = observe(INPUT.with_name("azure-first-session-review-input-" + attempt + ".json"),
                     value["helper_release"])
    print("SL_RETIREMENT_SAFETY " + json.dumps(result, sort_keys=True))
