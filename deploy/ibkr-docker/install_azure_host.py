"""Operator-only root helper preparation/migration; never invokes the daily wrapper."""

import argparse
import base64
import csv
import hashlib
import importlib.util
import io
import json
import marshal
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from prepare_azure_host import PreparationBlocked, SOURCES, wheel_lock

REPO = Path("/opt/strategy-lab")
RELEASES = Path("/opt/strategy-lab-host/releases")
WRAPPER = Path("/usr/local/sbin/strategy-lab-azure-resume")
SUDOERS = Path("/etc/sudoers.d/strategy-lab-azure-resume")
DAILY_POLICY = Path("/etc/strategy-lab/azure-daily.json")
BOOTSTRAP = Path("/run/strategy-lab/bootstrap.json")
LEGACY_SHA = "053ce752f1a0ef21d15436724a46e71013ab3ce0"
MODERN_SHA = "a50f79defc425c74ad01bb7495a1dd74f4cec9ef"
RELEASED_SHA = "796232cb28c0788bbe1536740ea75ba7395a0039"
COMMISSION_SHA = "9dfeeeafce080f3f417bc5f1f9c02d09c6400dde"
COMMISSION_SOURCES = (
    "deploy/ibkr-docker/azure_commission.py",
    "deploy/ibkr-docker/azure_resume.py",
    "deploy/ibkr-docker/azure_runtime.py",
    "deploy/ibkr-docker/azure_stop.py",
    "deploy/ibkr-docker/azure_controller.py",
    "vibe/__init__.py",
    "vibe/trading_bot/__init__.py",
    "vibe/trading_bot/core/__init__.py",
    "vibe/trading_bot/core/azure_coordination.py",
    "vibe/trading_bot/core/daily_lifecycle.py",
    "vibe/trading_bot/core/first_install.py",
    "vibe/trading_bot/core/durable_files.py",
    "vibe/trading_bot/core/recovery_sets.py",
    "vibe/trading_bot/core/shutdown_receipt.py",
    "vibe/trading_bot/core/shutdown_snapshot.py",
    "vibe/trading_bot/brokers/__init__.py",
    "vibe/trading_bot/brokers/base.py",
    "vibe/trading_bot/storage/__init__.py",
    "vibe/trading_bot/storage/sqlite_store.py",
    "vibe/trading_bot/storage/sync.py",
)
PRE_COMMISSION_SOURCES = tuple(name for name in COMMISSION_SOURCES if name != "deploy/ibkr-docker/azure_commission.py")
LEGACY_SOURCES = tuple(name for name in PRE_COMMISSION_SOURCES if name != "vibe/trading_bot/core/first_install.py")
CACHED_COMMISSION_SHA = "e874babc225f1252897dee7aa8afb488dec4aead"
CACHED_COMMISSION_SOURCES = (
    "deploy/ibkr-docker/docker_identity.py",
    "deploy/ibkr-docker/capital_requalification.py",
    *COMMISSION_SOURCES,
)
PREDECESSORS = (LEGACY_SHA, MODERN_SHA, RELEASED_SHA, COMMISSION_SHA, CACHED_COMMISSION_SHA)
READINESS_SHA = "a9317843b9873012df47d185e8a88490e1d12aa5"
CONFIG_CHECK_SHA = "27f629c6fb1fc7efbd84e7ad97ba1952ce6f37bf"
UNUSED_FIRST_SHA = "83aae1f7592e6973680a41ef103aba9bd670d862"
COMMISSION_POLICY = Path("/etc/strategy-lab/azure-commission.json")
COMMISSION_CONTROL = Path("/var/lib/strategy-lab-commission")
HOST_ACTIVATION = Path("/etc/strategy-lab/azure-host-activation.json")
HOST_ACTIVATION_REVIEW = Path("/etc/strategy-lab/azure-host-activation-review.json")
HOST_ACTIVATION_STATE = Path("/var/lib/strategy-lab-host-activation")
DEPLOY_LOCK = Path("/tmp/strategy-lab-deploy.lock")
BUILD_ENV = {
    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
    "PYTHONDONTWRITEBYTECODE": "1", "PIP_CONFIG_FILE": "/dev/null", "GIT_OPTIONAL_LOCKS": "0",
}


def sha256(body):
    return hashlib.sha256(body).hexdigest()


def present(path):
    return os.path.lexists(path)


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def root_path(path, *, directory=False, mode=None):
    metadata = path.lstat()
    if (
        path.resolve() != path or metadata.st_uid != 0
        or metadata.st_mode & 0o022
        or (not stat.S_ISDIR(metadata.st_mode) if directory else
            not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1)
        or (mode is not None and stat.S_IMODE(metadata.st_mode) != mode)
    ):
        raise PreparationBlocked("Helper installation path is not original, restricted and root-owned")


def write_new(path, body, mode):
    with path.open("xb") as stream:
        os.fchmod(stream.fileno(), mode)
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(path.parent)


def tree_digest(root, *, excluded=()):
    """Fingerprint a restricted tree without following the finite venv aliases."""
    root_path(root, directory=True)
    entries = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if name in excluded:
            continue
        metadata = path.lstat()
        if path.is_symlink():
            if name not in {"venv/lib64", "venv/bin/python", "venv/bin/python3", "venv/bin/python3.12"}:
                raise PreparationBlocked("Unknown helper installation alias")
            value = os.readlink(path)
            if metadata.st_uid != 0:
                raise PreparationBlocked("Helper alias is not root-owned")
        else:
            root_path(path, directory=path.is_dir())
            value = None if path.is_dir() else sha256(path.read_bytes())
        entries[name] = [stat.S_IMODE(metadata.st_mode), value]
    return sha256(json.dumps(entries, sort_keys=True).encode())


def verify_bundle(bundle, expected_sha, *, sources=SOURCES, source_caches=False):
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    if (
        set(manifest) != {"schema", "release_sha", "candidate_only", "runtime", "source", "wheels", "requirements_sha"}
        or type(manifest["schema"]) is not int or manifest["schema"] != 1 or manifest["candidate_only"] is not False
        or manifest["release_sha"] != expected_sha or re.fullmatch("[0-9a-f]{40}", expected_sha) is None
        or manifest["runtime"] != "Ubuntu24.04-Python3.12-x86_64"
        or set(manifest["source"]) != set(sources)
    ):
        raise PreparationBlocked("An exact installable reviewed-main host bundle is required")
    if (bundle / "source").is_symlink() or (bundle / "wheels").is_symlink():
        raise PreparationBlocked("Helper bundle roots cannot be aliases")
    actual = set()
    for path in (bundle / "source").rglob("*"):
        if path.is_symlink():
            raise PreparationBlocked("Helper bundle aliases are unsupported")
        if path.is_file():
            if source_caches and path.suffix == ".pyc":
                continue
            name = path.relative_to(bundle / "source").as_posix()
            actual.add(name)
            if name not in manifest["source"] or hashlib.sha256(path.read_bytes()).hexdigest() != manifest["source"][name]:
                raise PreparationBlocked("Helper source hash differs from reviewed bundle")
    if actual != set(sources):
        raise PreparationBlocked("Required helper source is missing")
    wheels, lock = wheel_lock(bundle / "wheels")
    if wheels != manifest["wheels"] or (bundle / "requirements.lock").read_bytes() != lock.encode() or (
        hashlib.sha256(lock.encode()).hexdigest() != manifest["requirements_sha"]
    ):
        raise PreparationBlocked("Helper dependency lock differs from reviewed bundle")
    return manifest


def launcher(release):
    return (
        "import sys\n"
        f"sys.path.insert(0, {str(release / 'source')!r})\n"
        f"sys.path.insert(0, {str(release / 'source' / 'deploy' / 'ibkr-docker')!r})\n"
        "import azure_resume\n"
        "raise SystemExit(azure_resume.main())\n"
    )


def stop_launcher(release, *, deploy=None, activation_path=None, controls=None):
    deploy = deploy or REPO / "deploy" / "ibkr-docker"
    activation_path = activation_path or HOST_ACTIVATION
    controls = controls or activation_controls()
    return (
        "import sys\nfrom pathlib import Path\n"
        f"sys.path[:0] = [{str(release / 'source' / 'deploy' / 'ibkr-docker')!r}, "
        f"{str(release / 'source')!r}]\n"
        "import install_azure_host as host\n"
        f"raise SystemExit(host.installed_stop(Path({str(release)!r}), "
        f"Path({str(deploy)!r}), Path({str(activation_path)!r}), "
        f"tuple(Path(p) for p in {tuple(str(path) for path in controls)!r})))\n"
    )


def stop_wrapper(release):
    return (
        "#!/bin/sh\nset -eu\n"
        "exec /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin PYTHONDONTWRITEBYTECODE=1 "
        f'{release}/venv/bin/python -I -B {release}/stop_launcher.py "$@"\n'
    ).encode()


def activation_controls():
    return (WRAPPER, SUDOERS, WRAPPER.with_name("strategy-lab-azure-commission-abort"),
            SUDOERS.with_name("strategy-lab-azure-commission-abort"))


def wrapper(release, *, historical=False):
    path = release.as_posix()
    return (
        "#!/bin/sh\nset -eu\n"
        '[ "$#" -eq 0 ] || exit 2\n'
        "exec /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin "
        f"PYTHONDONTWRITEBYTECODE=1 {path}/venv/bin/python -I "
        f"{'' if historical else '-B '}{path}/launcher.py\n"
    )


def abort_wrapper(release, *, historical=False):
    return wrapper(release, historical=historical).replace(
        f"{release.as_posix()}/launcher.py\n",
        f"{release.as_posix()}/launcher.py --commission-abort\n",
    )


def check_abort_controls(releases, *, required=False):
    executable = WRAPPER.with_name("strategy-lab-azure-commission-abort")
    rule = SUDOERS.with_name("strategy-lab-azure-commission-abort")
    for path, bodies, mode in (
        (executable, [abort_wrapper(release, historical=release.name in PREDECESSORS).encode()
                      for release in releases], 0o755),
        (rule, [f'ubuntu ALL=(root) NOPASSWD: {executable} ""\n'.encode()], 0o440),
    ):
        if not present(path):
            if required:
                raise PreparationBlocked("Exact predecessor commissioning abort controls are missing")
            continue
        root_path(path, mode=mode)
        if path.read_bytes() not in bodies:
            raise PreparationBlocked("Unknown commissioning abort control; preserve it for review")


def install_abort_controls(release, *, previous=None):
    """Finite additional no-argument stop capability; never broaden the daily grant."""
    executable = WRAPPER.with_name("strategy-lab-azure-commission-abort")
    rule = SUDOERS.with_name("strategy-lab-azure-commission-abort")
    desired = (
        (executable, abort_wrapper(release).encode(), 0o755),
        (rule, f'ubuntu ALL=(root) NOPASSWD: {executable} ""\n'.encode(), 0o440),
    )
    for path, body, mode in desired:
        if present(path):
            root_path(path, mode=mode)
            if path.read_bytes() == body:
                continue
            if previous is None or path != executable or path.read_bytes() != abort_wrapper(
                previous, historical=previous.name not in (READINESS_SHA, CONFIG_CHECK_SHA),
            ).encode():
                raise PreparationBlocked("Unknown commissioning abort control; preserve it for review")
        temporary = path.with_suffix(".new")
        if present(temporary):
            root_path(temporary, mode=mode)
            if temporary.read_bytes() != body:
                raise PreparationBlocked("Interrupted abort control differs from the recorded release")
        else:
            write_new(temporary, body, mode)
        if path == rule:
            subprocess.run(["visudo", "-cf", str(temporary)], check=True, capture_output=True, env=BUILD_ENV)
        os.rename(temporary, path)
        sync_directory(path.parent)


def copy_reviewed_manifest(source, destination):
    from azure_runtime import read_reviewed_manifest, validate_manifest

    if os.getuid() != 0 or destination != DAILY_POLICY.with_name("azure-credentials-readable.json"):
        raise PreparationBlocked("Only the fixed deployment-readable metadata copy is supported")
    root_path(source, mode=0o600)
    root_path(destination.parent, directory=True)
    document = read_reviewed_manifest(source)
    validate_manifest(document)
    body = json.dumps(document, sort_keys=True).encode()
    if present(destination):
        root_path(destination, mode=0o640)
        if destination.stat().st_gid != 1000 or destination.read_bytes() != body:
            raise PreparationBlocked("Existing metadata copy differs; explicit review required")
        return
    write_new(destination, body, 0o640)
    os.chown(destination, 0, 1000)
    with destination.open("rb") as stream:
        os.fsync(stream.fileno())
    sync_directory(destination.parent)


def check_host(sha):
    if sys.platform != "linux" or sys.version_info[:2] != (3, 12) or os.getuid() != 0:
        raise PreparationBlocked("Initial helper installation requires root on Ubuntu Python3.12")
    if 'VERSION_ID="24.04"' not in Path("/etc/os-release").read_text():
        raise PreparationBlocked("Reviewed Ubuntu24.04 host required")
    for args in (["branch", "--show-current"], ["rev-parse", "HEAD"], ["rev-parse", "origin/main"]):
        result = subprocess.check_output(
            ["git", "-c", f"safe.directory={REPO}", "-C", str(REPO), *args], text=True, env=BUILD_ENV,
        ).strip()
        if result != ("main" if args[0] == "branch" else sha):
            raise PreparationBlocked("Actual host must match the reviewed main revision")
    if subprocess.check_output(
        ["git", "-c", f"safe.directory={REPO}", "-C", str(REPO), "status", "--porcelain"],
        text=True, env=BUILD_ENV,
    ).strip():
        raise PreparationBlocked("Actual host source is not clean")


def check_parents():
    for parent in (RELEASES, RELEASES.parent, WRAPPER.parent, SUDOERS.parent):
        root_path(parent, directory=True)


def build_venv(release):
    python = release / "venv" / "bin" / "python"
    subprocess.run([sys.executable, "-I", "-m", "venv", str(release / "venv")],
                   check=True, env=BUILD_ENV, capture_output=True)
    subprocess.run([str(python), "-I", "-m", "pip", "--isolated", "install", "--no-index", "--require-hashes",
                    "--find-links", str(release / "wheels"), "-r", str(release / "requirements.lock")],
                   check=True, env=BUILD_ENV, capture_output=True)
    subprocess.run([str(python), "-I", "-m", "pip", "--isolated", "check"],
                   check=True, env=BUILD_ENV, capture_output=True)


def build_release(bundle, sha, manifest):
    release = RELEASES / sha
    release.mkdir(mode=0o755)
    sync_directory(RELEASES)
    shutil.copytree(bundle / "source", release / "source")
    shutil.copytree(bundle / "wheels", release / "wheels")
    shutil.copyfile(bundle / "requirements.lock", release / "requirements.lock")
    (release / "manifest.json").write_text(json.dumps(manifest, sort_keys=True))
    for path in release.rglob("*"):
        if path.is_symlink():
            raise PreparationBlocked("Copied helper bundle contains an alias")
        path.chmod(0o755 if path.is_dir() else 0o644)
    verify_bundle(release, sha)
    for name in manifest["source"]:
        path = release.joinpath("source", *name.split("/"))
        original = subprocess.check_output(
            ["git", "-c", f"safe.directory={REPO}", "-C", str(REPO), "show", f"{sha}:{name}"], env=BUILD_ENV,
        )
        if path.read_bytes() != original:
            raise PreparationBlocked("Installed source differs from actual reviewed main")
    build_venv(release)
    python = str(release / "venv" / "bin" / "python")
    (release / "launcher.py").write_text(launcher(release))
    (release / "stop_launcher.py").write_text(stop_launcher(release))
    subprocess.run([python, "-B", "-I", "-c", (
        f"import sys;sys.path[:0]=[{str(release / 'source')!r},"
        f"{str(release / 'source' / 'deploy' / 'ibkr-docker')!r}];"
        "import azure_resume,azure_stop;from azure.storage.blob import ContainerClient"
    )], check=True, env=BUILD_ENV, capture_output=True)
    for path in release.rglob("*"):
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() or path.parent.name == "bin" else 0o644)
            if path.is_file():
                with path.open("rb") as stream:
                    os.fsync(stream.fileno())
    for directory in sorted((path for path in release.rglob("*") if path.is_dir() and not path.is_symlink()),
                            key=lambda path: len(path.parts), reverse=True):
        sync_directory(directory)
    sync_directory(release)


def sudoers():
    return f'ubuntu ALL=(root) NOPASSWD: {WRAPPER} ""\n'.encode()


def install(bundle, sha):
    check_host(sha)
    manifest = verify_bundle(bundle, sha)
    release = RELEASES / sha
    if any(present(path) for path in (release, WRAPPER, SUDOERS)):
        raise PreparationBlocked("Existing helper installation requires separately reviewed migration")
    RELEASES.mkdir(parents=True, mode=0o755, exist_ok=True)
    check_parents()
    build_release(bundle, sha, manifest)
    temporary = WRAPPER.with_suffix(".new")
    write_new(temporary, wrapper(release).encode(), 0o755)
    os.rename(temporary, WRAPPER)
    temporary_rule = SUDOERS.with_suffix(".new")
    write_new(temporary_rule, sudoers(), 0o440)
    subprocess.run(["visudo", "-cf", str(temporary_rule)], check=True)
    os.rename(temporary_rule, SUDOERS)
    for parent in (WRAPPER.parent, SUDOERS.parent):
        sync_directory(parent)
    install_abort_controls(release)


def verify_bytecode(path, source, body, *, code_equality=False):
    raw = path.read_bytes()
    optimization = re.fullmatch(r".+\.cpython-312(?:\.opt-([12]))?\.pyc", path.name)
    if (
        optimization is None or raw[:4] != importlib.util.MAGIC_NUMBER
        or raw[4:8] not in (b"\0\0\0\0", b"\1\0\0\0", b"\3\0\0\0")
    ):
        raise PreparationBlocked("Installed helper bytecode header differs from the native runtime")
    # marshal reference flags depend on holding the code object, as import/py_compile do.
    code = compile(body, str(source), "exec", dont_inherit=True, optimize=int(optimization[1] or "0"))
    if code_equality:
        # Tree-pinned e874/a931/main27 venvs or e874-only source caches, never arbitrary bytecode.
        def same(observed, expected):
            if type(observed) is not type(expected):
                return False
            if isinstance(expected, type(code)):
                return (observed == expected and observed.co_filename == expected.co_filename
                        and same(observed.co_consts, expected.co_consts))
            if isinstance(expected, tuple):
                return len(observed) == len(expected) and all(same(a, b) for a, b in zip(observed, expected))
            return observed == expected

        try:
            stream = io.BytesIO(raw[16:])
            observed = marshal.load(stream)
            if same(observed, code) and stream.tell() == len(raw) - 16:
                return
        except (ValueError, EOFError, TypeError):
            pass
        raise PreparationBlocked("Pinned helper bytecode code/path differs from its reviewed source")
    if raw[16:] != marshal.dumps(code):
        raise PreparationBlocked("Installed helper bytecode differs from its reviewed source")


def compare_venv(actual, expected, *, code_equality=False):
    """Compare with a freshly built trusted environment, never execute the old interpreter."""
    files = lambda root: {path.relative_to(root) for path in root.rglob("*")}
    if files(actual) != files(expected):
        raise PreparationBlocked("Installed helper environment has missing or unknown files")
    for relative in sorted(files(expected)):
        old, fresh = actual / relative, expected / relative
        if fresh.is_symlink():
            if not old.is_symlink() or os.readlink(old) != os.readlink(fresh):
                raise PreparationBlocked("Installed helper interpreter alias differs from the native runtime")
        elif fresh.is_dir():
            if not old.is_dir() or old.is_symlink():
                raise PreparationBlocked("Installed helper environment directory differs")
        elif fresh.suffix == ".pyc":
            source = Path(importlib.util.source_from_cache(str(old)))
            trusted = Path(importlib.util.source_from_cache(str(fresh)))
            verify_bytecode(old, source, trusted.read_bytes(), code_equality=code_equality)
        elif fresh.name == "RECORD":
            with fresh.open(newline="") as stream:
                reference = {row[0]: bool(row[1]) for row in csv.reader(stream)}
            with old.open(newline="") as stream:
                rows = list(csv.reader(stream))
            if len(rows) != len(reference) or {row[0]: bool(row[1]) for row in rows} != reference:
                raise PreparationBlocked("Installed dependency RECORD inventory differs")
            for name, checksum, size in rows:
                target = (old.parent.parent / name).resolve()
                if not target.is_relative_to(actual.resolve()):
                    raise PreparationBlocked("Installed dependency RECORD escapes its environment")
                if checksum:
                    body = target.read_bytes()
                    digest = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b"=").decode()
                    if checksum != "sha256=" + digest or size != str(len(body)):
                        raise PreparationBlocked("Installed dependency RECORD hash differs")
        else:
            wanted = fresh.read_bytes()
            if relative.parts[0] == "bin" or relative.name == "pyvenv.cfg":
                wanted = wanted.replace(str(expected).encode(), str(actual).encode())
            observed = old.read_bytes()
            if relative.name == "pyvenv.cfg":
                wanted = b"\n".join(line for line in wanted.splitlines() if not line.startswith(b"command = "))
                observed = b"\n".join(line for line in observed.splitlines() if not line.startswith(b"command = "))
            if wanted != observed:
                raise PreparationBlocked(
                    f"Installed helper environment differs from the pinned native package ({relative.as_posix()})"
                )


def verify_previous(previous, previous_lock, workspace):
    if previous not in (*PREDECESSORS, READINESS_SHA, CONFIG_CHECK_SHA, UNUSED_FIRST_SHA):
        raise PreparationBlocked("Unknown helper predecessor")
    release = RELEASES / previous
    before = tree_digest(release)
    expected = {"source", "wheels", "requirements.lock", "venv", "launcher.py"}
    if previous != LEGACY_SHA:
        expected.add("manifest.json")
    if {path.name for path in release.iterdir()} != expected:
        raise PreparationBlocked("Unknown or partial predecessor release")
    lock = (release / "requirements.lock").read_bytes()
    if re.fullmatch("[0-9a-f]{64}", previous_lock) is None or sha256(lock) != previous_lock:
        raise PreparationBlocked("Predecessor dependency lock differs from the independently reviewed original bundle")
    _, pinned = wheel_lock(release / "wheels")
    if pinned.encode() != lock:
        raise PreparationBlocked("Predecessor wheels differ from the independently reviewed lock")
    inventory = (CACHED_COMMISSION_SOURCES if previous in (CACHED_COMMISSION_SHA, READINESS_SHA, CONFIG_CHECK_SHA, UNUSED_FIRST_SHA) else
                 LEGACY_SOURCES if previous == LEGACY_SHA else
                 COMMISSION_SOURCES if previous == COMMISSION_SHA else PRE_COMMISSION_SOURCES)
    if previous != LEGACY_SHA:
        verify_bundle(release, previous, sources=inventory, source_caches=previous == CACHED_COMMISSION_SHA)
    sources = {}
    for name in inventory:
        body = subprocess.check_output(
            ["git", "-c", f"safe.directory={REPO}", "-C", str(REPO), "show", f"{previous}:{name}"], env=BUILD_ENV,
        )
        if release.joinpath("source", *name.split("/")).read_bytes() != body:
            raise PreparationBlocked("Predecessor helper source differs from the supported installed revision")
        sources[name] = body
    for path in (release / "source").rglob("*"):
        if path.is_file():
            name = path.relative_to(release / "source").as_posix()
            if name not in sources:
                if path.suffix != ".pyc":
                    raise PreparationBlocked("Unknown predecessor helper source file")
                source = Path(importlib.util.source_from_cache(str(path)))
                original = source.relative_to(release / "source").as_posix()
                if original not in sources:
                    raise PreparationBlocked("Unknown predecessor helper bytecode")
                verify_bytecode(path, source, sources[original], code_equality=previous == CACHED_COMMISSION_SHA)
    if (release / "launcher.py").read_bytes() != launcher(release).encode():
        raise PreparationBlocked("Predecessor launcher differs from the fixed installed helper")
    with tempfile.TemporaryDirectory(prefix="verify-", dir=workspace) as directory:
        container = Path(directory)
        padding = len(str(release)) - len(str(container)) - 1
        if padding < 1:
            raise PreparationBlocked("Native verification workspace cannot reproduce the predecessor path layout")
        # pip changes console-script shebangs at path-length limits; compare identical layouts.
        reference = container / ("v" * padding)
        reference.mkdir(mode=0o700)
        (reference / "wheels").symlink_to(release / "wheels", target_is_directory=True)
        (reference / "requirements.lock").write_bytes(lock)
        build_venv(reference)
        compare_venv(release / "venv", reference / "venv",
                     code_equality=previous in (CACHED_COMMISSION_SHA, READINESS_SHA, CONFIG_CHECK_SHA, UNUSED_FIRST_SHA))
    if tree_digest(release) != before:
        raise PreparationBlocked("Predecessor installation changed during verification")
    return before


def check_uncommissioned(*, commissioning=False):
    import pwd

    if pwd.getpwnam("ubuntu").pw_uid != 1000:
        raise PreparationBlocked("Supported deployment account must be ubuntu UID1000")
    paths = (DAILY_POLICY, BOOTSTRAP)
    if commissioning:
        paths += (COMMISSION_POLICY, COMMISSION_CONTROL)
    for path in paths:
        if present(path.parent):
            root_path(path.parent, directory=True)
        if present(path):
            raise PreparationBlocked("Migration requires absent daily/boot and applicable commissioning controls")


def save_transaction(path, document):
    temporary = path.with_suffix(".new")
    write_new(temporary, json.dumps(document, sort_keys=True).encode(), 0o600)
    os.replace(temporary, path)
    sync_directory(path.parent)


def reviewed_document(path):
    root_path(path, mode=0o600)
    if path.stat().st_size > 1024 * 1024:
        raise PreparationBlocked("Reviewed helper migration document exceeds its bound")

    def unique(pairs):
        document = {}
        for key, value in pairs:
            if key in document:
                raise PreparationBlocked("Duplicate helper migration field")
            document[key] = value
        return document

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


class CacheOnlyMigration:
    """Finite e874 exception: retain the original installation and every cache byte."""

    def __init__(self, path, original_tree, transactions):
        self.path, self.descriptor = path, None
        self.document = reviewed_document(path)
        fields = {
            "schema", "previous_release", "original_tree_sha256", "observed_tree_sha256",
            "predecessor_transaction_sha256", "commission_policy_sha256",
            "commission_active_sha256", "commission_aborted_sha256", "history_sha256",
        }
        if (
            not isinstance(self.document, dict) or set(self.document) != fields or type(self.document["schema"]) is not int
            or self.document["schema"] != 1
            or self.document["previous_release"] != CACHED_COMMISSION_SHA
            or self.document["original_tree_sha256"] != original_tree
            or any(not isinstance(value, str) or re.fullmatch("[0-9a-f]{64}", value) is None
                   for key, value in self.document.items() if key.endswith("_sha256"))
        ):
            raise PreparationBlocked("Exact root-reviewed e874 original/cache/attempt bindings required")
        self.review_sha = sha256(path.read_bytes())
        self.original_record = transactions / f"{COMMISSION_SHA}-{CACHED_COMMISSION_SHA}.json"

    def acquire(self):
        import fcntl

        root_path(COMMISSION_CONTROL, directory=True, mode=0o700)
        path = COMMISSION_CONTROL / "lifecycle.lock"
        root_path(path, mode=0o600)
        self.descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
        fcntl.flock(self.descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.lock_identity = (os.fstat(self.descriptor).st_dev, os.fstat(self.descriptor).st_ino)
        self.local_check()

    def local_check(self):
        for path in (DAILY_POLICY, BOOTSTRAP):
            if present(path.parent):
                root_path(path.parent, directory=True)
            if present(path):
                raise PreparationBlocked("Cache migration requires absent daily and boot authority")
        if sha256(self.path.read_bytes()) != self.review_sha or reviewed_document(self.path) != self.document:
            raise PreparationBlocked("Reviewed cache migration selection changed")
        root_path(COMMISSION_CONTROL, directory=True, mode=0o700)
        if {path.name for path in COMMISSION_CONTROL.iterdir()} != {"lifecycle.lock", "active.json", "aborted.json"}:
            raise PreparationBlocked("Unknown commissioning controls must remain preserved for review")
        lock = COMMISSION_CONTROL / "lifecycle.lock"
        root_path(lock, mode=0o600)
        if (lock.stat().st_dev, lock.stat().st_ino) != self.lock_identity or lock.stat().st_size != 0:
            raise PreparationBlocked("Original commissioning lifecycle lock changed")
        for path, key in (
            (COMMISSION_POLICY, "commission_policy_sha256"),
            (COMMISSION_CONTROL / "active.json", "commission_active_sha256"),
            (COMMISSION_CONTROL / "aborted.json", "commission_aborted_sha256"),
        ):
            document = reviewed_document(path)
            if sha256(path.read_bytes()) != self.document[key]:
                raise PreparationBlocked("Original commissioning control identity changed")
            if path.name == "aborted.json" and document != {"schema": 1, "automatic_resume": False}:
                raise PreparationBlocked("Original commissioning attempt must be explicitly aborted")
        policy = reviewed_document(COMMISSION_POLICY)
        active = reviewed_document(COMMISSION_CONTROL / "active.json")
        expires = datetime.fromisoformat(active["expires_at"])
        if (
            policy["release_sha"] != CACHED_COMMISSION_SHA
            or active["attempt_id"] != policy["attempt_id"] or active["expires_at"] != policy["expires_at"]
            or expires.tzinfo is None or expires.utcoffset() is None or expires > datetime.now(timezone.utc)
            or type(active["supervisor_pid"]) is not int or active["supervisor_pid"] <= 1
            or not isinstance(active["supervisor_boot_id"], str)
            or re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", active["supervisor_boot_id"]) is None
            or (active["supervisor_boot_id"] == Path("/proc/sys/kernel/random/boot_id").read_text().strip()
                and Path(f'/proc/{active["supervisor_pid"]}').exists())
        ):
            raise PreparationBlocked("Expired aborted original attempt and dead exact supervisor required")

    def check_tree(self, release):
        record = reviewed_document(self.original_record)
        manifest = json.loads((release / "manifest.json").read_bytes())
        if (
            sha256(self.original_record.read_bytes()) != self.document["predecessor_transaction_sha256"]
            or set(record) != {
                "schema", "from", "to", "previous_lock_sha256", "bundle_sha256",
                "legacy_tree_sha256", "state", "target_tree_sha256",
            }
            or record["schema"] != 1 or record["from"] != COMMISSION_SHA
            or record["to"] != CACHED_COMMISSION_SHA or record["state"] != "committed"
            or any(not isinstance(record[key], str) or re.fullmatch("[0-9a-f]{64}", record[key]) is None
                   for key in ("previous_lock_sha256", "legacy_tree_sha256"))
            or tree_digest(RELEASES / COMMISSION_SHA) != record["legacy_tree_sha256"]
            or sha256((RELEASES / COMMISSION_SHA / "requirements.lock").read_bytes()) != record["previous_lock_sha256"]
            or record["target_tree_sha256"] != self.document["original_tree_sha256"]
            or record["bundle_sha256"] != sha256(json.dumps(manifest, sort_keys=True).encode())
            or tree_digest(release) != self.document["observed_tree_sha256"]
        ):
            raise PreparationBlocked("Original committed9d-to-e874 provenance and exact observed tree required")
        excluded, caches = set(), []
        source_root = release / "source"
        for path in source_root.rglob("*"):
            if path.is_file() and path.suffix == ".pyc":
                if path.parent.name != "__pycache__" or not path.name.endswith(".cpython-312.pyc"):
                    raise PreparationBlocked("Only original-path optimize0 CPython3.12 source caches are supported")
                source = Path(importlib.util.source_from_cache(str(path)))
                if source.relative_to(source_root).as_posix() not in CACHED_COMMISSION_SOURCES:
                    raise PreparationBlocked("Unknown generated helper cache")
                raw = path.read_bytes()
                metadata = source.stat()
                if (
                    len(raw) < 16 or raw[4:8] != b"\0" * 4
                    or int.from_bytes(raw[8:12], "little") != int(metadata.st_mtime) & 0xFFFFFFFF
                    or int.from_bytes(raw[12:16], "little") != metadata.st_size & 0xFFFFFFFF
                ):
                    raise PreparationBlocked("Generated helper cache header differs from its retained source")
                caches.append((path, source))
                excluded.update((path.relative_to(release).as_posix(),
                                 path.parent.relative_to(release).as_posix()))
        if not excluded or tree_digest(release, excluded=excluded) != self.document["original_tree_sha256"]:
            raise PreparationBlocked("Observed predecessor differs by more than verified new source caches")
        for path, source in caches:
            verify_bytecode(path, source, source.read_bytes(), code_equality=True)

    def check(self, release, target_tree):
        def controls():
            check_abort_controls([RELEASES / CACHED_COMMISSION_SHA, release], required=True)
            root_path(WRAPPER, mode=0o755)
            root_path(SUDOERS, mode=0o440)
            if (
                tree_digest(release) != target_tree or SUDOERS.read_bytes() != sudoers()
                or WRAPPER.read_bytes() not in (
                    wrapper(RELEASES / CACHED_COMMISSION_SHA, historical=True).encode(), wrapper(release).encode(),
                )
            ):
                raise PreparationBlocked("Exact target and both recorded controls required before publication")

        self.local_check()
        self.check_tree(RELEASES / CACHED_COMMISSION_SHA)
        controls()
        source = release / "source"
        script = (
            "import sys,logging\nlogging.disable(logging.CRITICAL)\n"
            "try:\n"
            f" sys.path[:0]=[{str(source)!r},{str(source / 'deploy' / 'ibkr-docker')!r}]\n"
            " import azure_commission\n"
            f" azure_commission.verify_aborted_helper_migration({str(self.path)!r})\n"
            "except Exception:\n raise SystemExit(1)\n"
        )
        subprocess.run(
            [str(release / "venv" / "bin" / "python"), "-I", "-B", "-c", script],
            check=True, capture_output=True, timeout=120, env=BUILD_ENV,
        )
        self.local_check()
        self.check_tree(RELEASES / CACHED_COMMISSION_SHA)
        controls()

    def close(self):
        if self.descriptor is not None:
            os.close(self.descriptor)


class AbortedReadinessMigration:
    """Only the unchanged a931 installation and two retained aborted attempts."""

    previous_release = READINESS_SHA
    verifier = "verify_aborted_readiness_migration"

    def __init__(self, path, previous_tree, transactions):
        self.path, self.descriptor = path, None
        self.document = reviewed_document(path)
        fields = {
            "schema", "previous_release", "previous_tree_sha256", "predecessor_transaction_sha256",
            "commission_policy_sha256", "commission_active_sha256", "commission_aborted_sha256",
            "history_sha256", "archived_attempt_id", "archived_active_sha256", "archived_aborted_sha256",
        }
        if (
            not isinstance(self.document, dict) or set(self.document) != fields
            or type(self.document["schema"]) is not int or self.document["schema"] != 1
            or self.document["previous_release"] != READINESS_SHA
            or self.document["previous_tree_sha256"] != previous_tree
            or not isinstance(self.document["archived_attempt_id"], str)
            or re.fullmatch("[0-9a-f]{32}", self.document["archived_attempt_id"]) is None
            or any(not isinstance(value, str) or re.fullmatch("[0-9a-f]{64}", value) is None
                   for key, value in self.document.items() if key.endswith("_sha256"))
        ):
            raise PreparationBlocked("Exact root-reviewed a931 tree, transaction and both aborted attempts required")
        self.review_sha = sha256(path.read_bytes())
        self.original_record = transactions / f"{CACHED_COMMISSION_SHA}-{READINESS_SHA}.json"

    def acquire(self):
        import fcntl

        root_path(COMMISSION_CONTROL, directory=True, mode=0o700)
        lock = COMMISSION_CONTROL / "lifecycle.lock"
        root_path(lock, mode=0o600)
        self.descriptor = os.open(lock, os.O_RDWR | os.O_NOFOLLOW)
        fcntl.flock(self.descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.lock_identity = (os.fstat(self.descriptor).st_dev, os.fstat(self.descriptor).st_ino)
        self.local_check()

    def local_check(self):
        check_uncommissioned()
        if reviewed_document(self.path) != self.document or sha256(self.path.read_bytes()) != self.review_sha:
            raise PreparationBlocked("Root-reviewed a931 migration selection changed")
        archive = COMMISSION_CONTROL.with_name(COMMISSION_CONTROL.name + "-" + self.document["archived_attempt_id"])
        attempts = []
        for directory, active_key, aborted_key in (
            (COMMISSION_CONTROL, "commission_active_sha256", "commission_aborted_sha256"),
            (archive, "archived_active_sha256", "archived_aborted_sha256"),
        ):
            root_path(directory, directory=True, mode=0o700)
            if {path.name for path in directory.iterdir()} != {"lifecycle.lock", "active.json", "aborted.json"}:
                raise PreparationBlocked("Exact retained aborted control inventories required")
            lock = directory / "lifecycle.lock"
            root_path(lock, mode=0o600)
            if lock.stat().st_size != 0 or (
                directory == COMMISSION_CONTROL
                and (lock.stat().st_dev, lock.stat().st_ino) != self.lock_identity
            ):
                raise PreparationBlocked("Retained commissioning lifecycle lock changed")
            active = reviewed_document(directory / "active.json")
            aborted = reviewed_document(directory / "aborted.json")
            if (
                sha256((directory / "active.json").read_bytes()) != self.document[active_key]
                or sha256((directory / "aborted.json").read_bytes()) != self.document[aborted_key]
                or aborted != {"schema": 1, "automatic_resume": False}
            ):
                raise PreparationBlocked("Retained aborted controls changed")
            expiry = datetime.fromisoformat(active["expires_at"])
            if (
                expiry.tzinfo is None or expiry.utcoffset() is None or expiry > datetime.now(timezone.utc)
                or type(active["supervisor_pid"]) is not int or active["supervisor_pid"] <= 1
                or not isinstance(active["supervisor_boot_id"], str)
                or re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", active["supervisor_boot_id"]) is None
                or (active["supervisor_boot_id"] == Path("/proc/sys/kernel/random/boot_id").read_text().strip()
                    and Path(f'/proc/{active["supervisor_pid"]}').exists())
            ):
                raise PreparationBlocked("Both original supervisors must be dead and their attempts expired")
            attempts.append(active)
        policy = reviewed_document(COMMISSION_POLICY)
        if (
            sha256(COMMISSION_POLICY.read_bytes()) != self.document["commission_policy_sha256"]
            or policy["release_sha"] != READINESS_SHA
            or any(attempts[0][key] != policy[key] for key in ("attempt_id", "expires_at"))
            or attempts[1]["attempt_id"] != self.document["archived_attempt_id"]
            or attempts[0]["attempt_id"] == attempts[1]["attempt_id"]
        ):
            raise PreparationBlocked("Exact a931 policy and distinct original archived attempt required")

    def check_tree(self, release):
        self._check_readiness_tree(
            release, self.original_record, self.document["previous_tree_sha256"],
            self.document["predecessor_transaction_sha256"],
        )

    @staticmethod
    def _check_readiness_tree(release, original_record, previous_tree, transaction_sha):
        record = reviewed_document(original_record)
        original = reviewed_document(original_record.parent / f"{COMMISSION_SHA}-{CACHED_COMMISSION_SHA}.json")
        manifest = json.loads((release / "manifest.json").read_bytes())
        cached = RELEASES / CACHED_COMMISSION_SHA
        if (
            sha256(original_record.read_bytes()) != transaction_sha
            or set(record) != {
                "schema", "from", "to", "previous_lock_sha256", "bundle_sha256", "legacy_tree_sha256",
                "original_tree_sha256", "observed_tree_sha256", "cache_review_sha256",
                "predecessor_transaction_sha256", "history_sha256", "state", "target_tree_sha256",
            }
            or type(record["schema"]) is not int or record["schema"] != 1 or record["from"] != CACHED_COMMISSION_SHA
            or record["to"] != READINESS_SHA or record["state"] != "committed"
            or record["target_tree_sha256"] != previous_tree
            or tree_digest(release) != previous_tree
            or record["bundle_sha256"] != sha256(json.dumps(manifest, sort_keys=True).encode())
            or record["legacy_tree_sha256"] != record["observed_tree_sha256"]
            or tree_digest(cached) != record["observed_tree_sha256"]
            or sha256((cached / "requirements.lock").read_bytes()) != record["previous_lock_sha256"]
            or sha256((original_record.parent / f"{COMMISSION_SHA}-{CACHED_COMMISSION_SHA}.json").read_bytes())
               != record["predecessor_transaction_sha256"]
            or set(original) != {
                "schema", "from", "to", "previous_lock_sha256", "bundle_sha256",
                "legacy_tree_sha256", "state", "target_tree_sha256",
            }
            or type(original["schema"]) is not int or original["schema"] != 1
            or original["state"] != "committed" or original["from"] != COMMISSION_SHA
            or original["to"] != CACHED_COMMISSION_SHA
            or original["target_tree_sha256"] != record["original_tree_sha256"]
            or tree_digest(RELEASES / COMMISSION_SHA) != original["legacy_tree_sha256"]
            or sha256((RELEASES / COMMISSION_SHA / "requirements.lock").read_bytes()) != original["previous_lock_sha256"]
        ):
            raise PreparationBlocked("Exact committed9d/e874/a931 provenance and unchanged installed trees required")

    def check(self, release, target_tree):
        def controls():
            self.local_check()
            self.check_tree(RELEASES / self.previous_release)
            check_abort_controls([RELEASES / self.previous_release, release], required=True)
            root_path(WRAPPER, mode=0o755)
            root_path(SUDOERS, mode=0o440)
            if (
                tree_digest(release) != target_tree or SUDOERS.read_bytes() != sudoers()
                or WRAPPER.read_bytes() not in (wrapper(RELEASES / self.previous_release).encode(), wrapper(release).encode())
            ):
                raise PreparationBlocked("Exact target and nonhistorical predecessor controls required before publication")

        controls()
        source = release / "source"
        script = (
            "import sys,logging\nlogging.disable(logging.CRITICAL)\n"
            "try:\n"
            f" sys.path[:0]=[{str(source)!r},{str(source / 'deploy' / 'ibkr-docker')!r}]\n"
            " import azure_commission\n"
            f" azure_commission.{self.verifier}({str(self.path)!r})\n"
            "except Exception:\n raise SystemExit(1)\n"
        )
        subprocess.run(
            [str(release / "venv" / "bin" / "python"), "-I", "-B", "-c", script],
            check=True, capture_output=True, timeout=120, env=BUILD_ENV,
        )
        controls()

    def close(self):
        if self.descriptor is not None:
            os.close(self.descriptor)


class AbortedConfigMigration(AbortedReadinessMigration):
    """Only exact main27, its committed ancestry and three unmodified failed attempts."""

    previous_release = CONFIG_CHECK_SHA
    verifier = "verify_aborted_config_migration"

    def __init__(self, path, previous_tree, transactions):
        self.path, self.descriptor = path, None
        self.document = reviewed_document(path)
        fields = {
            "schema", "previous_release", "previous_tree_sha256", "predecessor_transaction_sha256",
            "commission_policy_sha256", "commission_active_sha256", "commission_aborted_sha256",
            "history_sha256", "containers_sha256", "archived_attempts",
        }
        archives = self.document.get("archived_attempts") if isinstance(self.document, dict) else None
        if (
            not isinstance(self.document, dict) or set(self.document) != fields
            or type(self.document["schema"]) is not int or self.document["schema"] != 1
            or self.document["previous_release"] != CONFIG_CHECK_SHA
            or self.document["previous_tree_sha256"] != previous_tree
            or not isinstance(archives, list) or len(archives) != 2
            or any(not isinstance(row, dict)
                   or set(row) != {"attempt_id", "release_sha", "active_sha256", "aborted_sha256"} for row in archives)
            or [row["release_sha"] for row in archives] != [CACHED_COMMISSION_SHA, READINESS_SHA]
            or any(not isinstance(row["attempt_id"], str)
                   or re.fullmatch("[0-9a-f]{32}", row["attempt_id"]) is None for row in archives)
            or len({row["attempt_id"] for row in archives}) != 2
            or any(not isinstance(value, str) or re.fullmatch("[0-9a-f]{64}", value) is None
                   for document in (self.document, *archives) for key, value in document.items()
                   if key.endswith("_sha256"))
        ):
            raise PreparationBlocked("Exact root-reviewed main27 tree, transaction, six containers and three attempts required")
        self.review_sha = sha256(path.read_bytes())
        self.original_record = transactions / f"{READINESS_SHA}-{CONFIG_CHECK_SHA}.json"

    def local_check(self):
        check_uncommissioned()
        if reviewed_document(self.path) != self.document or sha256(self.path.read_bytes()) != self.review_sha:
            raise PreparationBlocked("Root-reviewed main27 migration selection changed")
        archives = self.document["archived_attempts"]
        directories = {COMMISSION_CONTROL.with_name(COMMISSION_CONTROL.name + "-" + row["attempt_id"])
                       for row in archives}
        if set(COMMISSION_CONTROL.parent.glob(COMMISSION_CONTROL.name + "-*")) != directories:
            raise PreparationBlocked("Only the two original archived control directories may exist")
        attempts = []
        selections = [(COMMISSION_CONTROL, self.document["commission_active_sha256"],
                       self.document["commission_aborted_sha256"])]
        selections += [(COMMISSION_CONTROL.with_name(COMMISSION_CONTROL.name + "-" + row["attempt_id"]),
                        row["active_sha256"], row["aborted_sha256"]) for row in archives]
        for directory, active_sha, aborted_sha in selections:
            root_path(directory, directory=True, mode=0o700)
            if {path.name for path in directory.iterdir()} != {"lifecycle.lock", "active.json", "aborted.json"}:
                raise PreparationBlocked("Exact three retained aborted control inventories required")
            lock = directory / "lifecycle.lock"
            root_path(lock, mode=0o600)
            if lock.stat().st_size != 0 or (
                directory == COMMISSION_CONTROL
                and (lock.stat().st_dev, lock.stat().st_ino) != self.lock_identity
            ):
                raise PreparationBlocked("Retained commissioning lifecycle lock changed")
            active = reviewed_document(directory / "active.json")
            if (
                sha256((directory / "active.json").read_bytes()) != active_sha
                or sha256((directory / "aborted.json").read_bytes()) != aborted_sha
                or reviewed_document(directory / "aborted.json") != {"schema": 1, "automatic_resume": False}
            ):
                raise PreparationBlocked("Retained aborted controls changed")
            expiry = datetime.fromisoformat(active["expires_at"])
            if (
                expiry.tzinfo is None or expiry.utcoffset() is None or expiry > datetime.now(timezone.utc)
                or type(active["supervisor_pid"]) is not int or active["supervisor_pid"] <= 1
                or not isinstance(active["supervisor_boot_id"], str)
                or re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", active["supervisor_boot_id"]) is None
                or (active["supervisor_boot_id"] == Path("/proc/sys/kernel/random/boot_id").read_text().strip()
                    and Path(f'/proc/{active["supervisor_pid"]}').exists())
            ):
                raise PreparationBlocked("All three original supervisors must be dead and their attempts expired")
            attempts.append(active)
        policy = reviewed_document(COMMISSION_POLICY)
        if (
            sha256(COMMISSION_POLICY.read_bytes()) != self.document["commission_policy_sha256"]
            or policy["release_sha"] != CONFIG_CHECK_SHA
            or any(attempts[0][key] != policy[key] for key in ("attempt_id", "expires_at"))
            or [row["attempt_id"] for row in attempts[1:]] != [row["attempt_id"] for row in archives]
            or len({row["attempt_id"] for row in attempts}) != 3
            or any(any(row[key] != policy[key] for key in ("data_root", "data_uuid")) for row in attempts)
        ):
            raise PreparationBlocked("Exact main27 policy and distinct original archived attempts required")

    def check_tree(self, release):
        record = reviewed_document(self.original_record)
        readiness = RELEASES / READINESS_SHA
        manifest = json.loads((release / "manifest.json").read_bytes())
        if (
            sha256(self.original_record.read_bytes()) != self.document["predecessor_transaction_sha256"]
            or set(record) != {
                "schema", "from", "to", "previous_lock_sha256", "bundle_sha256", "legacy_tree_sha256",
                "attempt_review_sha256", "predecessor_transaction_sha256", "history_sha256",
                "state", "target_tree_sha256",
            }
            or type(record["schema"]) is not int or record["schema"] != 1
            or record["from"] != READINESS_SHA or record["to"] != CONFIG_CHECK_SHA or record["state"] != "committed"
            or any(not isinstance(record[key], str) or re.fullmatch("[0-9a-f]{64}", record[key]) is None
                   for key in record if key.endswith("_sha256"))
            or record["target_tree_sha256"] != self.document["previous_tree_sha256"]
            or tree_digest(release) != self.document["previous_tree_sha256"]
            or record["bundle_sha256"] != sha256(json.dumps(manifest, sort_keys=True).encode())
            or tree_digest(readiness) != record["legacy_tree_sha256"]
            or sha256((readiness / "requirements.lock").read_bytes()) != record["previous_lock_sha256"]
        ):
            raise PreparationBlocked("Exact committed a931-to-main27 provenance and unchanged installed tree required")
        self._check_readiness_tree(
            readiness, self.original_record.parent / f"{CACHED_COMMISSION_SHA}-{READINESS_SHA}.json",
            record["legacy_tree_sha256"], record["predecessor_transaction_sha256"],
        )


def migrate(bundle, sha, previous, previous_lock, previous_tree=None, cache_review=None, attempt_review=None):
    """Resume only a complete recorded stage; unknown/partial stages require operator review."""
    readiness = previous == READINESS_SHA
    config_check = previous == CONFIG_CHECK_SHA
    aborted = readiness or config_check
    if previous not in (*PREDECESSORS, READINESS_SHA, CONFIG_CHECK_SHA) or sha == previous:
        raise PreparationBlocked("Only the explicitly reviewed legacy053/a50/796/9d/e874/a931/main27 forward migrations are supported")
    if previous in (RELEASED_SHA, COMMISSION_SHA, CACHED_COMMISSION_SHA, READINESS_SHA, CONFIG_CHECK_SHA) and (
        not isinstance(previous_tree, str) or re.fullmatch("[0-9a-f]{64}", previous_tree) is None
    ):
        raise PreparationBlocked("Exact796/9d/e874/a931/main27 migration also requires independently established installed-tree provenance")
    if (previous == CACHED_COMMISSION_SHA) != (cache_review is not None):
        raise PreparationBlocked("Only the exact e874 route requires the separate root cache/attempt review")
    if aborted != (attempt_review is not None):
        raise PreparationBlocked("Only the exact a931/main27 routes require their separate root aborted-attempt review")
    previous_wrapper = wrapper(RELEASES / previous, historical=not aborted).encode()
    abort_required = previous in (COMMISSION_SHA, CACHED_COMMISSION_SHA, READINESS_SHA, CONFIG_CHECK_SHA)
    check_host(sha)
    subprocess.run(["git", "-c", f"safe.directory={REPO}", "-C", str(REPO),
                    "merge-base", "--is-ancestor", previous, sha],
                   check=True, capture_output=True, env=BUILD_ENV)
    import fcntl

    check_uncommissioned(commissioning=previous == COMMISSION_SHA)
    manifest = verify_bundle(bundle, sha)
    check_parents()
    lock_path = RELEASES.parent / "install.lock"
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    cache = None
    try:
        root_path(lock_path, mode=0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        transactions = RELEASES.parent / "migrations"
        transactions.mkdir(mode=0o700, exist_ok=True)
        root_path(transactions, directory=True, mode=0o700)
        sync_directory(transactions.parent)
        record = transactions / f"{previous}-{sha}.json"
        if previous == CACHED_COMMISSION_SHA:
            cache = CacheOnlyMigration(cache_review, previous_tree, transactions)
            cache.acquire()
        elif readiness:
            cache = AbortedReadinessMigration(attempt_review, previous_tree, transactions)
            cache.acquire()
        elif config_check:
            cache = AbortedConfigMigration(attempt_review, previous_tree, transactions)
            cache.acquire()
        if present(record.with_suffix(".new")):
            raise PreparationBlocked("Interrupted transaction write requires operator review; preserve all files")
        root_path(SUDOERS, mode=0o440)
        root_path(WRAPPER, mode=0o755)
        if SUDOERS.read_bytes() != sudoers():
            raise PreparationBlocked("Installed sudoers differs from the exact predecessor no-argument grant")
        subprocess.run(["visudo", "-cf", str(SUDOERS)], check=True, capture_output=True, env=BUILD_ENV)
        if any(present(path.with_suffix(".new")) for path in (WRAPPER, SUDOERS)):
            raise PreparationBlocked("Unrecorded partial control installation requires operator review")
        if cache is not None:
            cache.check_tree(RELEASES / previous)
        legacy = verify_previous(previous, previous_lock, transactions)
        if previous in (RELEASED_SHA, COMMISSION_SHA, READINESS_SHA, CONFIG_CHECK_SHA) and legacy != previous_tree:
            raise PreparationBlocked("Actual predecessor installed helper differs from the independently established tree")
        release = RELEASES / sha
        binding = {
            "schema": 1, "from": previous, "to": sha, "previous_lock_sha256": previous_lock,
            "bundle_sha256": sha256(json.dumps(manifest, sort_keys=True).encode()), "legacy_tree_sha256": legacy,
        }
        if aborted:
            cache.check_tree(RELEASES / previous)
            binding.update(
                attempt_review_sha256=cache.review_sha,
                predecessor_transaction_sha256=cache.document["predecessor_transaction_sha256"],
                history_sha256=cache.document["history_sha256"],
            )
        elif cache is not None:
            cache.check_tree(RELEASES / previous)
            binding.update(
                original_tree_sha256=previous_tree, observed_tree_sha256=legacy,
                cache_review_sha256=cache.review_sha,
                predecessor_transaction_sha256=cache.document["predecessor_transaction_sha256"],
                history_sha256=cache.document["history_sha256"],
            )
        if present(record):
            root_path(record, mode=0o600)
            transaction = json.loads(record.read_bytes())
            if (
                set(transaction) != set(binding) | {"state", "target_tree_sha256"}
                or any(transaction.get(key) != value for key, value in binding.items())
                or transaction["state"] not in {"ready", "committed"}
            ):
                raise PreparationBlocked("Unknown, changed or incomplete migration intent; preserve it for review")
            if tree_digest(release) != transaction["target_tree_sha256"]:
                raise PreparationBlocked("Prepared migration target changed; preserve it for review")
        else:
            check_abort_controls(
                [RELEASES / previous] if abort_required else [], required=abort_required,
            )
            if any(present(path.with_suffix(".new")) for path in (
                WRAPPER.with_name("strategy-lab-azure-commission-abort"),
                SUDOERS.with_name("strategy-lab-azure-commission-abort"),
            )):
                raise PreparationBlocked("Unrecorded partial abort installation requires operator review")
            if (
                present(release) or present(WRAPPER.with_suffix(".migration"))
                or WRAPPER.read_bytes() != previous_wrapper
            ):
                raise PreparationBlocked("Unknown target or installed wrapper; migration cannot adopt it")
            transaction = dict(binding, state="preparing", target_tree_sha256=None)
            save_transaction(record, transaction)
            build_release(bundle, sha, manifest)
            transaction.update(state="ready", target_tree_sha256=tree_digest(release))
            save_transaction(record, transaction)
        current = WRAPPER.read_bytes()
        check_abort_controls([RELEASES / previous, release], required=abort_required)
        if current not in (previous_wrapper, wrapper(release).encode()):
            raise PreparationBlocked("Installed wrapper changed during migration")
        if transaction["state"] == "committed" and current != wrapper(release).encode():
            raise PreparationBlocked("Committed wrapper was rolled back outside the supported migration")
        check_host(sha)
        check_uncommissioned(commissioning=previous == COMMISSION_SHA)
        check_parents()
        root_path(SUDOERS, mode=0o440)
        root_path(WRAPPER, mode=0o755)
        if (
            SUDOERS.read_bytes() != sudoers() or tree_digest(RELEASES / previous) != legacy
            or tree_digest(release) != transaction["target_tree_sha256"]
        ):
            raise PreparationBlocked("Predecessor controls changed before handover")
        if cache is not None:
            cache.check(release, transaction["target_tree_sha256"])
        temporary = WRAPPER.with_suffix(".migration")
        if present(temporary):
            root_path(temporary, mode=0o755)
            if temporary.read_bytes() != wrapper(release).encode():
                raise PreparationBlocked("Interrupted wrapper stage differs from the recorded target")
        elif current != wrapper(release).encode():
            write_new(temporary, wrapper(release).encode(), 0o755)
        if present(temporary):
            os.replace(temporary, WRAPPER)
        sync_directory(WRAPPER.parent)
        if WRAPPER.read_bytes() != wrapper(release).encode() or tree_digest(release) != transaction["target_tree_sha256"]:
            raise PreparationBlocked("Migration handover readback differs")
        if cache is not None:
            cache.check(release, transaction["target_tree_sha256"])
        install_abort_controls(release, previous=RELEASES / previous
                               if abort_required else None)
        check_abort_controls([release], required=True)
        if aborted:
            cache.check(release, transaction["target_tree_sha256"])
        if config_check:
            check_abort_controls([release], required=True)
            if WRAPPER.read_bytes() != wrapper(release).encode():
                raise PreparationBlocked("Exact target wrappers required after final main27 quiescence")
        transaction["state"] = "committed"
        save_transaction(record, transaction)
    finally:
        if cache is not None:
            cache.close()
        os.close(descriptor)


def prepare_missed_first_sidecar(bundle, sha):
    """Finite83 sidecar, not a daily wrapper migration or startup capability."""
    check_host(sha)
    sys.path.insert(0, str(REPO))
    from missed_first_session import load_review, CONTROL, ABORT
    from vibe.trading_bot.core.daily_lifecycle import digest
    import fcntl

    review = load_review()
    selection = review["selection"]
    if selection["helper_release"] != sha:
        raise PreparationBlocked("Reviewed sidecar release differs from exact current main")
    manifest = verify_bundle(bundle, sha)
    check_parents()
    descriptor = os.open(RELEASES.parent / "install.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        root_path(RELEASES.parent / "install.lock", mode=0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        subprocess.run(["git", "-c", f"safe.directory={REPO}", "-C", str(REPO),
                        "merge-base", "--is-ancestor", UNUSED_FIRST_SHA, sha],
                       check=True, capture_output=True, env=BUILD_ENV)
        for path, body, mode in (
            (WRAPPER, wrapper(RELEASES / UNUSED_FIRST_SHA).encode(), 0o755),
            (SUDOERS, sudoers(), 0o440),
        ):
            root_path(path, mode=mode)
            if path.read_bytes() != body:
                raise PreparationBlocked("Only the exact unchanged83 installed daily controls are supported")
        check_abort_controls([RELEASES / UNUSED_FIRST_SHA], required=True)
        observed = verify_previous(UNUSED_FIRST_SHA, selection["previous_lock_sha256"], RELEASES.parent)
        if observed != selection["previous_tree_sha256"]:
            raise PreparationBlocked("Independently reviewed frozen83 helper tree differs")
        release = RELEASES / sha
        CONTROL.mkdir(mode=0o700, exist_ok=True)
        root_path(CONTROL, directory=True, mode=0o700)
        sync_directory(CONTROL.parent)
        reused = release.exists()
        if reused:
            from first_session_postroot import verify_reusable_sidecar

            verify_reusable_sidecar(selection, sha, manifest)
        # A partial preparation is retained, never silently rebuilt or adopted.
        intent = CONTROL / ("preparing-" + sha + ".json")
        write_new(intent, json.dumps({"schema": 1, "review_sha": digest(review)}, sort_keys=True).encode(), 0o600)
        if not reused:
            build_release(bundle, sha, manifest)
        subprocess.run(
            [str(release / "venv/bin/python"), "-I", "-B", str(release / "launcher.py"),
             "--first-session-rollover-inspect"],
            check=True, capture_output=True, timeout=180, env=BUILD_ENV,
        )
        if tree_digest(RELEASES / UNUSED_FIRST_SHA) != observed:
            raise PreparationBlocked("Original installed helper changed during sidecar preparation")
        write_new(ABORT, wrapper(release).replace(
            "/launcher.py\n", "/launcher.py --first-session-rollover-abort\n",
        ).encode(), 0o755)
        write_new(CONTROL / ("prepared-" + sha + ".json"),
                  json.dumps({"schema": 2, "review_sha": digest(review),
                              "tree_sha256": tree_digest(release)}, sort_keys=True).encode(), 0o600)
    finally:
        os.close(descriptor)


def activation_authority(owner):
    """Stable first-session authority, not the pre-start observation/deadline."""
    return {key: owner[key] for key in (
        "owner_vm", "generation", "release_sha", "config_sha", "calendar_sha", "image_sha",
        "admission", "first_install",
    )}


def activation_control_bodies(release, controls=None, *, include_stop=False):
    daily, rule, abort, abort_rule = controls or activation_controls()
    result = {
        daily: (wrapper(release).encode(), 0o755),
        rule: (f'ubuntu ALL=(root) NOPASSWD: {daily} ""\n'.encode(), 0o440),
        abort: (abort_wrapper(release).encode(), 0o755),
        abort_rule: (f'ubuntu ALL=(root) NOPASSWD: {abort} ""\n'.encode(), 0o440),
    }
    if include_stop:
        result[daily.with_name("strategy-lab-azure-stop")] = (stop_wrapper(release), 0o755)
    return result


def verify_active_host(release, deploy, path, controls=None, *, pending=False):
    """Read-only installed-code/metadata check, also executable by deployment UID."""
    from azure_runtime import read_reviewed_manifest

    root_path(path, mode=0o644)
    record = read_reviewed_manifest(path)
    fields = {
        "schema", "state", "review_sha256", "release", "deployment", "data_root",
        "tree_sha256", "manifest_sha256", "runtime_sha256", "authority_sha256",
        "session_sha256", "data_sha256", "daily_sha256", "files", "controls",
    }
    if (
        set(record) != fields or type(record["schema"]) is not int or record["schema"] != 1
        or record["state"] not in ({"pending"} if pending else {"completed"})
        or record["release"] != str(release) or record["deployment"] != str(deploy)
        or re.fullmatch("[0-9a-f]{40}", release.name) is None or release.name == UNUSED_FIRST_SHA
        or any(not isinstance(value, str) or re.fullmatch("[0-9a-f]{64}", value) is None
               for key, value in record.items() if key.endswith("_sha256"))
    ):
        raise PreparationBlocked("Exact completed installed host-source activation required")
    if not pending:
        committed = path.with_suffix(".committed.json")
        root_path(committed, mode=0o644)
        if read_reviewed_manifest(committed) != {"schema": 1, "record_sha256": sha256(path.read_bytes())}:
            raise PreparationBlocked("Original durable host activation completion barrier required")
    root_path(release, directory=True)
    for parent in (release.parent, release.parent.parent, path.parent):
        root_path(parent, directory=True)
    if tree_digest(release) != record["tree_sha256"]:
        raise PreparationBlocked("Activated installed helper tree changed")
    manifest = verify_bundle(release, release.name)
    if sha256((release / "manifest.json").read_bytes()) != record["manifest_sha256"]:
        raise PreparationBlocked("Activated complete helper manifest changed")
    if ((release / "launcher.py").read_bytes() != launcher(release).encode()
            or (release / "stop_launcher.py").read_bytes() != stop_launcher(
                release, deploy=deploy, activation_path=path, controls=controls,
            ).encode()):
        raise PreparationBlocked("Activated installed launcher resolution differs")
    bodies = activation_control_bodies(release, controls, include_stop=True)
    for filename, (body, mode) in bodies.items():
        root_path(filename, mode=mode)
        if (record["controls"].get(str(filename)) != sha256(body)
                or ((mode != 0o440 or os.getuid() == 0) and filename.read_bytes() != body)):
            raise PreparationBlocked("Activated fixed daily/abort controls differ")
    if set(record["controls"]) != {str(p) for p in bodies}:
        raise PreparationBlocked("Unknown activated host control")
    for filename, checksum in record["files"].items():
        source = Path(filename)
        root_path(source)
        if sha256(source.read_bytes()) != checksum:
            raise PreparationBlocked("Activated public runtime/credential metadata changed")
    environment = {**BUILD_ENV, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
    for arguments, expected in ((["branch", "--show-current"], "main"), (["rev-parse", "HEAD"], release.name),
                                (["status", "--porcelain"], "")):
        observed = subprocess.check_output(
            ["git", "-c", f"safe.directory={deploy.parents[1]}", "-C", str(deploy), *arguments],
            env=environment, text=True, timeout=15,
        ).strip()
        if observed != expected:
            raise PreparationBlocked("Exact clean bound reviewed host source/main required")
    for name in manifest["source"]:
        module_name = name[:-3].replace("/", ".")
        if name.startswith("deploy/ibkr-docker/"):
            module_name = Path(name).stem
        elif module_name.endswith(".__init__"):
            module_name = module_name[:-9]
        module = sys.modules.get(module_name)
        if module is not None and Path(module.__file__).resolve() != release / "source" / name:
            raise PreparationBlocked("Host module resolved outside the exact installed release")
    if Path(sys.prefix) != release / "venv":
        raise PreparationBlocked("Activated host requires its exact installed interpreter")
    return record


def verify_activated_binding(record, binding, policy, owner=None):
    from vibe.trading_bot.core.daily_lifecycle import digest

    runtime = binding["policy"]
    if (
        runtime["release_sha"] != UNUSED_FIRST_SHA or digest(runtime) != record["runtime_sha256"]
        or digest({"session": binding["session"]}) != record["session_sha256"]
        or policy["data_root"] != record["data_root"]
        or digest({"data_root": policy["data_root"], "data_uuid": policy["data_uuid"]}) != record["data_sha256"]
        or (owner is not None and digest(activation_authority(owner)) != record["authority_sha256"])
    ):
        raise PreparationBlocked("Activated host/runtime83/session authority differs")


def host_activation_started():
    return any(present(path) for path in (
        HOST_ACTIVATION, HOST_ACTIVATION_STATE, HOST_ACTIVATION.with_suffix(".committed.json"),
    ))


def host_activation_required():
    if host_activation_started():
        return True
    release = Path(__file__).resolve().parents[3]
    if release.parent == RELEASES and present(DAILY_POLICY):
        from azure_runtime import read_reviewed_manifest

        return (release.name != UNUSED_FIRST_SHA
                and read_reviewed_manifest(DAILY_POLICY)["runtime_policy"]["release_sha"] == UNUSED_FIRST_SHA)
    return False


def root_activation_gate():
    """Completed activation selects daily mode without erasing original commission policy."""
    from azure_runtime import read_reviewed_manifest

    release = Path(__file__).resolve().parents[3]
    record = verify_active_host(release, REPO / "deploy" / "ibkr-docker", HOST_ACTIVATION)
    completed = reviewed_document(HOST_ACTIVATION_STATE / "completed.json")
    intent = reviewed_document(HOST_ACTIVATION_STATE / "intent.json")
    from vibe.trading_bot.core.daily_lifecycle import digest

    if (completed["review_sha256"] != record["review_sha256"]
            or digest(intent["review"]) != record["review_sha256"]
            or completed["import_proof"]["tree_sha256"] != record["tree_sha256"]
            or sha256(DAILY_POLICY.read_bytes()) != record["daily_sha256"]):
        raise PreparationBlocked("Original completed root host activation binding required")
    for filename, checksum in intent["snapshot"]["files"].items():
        path = Path(filename)
        root_path(path)
        if sha256(path.read_bytes()) != checksum:
            raise PreparationBlocked("Retained original/adopted root policy changed after activation")
    daily = read_reviewed_manifest(DAILY_POLICY)
    if digest(daily["runtime_policy"]) != record["runtime_sha256"]:
        raise PreparationBlocked("Activated daily runtime83 binding changed")


def installed_stop(release, deploy, path, controls):
    """Fixed unprivileged launcher; inspection cannot stop a container or mint a receipt."""
    try:
        if sys.platform != "linux" or os.getuid() != 1000:
            raise PreparationBlocked("Installed stop launcher requires deployment UID1000")
        inspection = sys.argv[1:] == ["--inspect-host"]
        import azure_resume
        import azure_stop
        import docker_identity

        record = verify_active_host(release, deploy, path, controls, pending=inspection)
        if sys.argv[1:] == ["--verify-host"]:
            return 0
        if inspection:
            original = {
                "id": "synthetic", "image": "synthetic", "restart": "no",
                "state": {"Running": False, "Restarting": False, "OOMKilled": False, "Dead": False,
                          "ExitCode": 0, "StartedAt": "synthetic"},
                "mounts": [{"Type": "bind", "Source": "/a", "Destination": "/a", "Mode": "ro", "RW": False,
                            "Propagation": "rprivate"},
                           {"Type": "bind", "Source": "/b", "Destination": "/b", "Mode": "ro", "RW": False,
                            "Propagation": "rprivate"}],
            }
            current = {**original, "mounts": list(reversed(original["mounts"]))}
            azure_stop.verify_container(current, original, stopped=True)
            changed = {**current, "mounts": [{**current["mounts"][0], "RW": True}, current["mounts"][1]]}
            from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked
            try:
                azure_stop.verify_container(changed, original, stopped=True)
            except LifecycleBlocked:
                pass
            else:
                raise PreparationBlocked("Installed stop lost complete mount-property verification")
            print(json.dumps({"schema": 1, "release": str(release), "tree_sha256": record["tree_sha256"],
                              "stop_sha256": sha256(Path(azure_stop.__file__).read_bytes())}, sort_keys=True))
            return 0
        if sys.argv[1:] and not (
            len(sys.argv) == 3 and sys.argv[1] == "--verify-receipt"
            and re.fullmatch(r"\d{4}-\d\d-\d\d/[0-9a-f]{32}\.json", sys.argv[2])
        ):
            raise PreparationBlocked("Only fixed stop or exact receipt confirmation is supported")
        return azure_stop.main(deploy=deploy, activation=record)
    except Exception as error:
        print(f"Installed Azure stop blocked ({type(error).__name__}); preserve activation and history.",
              file=sys.stderr)
        return 1


def activation_snapshot(sha, *, switched=False):
    """Observe CLOSED rollover evidence without reviving its expired authority."""
    import azure_commission as commission
    import missed_first_session as rollover
    from azure_runtime import read_reviewed_manifest, verify_data_mount, verify_deploy_links
    from azure_stop import DockerHost
    from docker_identity import canonical_container_inspect
    from vibe.trading_bot.core.daily_lifecycle import Identity, SessionManifest, digest
    from vibe.trading_bot.core.first_install import validate_first_install
    from azure.storage.blob import ContainerClient
    from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity
    from vibe.trading_bot.core.azure_coordination import read_json_url
    from contextlib import ExitStack
    import time

    check_host(sha)
    root_path(rollover.POLICY, mode=0o600)
    review = read_reviewed_manifest(rollover.POLICY)
    selection = review["selection"]
    rollover.verify_retirement_link(selection)
    attempt = selection["attempt_id"]
    if (re.fullmatch("[0-9a-f]{32}", attempt) is None or selection["helper_release"] != sha
            or selection["source_runtime"]["release_sha"] != UNUSED_FIRST_SHA):
        raise PreparationBlocked("Only the exact prepared83 first-session successor is supported")
    directory = rollover.CONTROL / attempt
    originals = rollover.read_root_intent(directory / "intent.json", review_sha=digest(review))
    adopting = read_reviewed_manifest(directory / "adopting.json")
    qualified = read_reviewed_manifest(directory / "qualified.json")
    ready = read_reviewed_manifest(directory / "release-ready.json")
    if (
        originals["review"] != review
        or read_reviewed_manifest(rollover.CONTROL / ("prepared-" + sha + ".json"))
        != {"schema": 2, "review_sha": digest(review), "tree_sha256": tree_digest(RELEASES / sha)}
        or read_reviewed_manifest(rollover.APPROVAL) != {
            "schema": 1, "review_sha": digest(review), "evidence_sha": qualified["evidence_sha"],
            "independently_reviewed": True,
        }
        or read_reviewed_manifest(directory / "staged.json") != {
            "schema": 1, "target_owner_sha": digest(adopting["target_owner"]), "controller_paused": True,
        }
        or ready != {"schema": 1, "controller": {
            "schema": 1, "paused": True, "cost_paused": False, "policy_sha": digest(adopting["controller_policy"]),
        }}
    ):
        raise PreparationBlocked("Complete independently adopted and released rollover evidence required")
    runtime = selection["target_runtime"]
    owner = adopting["target_owner"]
    root = Path(owner["first_install"]["data_root"])
    if (runtime["release_sha"] != UNUSED_FIRST_SHA or adopting["controller_policy"]["runtime_policy"] != runtime
            or owner["generation"] != 2 or owner["first_install"]["lineage_id"]
            != selection["source_owner"]["first_install"]["lineage_id"]):
        raise PreparationBlocked("Unchanged83 runtime and original unused genesis lineage required")
    now = datetime.now(timezone.utc)
    session = SessionManifest(runtime["calendar"], digest(runtime["calendar"])).sessions[selection["target_session"]]
    if now >= session.opens - timedelta(hours=1):
        raise PreparationBlocked("Host activation must close before the unchanged first boot window")
    verify_data_mount(root, runtime["data_uuid"])
    compute = read_json_url(
        "http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01", {"Metadata": "true"},
    )
    if compute.get("resourceId") != runtime["vm_id"]:
        raise PreparationBlocked("Original actual Azure VM identity required")
    deploy = REPO / "deploy" / "ibkr-docker"
    verify_deploy_links(deploy, root)
    commission.virgin(root)
    if present(BOOTSTRAP) or present(DAILY_POLICY.with_name("azure-capital-requalification.json")):
        raise PreparationBlocked("Bootstrap or another active root lifecycle selection excludes host activation")
    release = RELEASES / sha
    manifest = verify_bundle(release, sha)
    for name, checksum in manifest["source"].items():
        original = subprocess.check_output(
            ["git", "-c", f"safe.directory={REPO}", "-C", str(REPO), "show", f"{sha}:{name}"],
            env=BUILD_ENV, timeout=15,
        )
        if sha256(original) != checksum:
            raise PreparationBlocked("Prepared installed source differs from the exact reviewed main commit")
    if tree_digest(RELEASES / UNUSED_FIRST_SHA) != selection["previous_tree_sha256"]:
        raise PreparationBlocked("Original frozen83 helper changed")
    for filename, (body, mode) in activation_control_bodies(
        release if switched else RELEASES / UNUSED_FIRST_SHA,
        include_stop=switched,
    ).items():
        root_path(filename, mode=mode)
        if filename.read_bytes() != body:
            raise PreparationBlocked("Unknown or partial daily/abort host controls")
    files = {}
    for filename, checksum in review["files"].items():
        path = Path(filename)
        root_path(path)
        document = read_reviewed_manifest(path)
        if filename in adopting["target_files"]:
            if document != adopting["target_files"][filename]:
                raise PreparationBlocked("Adopted root policy changed")
        elif sha256(path.read_bytes()) != checksum:
            raise PreparationBlocked("Original retained root metadata changed")
        files[filename] = sha256(path.read_bytes())
    credentials = Path(adopting["target_files"][str(rollover.DAILY)]["credentials_manifest"])
    if read_reviewed_manifest(credentials) != review["target_credentials"]:
        raise PreparationBlocked("Adopted credential versions/config changed")
    files[str(credentials)] = sha256(credentials.read_bytes())
    if present(COMMISSION_POLICY):
        root_path(COMMISSION_POLICY)
        retained = read_reviewed_manifest(COMMISSION_POLICY)
        if (retained["release_sha"] != UNUSED_FIRST_SHA or retained["data_root"] != str(root)
                or retained["data_uuid"] != runtime["data_uuid"] or retained["vm_id"] != runtime["vm_id"]):
            raise PreparationBlocked("Only bound original83 commissioning selection may be retained")
        files[str(COMMISSION_POLICY)] = sha256(COMMISSION_POLICY.read_bytes())
    evidence = read_reviewed_manifest(rollover.EVIDENCE)
    if digest(evidence) != qualified["evidence_sha"] or evidence["runtime_policy"] != runtime:
        raise PreparationBlocked("Actual adopted target cold-login evidence changed")
    trees = {}
    for filename, checksum in review["trees"].items():
        actual = commission.commissioning_history_digest(Path(filename))
        if actual != checksum:
            raise PreparationBlocked("Original retained commissioning history changed")
        trees[filename] = actual
    for path in (rollover.CONTROL, root / "first-session-rollovers"):
        trees[str(path)] = commission.commissioning_history_digest(path)
    host = DockerHost(deploy, time.monotonic() + 120)
    active = read_reviewed_manifest(directory / "commission" / "active.json")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    attempts = [active]
    for filename in review["trees"]:
        candidate = Path(filename) / "active.json"
        if Path(filename).name.startswith(COMMISSION_CONTROL.name) and present(candidate):
            attempts.append(read_reviewed_manifest(candidate))
    for state in attempts:
        if (type(state["supervisor_pid"]) is not int or state["supervisor_pid"] <= 1
                or (state["supervisor_boot_id"] == boot and Path(f'/proc/{state["supervisor_pid"]}').exists())):
            raise PreparationBlocked("Active or uncertain commissioning supervisor excludes activation")
        for suffix in (".timer", ".service"):
            result = subprocess.run(
                ["systemctl", "show", "strategy-lab-commission-" + state["attempt_id"] + suffix,
                 "--property=LoadState,ActiveState"], capture_output=True, timeout=10,
            )
            properties = dict(line.split("=", 1) for line in result.stdout.decode().splitlines() if "=" in line)
            if not (properties == {"LoadState": "not-found", "ActiveState": "inactive"} or (
                result.returncode == 0 and properties == {"LoadState": "loaded", "ActiveState": "inactive"}
            )):
                raise PreparationBlocked("Original commissioning watchdog is active or unknown")
    policy = review["commission"]
    stopped = commission._verify_stopped_commission_containers(host, policy, active, never_restarted=True)
    if len(stopped) != 4 or host.run(["ps", "-q"]).strip():
        raise PreparationBlocked("All four actual target cold-login containers must remain stopped")
    from docker_identity import verify_gateway_image

    gateway_id = verify_gateway_image(host)
    if (any(entry["image"] != gateway_id for entry in active["containers"][::2])
            or host.run(["image", "inspect", "--format", "{{.Id}}", "sha256:" + runtime["image_sha"]]).strip()
            != "sha256:" + runtime["image_sha"]
            or host.run(["image", "inspect", "--format",
                         '{{index .Config.Labels "org.opencontainers.image.revision"}}',
                         "sha256:" + runtime["image_sha"]]).strip() != UNUSED_FIRST_SHA):
        raise PreparationBlocked("Unchanged pinned local83 bot/Gateway images required")
    expected_names = set(review["containers"]) | {entry["name"] for entry in active["containers"]}
    if (set(host.run(["container", "ls", "-a", "--format", "{{.Names}}"]).splitlines()) != expected_names
            or len(expected_names) != len(review["containers"]) + 4):
        raise PreparationBlocked("Exact retained configuration/original/target container inventory required")
    containers = {}
    for name in expected_names:
        actual = host.inspect(name)
        if (actual["restart"] != "no" or any(actual["state"].get(key) is not False
                                           for key in ("Running", "Restarting", "Dead", "OOMKilled"))):
            raise PreparationBlocked("Retained stopped container changed")
        canonical = canonical_container_inspect(actual)
        if name in review["containers"] and canonical != canonical_container_inspect(review["containers"][name]):
            raise PreparationBlocked("Original retained complete container identity changed")
        containers[name] = sha256(canonical)
    prefix = "first-session-rollovers/" + attempt
    cloud = {}
    with ExitStack() as stack:
        clients = {}
        for container in ("control", "receipts", "backups"):
            client = ContainerClient(f"https://{runtime['storage']}.blob.core.windows.net", container,
                                     credential=StorageManagedIdentity("https://storage.azure.com/"))
            stack.callback(client.close)
            clients[container] = client
        control = clients["control"]
        names = {row.name for row in control.list_blobs(timeout=10)}
        expected = {"owner.json", "controller.json", prefix + ".json",
                    *(prefix + "/" + phase + ".json" for phase in ("qualify", "adopt", "release"))}
        from first_session_closure import history, verify_bound

        expected.update(verify_bound(control, history(selection)["control"]))
        if names != expected:
            raise PreparationBlocked("Dispatch/claim/daily/recovery or foreign cloud state excludes activation")
        for name in sorted(names):
            blob = control.get_blob_client(name)
            cloud[name] = read_cloud_document(blob)
            if name in ("owner.json", "controller.json") and blob.get_blob_properties(timeout=10).lease.status != "unlocked":
                raise PreparationBlocked("Active authority writer excludes host activation")
        if cloud["owner.json"] != owner or cloud["controller.json"] != {**ready["controller"], "paused": False}:
            raise PreparationBlocked("Exact released unused target owner/controller required")
        observed = {**owner, "observed_at": datetime.now(timezone.utc).isoformat()}
        validate_first_install(owner["first_install"], runtime, observed, Identity(
            selection["target_session"], runtime["vm_id"], "unused-grant", runtime["release_sha"],
            digest(runtime), digest(runtime["calendar"]), owner["generation"], runtime["image_sha"],
        ), datetime.now(timezone.utc))
        if cloud[prefix + ".json"] != {
            "schema": 1, "review_sha": digest(review), "source_owner": selection["source_owner"],
        }:
            raise PreparationBlocked("Original completed cloud rollover intent changed")
        for phase in ("qualify", "adopt", "release"):
            result = {"schema": 1, "review_sha": digest(review), "action": phase}
            result.update({"evidence_sha": qualified["evidence_sha"]} if phase == "qualify" else {
                "target_owner_sha": digest(owner), "controller_policy_sha": digest(adopting["controller_policy"]),
            })
            document = cloud[prefix + "/" + phase + ".json"]
            fields = {"schema", "review_sha", "action", "state", "request_id",
                      "operation_url", "result_url", "result"}
            asynchronous = set(document) == fields | {"accepted_status", "status_required"}
            if asynchronous:
                if (type(document["accepted_status"]) is not int or document["accepted_status"] != 202
                        or type(document["status_required"]) is not bool
                        or (not document["status_required"]
                            and document["operation_url"] != document["result_url"])):
                    raise PreparationBlocked("Exact original accepted asynchronous phase metadata required")
                fields |= {"accepted_status", "status_required"}
            if (set(document) != fields
                    or type(document["schema"]) is not int or document["schema"] != 1
                    or document["review_sha"] != digest(review) or document["action"] != phase
                    or re.fullmatch("[0-9a-f]{32}", document["request_id"]) is None
                    or document["state"] != "completed" or document["result"] != result):
                raise PreparationBlocked("Every original operator phase must have completed exact readback")
            from azure_controller import ArmClient

            if document["operation_url"] is None:
                if asynchronous or document["result_url"] is not None:
                    raise PreparationBlocked("Completed phase has inconsistent retained operation identity")
            else:
                arm = ArmClient(runtime["vm_id"], None)
                arm.status_url(document["operation_url"])
                if document["result_url"] is not None:
                    arm.status_url(document["result_url"])
        derived = read_reviewed_manifest(rollover.CONTROL / ("review-" + attempt) / "derived.json")
        artifact = "first-session-reviews/" + attempt + ".encrypted.json"
        if derived["review_sha"] != digest(review):
            raise PreparationBlocked("Exact retained encrypted review transport required")
        rollover.verify_preparation_artifacts(
            selection, clients["receipts"], clients["backups"], review_artifact=artifact,
        )
        encrypted = clients["receipts"].get_blob_client(artifact).download_blob(
            offset=0, length=262145, timeout=10,
        ).readall()
        if len(encrypted) > 262144 or sha256(encrypted) != derived["encrypted_sha256"]:
            raise PreparationBlocked("Retained encrypted review transport changed")
    return {
        "schema": 1, "helper_release": sha, "helper_tree_sha256": tree_digest(release),
        "predecessor_tree_sha256": selection["previous_tree_sha256"],
        "manifest_sha256": sha256((release / "manifest.json").read_bytes()),
        "runtime_sha256": digest(runtime), "authority_sha256": digest(activation_authority(owner)),
        "session_sha256": digest({"session": selection["target_session"]}),
        "data_sha256": digest({"data_root": str(root), "data_uuid": runtime["data_uuid"]}),
        "data_root": str(root), "deployment": str(deploy), "credentials": str(credentials),
        "daily_sha256": sha256(rollover.DAILY.read_bytes()), "files": files, "trees": trees,
        "containers": containers, "cloud_sha256": digest(cloud),
        "encrypted_sha256": sha256(encrypted), "previous_lock_sha256": selection["previous_lock_sha256"],
        "review_sha256": digest(review),
    }


def read_cloud_document(blob):
    from vibe.trading_bot.core.shutdown_receipt import strict_document

    raw = blob.download_blob(offset=0, length=131073, timeout=10).readall()
    if len(raw) > 131072:
        raise PreparationBlocked("Bounded original cloud document required")
    return strict_document(raw)


def activate_unused_first_host(sha):
    """One-predecessor, no-retry maintenance transaction; never starts the application."""
    import fcntl
    from contextlib import ExitStack
    import missed_first_session as rollover
    from vibe.trading_bot.core.daily_lifecycle import SessionManifest, aware, digest
    from azure_runtime import read_reviewed_manifest

    check_host(sha)
    review = reviewed_document(HOST_ACTIVATION_REVIEW)
    if (set(review) != {"schema", "activation_id", "expires_at", "snapshot_sha256", "independently_reviewed"}
            or type(review["schema"]) is not int or review["schema"] != 1
            or review["independently_reviewed"] is not True
            or re.fullmatch("[0-9a-f]{32}", review["activation_id"]) is None
            or re.fullmatch("[0-9a-f]{64}", review["snapshot_sha256"]) is None):
        raise PreparationBlocked("Separate exact independently reviewed host activation intent required")
    deadline = aware(datetime.fromisoformat(review["expires_at"]))
    now = datetime.now(timezone.utc)
    if not now < deadline <= now + timedelta(minutes=10):
        raise PreparationBlocked("Separate short host activation deadline required; never reuse rollover authority")
    selection = read_reviewed_manifest(rollover.POLICY)["selection"]
    runtime = selection["target_runtime"]
    session = SessionManifest(runtime["calendar"], digest(runtime["calendar"])).sessions[selection["target_session"]]
    deadline = min(deadline, session.opens - timedelta(hours=1))
    check_parents()
    with ExitStack() as stack:
        for path in (RELEASES.parent / "install.lock", rollover.CONTROL / "operation.lock"):
            descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
            stack.callback(os.close, descriptor)
            root_path(path, mode=0o600)
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not present(DEPLOY_LOCK):
            descriptor = os.open(DEPLOY_LOCK, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o644)
            os.fchown(descriptor, 1000, 1000)
            os.close(descriptor)
        descriptor = os.open(DEPLOY_LOCK, os.O_RDWR | os.O_NOFOLLOW)
        stack.callback(os.close, descriptor)
        metadata = os.fstat(descriptor)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                or metadata.st_uid != 1000 or metadata.st_mode & 0o022):
            raise PreparationBlocked("Original deployment-user operation lock required")
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any(present(path) for path in (
            HOST_ACTIVATION_STATE, HOST_ACTIVATION, HOST_ACTIVATION.with_suffix(".new"),
            HOST_ACTIVATION.with_suffix(".committed.json"),
        )):
            raise PreparationBlocked("Host activation already attempted; retain partial/unknown progress without replay")

        def check(*, switched=False):
            if datetime.now(timezone.utc) >= deadline:
                raise PreparationBlocked("Original host activation deadline expired")
            snapshot = activation_snapshot(sha, switched=switched)
            if datetime.now(timezone.utc) >= deadline or digest(snapshot) != review["snapshot_sha256"]:
                raise PreparationBlocked("Reviewed full host activation observation changed")
            if reviewed_document(HOST_ACTIVATION_REVIEW) != review:
                raise PreparationBlocked("Separate host activation approval changed")
            return snapshot

        snapshot = check()
        if present(WRAPPER.with_name("strategy-lab-azure-stop")):
            raise PreparationBlocked("Unknown existing unprivileged stop launcher")
        HOST_ACTIVATION_STATE.mkdir(mode=0o700)
        sync_directory(HOST_ACTIVATION_STATE.parent)
        write_new(HOST_ACTIVATION_STATE / "intent.json", json.dumps({
            "schema": 1, "review": review, "snapshot": snapshot,
            "original_controls": {str(path): path.read_text() for path in activation_controls()},
        }, sort_keys=True).encode(), 0o600)
        release = RELEASES / sha
        record = {key: snapshot[key] for key in (
            "manifest_sha256", "runtime_sha256", "authority_sha256", "session_sha256",
            "data_sha256", "data_root", "deployment", "daily_sha256",
        )}
        record.update(schema=1, state="pending", review_sha256=digest(review), release=str(release),
                      tree_sha256=snapshot["helper_tree_sha256"],
                      files={str(path): snapshot["files"][str(path)] for path in (
                          rollover.STOP, rollover.EVIDENCE, rollover.READABLE, Path(snapshot["credentials"]),
                      )},
                      controls={str(path): sha256(body)
                                for path, (body, mode) in activation_control_bodies(release, include_stop=True).items()})
        write_new(HOST_ACTIVATION, json.dumps(record, sort_keys=True).encode(), 0o644)
        check()
        for path in (WRAPPER, WRAPPER.with_name("strategy-lab-azure-commission-abort"),
                     WRAPPER.with_name("strategy-lab-azure-stop")):
            if datetime.now(timezone.utc) >= deadline:
                raise PreparationBlocked("Host activation deadline expired before control publication")
            old = activation_control_bodies(RELEASES / UNUSED_FIRST_SHA).get(path)
            if old is not None:
                root_path(path, mode=old[1])
                if path.read_bytes() != old[0]:
                    raise PreparationBlocked("Original control changed before publication; preserve partial progress")
            elif present(path):
                raise PreparationBlocked("Unknown unprivileged stop control appeared before publication")
            body, mode = activation_control_bodies(release, include_stop=True)[path]
            temporary = path.with_suffix(".new")
            write_new(temporary, body, mode)
            os.replace(temporary, path)
            sync_directory(path.parent)
        check(switched=True)
        result = subprocess.run(
            [str(release / "venv/bin/python"), "-I", "-B", str(release / "stop_launcher.py"), "--inspect-host"],
            user=1000, group=1000, extra_groups=(), cwd="/", env=BUILD_ENV,
            capture_output=True, timeout=90, check=True,
        )
        proof = json.loads(result.stdout)
        if proof != {
            "schema": 1, "release": str(release), "tree_sha256": snapshot["helper_tree_sha256"],
            "stop_sha256": sha256((release / "source/deploy/ibkr-docker/azure_stop.py").read_bytes()),
        }:
            raise PreparationBlocked("Actual installed unprivileged stop import/control proof differs")
        check(switched=True)
        write_new(HOST_ACTIVATION_STATE / "completed.json", json.dumps({
            "schema": 1, "review_sha256": digest(review), "import_proof": proof,
        }, sort_keys=True).encode(), 0o600)
        record["state"] = "completed"
        temporary = HOST_ACTIVATION.with_suffix(".new")
        write_new(temporary, json.dumps(record, sort_keys=True).encode(), 0o644)
        os.replace(temporary, HOST_ACTIVATION)
        sync_directory(HOST_ACTIVATION.parent)
        if HOST_ACTIVATION.read_bytes() != json.dumps(record, sort_keys=True).encode():
            raise PreparationBlocked("Host activation publication readback failed; preserve all progress")
        if datetime.now(timezone.utc) >= deadline:
            raise PreparationBlocked("Original activation/first-boot deadline expired before completion barrier")
        write_new(HOST_ACTIVATION.with_suffix(".committed.json"), json.dumps({
            "schema": 1, "record_sha256": sha256(HOST_ACTIVATION.read_bytes()),
        }, sort_keys=True).encode(), 0o644)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--release-sha")
    parser.add_argument("--migrate-from", help="Explicit exact legacy053/a50/796/9d/e874/a931/main27 migration, never a daily operation")
    parser.add_argument("--previous-lock-sha256", help="Independently reviewed original predecessor bundle lock SHA256")
    parser.add_argument("--previous-tree-sha256", help="Additional exact796/9d/e874/a931/main27 installed tree provenance")
    parser.add_argument("--cache-migration-review", type=Path, help="Separate root-reviewed expired aborted e874 cache-only migration")
    parser.add_argument("--aborted-attempt-review", type=Path, help="Separate root-reviewed exact a931 two-attempt or main27 three-attempt migration")
    parser.add_argument("--copy-reviewed-manifest", type=Path)
    parser.add_argument("--prepare-missed-first-session-sidecar", action="store_true",
                        help="Root-only finite83 unused-genesis sidecar; never switches the daily wrapper")
    parser.add_argument("--inspect-unused-first-session-host", action="store_true")
    parser.add_argument("--activate-unused-first-session-host", action="store_true")
    parser.add_argument("--prepare-qualified-retirement-sidecar", type=Path,
                        help="Exact original versioned input; finite read-only retirement helper only")
    args = parser.parse_args()
    if bool(args.migrate_from) != bool(args.previous_lock_sha256):
        parser.error("--migrate-from and --previous-lock-sha256 must be supplied together")
    if args.previous_tree_sha256 and not args.migrate_from:
        parser.error("--previous-tree-sha256 requires --migrate-from")
    if args.cache_migration_review and not args.migrate_from:
        parser.error("--cache-migration-review requires --migrate-from")
    if args.aborted_attempt_review and not args.migrate_from:
        parser.error("--aborted-attempt-review requires --migrate-from")
    try:
        if args.prepare_qualified_retirement_sidecar:
            if (not args.bundle or not args.release_sha or any((
                args.migrate_from, args.previous_lock_sha256, args.previous_tree_sha256,
                args.copy_reviewed_manifest, args.cache_migration_review, args.aborted_attempt_review,
                args.prepare_missed_first_session_sidecar, args.inspect_unused_first_session_host,
                args.activate_unused_first_session_host,
            ))):
                parser.error("Finite retirement preparation requires only original input, bundle and release")
            check_host(args.release_sha)
            sys.path.insert(0, str(REPO))
            from first_session_postroot import prepare
            from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

            try:
                prepare(args.bundle, args.release_sha, args.prepare_qualified_retirement_sidecar)
            except LifecycleBlocked as error:
                raise PreparationBlocked(str(error)) from None
        elif args.inspect_unused_first_session_host or args.activate_unused_first_session_host:
            if (not args.release_sha or any((
                args.bundle, args.copy_reviewed_manifest, args.migrate_from, args.previous_lock_sha256,
                args.previous_tree_sha256, args.cache_migration_review, args.aborted_attempt_review,
                args.prepare_missed_first_session_sidecar,
            )) or (args.inspect_unused_first_session_host and args.activate_unused_first_session_host)):
                parser.error("Unused83 host inspection/activation requires only the exact --release-sha")
            check_host(args.release_sha)
            sys.path.insert(0, str(REPO))
            if args.inspect_unused_first_session_host:
                print(json.dumps(activation_snapshot(args.release_sha), sort_keys=True))
                return 0
            activate_unused_first_host(args.release_sha)
        elif args.prepare_missed_first_session_sidecar:
            if (not args.bundle or not args.release_sha or any((
                args.copy_reviewed_manifest, args.migrate_from, args.previous_lock_sha256,
                args.previous_tree_sha256, args.cache_migration_review, args.aborted_attempt_review,
            ))):
                parser.error("Sidecar preparation requires only --bundle and --release-sha")
            prepare_missed_first_sidecar(args.bundle, args.release_sha)
        elif args.copy_reviewed_manifest:
            if any((args.bundle, args.release_sha, args.migrate_from, args.previous_tree_sha256,
                    args.cache_migration_review, args.aborted_attempt_review)):
                parser.error("Metadata copying is separate from helper installation/migration")
            copy_reviewed_manifest(args.copy_reviewed_manifest, DAILY_POLICY.with_name("azure-credentials-readable.json"))
        elif not args.bundle or not args.release_sha:
            parser.error("--bundle and --release-sha required for installation/migration")
        elif args.migrate_from:
            migrate(args.bundle, args.release_sha, args.migrate_from, args.previous_lock_sha256,
                    args.previous_tree_sha256, args.cache_migration_review, args.aborted_attempt_review)
        else:
            if args.aborted_attempt_review or args.cache_migration_review:
                parser.error("Migration review requires --migrate-from")
            install(args.bundle, args.release_sha)
    except PreparationBlocked as error:
        print(f"Host helper blocked: {error}. No service started; preserve releases and intent.", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(f"Host helper preparation/migration failed ({type(error).__name__}); no service started. "
              "Preserve releases and intent for review.",
              file=sys.stderr)
        return 1
    print("Root helper prepared; no credentials hydrated, authority granted, service or broker session started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
