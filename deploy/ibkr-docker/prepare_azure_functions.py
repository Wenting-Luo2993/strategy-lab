"""Build a reviewed hash-locked native Functions ZIP offline; never publish or arm."""

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azure_controller import validate_policy
from prepare_azure_host import PreparationBlocked, prepare
from vibe.trading_bot.core.shutdown_receipt import strict_document


def build(repo, wheelhouse, destination, policy_path, *, candidate=False):
    if sys.platform != "linux" or sys.version_info[:2] != (3, 12):
        raise PreparationBlocked("Function packages require actual Linux Python3.12")
    raw = policy_path.read_bytes()
    policy = strict_document(raw)
    validate_policy(policy)
    if policy["job_seconds"] > 570:
        raise PreparationBlocked("Functions controller must retain its own deadline below the host timeout")
    manifest = prepare(repo, wheelhouse, destination, candidate=candidate)
    if not candidate and policy["runtime_policy"]["release_sha"] != manifest["release_sha"]:
        raise PreparationBlocked("Function package must match the reviewed runtime main release")
    for name in ("function_app.py", "host.json", "requirements.txt"):
        source = repo / "deploy" / "azure-functions" / name
        original = subprocess.check_output(["git", "-C", str(repo), "show",
                                            f"{manifest['release_sha']}:deploy/azure-functions/{name}"])
        if source.read_bytes() != original:
            raise PreparationBlocked("Function hosting source differs from committed main")
        (destination / name).write_bytes(original)
    sdk_pins = [
        line.strip() for line in (destination / "requirements.txt").read_text().splitlines()
        if line.strip().startswith("azure-functions==")
    ]
    locked_pins = [
        line.partition(" --hash=sha256:")[0]
        for line in (destination / "requirements.lock").read_text().splitlines()
    ]
    if len(sdk_pins) != 1 or sdk_pins[0] not in locked_pins:
        raise PreparationBlocked("The committed pinned Functions SDK must be in the artifact lock")
    sdk_version = sdk_pins[0].partition("==")[2]
    manifest["policy_sha"] = hashlib.sha256(raw).hexdigest()
    (destination / "policy.json").write_bytes(raw)
    (destination / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2))
    target = destination / ".python_packages" / "lib" / "site-packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--require-hashes",
                    "--find-links", str(destination / "wheels"), "--target", str(target),
                    "-r", str(destination / "requirements.lock")], check=True)
    subprocess.run([sys.executable, "-B", "-I", "-S", "-c", (
        f"import sys;sys.path[:0]=[{str(target)!r},{str(destination)!r}];"
        "from pathlib import Path;from importlib.metadata import version;"
        f"assert version('azure-functions')=={sdk_version!r};"
        "import azure.functions;"
        f"assert Path(azure.functions.__file__).resolve().is_relative_to(Path({str(target)!r}).resolve());"
        "import function_app;assert len(function_app.app.get_functions())==1;"
        "assert 'vibe.trading_bot.main' not in sys.modules"
    )], check=True)
    archive = destination.parent / "released-package.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as output:
        for path in sorted(destination.rglob("*")):
            if path.is_file() and not path.is_symlink() and not any(
                name in path.parts for name in ("wheels", "__pycache__")
            ):
                output.write(path, path.relative_to(destination).as_posix())
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    try:
        archive = build(Path(__file__).resolve().parents[2], args.wheelhouse, args.output,
                        args.policy, candidate=args.candidate)
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile):
        print("Function package failed; no Azure publication or arming occurred.", file=sys.stderr)
        return 1
    print(json.dumps({"archive": str(archive), "candidate_only": args.candidate}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
