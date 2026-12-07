"""Operator-only initial root installation from reviewed main; no service/cloud operation."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from prepare_azure_host import PreparationBlocked, SOURCES, wheel_lock

REPO = Path("/opt/strategy-lab")
RELEASES = Path("/opt/strategy-lab-host/releases")
WRAPPER = Path("/usr/local/sbin/strategy-lab-azure-resume")
SUDOERS = Path("/etc/sudoers.d/strategy-lab-azure-resume")


def verify_bundle(bundle, expected_sha):
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    if (
        set(manifest) != {"schema", "release_sha", "candidate_only", "runtime", "source", "wheels", "requirements_sha"}
        or type(manifest["schema"]) is not int or manifest["schema"] != 1 or manifest["candidate_only"] is not False
        or manifest["release_sha"] != expected_sha or re.fullmatch("[0-9a-f]{40}", expected_sha) is None
        or manifest["runtime"] != "Ubuntu24.04-Python3.12-x86_64"
        or set(manifest["source"]) != set(SOURCES)
    ):
        raise PreparationBlocked("An exact installable reviewed-main host bundle is required")
    if (bundle / "source").is_symlink() or (bundle / "wheels").is_symlink():
        raise PreparationBlocked("Helper bundle roots cannot be aliases")
    actual = set()
    for path in (bundle / "source").rglob("*"):
        if path.is_symlink():
            raise PreparationBlocked("Helper bundle aliases are unsupported")
        if path.is_file():
            name = path.relative_to(bundle / "source").as_posix()
            actual.add(name)
            if name not in manifest["source"] or hashlib.sha256(path.read_bytes()).hexdigest() != manifest["source"][name]:
                raise PreparationBlocked("Helper source hash differs from reviewed bundle")
    if actual != set(SOURCES):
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


def wrapper(release):
    path = release.as_posix()
    return (
        "#!/bin/sh\nset -eu\n"
        '[ "$#" -eq 0 ] || exit 2\n'
        "exec /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin "
        f"PYTHONDONTWRITEBYTECODE=1 {path}/venv/bin/python -I {path}/launcher.py\n"
    )


def install(bundle, sha):
    if sys.platform != "linux" or sys.version_info[:2] != (3, 12) or os.getuid() != 0:
        raise PreparationBlocked("Initial helper installation requires root on Ubuntu Python3.12")
    if 'VERSION_ID="24.04"' not in Path("/etc/os-release").read_text():
        raise PreparationBlocked("Reviewed Ubuntu24.04 host required")
    manifest = verify_bundle(bundle, sha)
    for args in (["branch", "--show-current"], ["rev-parse", "HEAD"], ["rev-parse", "origin/main"]):
        result = subprocess.check_output(["git", "-C", str(REPO), *args], text=True).strip()
        if result != ("main" if args[0] == "branch" else sha):
            raise PreparationBlocked("Actual host must match the reviewed main revision")
    if subprocess.check_output(["git", "-C", str(REPO), "status", "--porcelain"], text=True).strip():
        raise PreparationBlocked("Actual host source is not clean")
    release = RELEASES / sha
    if release.exists() or WRAPPER.exists() or SUDOERS.exists():
        raise PreparationBlocked("Existing helper installation requires separately reviewed migration")
    RELEASES.mkdir(parents=True, mode=0o755, exist_ok=True)
    for parent in (RELEASES, RELEASES.parent, WRAPPER.parent, SUDOERS.parent):
        metadata = parent.lstat()
        if parent.is_symlink() or not parent.is_dir() or metadata.st_uid != 0 or metadata.st_mode & 0o022:
            raise PreparationBlocked("Root helper installation parent must be original root-owned and restricted")
    release.mkdir(mode=0o755)
    shutil.copytree(bundle / "source", release / "source")
    shutil.copytree(bundle / "wheels", release / "wheels")
    shutil.copyfile(bundle / "requirements.lock", release / "requirements.lock")
    for name, expected in manifest["source"].items():
        path = release.joinpath("source", *name.split("/"))
        original = subprocess.check_output(["git", "-C", str(REPO), "show", f"{sha}:{name}"])
        if path.read_bytes() != original or hashlib.sha256(original).hexdigest() != expected:
            raise PreparationBlocked("Installed source differs from actual reviewed main")
    subprocess.run([sys.executable, "-m", "venv", str(release / "venv")], check=True)
    python = str(release / "venv" / "bin" / "python")
    subprocess.run([python, "-m", "pip", "install", "--no-index", "--require-hashes",
                    "--find-links", str(release / "wheels"), "-r", str(release / "requirements.lock")], check=True)
    subprocess.run([python, "-m", "pip", "check"], check=True)
    (release / "launcher.py").write_text(launcher(release))
    subprocess.run([python, "-I", "-c", (
        f"import sys;sys.path[:0]=[{str(release / 'source')!r},"
        f"{str(release / 'source' / 'deploy' / 'ibkr-docker')!r}];"
        "import azure_resume,azure_stop;from azure.storage.blob import ContainerClient"
    )], check=True)
    for path in release.rglob("*"):
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() or path.parent.name == "bin" else 0o644)
    temporary = WRAPPER.with_suffix(".new")
    with temporary.open("x") as stream:
        stream.write(wrapper(release))
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(0o755)
    os.rename(temporary, WRAPPER)
    temporary_rule = SUDOERS.with_suffix(".new")
    with temporary_rule.open("x") as stream:
        stream.write(f'ubuntu ALL=(root) NOPASSWD: {WRAPPER} ""\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary_rule.chmod(0o440)
    subprocess.run(["visudo", "-cf", str(temporary_rule)], check=True)
    os.rename(temporary_rule, SUDOERS)
    for parent in (WRAPPER.parent, SUDOERS.parent):
        descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--release-sha", required=True)
    args = parser.parse_args()
    try:
        install(args.bundle, args.release_sha)
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Initial host helper installation failed; no service started. Preserve the partial release for review.",
              file=sys.stderr)
        return 1
    print("Root helper prepared; no credentials, cloud action, service or broker session started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
