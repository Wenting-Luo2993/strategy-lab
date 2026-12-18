"""Private frozen-image settings derivation; no broker connection or trading process."""

import argparse
import base64
import copy
import hashlib
import json
import os
import re
import sys
import time
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from docker_identity import canonical_container_inspect
from missed_first_session import (
    BOOTSTRAP, COMMISSION_BASE, CONTROL, DAILY, EVIDENCE, POLICY, PREDECESSOR,
    PREPARATION, READABLE, STOP, raw, read_source_credentials, validate_selection,
)
from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, SessionManifest, aware, digest
from vibe.trading_bot.core.first_install import create_once, validate_first_install
from vibe.trading_bot.core.shutdown_receipt import strict_document

INPUT = Path("/etc/strategy-lab/azure-first-session-review-input.json")
RETIRE_REVIEW = Path("/etc/strategy-lab/azure-first-session-retirement-review.json")

# Executed by the original image's interpreter, with no network or application entrypoint.
MODEL_SCRIPT = """
import copy, json, logging, os, signal
from pathlib import Path
logging.disable(logging.CRITICAL)
signal.signal(signal.SIGALRM, lambda *args: os._exit(124))
signal.alarm(45)
from vibe.trading_bot.core.commission_probe import AppSettings, configuration
request = json.loads(Path("/review-request.json").read_bytes())
source = AppSettings()
active_sha = None
if request.get("retired") is not None:
    retired = request["retired"]
    actual = source.model_dump(mode="json")
    if actual != retired["selected_settings"] or configuration(request["request"], source) != retired["selected_runtime"]:
        raise ValueError("Actual retained active target configuration changed")
    active_sha = retired["selected_runtime"]["settings_sha"]
    source = AppSettings.model_validate(retired["source_settings"])
source_runtime = configuration(request["request"], source)
if source_runtime != request["source_runtime"]:
    raise ValueError("Frozen original full settings/runtime mismatch")
body = source.model_dump(mode="json")
target_body = copy.deepcopy(body)
target_body["broker"]["observed_cad_acceptance"].update(request["target_acceptance"])
target = AppSettings.model_validate(target_body)
target_runtime = configuration(request["request"], target)
output = {"source_settings": body, "target_settings": target.model_dump(mode="json"),
          "target_runtime": target_runtime}
if active_sha is not None:
    output["observed_active_settings_sha"] = active_sha
path = Path("/review-output/models.json")
descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(descriptor, "w") as stream:
    json.dump(output, stream, sort_keys=True, allow_nan=False)
    stream.flush()
    os.fsync(stream.fileno())
"""


def seal(body, public_pem):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    public = serialization.load_pem_public_key(public_pem.encode())
    if not isinstance(public, rsa.RSAPublicKey) or public.key_size < 3072:
        raise LifecycleBlocked("Explicit operator RSA3072-or-stronger public review key required")
    key, nonce = os.urandom(32), os.urandom(12)
    checksum = hashlib.sha256(body).hexdigest()
    encrypted_key = public.encrypt(key, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    return {
        "schema": 1, "sha256": checksum,
        "key": base64.b64encode(encrypted_key).decode(), "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(AESGCM(key).encrypt(nonce, body, checksum.encode())).decode(),
    }


def unseal(envelope, private_pem):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if set(envelope) != {"schema", "sha256", "key", "nonce", "ciphertext"} or envelope["schema"] != 1:
        raise LifecycleBlocked("Exact private review envelope required")
    private = serialization.load_pem_private_key(private_pem, password=None)
    key = private.decrypt(base64.b64decode(envelope["key"], validate=True), padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None,
    ))
    body = AESGCM(key).decrypt(base64.b64decode(envelope["nonce"], validate=True),
                               base64.b64decode(envelope["ciphertext"], validate=True), envelope["sha256"].encode())
    if hashlib.sha256(body).hexdigest() != envelope["sha256"]:
        raise LifecycleBlocked("Full root review checksum mismatch")
    return body


def write_operator_file(path, body):
    if path.parent.resolve() != path.parent.absolute():
        raise LifecycleBlocked("Use the existing unaliased protected operator directory")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    if path.read_bytes() != body:
        raise LifecycleBlocked("Private operator file lacks exact durable readback")


def settings_compose(service, runtime, directory, attempt):
    return {
        "name": "sl-first-settings-" + attempt,
        "services": {"settings": {
            "image": "sha256:" + runtime["image_sha"], "platform": "linux/amd64",
            "container_name": "sl-first-settings-" + attempt, "user": "1000:1000",
            "environment": service["environment"], "env_file": service["env_file"],
            "entrypoint": ["/app/venv/bin/python", "-c", MODEL_SCRIPT],
            "network_mode": "none", "read_only": True, "privileged": False, "restart": "no",
            "cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"],
            "pids_limit": 64, "mem_limit": "512m", "cpus": 1.0,
            "tmpfs": ["/tmp:size=64m,mode=1777"], "logging": {"driver": "none"},
            "volumes": [
                {"type": "bind", "source": str(directory / "request.json"),
                 "target": "/review-request.json", "read_only": True},
                {"type": "bind", "source": str(directory / "output"), "target": "/review-output"},
            ],
        }},
    }


def derive_models(host, runtime, directory, attempt, request, acceptance, *, retired=None):
    from azure_runtime import read_reviewed_manifest
    from azure_stop import DockerHost

    output = directory / "output"
    output.mkdir(mode=0o700)
    os.chown(output, 1000, 1000)
    create_once(directory / "request.json", raw({
        "source_runtime": runtime, "request": request, "target_acceptance": acceptance,
        **({"retired": retired} if retired is not None else {}),
    }))
    os.chmod(directory / "request.json", 0o640)
    os.chown(directory / "request.json", 0, 1000)
    # Preserve raw env files instead of reinterpreting rendered secret '$' characters.
    base = strict_document(host.run([
        "compose", "-f", str(host.deploy / "docker-compose.paper.yml"),
        "-f", str(host.deploy / "docker-compose.azure.yml"), "config", "--format", "json",
        "--no-env-resolution", "--no-interpolate",
    ]).encode())
    config = directory / "compose.json"
    create_once(config, raw(settings_compose(
        base["services"]["trading-bot"], runtime, directory, attempt,
    )))
    name = "sl-first-settings-" + attempt
    command = ["compose", "-f", str(config)]
    host.run([*command, "create", "--no-build", "--pull", "never"])
    initial = host.inspect(name)
    if initial["image"] != "sha256:" + runtime["image_sha"] or initial["state"]["Running"]:
        raise LifecycleBlocked("Exact new stopped frozen settings container required")
    try:
        host.run([*command, "start", "settings"])
        if host.run(["wait", name]).strip() != "0":
            raise LifecycleBlocked("Original frozen configuration model derivation refused")
    finally:
        cleanup = DockerHost(host.deploy, time.monotonic() + 20)
        if cleanup.inspect(name)["id"] != initial["id"]:
            raise LifecycleBlocked("Settings container identity changed; no foreign process stopped")
        cleanup.run(["stop", "--time", "1", name])
        if cleanup.inspect(name)["state"]["Running"]:
            raise LifecycleBlocked("Settings container did not stop")
    path = output / "models.json"
    metadata = path.lstat()
    import stat

    if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 1000 or metadata.st_nlink != 1
            or stat.S_IMODE(metadata.st_mode) != 0o600):
        raise LifecycleBlocked("Exact private model output required")
    os.chown(path, 0, 0)
    os.chown(output, 0, 0)
    models = read_reviewed_manifest(path)
    if retired is not None and models.pop("observed_active_settings_sha", None) != retired["selected_runtime"]["settings_sha"]:
        raise LifecycleBlocked("Frozen settings worker did not prove actual retained active selection")
    return models, host.inspect(name)


def read_input(path, now, *, fresh=True):
    from azure_runtime import read_reviewed_manifest
    from install_azure_host import root_path
    from missed_first_session import validate_preparation

    root_path(path.parent, directory=True)
    root_path(path, mode=0o600)
    document = read_reviewed_manifest(path)
    fields = {
        "schema", "attempt_id", "expires_at", "helper_release", "previous_tree_sha256",
        "previous_lock_sha256", "target_session", "target_grant", "target_acceptance",
        "controller_policy_path", "operator_public_key", "exclusive_paper_login_reviewed",
    }
    if (set(document) not in (fields, fields | {"preparation"})
            or type(document["schema"]) is not int or document["schema"] != 1
            or document["exclusive_paper_login_reviewed"] is not True
            or any(not isinstance(document[key], str) or re.fullmatch("[0-9a-f]{32}", document[key]) is None
                   for key in ("attempt_id", "target_grant"))
            or re.fullmatch("[0-9a-f]{40}", document["helper_release"]) is None
            or any(re.fullmatch("[0-9a-f]{64}", document[key]) is None
                   for key in ("previous_tree_sha256", "previous_lock_sha256"))
            or set(document["target_acceptance"]) != {"session_date", "accepted_at", "expires_at"}
            or document["target_acceptance"]["session_date"] != document["target_session"]
            or path.parent != INPUT.parent
            or (path != INPUT and path.name != "azure-first-session-review-input-" + document["attempt_id"] + ".json")):
        raise LifecycleBlocked("Exact private explicitly selected preparation input required")
    expiry = aware(datetime.fromisoformat(document["expires_at"]))
    if (fresh and not now < expiry <= now + timedelta(minutes=15)) or (not fresh and now < expiry):
        raise LifecycleBlocked("Original preparation deadline must be fresh, or expired for retirement only")
    validate_preparation(document.get("preparation"))
    return document


@contextmanager
def preparation_lock():
    import fcntl
    from install_azure_host import root_path

    root_path(CONTROL, directory=True, mode=0o700)
    descriptor = os.open(CONTROL / "operation.lock", os.O_RDWR | os.O_NOFOLLOW)
    try:
        root_path(CONTROL / "operation.lock", mode=0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(descriptor)


def retirement_snapshot(path, release, now, *, derived=None):
    """Authenticate the unused host and only known nonsecret probes; never stop a process."""
    import install_azure_host as installation
    from azure_commission import outside_market, virgin, DEPLOY, commissioning_history_digest
    from azure_runtime import read_reviewed_manifest, verify_data_mount, verify_deploy_links
    from azure_stop import DockerHost
    from azure.storage.blob import ContainerClient
    from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity, read_json_url

    if sys.platform != "linux" or os.getuid() != 0:
        raise LifecycleBlocked("Original-host root preparation retirement required")
    document = read_input(path, now, fresh=False)
    from first_session_closure import history, verify_bound, verify_local

    retained_history = history(document)
    verify_local(retained_history)
    installation.check_host(release)
    outside_market(now)
    retained = set(derived["local"]) if derived else set(retained_history["local"])
    if derived and derived.get("postroot"):
        retained.add("safety-" + document["attempt_id"])
    if os.path.lexists(BOOTSTRAP) or (os.path.lexists(POLICY) != bool(derived and not derived["archived"])) or any(
        p.name not in {"operation.lock", "retirements"} | retained for p in CONTROL.iterdir()
    ):
        raise LifecycleBlocked("Only failed-before-derivation input and lock may be retired")
    daily = read_reviewed_manifest(DAILY)
    read_source_credentials(daily)
    runtime, root = daily["runtime_policy"], Path(daily["data_root"])
    if runtime["release_sha"] != PREDECESSOR or (
        (root / "first-session-rollovers").exists() and not (derived and derived.get("postroot"))
        and not retained_history.get("postroot")
    ):
        raise LifecycleBlocked("Frozen83 with no rollover workspace required")
    for filename, body, mode in (
        (installation.WRAPPER, installation.wrapper(installation.RELEASES / PREDECESSOR).encode(), 0o755),
        (installation.SUDOERS, installation.sudoers(), 0o440),
    ):
        installation.root_path(filename, mode=mode)
        if filename.read_bytes() != body:
            raise LifecycleBlocked("Original unused83 controls changed")
    installation.check_abort_controls([installation.RELEASES / PREDECESSOR], required=True)
    original = installation.RELEASES / PREDECESSOR
    if (installation.tree_digest(original) != document["previous_tree_sha256"]
            or hashlib.sha256((original / "requirements.lock").read_bytes()).hexdigest()
            != document["previous_lock_sha256"]):
        raise LifecycleBlocked("Original immutable83 tree/lock changed")
    if read_json_url("http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01",
                     {"Metadata": "true"}).get("resourceId") != runtime["vm_id"]:
        raise LifecycleBlocked("Original VM differs")
    virgin(root)
    verify_data_mount(root, runtime["data_uuid"])
    verify_deploy_links(DEPLOY, root)
    host = DockerHost(DEPLOY, time.monotonic() + 90)
    names = host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines()
    containers = {name: strict_document(canonical_container_inspect(host.inspect(name))) for name in names}
    if host.run(["ps", "-q"]).strip() or any(
        (re.fullmatch(r"sl-commission-[0-9a-f]{32}-(initial|restored)-(gateway|probe)", name) is None
         and not (derived and name in derived["review"]["containers"]))
        and name not in retained_history["settings"]
        or row["restart"] != "no"
        or any(row["state"].get(key) is not False for key in ("Running", "Restarting", "Dead", "OOMKilled"))
        for name, row in containers.items()
    ):
        raise LifecycleBlocked("Only the exact retained stopped commissioning containers may remain")
    if derived and containers != (derived["containers"] if derived.get("postroot") else {
        name: strict_document(canonical_container_inspect(row))
        for name, row in derived["review"]["containers"].items()
    }):
        raise LifecycleBlocked("Complete original derived container models changed")
    if host.run(["image", "inspect", "--format", '{{index .Config.Labels "org.opencontainers.image.revision"}}',
                 "sha256:" + runtime["image_sha"]]).strip() != PREDECESSOR:
        raise LifecycleBlocked("Original frozen local image label required")
    with ExitStack() as stack:
        clients = {name: stack.enter_context(ContainerClient(
            account_url=f"https://{runtime['storage']}.blob.core.windows.net",
            container_name=name, credential=StorageManagedIdentity(), retry_total=0,
            connection_timeout=5, read_timeout=10, logging_enable=False, use_env_settings=False,
        )) for name in ("control", "receipts", "backups")}
        expected_cloud = set(derived["control"]) if derived else {
            "owner.json", "controller.json", *retained_history["control"],
        }
        if {row.name for row in clients["control"].list_blobs(timeout=10)} != expected_cloud:
            raise LifecycleBlocked("Any phase/claim/dispatcher excludes pre-derivation retirement")
        verify_bound(clients["control"], retained_history["control"])
        cloud, authority_metadata = {}, {}
        for name in ("owner.json", "controller.json"):
            blob = clients["control"].get_blob_client(name)
            properties = blob.get_blob_properties(timeout=10)
            if properties.lease.status != "unlocked":
                raise LifecycleBlocked("Active authority writer excludes retirement")
            from azure.core import MatchConditions

            cloud[name] = strict_document(blob.download_blob(
                timeout=10, etag=properties.etag, match_condition=MatchConditions.IfNotModified,
            ).readall())
            after = blob.get_blob_properties(timeout=10)
            if (after.etag != properties.etag or after.version_id != properties.version_id
                    or after.lease.status != "unlocked"):
                raise LifecycleBlocked("Original authority changed during retirement observation")
            authority_metadata[name] = {"etag": properties.etag, "version_id": properties.version_id}
        owner = cloud["owner.json"]
        controller = read_reviewed_manifest(Path(document["controller_policy_path"]))
        paused = bool(derived and not derived["unpaused"])
        if (controller["runtime_policy"] != runtime or cloud["controller.json"] != {
            "schema": 1, "paused": paused, "cost_paused": False, "policy_sha": digest(controller),
        }):
            raise LifecycleBlocked("Original unpaused unchanged controller policy required")
        identity = Identity(owner["admission"]["session"], runtime["vm_id"], "unused-grant", PREDECESSOR,
                            digest(runtime), digest(runtime["calendar"]), 1, runtime["image_sha"])
        validate_first_install(daily["first_install"], runtime,
                               {**owner, "paused": False, "observed_at": now.isoformat()}, identity, now)
        if (owner["generation"] != 1 or owner["paused"] is not paused or owner["armed"] is not False
                or owner["recovery"] is not None or owner["gateway_sha"] != digest({})):
            raise LifecycleBlocked("Original genuinely unused genesis owner required")
        if derived and owner != {**derived["review"]["selection"]["source_owner"], "paused": paused}:
            raise LifecycleBlocked("Exact original derived unused owner changed")
        from missed_first_session import observe_probe_pair

        inventory = observe_probe_pair(clients["receipts"], clients["backups"],
                                       retained=derived["receipts"] if derived else retained_history["receipts"])
        bindings = {}
        if derived:
            from first_session_closure import read_bound

            for name in sorted(expected_cloud):
                _, bindings[name] = read_bound(clients["control"], name, unlocked=True)
    files = (DAILY, STOP, EVIDENCE, READABLE, Path(daily["credentials_manifest"]),
             Path(document["controller_policy_path"]))
    for filename in files:
        installation.root_path(filename)
    trees = (root / "commissioning", PREPARATION, COMMISSION_BASE,
             *COMMISSION_BASE.parent.glob(COMMISSION_BASE.name + "-*"))
    snapshot = {
        "schema": 1, "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "source_runtime_sha256": digest(runtime), "owner_sha256": digest({**owner, "paused": False}),
        "controller_sha256": digest({**cloud["controller.json"], "paused": False}), "artifacts": inventory,
        "authority_metadata": authority_metadata,
        "files": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "trees": {str(p): commissioning_history_digest(p) for p in trees},
        "containers": containers, "release": release,
    }
    if derived:
        snapshot["cloud_bindings"] = bindings
    elif any(retained_history.values()):
        snapshot["history"] = retained_history
    return snapshot


def retire_prederivation(path, *, observe_release=None):
    import install_azure_host as installation
    from azure_runtime import read_reviewed_manifest
    from missed_first_session import verify_retirement_link, retirement_history

    now = datetime.now(timezone.utc)
    with preparation_lock():
        document = read_input(path, now, fresh=False)
        verify_retirement_link(document)
        if observe_release is not None:
            return digest(retirement_snapshot(path, observe_release, now))
        installation.root_path(RETIRE_REVIEW, mode=0o600)
        review = read_reviewed_manifest(RETIRE_REVIEW)
        fields = {"schema", "attempt_id", "helper_release", "expires_at", "snapshot_sha256",
                  "failure_evidence_sha256", "failure_observed_before_derivation"}
        if (set(review) != fields or type(review["schema"]) is not int or review["schema"] != 1
                or review["attempt_id"] != document["attempt_id"]
                or review["failure_observed_before_derivation"] is not True
                or any(re.fullmatch("[0-9a-f]{64}", review[key]) is None
                       for key in ("snapshot_sha256", "failure_evidence_sha256"))
                or not now < aware(datetime.fromisoformat(review["expires_at"])) <= now + timedelta(minutes=10)):
            raise LifecycleBlocked("Fresh independently reviewed exact pre-derivation retirement required")
        snapshot = retirement_snapshot(path, review["helper_release"], now)
        if digest(snapshot) != review["snapshot_sha256"]:
            raise LifecycleBlocked("Reviewed failed preparation state changed")
        evidence = INPUT.parent / ("azure-first-session-retirement-evidence-" + document["attempt_id"] + ".bin")
        installation.root_path(evidence, mode=0o600)
        if not 1 <= evidence.stat().st_size <= 262144:
            raise LifecycleBlocked("Bounded original failure/selection evidence bundle required")
        failure = evidence.read_bytes()
        if hashlib.sha256(failure).hexdigest() != review["failure_evidence_sha256"]:
            raise LifecycleBlocked("Independently reviewed original failure/selection evidence changed")
        history = CONTROL / "retirements"
        history.mkdir(mode=0o700, exist_ok=True)
        installation.sync_directory(CONTROL)
        installation.root_path(history, directory=True, mode=0o700)
        directory = history / document["attempt_id"]
        directory.mkdir(mode=0o700)
        installation.sync_directory(directory.parent)
        create_once(directory / "input.json", path.read_bytes())
        create_once(directory / "failure-evidence.bin", failure)
        intent = {"schema": 1, "review": review, "input_sha256": snapshot["input_sha256"],
                  "snapshot": snapshot, "started_at": now.isoformat()}
        create_once(directory / "intent.json", raw(intent))
        if retirement_snapshot(path, review["helper_release"], datetime.now(timezone.utc)) != snapshot:
            raise LifecycleBlocked("Preparation changed during retirement; retain sticky partial journal")
        closed_at = datetime.now(timezone.utc)
        if not now <= closed_at < aware(datetime.fromisoformat(review["expires_at"])):
            raise LifecycleBlocked("Retirement approval expired; retain sticky partial journal")
        create_once(directory / "closed.json", raw({
            "schema": 1, "intent_sha256": digest(intent), "closed_at": closed_at.isoformat(),
        }))
        head, _ = retirement_history()
        return head


def observe_probes(path, release):
    from missed_first_session import verify_retirement_link

    with preparation_lock():
        verify_retirement_link(read_input(path, datetime.now(timezone.utc), fresh=False))
        before = retirement_snapshot(path, release, datetime.now(timezone.utc))
        if retirement_snapshot(path, release, datetime.now(timezone.utc)) != before:
            raise LifecycleBlocked("Original failed preparation changed during probe observation")
        return before["artifacts"]


def build_review(input_path=None):
    import fcntl
    import install_azure_host as installation
    import missed_first_session as rollover
    from azure_commission import outside_market, virgin, commissioning_history_digest
    from azure_runtime import read_reviewed_manifest, verify_data_mount, verify_deploy_links, CAD_ACCEPTANCE_KEY
    from azure_stop import DockerHost
    from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity, read_json_url
    from azure.storage.blob import ContainerClient

    if sys.platform != "linux" or os.getuid() != 0:
        raise LifecycleBlocked("Explicit original-host root private derivation required")
    input_path = INPUT if input_path is None else input_path
    now = datetime.now(timezone.utc)
    document = read_input(input_path, now)
    installation.check_host(document["helper_release"])
    outside_market(now)
    daily = read_reviewed_manifest(DAILY)
    manifest = rollover.read_source_credentials(daily)
    runtime = daily["runtime_policy"]
    root = Path(daily["data_root"])
    if runtime["release_sha"] != PREDECESSOR or BOOTSTRAP.exists() or POLICY.exists():
        raise LifecycleBlocked("Only unattempted frozen83 pre-genesis review derivation supported")
    for path, body in (
        (installation.WRAPPER, installation.wrapper(installation.RELEASES / PREDECESSOR).encode()),
        (installation.SUDOERS, installation.sudoers()),
    ):
        installation.root_path(path, mode=0o755 if path == installation.WRAPPER else 0o440)
        if path.read_bytes() != body:
            raise LifecycleBlocked("Original83 controls must remain exact")
    installation.check_abort_controls([installation.RELEASES / PREDECESSOR], required=True)
    if installation.tree_digest(installation.RELEASES / PREDECESSOR) != document["previous_tree_sha256"]:
        raise LifecycleBlocked("Original installed helper tree differs from explicit private binding")
    if hashlib.sha256((installation.RELEASES / PREDECESSOR / "requirements.lock").read_bytes()).hexdigest() \
            != document["previous_lock_sha256"]:
        raise LifecycleBlocked("Original dependency lock differs")
    if read_json_url("http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01",
                     {"Metadata": "true"}).get("resourceId") != runtime["vm_id"]:
        raise LifecycleBlocked("Original VM identity differs")
    CONTROL.mkdir(mode=0o700, exist_ok=True)
    installation.root_path(CONTROL, directory=True, mode=0o700)
    directory = CONTROL / ("review-" + document["attempt_id"])
    with ExitStack() as stack:
        descriptor = os.open(CONTROL / "operation.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        stack.callback(os.close, descriptor)
        installation.root_path(CONTROL / "operation.lock", mode=0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        retired = rollover.verify_retirement_link(document)
        if input_path != INPUT and retired is None:
            raise LifecycleBlocked("A versioned successor input requires an exact closed prior retirement")
        from first_session_closure import history, verify_bound, verify_local

        retained_history = history(document)
        verify_local(retained_history)
        if any(path.name not in {"operation.lock", "retirements", *retained_history["local"]} for path in CONTROL.iterdir()):
            raise LifecycleBlocked("Retained or uncertain first-session preparation excludes a new derivation")
        clients = {name: stack.enter_context(ContainerClient(
            account_url=f"https://{runtime['storage']}.blob.core.windows.net",
            container_name=name, credential=StorageManagedIdentity(), retry_total=0,
            connection_timeout=5, read_timeout=10, logging_enable=False, use_env_settings=False,
        )) for name in ("control", "receipts", "backups")}
        if {row.name for row in clients["control"].list_blobs(timeout=10)} != {
            "owner.json", "controller.json", *verify_bound(clients["control"], retained_history["control"]),
        }:
            raise LifecycleBlocked("Claims, attempts, receipts or recovery exclude private first-session derivation")
        rollover.verify_preparation_artifacts(document, clients["receipts"], clients["backups"])
        owner = strict_document(clients["control"].get_blob_client("owner.json").download_blob(timeout=10).readall())
        if retired is not None:
            controller = strict_document(clients["control"].get_blob_client("controller.json").download_blob(
                timeout=10).readall())
            if (digest(owner) != retired["owner_sha256"] or digest(controller) != retired["controller_sha256"]
                    or digest(runtime) != retired["source_runtime_sha256"]
                    or any(hashlib.sha256(Path(p).read_bytes()).hexdigest() != value
                           for p, value in retired["files"].items())
                    or any(commissioning_history_digest(Path(p)) != value
                           for p, value in retired["trees"].items())
                    or retired["artifacts"] != document["preparation"]["artifacts"]):
                raise LifecycleBlocked("Retirement cannot authorize changed original authority or policies")
            for name, binding in retired["authority_metadata"].items():
                properties = clients["control"].get_blob_client(name).get_blob_properties(timeout=10)
                if (properties.lease.status != "unlocked"
                        or {"etag": properties.etag, "version_id": properties.version_id} != binding):
                    raise LifecycleBlocked("Original retired authority was written or leased")
        identity = Identity(owner["admission"]["session"], runtime["vm_id"], "unused-grant", runtime["release_sha"],
                            digest(runtime), digest(runtime["calendar"]), 1, runtime["image_sha"])
        validate_first_install(daily["first_install"], runtime, {**owner, "observed_at": now.isoformat()}, identity, now)
        calendar = SessionManifest(runtime["calendar"], digest(runtime["calendar"]))
        target_session = rollover.next_preparable_session(calendar, identity.session, now)
        if (owner["generation"] != 1 or owner["paused"] is not False or owner["armed"] is not False
                or owner["recovery"] is not None or owner["gateway_sha"] != digest({})
                or target_session is None or target_session.day != document["target_session"]
                or now < calendar.sessions[identity.session].closes
                or now >= target_session.opens - timedelta(hours=1)):
            raise LifecycleBlocked("Only the genuinely unused missed first-session authority may derive settings")
        virgin(root)
        verify_data_mount(root, runtime["data_uuid"])
        from azure_commission import DEPLOY

        verify_deploy_links(DEPLOY, root)
        host = DockerHost(DEPLOY, time.monotonic() + 90)
        original_containers = {name: host.inspect(name) for name in
                               host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines()}
        if (host.run(["ps", "-q"]).strip() or any(
                re.fullmatch(r"sl-commission-[0-9a-f]{32}-(initial|restored)-(gateway|probe)", name) is None
                and name not in retained_history["settings"]
                for name in original_containers)):
            raise LifecycleBlocked("Only original stopped commissioning containers may precede derivation")
        if retired is not None and {
            name: strict_document(canonical_container_inspect(row)) for name, row in original_containers.items()
        } != retired["containers"]:
            raise LifecycleBlocked("Retirement cannot authorize changed original stopped containers")
        if host.run(["image", "inspect", "--format", '{{index .Config.Labels "org.opencontainers.image.revision"}}',
                     "sha256:" + runtime["image_sha"]]).strip() != PREDECESSOR:
            raise LifecycleBlocked("Original frozen local image label required; no pull/build")
        # Validate the recipient before creating a configuration-only container.
        seal(b"recipient-validation", document["operator_public_key"])
        directory.mkdir(mode=0o700)
        create_once(directory / "input.json", raw(document))
        request = {
            "release_sha": PREDECESSOR, "bot_image_sha": runtime["image_sha"], "storage": runtime["storage"],
            "vm_id": runtime["vm_id"], "data_uuid": runtime["data_uuid"],
            "calendar_first": runtime["calendar"]["first_day"], "calendar_last": runtime["calendar"]["last_day"],
        }
        # UID1000 can reach only these two exact configuration mounts.
        os.chmod(directory, 0o750)
        os.chown(directory, 0, 1000)
        retired_models = None
        if retained_history.get("postroot"):
            retired_id = next(iter(retained_history["postroot"]))
            retired_review = read_reviewed_manifest(CONTROL / "retirements" / retired_id / "retained" / "policy.json")
            retired_selection = retired_review["selection"]
            retired_models = {
                "selected_settings": retired_selection["target_settings"],
                "selected_runtime": retired_selection["target_runtime"],
                "source_settings": retired_selection["source_settings"],
            }
        models, container = derive_models(
            host, runtime, directory, document["attempt_id"], request, document["target_acceptance"],
            **({"retired": retired_models} if retired_models is not None else {}))
        os.chmod(directory, 0o700)
        os.chown(directory, 0, 0)
        selection = {key: value for key, value in document.items()
                     if key not in {"controller_policy_path", "operator_public_key", "target_acceptance",
                                    "exclusive_paper_login_reviewed"}}
        selection.update(source_owner=owner, source_runtime=runtime, **models)
        validate_selection(selection, datetime.now(timezone.utc))
        controller_path = Path(document["controller_policy_path"])
        credentials = Path(daily["credentials_manifest"])
        target_manifest = copy.deepcopy(manifest)
        template = {key: value for key, value in
                    models["target_settings"]["broker"]["observed_cad_acceptance"].items() if key != "account_id"}
        target_manifest["config"][CAD_ACCEPTANCE_KEY] = json.dumps(template, sort_keys=True, separators=(",", ":"))
        commission = {
            "schema": 1, "attempt_id": document["attempt_id"], "expires_at": document["expires_at"],
            **request, "data_root": str(root),
            "exclusive_paper_login_reviewed": document["exclusive_paper_login_reviewed"],
            "credentials_manifest": str(DAILY.with_name("credentials-rollover-" + document["attempt_id"] + ".json")),
        }
        files = (DAILY, STOP, EVIDENCE, READABLE, credentials, controller_path)
        trees = [root / "commissioning", PREPARATION, COMMISSION_BASE,
                 *COMMISSION_BASE.parent.glob(COMMISSION_BASE.name + "-*")]
        review = {
            "selection": selection, "commission": commission,
            "files": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in files},
            "trees": {str(path): commissioning_history_digest(path) for path in trees},
            "containers": {**original_containers, "sl-first-settings-" + document["attempt_id"]: container},
            "target_credentials": target_manifest, "controller_policy_path": str(controller_path),
            "controller_policy": read_reviewed_manifest(controller_path),
        }
        body = raw(review)
        if len(body) > 131072:
            raise LifecycleBlocked("Complete private review exceeds supported native review bound")
        envelope = raw(seal(body, document["operator_public_key"]))
        create_once(directory / "derived.json", raw({
            "schema": 1, "review_sha": digest(review), "encrypted_sha256": hashlib.sha256(envelope).hexdigest(),
        }))
        create_once(POLICY, body)
        # Validate the exact final input locally before any encrypted delivery.
        rollover.load_review()
        create_once(directory / "encrypted.json", envelope)
        clients["receipts"].get_blob_client(
            "first-session-reviews/" + document["attempt_id"] + ".encrypted.json",
        ).upload_blob(envelope, overwrite=False, timeout=10)
        candidate = rollover.Rollover(
            review, host, clients["control"], clients["receipts"], clients["backups"],
        )
        candidate.documents()
        candidate.check()
        actual = strict_document(clients["control"].get_blob_client("owner.json").download_blob(timeout=10).readall())
        if actual != owner:
            raise LifecycleBlocked("Original owner changed during private derivation; no qualification authorized")
        virgin(root)
        if host.run(["ps", "-q"]).strip() or any(
                canonical_container_inspect(host.inspect(name)) != canonical_container_inspect(value)
                for name, value in original_containers.items()):
            raise LifecycleBlocked("Original stopped containers changed during private derivation")
        print("Private review derived and encrypted; no login/session. Full-model SHA " + digest(review))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--build", action="store_true")
    actions.add_argument("--observe-retirement", action="store_true")
    actions.add_argument("--retire-prederivation", action="store_true")
    actions.add_argument("--observe-probes", action="store_true")
    actions.add_argument("--observe-derived-closure", action="store_true")
    actions.add_argument("--close-derived", action="store_true")
    actions.add_argument("--finalize-derived-closure", action="store_true")
    actions.add_argument("--observe-qualified-closure", action="store_true")
    actions.add_argument("--close-qualified", action="store_true")
    actions.add_argument("--finalize-qualified-closure", action="store_true")
    actions.add_argument("--create-key", type=Path)
    actions.add_argument("--download", action="store_true")
    parser.add_argument("--private-key", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--storage")
    parser.add_argument("--attempt")
    parser.add_argument("--subscription")
    parser.add_argument("--tenant")
    parser.add_argument("--principal-id")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--helper-release")
    args = parser.parse_args()
    try:
        if any((args.observe_derived_closure, args.close_derived, args.finalize_derived_closure,
                args.observe_qualified_closure, args.close_qualified, args.finalize_qualified_closure)):
            from first_session_closure import root_close

            if not args.helper_release or re.fullmatch("[0-9a-f]{40}", args.helper_release) is None:
                raise LifecycleBlocked("Exact reviewed-main closure helper release required")
            result = root_close(
                INPUT if args.input is None else args.input, args.helper_release,
                observe=args.observe_derived_closure or args.observe_qualified_closure,
                finalize=args.finalize_derived_closure or args.finalize_qualified_closure,
                postroot=args.observe_qualified_closure or args.close_qualified or args.finalize_qualified_closure)
            print("SL_DERIVED_CLOSURE " + json.dumps(result, sort_keys=True))
        elif args.build:
            build_review(args.input)
        elif args.observe_probes:
            if not args.helper_release:
                raise LifecycleBlocked("Exact reviewed-main helper release required")
            print("SL_PROBE_BASELINE " + json.dumps(observe_probes(
                INPUT if args.input is None else args.input, args.helper_release,
            ), sort_keys=True))
        elif args.observe_retirement or args.retire_prederivation:
            if args.observe_retirement and not args.helper_release:
                raise LifecycleBlocked("Exact reviewed-main helper release required for observation")
            checksum = retire_prederivation(
                INPUT if args.input is None else args.input,
                observe_release=args.helper_release if args.observe_retirement else None,
            )
            print("SL_PREPARATION " + json.dumps({"schema": 1, "sha256": checksum,
                                                "action": "observe" if args.observe_retirement else "retired"}))
        elif args.create_key:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa

            private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
            write_operator_file(args.create_key, private.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
            ))
            write_operator_file(args.create_key.with_suffix(".pub"), private.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
            ))
            print("Private operator key created; deliver only its .pub file through the approved channel.")
        else:
            if (not args.private_key or not args.output or not args.storage or not args.attempt
                    or re.fullmatch("[a-z0-9]{3,24}", args.storage) is None
                    or re.fullmatch("[0-9a-f]{32}", args.attempt) is None):
                raise LifecycleBlocked("Exact private key/output and original storage/attempt required")
            from azure_first_session_operator import SelectedRolloverIdentity
            from azure.storage.blob import ContainerClient

            identity = SelectedRolloverIdentity(args.subscription, args.tenant, args.principal_id)
            identity.get_token("https://storage.azure.com/.default")
            with ContainerClient(
                account_url=f"https://{args.storage}.blob.core.windows.net", container_name="receipts",
                credential=identity, retry_total=0, connection_timeout=5, read_timeout=10,
                logging_enable=False, use_env_settings=False,
            ) as container:
                encrypted = container.get_blob_client(
                    "first-session-reviews/" + args.attempt + ".encrypted.json",
                ).download_blob(offset=0, length=262145, timeout=10).readall()
            if len(encrypted) > 262144:
                raise LifecycleBlocked("Private review envelope exceeds supported delivery bound")
            body = unseal(strict_document(encrypted), args.private_key.read_bytes())
            review = strict_document(body)
            if review["selection"]["attempt_id"] != args.attempt or review["selection"]["source_runtime"]["storage"] != args.storage:
                raise LifecycleBlocked("Decrypted review differs from exact original selection")
            validate_selection(review["selection"], datetime.now(timezone.utc))
            write_operator_file(args.output, body)
            print("Complete private review received without displaying values; SHA " + digest(review))
        return 0
    except Exception as error:
        print("SL_FAILURE " + json.dumps({"schema": 1, "error_type": type(error).__name__,
                                         "action": "preserve_private_review_no_replay"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
