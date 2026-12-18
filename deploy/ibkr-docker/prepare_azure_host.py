"""Prepare a finite hash-pinned host helper bundle locally; never installs or starts it."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from email.parser import BytesParser
from pathlib import Path

SOURCES = (
    "deploy/ibkr-docker/first_session_postroot.py",
    "deploy/ibkr-docker/first_session_review.py",
    "deploy/ibkr-docker/first_session_closure.py",
    "deploy/ibkr-docker/missed_first_session.py",
    "deploy/ibkr-docker/install_azure_host.py",
    "deploy/ibkr-docker/prepare_azure_host.py",
    "deploy/ibkr-docker/docker_identity.py",
    "deploy/ibkr-docker/capital_requalification.py",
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


class PreparationBlocked(ValueError):
    pass


def wheel_lock(wheelhouse):
    """Require cp312 Linux/pure wheels and lock every transitive distribution."""
    entries, pins = {}, {}
    for wheel in sorted(wheelhouse.iterdir()):
        if not wheel.is_file() or wheel.is_symlink() or not wheel.name.endswith(".whl"):
            raise PreparationBlocked("Wheelhouse must contain only actual wheel files")
        with zipfile.ZipFile(wheel) as archive:
            metadata = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
            tags = [name for name in archive.namelist() if name.endswith(".dist-info/WHEEL")]
            if len(metadata) != 1 or len(tags) != 1:
                raise PreparationBlocked("Wheel metadata is ambiguous")
            document = BytesParser().parsebytes(archive.read(metadata[0]))
            wheel_meta = BytesParser().parsebytes(archive.read(tags[0]))
            supported = any(
                tag in {"py3-none-any", "py2.py3-none-any"}
                or (tag.startswith(("cp312-cp312-manylinux", "cp312-abi3-manylinux",
                                    "cp39-abi3-manylinux", "cp310-abi3-manylinux", "cp311-abi3-manylinux"))
                    and "x86_64" in tag)
                for tag in wheel_meta.get_all("Tag", [])
            )
            name, version = document["Name"], document["Version"]
            if not supported or not name or not version or any(c in name + version for c in "\r\n "):
                raise PreparationBlocked("Unsupported Ubuntu Python3.12 wheel")
            normalized = re.sub(r"[-_.]+", "-", name).lower()
            if normalized in pins:
                raise PreparationBlocked("Multiple versions of a helper dependency")
            checksum = hashlib.sha256(wheel.read_bytes()).hexdigest()
            entries[wheel.name] = checksum
            pins[normalized] = f"{name}=={version} --hash=sha256:{checksum}"
    if "azure-storage-blob" not in pins or not pins["azure-storage-blob"].startswith("azure-storage-blob==12.30.3 "):
        raise PreparationBlocked("The tested Blob12.30.3 wheel is required")
    return entries, "\n".join(pins[name] for name in sorted(pins)) + "\n"


def prepare(repo, wheelhouse, destination, *, candidate=False):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    sha = git("rev-parse", "HEAD")
    if not re.fullmatch("[0-9a-f]{40}", sha) or git("status", "--porcelain"):
        raise PreparationBlocked("A clean committed source revision is required")
    if not candidate and (git("branch", "--show-current") != "main" or git("rev-parse", "origin/main") != sha):
        raise PreparationBlocked("Installable helper bundles must come from reviewed main")
    wheels, lock = wheel_lock(wheelhouse)
    destination.mkdir(mode=0o700)
    files = {}
    for name in SOURCES:
        source = repo.joinpath(*name.split("/"))
        body = source.read_bytes()
        tracked = subprocess.check_output(["git", "-C", str(repo), "show", f"{sha}:{name}"])
        if body != tracked or source.is_symlink():
            raise PreparationBlocked("A helper source differs from the committed release")
        target = destination.joinpath("source", *name.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        files[name] = hashlib.sha256(body).hexdigest()
    (destination / "wheels").mkdir()
    for name in wheels:
        (destination / "wheels" / name).write_bytes((wheelhouse / name).read_bytes())
    (destination / "requirements.lock").write_bytes(lock.encode("ascii"))
    manifest = {
        "schema": 1, "release_sha": sha, "candidate_only": candidate,
        "runtime": "Ubuntu24.04-Python3.12-x86_64", "source": files, "wheels": wheels,
        "requirements_sha": hashlib.sha256(lock.encode()).hexdigest(),
    }
    (destination / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    try:
        manifest = prepare(Path(__file__).resolve().parents[2], args.wheelhouse, args.output,
                           candidate=args.candidate)
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile):
        print("Host bundle preparation failed; no installation or startup occurred.", file=sys.stderr)
        return 1
    print(json.dumps({"release_sha": manifest["release_sha"], "candidate_only": manifest["candidate_only"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
