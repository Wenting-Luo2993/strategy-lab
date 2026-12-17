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
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from docker_identity import canonical_container_inspect
from missed_first_session import (
    BOOTSTRAP, COMMISSION_BASE, CONTROL, DAILY, EVIDENCE, POLICY, PREDECESSOR,
    PREPARATION, READABLE, STOP, raw, validate_selection,
)
from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, SessionManifest, aware, digest
from vibe.trading_bot.core.first_install import create_once, validate_first_install
from vibe.trading_bot.core.shutdown_receipt import strict_document

INPUT = Path("/etc/strategy-lab/azure-first-session-review-input.json")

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


def derive_models(host, runtime, directory, attempt, request, acceptance):
    from azure_runtime import read_reviewed_manifest
    from azure_stop import DockerHost

    output = directory / "output"
    output.mkdir(mode=0o700)
    os.chown(output, 1000, 1000)
    create_once(directory / "request.json", raw({
        "source_runtime": runtime, "request": request, "target_acceptance": acceptance,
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
    return read_reviewed_manifest(path), host.inspect(name)


def build_review():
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
    installation.root_path(INPUT, mode=0o600)
    document = read_reviewed_manifest(INPUT)
    fields = {
        "schema", "attempt_id", "expires_at", "helper_release", "previous_tree_sha256",
        "previous_lock_sha256", "target_session", "target_grant", "target_acceptance",
        "controller_policy_path", "operator_public_key", "exclusive_paper_login_reviewed",
    }
    now = datetime.now(timezone.utc)
    if (set(document) != fields or type(document["schema"]) is not int or document["schema"] != 1
            or document["exclusive_paper_login_reviewed"] is not True
            or any(re.fullmatch("[0-9a-f]{32}", document[key]) is None for key in ("attempt_id", "target_grant"))
            or any(re.fullmatch("[0-9a-f]{64}", document[key]) is None
                   for key in ("previous_tree_sha256", "previous_lock_sha256"))
            or set(document["target_acceptance"]) != {"session_date", "accepted_at", "expires_at"}
            or document["target_acceptance"]["session_date"] != document["target_session"]
            or not now < aware(datetime.fromisoformat(document["expires_at"])) <= now + timedelta(minutes=15)):
        raise LifecycleBlocked("Exact short-lived private review derivation input required")
    installation.check_host(document["helper_release"])
    outside_market(now)
    daily = read_reviewed_manifest(DAILY)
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
        if any(path.name != "operation.lock" for path in CONTROL.iterdir()):
            raise LifecycleBlocked("Retained or uncertain first-session preparation excludes a new derivation")
        clients = {name: stack.enter_context(ContainerClient(
            account_url=f"https://{runtime['storage']}.blob.core.windows.net",
            container_name=name, credential=StorageManagedIdentity(), retry_total=0,
            connection_timeout=5, read_timeout=10, logging_enable=False, use_env_settings=False,
        )) for name in ("control", "receipts", "backups")}
        if ({row.name for row in clients["control"].list_blobs(timeout=10)} != {"owner.json", "controller.json"}
                or any(next(clients[name].list_blobs(timeout=10), None) is not None for name in ("receipts", "backups"))):
            raise LifecycleBlocked("Claims, attempts, receipts or recovery exclude private first-session derivation")
        owner = strict_document(clients["control"].get_blob_client("owner.json").download_blob(timeout=10).readall())
        identity = Identity(owner["admission"]["session"], runtime["vm_id"], "unused-grant", runtime["release_sha"],
                            digest(runtime), digest(runtime["calendar"]), 1, runtime["image_sha"])
        validate_first_install(daily["first_install"], runtime, {**owner, "observed_at": now.isoformat()}, identity, now)
        calendar = SessionManifest(runtime["calendar"], digest(runtime["calendar"]))
        eligible = [row for day, row in sorted(calendar.sessions.items())
                    if day > identity.session and row is not None and row.eligible]
        if (owner["generation"] != 1 or owner["paused"] is not False or owner["armed"] is not False
                or owner["recovery"] is not None or owner["gateway_sha"] != digest({})
                or not eligible or eligible[0].day != document["target_session"]
                or now < calendar.sessions[identity.session].closes
                or now >= eligible[0].opens - timedelta(hours=1)):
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
                for name in original_containers)):
            raise LifecycleBlocked("Only original stopped commissioning containers may precede derivation")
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
        models, container = derive_models(host, runtime, directory, document["attempt_id"],
                                         request, document["target_acceptance"])
        os.chmod(directory, 0o700)
        os.chown(directory, 0, 0)
        selection = {key: value for key, value in document.items()
                     if key not in {"controller_policy_path", "operator_public_key", "target_acceptance",
                                    "exclusive_paper_login_reviewed"}}
        selection.update(source_owner=owner, source_runtime=runtime, **models)
        validate_selection(selection, datetime.now(timezone.utc))
        controller_path = Path(document["controller_policy_path"])
        credentials = Path(daily["credentials_manifest"])
        manifest = read_reviewed_manifest(credentials)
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
    actions.add_argument("--create-key", type=Path)
    actions.add_argument("--download", action="store_true")
    parser.add_argument("--private-key", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--storage")
    parser.add_argument("--attempt")
    parser.add_argument("--subscription")
    parser.add_argument("--tenant")
    parser.add_argument("--principal-id")
    args = parser.parse_args()
    try:
        if args.build:
            build_review()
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
