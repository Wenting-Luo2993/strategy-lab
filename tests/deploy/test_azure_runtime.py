"""Offline credential failure tests; all values and identities are synthetic."""

import importlib.util
import json
import os
import shutil
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

MODULE_PATH = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker" / "azure_runtime.py"
spec = importlib.util.spec_from_file_location("azure_runtime", MODULE_PATH)
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)
NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


@pytest.fixture
def manifest():
    return {
        "schema": 1, "vault": "kv-synthetic",
        "versions": {key: "a" * 32 for key in runtime.SECRET_TARGETS},
        "config": {
            "DASHBOARD__ENABLED": "true", "DASHBOARD__REMOTE_PROVIDER": "supabase",
            "DASHBOARD__SYMBOLS": '["QQQ","AMZN","GOOGL","MSFT","TSLA"]',
            "BROKER__IB_ACCOUNT_BASE_CURRENCY": "USD",
            "OPERATIONAL_METRICS__REMOTE_ENABLED": "true",
            "DASHBOARD__SUPABASE_URL": "https://example.supabase.co",
            "OPERATIONAL_METRICS__SUPABASE_URL": "https://example.supabase.co",
        },
    }


@pytest.mark.parametrize("mutation", ["missing", "latest", "extra", "secret_config", "database", "http"])
def test_unapproved_configuration_blocks(manifest, mutation):
    if mutation == "missing":
        manifest["versions"].pop("ib-account")
    elif mutation == "latest":
        manifest["versions"]["ib-account"] = "latest"
    elif mutation == "extra":
        manifest["versions"]["unreviewed"] = "a" * 32
    elif mutation == "secret_config":
        manifest["config"]["BROKER__IB_ACCOUNT_ID"] = "synthetic"
    elif mutation == "database":
        manifest["config"]["DASHBOARD__REMOTE_PROVIDER"] = "azure"
    else:
        manifest["config"]["DASHBOARD__SUPABASE_URL"] = "http://example.supabase.co"
    with pytest.raises(runtime.RuntimeBlocked):
        runtime.validate_manifest(manifest)


@pytest.mark.parametrize("key,value", [
    ("DASHBOARD__SYMBOLS", '["AAPL"]'),
    ("DASHBOARD__PRICE_TIMEFRAMES", '["1m"]'),
    ("BROKER__IB_ACCOUNT_BASE_CURRENCY", "BASE"),
    ("BROKER__IB_MODEL_CODE", "unreviewed-model"),
    ("OPERATIONAL_METRICS__REMOTE_ENABLED", "false"),
    ("OPERATIONAL_METRICS__SUPABASE_TABLE", "replacement_table"),
    ("BROKER__IB_ACCOUNT_DATA_TIMEOUT_SECONDS", "nan"),
    ("BROKER__IB_ACCOUNT_DATA_TIMEOUT_SECONDS", "600"),
    ("NOTIFICATIONS__NOTIFY_ROUTINE", "maybe"),
])
def test_hydrated_configuration_cannot_drift_collection_account_or_timeout_scope(manifest, key, value):
    manifest["config"][key] = value
    with pytest.raises(runtime.RuntimeBlocked):
        runtime.validate_manifest(manifest)


def test_reviewed_cad_base_is_not_replaced_by_usd(manifest):
    manifest["config"]["BROKER__IB_ACCOUNT_BASE_CURRENCY"] = "CAD"
    runtime.validate_manifest(manifest)
    assert manifest["config"]["BROKER__IB_ACCOUNT_BASE_CURRENCY"] == "CAD"


@pytest.mark.parametrize("value", [None, "", "cad", "US", "BASE"])
def test_missing_or_ambiguous_base_currency_is_not_inferred(manifest, value):
    if value is None:
        manifest["config"].pop("BROKER__IB_ACCOUNT_BASE_CURRENCY")
    else:
        manifest["config"]["BROKER__IB_ACCOUNT_BASE_CURRENCY"] = value
    with pytest.raises(runtime.RuntimeBlocked):
        runtime.validate_manifest(manifest)


def test_duplicate_keys_rejected():
    with pytest.raises(runtime.RuntimeBlocked, match="Duplicate"):
        runtime.strict_json('{"schema":1,"schema":1}')


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_json_is_not_an_approved_manifest(value):
    with pytest.raises(runtime.RuntimeBlocked, match="Nonfinite"):
        runtime.strict_json('{"value":' + value + '}')


@pytest.mark.skipif(shutil.which("docker") is None, reason="Docker Compose parser available in Linux guardrail CI")
@pytest.mark.parametrize("value", [
    "trailing\\", "has'quote", "${DO_NOT_EXPAND}", "dollar$#comment", " space ",
    "'quoted'", '"quoted"', "twice$$dollar",
])
def test_actual_compose_parser_preserves_runtime_values_and_account_precedence(tmp_path, monkeypatch, value):
    deploy = MODULE_PATH.parent
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "ib-gateway.env").write_text(runtime.env_line("TWS_USERID", value), encoding="utf-8")
    (secrets / "trading-bot.env").write_text(
        runtime.env_line("BROKER__IB_ACCOUNT_ID", value)
        + runtime.env_line("BROKER__IB_ACCOUNT_BASE_CURRENCY", "CAD")
        + runtime.env_line("DASHBOARD__ACCOUNT_ID", "synthetic-report-identity"),
        encoding="utf-8",
    )
    (secrets / "tws_password").write_text("synthetic-password", encoding="utf-8")
    for name in ("docker-compose.paper.yml", "docker-compose.azure.yml"):
        shutil.copyfile(deploy / name, tmp_path / name)
    monkeypatch.setenv("DO_NOT_EXPAND", "synthetic-poison")
    result = subprocess.run(
        ["docker", "compose", "-f", "docker-compose.paper.yml", "-f", "docker-compose.azure.yml",
         "config", "--format", "json"],
        cwd=tmp_path, text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 0, "Synthetic Compose parsing failed"
    services = json.loads(result.stdout)["services"]
    # Standard config rendering may escape dollars for re-importing that
    # rendered model. It must never expand the literal raw env-file value.
    assert services["ib-gateway"]["environment"]["TWS_USERID"] in {value, value.replace("$", "$$")}
    assert services["trading-bot"]["environment"]["BROKER__IB_ACCOUNT_ID"] in {value, value.replace("$", "$$")}
    assert services["trading-bot"]["environment"]["DASHBOARD__ACCOUNT_ID"] == "synthetic-report-identity"
    assert services["trading-bot"]["environment"]["BROKER__IB_ACCOUNT_BASE_CURRENCY"] == "CAD"
    assert all(services[name]["restart"] == "no" for name in ("ib-gateway", "trading-bot"))


@pytest.mark.parametrize("version,allowed", [("2.29.9", False), ("unknown", False), ("2.30.0", True), ("5.6.0", True)])
def test_old_or_unknown_compose_cannot_prepare_literal_runtime_files(monkeypatch, version, allowed):
    monkeypatch.setattr(runtime.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=version))
    if allowed:
        runtime.verify_compose_version()
    else:
        with pytest.raises(runtime.RuntimeBlocked, match="2.30"):
            runtime.verify_compose_version()


@pytest.mark.parametrize("failure", [
    "denied", "disabled", "expired", "future", "wrong_version", "partial", "multiline",
    "nan_expiry", "boolean_expiry", "unknown_attributes",
])
def test_vault_failure_redacted_and_never_returns_partial_set(manifest, monkeypatch, failure):
    calls = []

    def request(url, headers):
        calls.append(url)
        if "169.254" in url:
            return {"access_token": "synthetic-token"}
        if failure == "denied" and len(calls) == 4:
            raise runtime.RuntimeBlocked("Identity/credential request failed")
        attributes = {"enabled": True}
        value = "synthetic-value"
        secret_id = url.split("?")[0]
        if len(calls) == 4:
            if failure == "disabled":
                attributes["enabled"] = False
            elif failure == "expired":
                attributes["exp"] = NOW.timestamp()
            elif failure == "future":
                attributes["nbf"] = NOW.timestamp() + 1
            elif failure == "wrong_version":
                secret_id += "wrong"
            elif failure == "partial":
                value = ""
            elif failure == "multiline":
                value += "\nINJECT=1"
            elif failure == "nan_expiry":
                attributes["exp"] = float("nan")
            elif failure == "boolean_expiry":
                attributes["exp"] = True
            elif failure == "unknown_attributes":
                attributes = None
        return {"id": secret_id, "value": value, "attributes": attributes}

    monkeypatch.setattr(runtime, "request_json", request)
    with pytest.raises(runtime.RuntimeBlocked) as error:
        runtime.fetch_versions(manifest, NOW)
    assert "synthetic-value" not in str(error.value)
    assert len(calls) == 4


def test_exact_versions_and_authentication_used(manifest, monkeypatch):
    def request(url, headers):
        if "169.254" in url:
            assert headers == {"Metadata": "true"}
            return {"access_token": "synthetic-token"}
        assert "/secrets/" in url and "/" + "a" * 32 + "?" in url
        assert headers == {"Authorization": "Bearer synthetic-token"}
        return {"id": url.split("?")[0], "value": "synthetic", "attributes": {"enabled": True}}

    monkeypatch.setattr(runtime, "request_json", request)
    assert set(runtime.fetch_versions(manifest, NOW)) == set(runtime.SECRET_TARGETS)


def test_missing_mount_blocks_before_secret_request(manifest, tmp_path, monkeypatch):
    monkeypatch.setattr(runtime.os, "getuid", lambda: 1000, raising=False)
    fetched = []

    def absent(*args):
        raise runtime.RuntimeBlocked("Correct persistent data mount is absent")

    with pytest.raises(runtime.RuntimeBlocked, match="mount is absent"):
        runtime.hydrate(
            manifest, tmp_path, tmp_path, "synthetic-uuid",
            mount_check=absent, fetch=lambda *args: fetched.append(True),
        )
    assert not fetched


@pytest.fixture
def runtime_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime.os, "getuid", lambda: 1000)
    monkeypatch.setattr(runtime, "verify_compose_version", lambda: None)
    deploy = tmp_path / "deploy"
    deploy.mkdir()
    root = tmp_path / "disk"
    generations = root / "runtime" / "credentials"
    generations.mkdir(parents=True, mode=0o700)
    for name in ("data", "logs", "state"):
        (root / name).mkdir()
        (deploy / name).symlink_to(root / name, target_is_directory=True)
    old = generations / "old"
    old.mkdir()
    (old / "tws_password").write_text("old-synthetic")
    link = deploy / "secrets"
    link.symlink_to(old)
    return deploy, root, generations, old, link


@pytest.mark.skipif(os.name == "nt", reason="Linux UID/mode/atomic symlink durability contract")
@pytest.mark.parametrize("fail", [False, True])
def test_all_or_nothing_generation_and_permissions(manifest, runtime_layout, fail):
    deploy, root, generations, old, link = runtime_layout

    def fetch(*args):
        values = {key: "new-synthetic" for key in runtime.SECRET_TARGETS}
        if fail:
            values.pop("ib-password")
        return values

    if fail:
        with pytest.raises(runtime.RuntimeBlocked, match="Partial"):
            runtime.hydrate(manifest, deploy, root, "uuid", fetch=fetch, mount_check=lambda *a: None)
        assert link.resolve() == old
    else:
        current = runtime.hydrate(manifest, deploy, root, "uuid", fetch=fetch, mount_check=lambda *a: None)
        assert link.resolve() == current
        assert (link / "tws_password").read_text() == "new-synthetic"
        assert stat.S_IMODE((link / "tws_password").stat().st_mode) == 0o400
        assert stat.S_IMODE((link / "trading-bot.env").stat().st_mode) == 0o600
        assert "BROKER__IB_ACCOUNT_ID=new-synthetic" in (link / "trading-bot.env").read_text()
    assert (old / "tws_password").read_text() == "old-synthetic"


@pytest.mark.skipif(os.name == "nt", reason="Linux descriptor/symlink/fsync failure contract")
@pytest.mark.parametrize("stage", ["chmod", "staging_fsync", "replace", "promoted_fsync"])
def test_failed_file_promotion_never_returns_startup_success(manifest, runtime_layout, monkeypatch, stage):
    deploy, root, generations, old, link = runtime_layout
    descriptors = []

    def fail_chmod(descriptor, mode):
        descriptors.append(descriptor)
        raise OSError("Synthetic permission failure")

    def fail_replace(*args):
        raise OSError("Synthetic promotion failure")

    fsync = runtime.fsync_directory

    def fail_fsync(directory):
        if (
            stage == "staging_fsync" and directory.parent == generations
            or stage == "promoted_fsync" and directory == deploy
        ):
            raise OSError("Synthetic durability failure")
        fsync(directory)

    if stage == "chmod":
        monkeypatch.setattr(runtime.os, "fchmod", fail_chmod)
    elif stage == "replace":
        monkeypatch.setattr(runtime.os, "replace", fail_replace)
    else:
        monkeypatch.setattr(runtime, "fsync_directory", fail_fsync)
    with pytest.raises(OSError):
        runtime.hydrate(
            manifest, deploy, root, "uuid", mount_check=lambda *a: None,
            fetch=lambda *a: {key: "new-synthetic" for key in runtime.SECRET_TARGETS},
        )
    assert (old / "tws_password").read_text() == "old-synthetic"
    assert not (deploy / ".secrets-next").is_symlink()
    if stage == "promoted_fsync":
        assert link.resolve() != old
        assert (link / "tws_password").read_text() == "new-synthetic"
    else:
        assert link.resolve() == old
        assert list(generations.iterdir()) == [old]
    for descriptor in descriptors:
        with pytest.raises(OSError):
            os.fstat(descriptor)
