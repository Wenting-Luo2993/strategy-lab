"""Host-only, version-pinned Key Vault hydration. Never logs response bodies."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import stat
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


class RuntimeBlocked(RuntimeError):
    """A startup prerequisite failed; existing runtime files are not a fallback."""


class RetrievedSecrets(dict[str, str]):
    """Complete retrieved values with their aggregate activation/expiry boundary."""

    def __init__(self, values: dict[str, str], valid_from: datetime, expires_at: float | None):
        super().__init__(values)
        self._valid_from = valid_from
        self._expires_at = expires_at
        self._checked_at = valid_from.timestamp()

    def require_active(self, now: datetime) -> None:
        if (
            now.tzinfo is None or now.utcoffset() is None
            or now.timestamp() < self._checked_at
            or (self._expires_at is not None and now.timestamp() >= self._expires_at)
        ):
            raise RuntimeBlocked("Retrieved secret versions are no longer active at credential preparation")
        self._checked_at = now.timestamp()


SECRET_TARGETS = {
    "ib-username": ("ib-gateway.env", "TWS_USERID"),
    "ib-password": ("tws_password", None),
    "ib-account": ("trading-bot.env", "BROKER__IB_ACCOUNT_ID"),
    "dashboard-account": ("trading-bot.env", "DASHBOARD__ACCOUNT_ID"),
    "supabase-service-key": ("trading-bot.env", "DASHBOARD__SUPABASE_SERVICE_KEY"),
    "discord-webhook": ("trading-bot.env", "NOTIFICATIONS__DISCORD_WEBHOOK_URL"),
    "metrics-anon-key": ("trading-bot.env", "OPERATIONAL_METRICS__SUPABASE_ANON_KEY"),
}
CAD_ACCEPTANCE_KEY = "BROKER__OBSERVED_CAD_ACCEPTANCE"
CONFIG_KEYS = {
    "BROKER__CAPITAL_POLICY_V2_ENABLED", "BROKER__CAPITAL_PROFILE",
    "BROKER__CAPITAL_FRACTION", "BROKER__FUNDING_POLICY",
    "BROKER__IB_ACCOUNT_BASE_CURRENCY", "BROKER__IB_MODEL_CODE",
    "BROKER__IB_ACCOUNT_DATA_TIMEOUT_SECONDS", "NOTIFICATIONS__NOTIFY_ROUTINE",
    "NOTIFICATIONS__NOTIFY_ON_ERROR", "DASHBOARD__ENABLED",
    "DASHBOARD__REMOTE_PROVIDER", "DASHBOARD__SYMBOLS",
    "DASHBOARD__PRICE_TIMEFRAMES", "DASHBOARD__SUPABASE_URL",
    "OPERATIONAL_METRICS__REMOTE_ENABLED", "OPERATIONAL_METRICS__SUPABASE_URL",
    "OPERATIONAL_METRICS__SUPABASE_TABLE",
    CAD_ACCEPTANCE_KEY,
}


def strict_json(text: str) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise RuntimeBlocked("Duplicate configuration key")
            result[key] = value
        return result

    try:
        def reject_constant(value):
            raise RuntimeBlocked("Nonfinite JSON values are unsupported")

        value = json.loads(text, object_pairs_hook=unique, parse_constant=reject_constant)
    except (ValueError, TypeError) as exc:
        raise RuntimeBlocked("Invalid JSON configuration") from None
    if not isinstance(value, dict):
        raise RuntimeBlocked("Configuration must be a JSON object")
    return value


def validate_manifest(manifest: dict) -> None:
    if (
        set(manifest) != {"schema", "vault", "versions", "config"}
        or type(manifest["schema"]) is not int or manifest["schema"] != 1
    ):
        raise RuntimeBlocked("Unsupported credential manifest schema")
    if not isinstance(manifest["vault"], str) or not re.fullmatch(
        r"[a-z][a-z0-9-]{1,22}[a-z0-9]", manifest["vault"]
    ) or "--" in manifest["vault"]:
        raise RuntimeBlocked("Invalid vault name")
    versions = manifest["versions"]
    if not isinstance(versions, dict) or set(versions) != set(SECRET_TARGETS):
        raise RuntimeBlocked("Incomplete approved secret version set")
    if any(not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{32}", v) for v in versions.values()):
        raise RuntimeBlocked("Each secret requires an explicit approved version")
    config = manifest["config"]
    if not isinstance(config, dict) or set(config) - CONFIG_KEYS:
        raise RuntimeBlocked("Unreviewed host configuration key")
    for key, value in config.items():
        if key == "BROKER__IB_MODEL_CODE" and value == "":
            continue
        validate_value(value)
    if config.get("DASHBOARD__ENABLED") != "true" or config.get("DASHBOARD__REMOTE_PROVIDER") != "supabase":
        raise RuntimeBlocked("Existing Supabase publication must remain enabled")
    base_currency = config.get("BROKER__IB_ACCOUNT_BASE_CURRENCY")
    if not isinstance(base_currency, str) or not re.fullmatch(r"[A-Z]{3}", base_currency):
        raise RuntimeBlocked("Explicit independently reviewed account base currency required")
    if CAD_ACCEPTANCE_KEY in config:
        acceptance = strict_json(config[CAD_ACCEPTANCE_KEY])
        if base_currency != "CAD" or set(acceptance) != {
            "policy", "session_date", "accepted_at", "expires_at",
        }:
            raise RuntimeBlocked("Reviewed CAD acceptance template must use the pinned account secret")
        for value in acceptance.values():
            validate_value(value)
    if (
        config.get("OPERATIONAL_METRICS__REMOTE_ENABLED") != "true"
        or config.get("BROKER__IB_MODEL_CODE", "") != ""
        or config.get("OPERATIONAL_METRICS__SUPABASE_TABLE", "operational_metrics") != "operational_metrics"
    ):
        raise RuntimeBlocked("Existing account-wide metrics persistence scope must be preserved")
    for key in ("NOTIFICATIONS__NOTIFY_ROUTINE", "NOTIFICATIONS__NOTIFY_ON_ERROR"):
        if key in config and config[key] not in {"true", "false"}:
            raise RuntimeBlocked("Notification settings must be explicit booleans")
    for key, required in (
        ("DASHBOARD__SYMBOLS", ["QQQ", "AMZN", "GOOGL", "MSFT", "TSLA"]),
        ("DASHBOARD__PRICE_TIMEFRAMES", ["5m", "1d"]),
    ):
        try:
            selected = json.loads(config[key]) if key in config else None
        except ValueError:
            raise RuntimeBlocked("Invalid reviewed dashboard collection configuration") from None
        if (key == "DASHBOARD__SYMBOLS" or key in config) and selected != required:
            raise RuntimeBlocked("Existing five-symbol collection/timeframes must be preserved")
    if "BROKER__IB_ACCOUNT_DATA_TIMEOUT_SECONDS" in config:
        try:
            timeout = float(config["BROKER__IB_ACCOUNT_DATA_TIMEOUT_SECONDS"])
        except ValueError:
            raise RuntimeBlocked("Account-data timeout must be bounded") from None
        if not math.isfinite(timeout) or not 0.1 <= timeout <= 10:
            raise RuntimeBlocked("Account-data timeout must be bounded")
    for key in ("DASHBOARD__SUPABASE_URL", "OPERATIONAL_METRICS__SUPABASE_URL"):
        parsed = urllib.parse.urlsplit(config.get(key, ""))
        if (
            parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("", "/")
        ):
            raise RuntimeBlocked("Reviewed Supabase HTTPS endpoint required")
    if config["DASHBOARD__SUPABASE_URL"] != config["OPERATIONAL_METRICS__SUPABASE_URL"]:
        raise RuntimeBlocked("Persistence endpoints disagree")


def validate_value(value: str) -> None:
    if not isinstance(value, str) or not value or any(c in value for c in "\r\n\x00"):
        raise RuntimeBlocked("Missing or multiline runtime value")


def request_json(url: str, headers: dict) -> dict:
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, request, response, code, message, headers, newurl):
            raise RuntimeBlocked("Identity/credential redirects are forbidden")

    request = urllib.request.Request(url, headers=headers)
    try:
        # No proxy routing for link-local identity requests or secret responses.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=10) as response:
            if response.status != 200:
                raise RuntimeBlocked("Identity/credential request was not successful")
            data = response.read(131073)
            if len(data) > 131072:
                raise RuntimeBlocked("Identity/credential response exceeds its bounded schema")
            return strict_json(data.decode("utf-8"))
    except (urllib.error.URLError, UnicodeError, OSError):
        raise RuntimeBlocked("Identity/credential request failed") from None


def fetch_versions(
    manifest: dict, now: datetime, *,
    clock: Callable = lambda: datetime.now(timezone.utc),
) -> RetrievedSecrets:
    if now.tzinfo is None or now.utcoffset() is None:
        raise RuntimeBlocked("Credential retrieval requires timezone-aware time")
    token = request_json(
        "http://169.254.169.254/metadata/identity/oauth2/token"
        "?api-version=2018-02-01&resource=https%3A%2F%2Fvault.azure.net",
        {"Metadata": "true"},
    ).get("access_token")
    validate_value(token)
    values = {}
    observed_at, expires_at = now, None
    for name, version in manifest["versions"].items():
        url = f"https://{manifest['vault']}.vault.azure.net/secrets/{name}/{version}?api-version=7.4"
        secret = request_json(url, {"Authorization": f"Bearer {token}"})
        attributes = secret.get("attributes", {})
        if not isinstance(attributes, dict) or any(
            value is not None and (
                type(value) not in (int, float) or not math.isfinite(value)
            )
            for value in (attributes.get("nbf"), attributes.get("exp"))
        ):
            raise RuntimeBlocked("Approved secret version activation metadata is invalid")
        checked_at = clock()
        if (
            checked_at.tzinfo is None or checked_at.utcoffset() is None
            or checked_at.timestamp() < observed_at.timestamp()
        ):
            raise RuntimeBlocked("Credential retrieval clock moved backwards or is ambiguous")
        if (
            secret.get("id") != url.split("?")[0]
            or attributes.get("enabled") is not True
            or (attributes.get("nbf") is not None and attributes["nbf"] > checked_at.timestamp())
            or (attributes.get("exp") is not None and attributes["exp"] <= checked_at.timestamp())
        ):
            raise RuntimeBlocked("Approved secret version is unavailable or not active")
        validate_value(secret.get("value"))
        values[name] = secret["value"]
        observed_at = checked_at
        expiry = attributes.get("exp")
        if expiry is not None:
            expires_at = expiry if expires_at is None else min(expires_at, expiry)
    retrieved = RetrievedSecrets(values, observed_at, expires_at)
    retrieved.require_active(clock())
    return retrieved


def verify_data_mount(root: Path, expected_uuid: str) -> None:
    if not root.is_absolute() or root.is_symlink() or not expected_uuid:
        raise RuntimeBlocked("Explicit nonsymlink data mount and UUID required")
    result = subprocess.run(
        ["findmnt", "--noheadings", "--raw", "--mountpoint", str(root),
         "--output", "UUID"], capture_output=True, text=True, timeout=10,
    )
    if result.returncode or result.stdout.strip() != expected_uuid:
        raise RuntimeBlocked("Correct persistent data mount is absent")
    for relative in ("data/trading-bot", "logs/trading-bot", "state/tws_settings", "runtime"):
        directory = root / relative
        if (
            not directory.is_dir() or directory.is_symlink()
            or directory.stat().st_uid != 1000
            or stat.S_IMODE(directory.stat().st_mode) & 0o022
            or directory.stat().st_dev != root.stat().st_dev
            or not directory.resolve().is_relative_to(root.resolve())
        ):
            raise RuntimeBlocked("Persistent runtime directory/UID prerequisite failed")


def fsync_directory(directory: Path, descriptor: int | None = None) -> None:
    if descriptor is not None:
        os.fsync(descriptor)
        return
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def verify_deploy_links(deploy: Path, data_root: Path) -> None:
    for name in ("data", "logs", "state"):
        link = deploy / name
        if not link.is_symlink() or link.resolve() != (data_root / name).resolve():
            raise RuntimeBlocked("Compose paths do not resolve to the verified data disk")


def read_reviewed_manifest(path: Path) -> dict:
    if not path.is_absolute() or path.resolve() != path.absolute():
        raise RuntimeBlocked("Unaliased reviewed credential manifest required")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
            or metadata.st_uid != 0 or stat.S_IMODE(metadata.st_mode) & 0o022
            or metadata.st_size > 131072
        ):
            raise RuntimeBlocked("Bounded regular root-owned reviewed credential manifest required")
        raw = stream.read(131073)
        finished = os.fstat(stream.fileno())
        current = path.lstat()
        if (
            len(raw) > 131072
            or (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino)
            or current.st_nlink != 1 or current.st_uid != 0
            or stat.S_IMODE(current.st_mode) & 0o022
            or path.resolve() != path.absolute()
            or (finished.st_size, finished.st_mtime_ns, finished.st_ctime_ns)
            != (metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns)
        ):
            raise RuntimeBlocked("Reviewed credential manifest changed during readback")
    return strict_json(raw.decode("utf-8"))


def env_line(key: str, value: str) -> str:
    return f"{key}={value}\n"


def verify_compose_version() -> None:
    result = subprocess.run(
        ["docker", "compose", "version", "--short"], capture_output=True, text=True, timeout=10,
    )
    match = re.fullmatch(r"v?([0-9]+)\.([0-9]+)\.([0-9]+)(?:[-+].*)?", result.stdout.strip())
    if (
        result.returncode or match is None
        or tuple(int(value) for value in match.groups()) < (2, 30, 0)
    ):
        raise RuntimeBlocked("Azure literal env-file handling requires Docker Compose 2.30 or newer")


def hydrate(
    manifest: dict, deploy: Path, data_root: Path, expected_uuid: str,
    *, now: datetime | None = None,
    fetch: Callable = fetch_versions,
    mount_check: Callable = verify_data_mount,
    layout_check: Callable = verify_deploy_links,
    clock: Callable = lambda: datetime.now(timezone.utc),
) -> Path:
    """Commit one complete file generation using one atomic symlink replacement."""
    now = now or clock()
    if now.tzinfo is None or now.utcoffset() is None or os.getuid() != 1000:
        raise RuntimeBlocked("Hydration requires aware time and deployment UID 1000")
    validate_manifest(manifest)
    mount_check(data_root, expected_uuid)
    layout_check(deploy, data_root)
    verify_compose_version()
    link = deploy / "secrets"
    generations = data_root / "runtime" / "credentials"
    if not link.is_symlink():
        raise RuntimeBlocked("Azure secrets must use the reviewed runtime symlink layout")
    if not link.resolve().is_relative_to(generations.resolve()):
        raise RuntimeBlocked("Secrets symlink is outside the approved runtime directory")
    import fcntl

    with ExitStack() as handles:
        def directory(name, parent=None):
            descriptor = os.open(
                name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent,
            )
            handles.callback(os.close, descriptor)
            if parent is not None and os.fstat(descriptor).st_dev != os.fstat(parent).st_dev:
                raise RuntimeBlocked("Runtime directory is on a different filesystem")
            return descriptor

        root_fd, deploy_fd = directory(data_root), directory(deploy)
        runtime_fd = directory("runtime", root_fd)
        bound_lock = None
        # Retain the symlink inode so unlink/recreate cannot reuse its identity.
        original_link_fd = os.open("secrets", os.O_PATH | os.O_NOFOLLOW, dir_fd=deploy_fd)
        handles.callback(os.close, original_link_fd)
        original_link = os.fstat(original_link_fd)
        if not stat.S_ISLNK(original_link.st_mode):
            raise RuntimeBlocked("Active credentials must remain a symlink")

        def verify_current_paths(expected_link=original_link):
            mount_check(data_root, expected_uuid)
            layout_check(deploy, data_root)
            for path, descriptor in (
                (data_root, root_fd), (deploy, deploy_fd),
                (data_root / "runtime", runtime_fd),
            ):
                actual, opened = path.lstat(), os.fstat(descriptor)
                if (actual.st_dev, actual.st_ino) != (opened.st_dev, opened.st_ino):
                    raise RuntimeBlocked("Verified hydration directory changed identity")
            active = os.stat("secrets", dir_fd=deploy_fd, follow_symlinks=False)
            if (active.st_dev, active.st_ino) != (expected_link.st_dev, expected_link.st_ino):
                raise RuntimeBlocked("Active credential generation changed concurrently")
            if not link.resolve().is_relative_to(generations.resolve()):
                raise RuntimeBlocked("Secrets symlink is outside the approved runtime directory")
            if bound_lock is not None:
                active_lock = os.stat(".hydration.lock", dir_fd=runtime_fd, follow_symlinks=False)
                if (
                    (active_lock.st_dev, active_lock.st_ino) != bound_lock
                    or os.fstat(lock_fd).st_nlink != 1
                ):
                    raise RuntimeBlocked("Hydration lock changed identity")

        verify_current_paths()
        lock_fd = os.open(
            ".hydration.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW,
            0o600, dir_fd=runtime_fd,
        )
        handles.callback(os.close, lock_fd)
        lock_info = os.fstat(lock_fd)
        if (
            not stat.S_ISREG(lock_info.st_mode) or lock_info.st_nlink != 1
            or stat.S_IMODE(lock_info.st_mode) != 0o600
        ):
            raise RuntimeBlocked("Restricted hydration lock required")
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeBlocked("Concurrent credential hydration blocks startup") from None
        bound_lock = (lock_info.st_dev, lock_info.st_ino)
        values = fetch(manifest, now)
        if set(values) != set(SECRET_TARGETS):
            raise RuntimeBlocked("Partial credential retrieval blocks startup")
        if not isinstance(values, RetrievedSecrets):
            raise RuntimeBlocked("Credential retrieval activation evidence is missing")
        values.require_active(clock())
        for value in values.values():
            validate_value(value)
        verify_current_paths()
        try:
            os.mkdir("credentials", mode=0o700, dir_fd=runtime_fd)
        except FileExistsError:
            pass
        else:
            fsync_directory(data_root / "runtime", runtime_fd)
        generations_fd = directory("credentials", runtime_fd)
        if stat.S_IMODE(os.fstat(generations_fd).st_mode) != 0o700:
            raise RuntimeBlocked("Credential directory must be owner-only")
        generation_name = f"generation-{uuid.uuid4().hex}"
        os.mkdir(generation_name, mode=0o700, dir_fd=generations_fd)
        staging = generations / generation_name
        staging_fd = directory(generation_name, generations_fd)
        committed, temporary_created, owns_temporary_link = False, False, False
        next_link_fd = None
        created_files = []
        contents = {"trading-bot.env": "", "ib-gateway.env": "", "tws_password": ""}
        for name, (filename, key) in SECRET_TARGETS.items():
            value = values[name]
            contents[filename] += (
                value if key is None else env_line(key, value)
            )
        for key, value in manifest["config"].items():
            if key == CAD_ACCEPTANCE_KEY:
                # Bind to this manifest's exact account-secret version, not a
                # duplicated private ID in the non-secret reviewed config.
                value = json.dumps({
                    **strict_json(value), "account_id": values["ib-account"],
                }, sort_keys=True, separators=(",", ":"))
            contents["trading-bot.env"] += env_line(key, value)

        def assert_staging_identity():
            try:
                current = os.stat(generation_name, dir_fd=generations_fd, follow_symlinks=False)
            except FileNotFoundError:
                raise RuntimeBlocked("Staged generation ownership changed; reconciliation required") from None
            opened = os.fstat(staging_fd)
            if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
                raise RuntimeBlocked("Staged generation ownership changed; reconciliation required")

        def assert_exact_target(descriptor):
            if (
                not stat.S_ISLNK(os.fstat(descriptor).st_mode)
                or os.readlink("", dir_fd=descriptor) != str(staging)
            ):
                raise RuntimeBlocked("Credential pointer does not select this staged generation")

        def assert_promoted_target():
            assert_exact_target(next_link_fd)
            assert_staging_identity()
            selected = os.stat("secrets", dir_fd=deploy_fd)
            opened = os.fstat(staging_fd)
            if (selected.st_dev, selected.st_ino) != (opened.st_dev, opened.st_ino):
                raise RuntimeBlocked("Active credentials do not select the exact staged generation")

        try:
            for filename, content in contents.items():
                mode = 0o400 if filename == "tws_password" else 0o600
                descriptor = os.open(
                    filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    mode, dir_fd=staging_fd,
                )
                with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                    retained = os.dup(stream.fileno())
                    handles.callback(os.close, retained)
                    created_files.append((filename, retained))
                    os.fchmod(stream.fileno(), mode)
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
            fsync_directory(staging, staging_fd)
            fsync_directory(generations, generations_fd)
            verify_current_paths()
            current = generations.lstat()
            opened = os.fstat(generations_fd)
            if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
                raise RuntimeBlocked("Credential directory changed before promotion")
            try:
                os.stat(".secrets-next", dir_fd=deploy_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise RuntimeBlocked("Concurrent or interrupted credential promotion requires review")
            os.symlink(staging, ".secrets-next", target_is_directory=True, dir_fd=deploy_fd)
            temporary_created = True
            next_link_fd = os.open(".secrets-next", os.O_PATH | os.O_NOFOLLOW, dir_fd=deploy_fd)
            handles.callback(os.close, next_link_fd)
            next_link = os.fstat(next_link_fd)
            assert_exact_target(next_link_fd)
            assert_staging_identity()
            owns_temporary_link = True
            values.require_active(clock())
            os.replace(".secrets-next", "secrets", src_dir_fd=deploy_fd, dst_dir_fd=deploy_fd)
            committed = True
            verify_current_paths(next_link)
            assert_promoted_target()
            actual, opened = staging.lstat(), os.fstat(staging_fd)
            if (actual.st_dev, actual.st_ino) != (opened.st_dev, opened.st_ino):
                raise RuntimeBlocked("Promoted credential generation changed identity")
            fsync_directory(deploy, deploy_fd)
            verify_current_paths(next_link)
            assert_promoted_target()
            values.require_active(clock())
            return staging
        finally:
            if not committed:
                assert_staging_identity()
                if temporary_created:
                    if not owns_temporary_link:
                        raise RuntimeBlocked("Unbound temporary credential pointer requires reconciliation")
                    try:
                        current = os.stat(".secrets-next", dir_fd=deploy_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        raise RuntimeBlocked("Temporary credential pointer ownership changed; reconciliation required") from None
                    retained = os.fstat(next_link_fd)
                    if (
                        (current.st_dev, current.st_ino) != (retained.st_dev, retained.st_ino)
                        or retained.st_nlink != 1
                    ):
                        raise RuntimeBlocked("Temporary credential pointer ownership changed; reconciliation required")
                    assert_exact_target(next_link_fd)
                for filename, descriptor in created_files:
                    try:
                        current = os.stat(filename, dir_fd=staging_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        raise RuntimeBlocked("Staged credential file ownership changed; reconciliation required") from None
                    retained = os.fstat(descriptor)
                    if (
                        (current.st_dev, current.st_ino) != (retained.st_dev, retained.st_ino)
                        or retained.st_nlink != 1
                    ):
                        raise RuntimeBlocked("Staged credential file ownership changed; reconciliation required")
                if owns_temporary_link:
                    os.unlink(".secrets-next", dir_fd=deploy_fd)
                for filename, _ in created_files:
                    os.unlink(filename, dir_fd=staging_fd)
                os.rmdir(generation_name, dir_fd=generations_fd)


def main() -> int:
    parser = argparse.ArgumentParser(description="Hydrate approved Key Vault versions; values never emitted")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--deploy", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--data-uuid", required=True)
    args = parser.parse_args()
    try:
        manifest = read_reviewed_manifest(args.manifest)
        hydrate(manifest, args.deploy, args.data_root, args.data_uuid)
    except (RuntimeBlocked, OSError, ValueError, TypeError, subprocess.SubprocessError):
        print("Credential/mount validation failed; startup blocked (details intentionally redacted)")
        return 1
    print("Approved credential generation prepared; no broker startup authorized")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
