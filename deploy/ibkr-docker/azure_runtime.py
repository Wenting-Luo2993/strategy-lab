"""Host-only, version-pinned Key Vault hydration. Never logs response bodies."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import stat
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


class RuntimeBlocked(RuntimeError):
    """A startup prerequisite failed; existing runtime files are not a fallback."""


SECRET_TARGETS = {
    "ib-username": ("ib-gateway.env", "TWS_USERID"),
    "ib-password": ("tws_password", None),
    "ib-account": ("trading-bot.env", "BROKER__IB_ACCOUNT_ID"),
    "dashboard-account": ("trading-bot.env", "DASHBOARD__ACCOUNT_ID"),
    "supabase-service-key": ("trading-bot.env", "DASHBOARD__SUPABASE_SERVICE_KEY"),
    "discord-webhook": ("trading-bot.env", "NOTIFICATIONS__DISCORD_WEBHOOK_URL"),
    "metrics-anon-key": ("trading-bot.env", "OPERATIONAL_METRICS__SUPABASE_ANON_KEY"),
}
CONFIG_KEYS = {
    "BROKER__IB_ACCOUNT_BASE_CURRENCY", "BROKER__IB_MODEL_CODE",
    "BROKER__IB_ACCOUNT_DATA_TIMEOUT_SECONDS", "NOTIFICATIONS__NOTIFY_ROUTINE",
    "NOTIFICATIONS__NOTIFY_ON_ERROR", "DASHBOARD__ENABLED",
    "DASHBOARD__REMOTE_PROVIDER", "DASHBOARD__SYMBOLS",
    "DASHBOARD__PRICE_TIMEFRAMES", "DASHBOARD__SUPABASE_URL",
    "OPERATIONAL_METRICS__REMOTE_ENABLED", "OPERATIONAL_METRICS__SUPABASE_URL",
    "OPERATIONAL_METRICS__SUPABASE_TABLE",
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


def fetch_versions(manifest: dict, now: datetime) -> dict[str, str]:
    token = request_json(
        "http://169.254.169.254/metadata/identity/oauth2/token"
        "?api-version=2018-02-01&resource=https%3A%2F%2Fvault.azure.net",
        {"Metadata": "true"},
    ).get("access_token")
    validate_value(token)
    values = {}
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
        if (
            secret.get("id") != url.split("?")[0]
            or attributes.get("enabled") is not True
            or (attributes.get("nbf") is not None and attributes["nbf"] > now.timestamp())
            or (attributes.get("exp") is not None and attributes["exp"] <= now.timestamp())
        ):
            raise RuntimeBlocked("Approved secret version is unavailable or not active")
        validate_value(secret.get("value"))
        values[name] = secret["value"]
    return values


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
            or not directory.resolve().is_relative_to(root.resolve())
        ):
            raise RuntimeBlocked("Persistent runtime directory/UID prerequisite failed")


def fsync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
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
    if (
        not path.is_absolute() or path.is_symlink() or not path.is_file()
        or path.stat().st_uid != 0 or stat.S_IMODE(path.stat().st_mode) & 0o022
    ):
        raise RuntimeBlocked("Credential version manifest must be root-owned and not writable by deployment users")
    return strict_json(path.read_text(encoding="utf-8"))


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
) -> Path:
    """Commit one complete file generation using one atomic symlink replacement."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or os.getuid() != 1000:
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
    values = fetch(manifest, now)
    if set(values) != set(SECRET_TARGETS):
        raise RuntimeBlocked("Partial credential retrieval blocks startup")
    for value in values.values():
        validate_value(value)
    generations.mkdir(mode=0o700, exist_ok=True)
    if generations.is_symlink() or stat.S_IMODE(generations.stat().st_mode) != 0o700:
        raise RuntimeBlocked("Credential directory must be owner-only")
    staging = Path(tempfile.mkdtemp(prefix="generation-", dir=generations))
    committed = False
    temporary_link = deploy / ".secrets-next"
    owns_temporary_link = False
    try:
        contents = {"trading-bot.env": "", "ib-gateway.env": "", "tws_password": ""}
        for name, (filename, key) in SECRET_TARGETS.items():
            value = values[name]
            contents[filename] += (
                value if key is None else env_line(key, value)
            )
        for key, value in manifest["config"].items():
            contents["trading-bot.env"] += env_line(key, value)
        for filename, content in contents.items():
            path = staging / filename
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400 if filename == "tws_password" else 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                os.fchmod(stream.fileno(), 0o400 if filename == "tws_password" else 0o600)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        fsync_directory(staging)
        fsync_directory(generations)
        if temporary_link.exists() or temporary_link.is_symlink():
            raise RuntimeBlocked("Concurrent or interrupted credential promotion requires review")
        temporary_link.symlink_to(staging, target_is_directory=True)
        owns_temporary_link = True
        os.replace(temporary_link, link)
        committed = True
        fsync_directory(deploy)
        return staging
    finally:
        if not committed:
            if owns_temporary_link and temporary_link.is_symlink():
                temporary_link.unlink()
            shutil.rmtree(staging)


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
