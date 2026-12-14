"""Offline credential failure tests; all values and identities are synthetic."""

import importlib.util
import json
import os
import shutil
import stat
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

MODULE_PATH = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker" / "azure_runtime.py"
spec = importlib.util.spec_from_file_location("azure_runtime", MODULE_PATH)
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)
NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


def unexpiring_secrets(values=None):
    return runtime.RetrievedSecrets(
        values if values is not None else {key: "new-synthetic" for key in runtime.SECRET_TARGETS},
        NOW, None,
    )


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


def cad_acceptance_template():
    return {
        "policy": "SUPERVISED_PAPER_OBSERVED_CAD_V1_UNBOUNDED_MARK_ERROR",
        "session_date": "2026-12-14",
        "accepted_at": "2026-12-14T14:20:00+00:00",
        "expires_at": "2026-12-14T21:05:00+00:00",
    }


@pytest.mark.parametrize("change", ["private_account", "missing", "base", "multiline"])
def test_cad_acceptance_template_cannot_override_account_or_expand_configuration(manifest, change):
    template = cad_acceptance_template()
    manifest["config"]["BROKER__IB_ACCOUNT_BASE_CURRENCY"] = "CAD"
    if change == "private_account":
        template["account_id"] = "DU-SYNTHETIC"
    elif change == "missing":
        template.pop("expires_at")
    elif change == "base":
        manifest["config"]["BROKER__IB_ACCOUNT_BASE_CURRENCY"] = "USD"
    else:
        template["policy"] += "\nUNREVIEWED=value"
    manifest["config"][runtime.CAD_ACCEPTANCE_KEY] = json.dumps(template)
    with pytest.raises(runtime.RuntimeBlocked):
        runtime.validate_manifest(manifest)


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
    acceptance = json.dumps({**cad_acceptance_template(), "account_id": value})
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "ib-gateway.env").write_text(runtime.env_line("TWS_USERID", value), encoding="utf-8")
    (secrets / "trading-bot.env").write_text(
        runtime.env_line("BROKER__IB_ACCOUNT_ID", value)
        + runtime.env_line("BROKER__IB_ACCOUNT_BASE_CURRENCY", "CAD")
        + runtime.env_line(runtime.CAD_ACCEPTANCE_KEY, acceptance)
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
    assert services["trading-bot"]["environment"][runtime.CAD_ACCEPTANCE_KEY] in {
        acceptance, acceptance.replace("$", "$$"),
    }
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
        runtime.fetch_versions(manifest, NOW, clock=lambda: NOW)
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
    assert set(runtime.fetch_versions(manifest, NOW, clock=lambda: NOW)) == set(runtime.SECRET_TARGETS)


@pytest.mark.parametrize("failure", ["expired_at_response", "expired_during_set", "backwards", "naive"])
def test_retrieval_start_time_cannot_certify_later_secret_activation(manifest, monkeypatch, failure):
    calls = []
    index = [0]

    def request(url, headers):
        calls.append(url)
        if "169.254" in url:
            return {"access_token": "synthetic-token"}
        attributes = {"enabled": True}
        if len(calls) == 2 and failure.startswith("expired"):
            attributes["exp"] = (NOW + timedelta(seconds=2)).timestamp()
        return {"id": url.split("?")[0], "value": "synthetic-private", "attributes": attributes}

    def clock():
        index[0] += 1
        if failure == "naive":
            return NOW.replace(tzinfo=None)
        if failure == "backwards":
            return NOW + timedelta(seconds=2 - index[0])
        if failure == "expired_at_response":
            return NOW + timedelta(seconds=3)
        return NOW + timedelta(seconds=index[0])

    monkeypatch.setattr(runtime, "request_json", request)
    with pytest.raises(runtime.RuntimeBlocked) as error:
        runtime.fetch_versions(manifest, NOW, clock=clock)
    assert "synthetic-private" not in str(error.value)
    if failure == "expired_during_set":
        assert len(calls) == len(runtime.SECRET_TARGETS) + 1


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


@pytest.mark.skipif(os.name == "nt", reason="Native reviewed hydration and settings binding")
@pytest.mark.parametrize("case", ["accepted", "absent", "wrong_policy", "wrong_session", "expired", "malformed"])
def test_pinned_account_hydration_delivers_scoped_cad_policy_to_actual_settings(
    manifest, runtime_layout, case,
):
    from vibe.trading_bot.config.settings import AppSettings
    from vibe.trading_bot.core.azure_session import _settings_sha
    from vibe.common.risk.valuation import ObservedCADAcceptance
    deploy, root, _, _, _ = runtime_layout
    template = cad_acceptance_template()
    if case == "wrong_policy":
        template["policy"] = "CURRENT_MARKS_GUARANTEED"
    elif case == "wrong_session":
        template["session_date"] = "2026-12-15"
    elif case == "expired":
        template["expires_at"] = "2026-12-14T14:21:00+00:00"
    elif case == "malformed":
        template["expires_at"] = "not-a-date"
    manifest["config"]["BROKER__IB_ACCOUNT_BASE_CURRENCY"] = "CAD"
    if case != "absent":
        manifest["config"][runtime.CAD_ACCEPTANCE_KEY] = json.dumps(template)
    values = {key: "synthetic" for key in runtime.SECRET_TARGETS}
    values["ib-account"] = "DU-SYNTHETIC"
    current = runtime.hydrate(
        manifest, deploy, root, "uuid", now=NOW,
        fetch=lambda *a: unexpiring_secrets(values), mount_check=lambda *a: None, clock=lambda: NOW,
    )
    if case == "malformed":
        with pytest.raises(ValueError):
            AppSettings(_env_file=current / "trading-bot.env")
        return
    settings = AppSettings(_env_file=current / "trading-bot.env")
    if case == "absent":
        assert settings.broker.observed_cad_acceptance is None
        return
    expected = ObservedCADAcceptance.from_dict({**template, "account_id": "DU-SYNTHETIC"})
    assert settings.broker.observed_cad_acceptance == expected
    decision_at = datetime.fromisoformat("2026-12-14T14:25:00+00:00")
    if case == "accepted":
        settings.broker.observed_cad_acceptance.validate(settings.broker.ib_account_id, decision_at)
    else:
        with pytest.raises(ValueError):
            settings.broker.observed_cad_acceptance.validate(settings.broker.ib_account_id, decision_at)
    changed = settings.model_copy(update={
        "broker": settings.broker.model_copy(update={"observed_cad_acceptance": None}),
    })
    assert _settings_sha(settings) != _settings_sha(changed)
    assert "DU-SYNTHETIC" not in json.dumps(manifest["config"])
    assert stat.S_IMODE((current / "trading-bot.env").stat().st_mode) == 0o600
    assert set(manifest["versions"]) == set(runtime.SECRET_TARGETS)


@pytest.mark.skipif(os.name == "nt", reason="Native activation deadline and atomic promotion contract")
@pytest.mark.parametrize("failure", [
    "expired_after_fetch", "expired_before_promotion", "expired_after_fsync",
    "backwards", "later_backwards", "missing_evidence",
])
def test_credential_deadline_is_rechecked_through_promotion_and_fsync(
    manifest, runtime_layout, monkeypatch, failure,
):
    deploy, root, generations, old, link = runtime_layout
    current_time = [NOW]
    expires = NOW + timedelta(seconds=5)
    values = runtime.RetrievedSecrets(
        {key: "new-synthetic" for key in runtime.SECRET_TARGETS},
        NOW + timedelta(seconds=1) if failure == "backwards" else NOW,
        expires.timestamp(),
    )
    if failure == "expired_after_fetch":
        current_time[0] = expires
    elif failure == "missing_evidence":
        values = dict(values)
    if failure in {"expired_before_promotion", "later_backwards"}:
        symlink = runtime.os.symlink

        def delayed_link(*args, **kwargs):
            result = symlink(*args, **kwargs)
            current_time[0] = NOW + timedelta(seconds=4) if failure == "later_backwards" else expires
            return result

        monkeypatch.setattr(runtime.os, "symlink", delayed_link)
    if failure in {"expired_after_fsync", "later_backwards"}:
        fsync = runtime.fsync_directory

        def delayed_fsync(directory, descriptor=None):
            result = fsync(directory, descriptor)
            if directory == deploy:
                current_time[0] = NOW + timedelta(seconds=3) if failure == "later_backwards" else expires
            return result

        monkeypatch.setattr(runtime, "fsync_directory", delayed_fsync)
    with pytest.raises(runtime.RuntimeBlocked, match="activation evidence|no longer active"):
        runtime.hydrate(
            manifest, deploy, root, "uuid", now=NOW, fetch=lambda *a: values,
            mount_check=lambda *a: None, clock=lambda: current_time[0],
        )
    assert (old / "tws_password").read_text() == "old-synthetic"
    assert not (deploy / ".secrets-next").exists()
    if failure in {"expired_after_fsync", "later_backwards"}:
        assert link.resolve() != old
        assert (link / "tws_password").read_text() == "new-synthetic"
    else:
        assert link.resolve() == old
        assert list(generations.iterdir()) == [old]


@pytest.mark.skipif(os.name == "nt", reason="Linux UID/mode/atomic symlink durability contract")
@pytest.mark.parametrize("fail", [False, True])
def test_all_or_nothing_generation_and_permissions(manifest, runtime_layout, fail):
    deploy, root, generations, old, link = runtime_layout

    def fetch(*args):
        values = {key: "new-synthetic" for key in runtime.SECRET_TARGETS}
        if fail:
            values.pop("ib-password")
        return unexpiring_secrets(values)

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

    def fail_replace(*args, **kwargs):
        raise OSError("Synthetic promotion failure")

    fsync = runtime.fsync_directory

    def fail_fsync(directory, descriptor=None):
        if (
            stage == "staging_fsync" and directory.parent == generations
            or stage == "promoted_fsync" and directory == deploy
        ):
            raise OSError("Synthetic durability failure")
        fsync(directory, descriptor)

    if stage == "chmod":
        monkeypatch.setattr(runtime.os, "fchmod", fail_chmod)
    elif stage == "replace":
        monkeypatch.setattr(runtime.os, "replace", fail_replace)
    else:
        monkeypatch.setattr(runtime, "fsync_directory", fail_fsync)
    with pytest.raises(OSError):
        runtime.hydrate(
            manifest, deploy, root, "uuid", mount_check=lambda *a: None,
            fetch=lambda *a: unexpiring_secrets(),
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


@pytest.mark.skipif(os.name == "nt", reason="Native anchored directory and promotion contract")
@pytest.mark.parametrize("phase", ["fetch", "write", "promote", "final_fsync"])
def test_changed_disk_path_never_writes_or_cleans_shadow_files(
    manifest, runtime_layout, monkeypatch, phase,
):
    deploy, root, generations, old, link = runtime_layout
    saved = root.with_name("original-disk")
    original_link_inode = link.lstat().st_ino
    shadows = []

    def replace_disk_path():
        root.rename(saved)
        for relative in ("data", "logs", "state", "runtime/credentials/old"):
            (root / relative).mkdir(parents=True, exist_ok=True)
        original_generations = saved / "runtime" / "credentials"
        for generation in original_generations.iterdir():
            shadow = root / "runtime" / "credentials" / generation.name
            shadow.mkdir(exist_ok=True)
            for filename in ("trading-bot.env", "ib-gateway.env", "tws_password"):
                target = shadow / filename
                target.write_text("untouched-shadow-synthetic")
                shadows.append(target)

    def fetch(*args):
        if phase == "fetch":
            replace_disk_path()
        return unexpiring_secrets()

    chmod, replace, fsync = runtime.os.fchmod, runtime.os.replace, runtime.fsync_directory
    switched = False

    def change_on_write(descriptor, mode):
        nonlocal switched
        if not switched:
            replace_disk_path()
            switched = True
        chmod(descriptor, mode)

    def change_on_promotion(*args, **kwargs):
        replace(*args, **kwargs)
        replace_disk_path()

    def change_on_final_fsync(directory, descriptor=None):
        fsync(directory, descriptor)
        if directory == deploy:
            replace_disk_path()

    if phase == "write":
        monkeypatch.setattr(runtime.os, "fchmod", change_on_write)
    elif phase == "promote":
        monkeypatch.setattr(runtime.os, "replace", change_on_promotion)
    elif phase == "final_fsync":
        monkeypatch.setattr(runtime, "fsync_directory", change_on_final_fsync)
    with pytest.raises(runtime.RuntimeBlocked, match="changed identity"):
        runtime.hydrate(
            manifest, deploy, root, "uuid", fetch=fetch, mount_check=lambda *a: None,
        )
    assert all(path.read_text() == "untouched-shadow-synthetic" for path in shadows)
    original_generations = saved / "runtime" / "credentials"
    assert (original_generations / "old" / "tws_password").read_text() == "old-synthetic"
    if phase in {"fetch", "write"}:
        assert link.lstat().st_ino == original_link_inode
        assert [path.name for path in original_generations.iterdir()] == ["old"]
    else:
        assert link.lstat().st_ino != original_link_inode
        promoted = [path for path in original_generations.iterdir() if path.name != "old"]
        assert len(promoted) == 1
        assert (promoted[0] / "tws_password").read_text() == "new-synthetic"


@pytest.mark.skipif(os.name == "nt", reason="Native file-description locking contract")
@pytest.mark.parametrize("fault", ["overlap", "replaced_lock", "changed_secrets"])
def test_hydration_lock_and_original_generation_are_not_rebindable(
    manifest, runtime_layout, fault,
):
    deploy, root, generations, old, link = runtime_layout
    fetched = []

    def fetch(*args):
        if fault == "overlap":
            with pytest.raises(runtime.RuntimeBlocked, match="Concurrent credential hydration"):
                runtime.hydrate(
                    manifest, deploy, root, "uuid", mount_check=lambda *a: None,
                    fetch=lambda *a: fetched.append(True),
                )
        elif fault == "replaced_lock":
            lock = root / "runtime" / ".hydration.lock"
            lock.unlink()
            lock.write_text("")
            lock.chmod(0o600)
        else:
            replacement = generations / "other"
            replacement.mkdir()
            link.unlink()
            link.symlink_to(replacement)
        return unexpiring_secrets()

    if fault == "overlap":
        current = runtime.hydrate(
            manifest, deploy, root, "uuid", fetch=fetch, mount_check=lambda *a: None,
        )
        assert link.resolve() == current
        assert not fetched
    else:
        with pytest.raises(runtime.RuntimeBlocked, match="changed (identity|concurrently)"):
            runtime.hydrate(
                manifest, deploy, root, "uuid", fetch=fetch, mount_check=lambda *a: None,
            )
        assert not any(path.name.startswith("generation-") for path in generations.iterdir())
    assert (old / "tws_password").read_text() == "old-synthetic"


@pytest.mark.skipif(os.name == "nt", reason="Native first-generation directory fsync contract")
def test_initial_directory_fsync_failure_cannot_be_swallowed(manifest, runtime_layout, monkeypatch):
    deploy, root, generations, old, link = runtime_layout
    (old / "tws_password").unlink()
    old.rmdir()
    generations.rmdir()
    fsync = runtime.fsync_directory

    def fail_initial_fsync(directory, descriptor=None):
        if directory == root / "runtime":
            raise FileExistsError("Synthetic directory fsync failure")
        fsync(directory, descriptor)

    monkeypatch.setattr(runtime, "fsync_directory", fail_initial_fsync)
    with pytest.raises(FileExistsError, match="fsync failure"):
        runtime.hydrate(
            manifest, deploy, root, "uuid", mount_check=lambda *a: None,
            fetch=lambda *a: unexpiring_secrets(),
        )
    assert link.is_symlink() and not link.exists()
    assert list(generations.iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="Native exact temporary/promoted pointer contract")
@pytest.mark.parametrize("window", ["before_capture", "before_failed_replace"])
def test_substituted_temporary_pointer_never_credits_old_credentials_or_deletes_replacement(
    manifest, runtime_layout, monkeypatch, window,
):
    deploy, root, generations, old, link = runtime_layout
    symlink = runtime.os.symlink
    replacement = {}
    old_inode = link.lstat().st_ino

    def substitute(name, directory):
        os.unlink(name, dir_fd=directory)
        symlink(old, name, dir_fd=directory, target_is_directory=True)
        replacement["inode"] = os.stat(name, dir_fd=directory, follow_symlinks=False).st_ino

    def replace_between_creation_and_capture(source, name, *args, **kwargs):
        symlink(source, name, *args, **kwargs)
        if name == ".secrets-next":
            substitute(name, kwargs["dir_fd"])

    def replace_before_failure(*args, **kwargs):
        substitute(".secrets-next", kwargs["src_dir_fd"])
        raise OSError("Synthetic promotion failure after foreign substitution")

    if window == "before_capture":
        monkeypatch.setattr(runtime.os, "symlink", replace_between_creation_and_capture)
    else:
        monkeypatch.setattr(runtime.os, "replace", replace_before_failure)
    with pytest.raises(runtime.RuntimeBlocked, match="reconciliation"):
        runtime.hydrate(
            manifest, deploy, root, "uuid", mount_check=lambda *a: None,
            fetch=lambda *a: unexpiring_secrets(),
        )
    pending = deploy / ".secrets-next"
    assert pending.lstat().st_ino == replacement["inode"]
    assert pending.resolve() == old
    assert link.lstat().st_ino == old_inode
    assert (old / "tws_password").read_text() == "old-synthetic"
    staged = [path for path in generations.iterdir() if path.name.startswith("generation-")]
    assert len(staged) == 1
    assert (staged[0] / "tws_password").read_text() == "new-synthetic"


@pytest.mark.skipif(os.name == "nt", reason="Native retained staging file/directory ownership")
@pytest.mark.parametrize("replacement", [
    "file", "directory", "missing_file", "missing_directory", "missing_pointer",
])
def test_failed_promotion_preserves_foreign_staged_name_replacements(
    manifest, runtime_layout, monkeypatch, replacement,
):
    deploy, root, generations, old, link = runtime_layout
    foreign = {}

    def substitute_before_failure(*args, **kwargs):
        staged = Path(os.readlink(".secrets-next", dir_fd=kwargs["src_dir_fd"]))
        if replacement in {"file", "missing_file"}:
            target = staged / "tws_password"
            target.unlink()
            if replacement == "file":
                target.write_text("foreign-synthetic")
        elif replacement in {"directory", "missing_directory"}:
            displaced = staged.with_name("displaced-synthetic-generation")
            staged.rename(displaced)
            target = staged / "foreign.txt"
            if replacement == "directory":
                staged.mkdir(mode=0o700)
                target.write_text("foreign-synthetic")
            foreign["displaced"] = displaced
        else:
            os.unlink(".secrets-next", dir_fd=kwargs["src_dir_fd"])
            target = staged / "tws_password"
        foreign["target"] = target
        raise OSError("Synthetic promotion failure after staged substitution")

    monkeypatch.setattr(runtime.os, "replace", substitute_before_failure)
    with pytest.raises(runtime.RuntimeBlocked, match="ownership changed; reconciliation"):
        runtime.hydrate(
            manifest, deploy, root, "uuid", mount_check=lambda *a: None,
            fetch=lambda *a: unexpiring_secrets(),
        )
    if replacement in {"file", "directory"}:
        assert foreign["target"].read_text() == "foreign-synthetic"
    elif replacement == "missing_pointer":
        assert foreign["target"].read_text() == "new-synthetic"
    else:
        assert not foreign["target"].exists()
    assert (deploy / ".secrets-next").is_symlink() == (replacement != "missing_pointer")
    assert link.resolve() == old
    assert (old / "tws_password").read_text() == "old-synthetic"
    if replacement in {"directory", "missing_directory"}:
        assert (foreign["displaced"] / "tws_password").read_text() == "new-synthetic"


@pytest.mark.skipif(os.name == "nt", reason="Native directory descriptor metadata contract")
def test_nested_runtime_filesystem_is_rejected_before_retrieval(manifest, runtime_layout, monkeypatch):
    deploy, root, generations, old, link = runtime_layout
    runtime_inode = (root / "runtime").stat().st_ino
    fstat = runtime.os.fstat
    fetched = []

    def different_device(descriptor):
        actual = fstat(descriptor)
        if actual.st_ino == runtime_inode:
            return SimpleNamespace(st_dev=actual.st_dev + 1)
        return actual

    monkeypatch.setattr(runtime.os, "fstat", different_device)
    with pytest.raises(runtime.RuntimeBlocked, match="different filesystem"):
        runtime.hydrate(
            manifest, deploy, root, "uuid", mount_check=lambda *a: None,
            fetch=lambda *a: fetched.append(True),
        )
    assert not fetched
    assert link.resolve() == old
    assert not (root / "runtime" / ".hydration.lock").exists()


@pytest.mark.skipif(os.name == "nt", reason="Native mount directory metadata contract")
@pytest.mark.parametrize("fault", ["writable", "different_device"])
def test_verified_mount_rejects_unsafe_runtime_directory_metadata(tmp_path, monkeypatch, fault):
    root = tmp_path / "disk"
    for relative in ("data/trading-bot", "logs/trading-bot", "state/tws_settings", "runtime"):
        (root / relative).mkdir(parents=True)
    if fault == "writable":
        (root / "runtime").chmod(0o777)
    path_stat = Path.stat

    def reviewed_uid(path, *args, **kwargs):
        actual = path_stat(path, *args, **kwargs)
        metadata = SimpleNamespace(**{
            field: getattr(actual, field) for field in dir(actual) if field.startswith("st_")
        })
        metadata.st_uid = 1000
        if fault == "different_device" and path == root / "runtime":
            metadata.st_dev += 1
        return metadata

    monkeypatch.setattr(Path, "stat", reviewed_uid)
    monkeypatch.setattr(
        runtime.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="uuid"),
    )
    with pytest.raises(runtime.RuntimeBlocked, match="directory/UID prerequisite"):
        runtime.verify_data_mount(root, "uuid")


@pytest.fixture
def synthetic_root_metadata(monkeypatch):
    """Simulate root ownership, retaining actual native identity/mode/timestamps."""
    fstat, lstat = runtime.os.fstat, Path.lstat
    fields = (
        "st_dev", "st_ino", "st_uid", "st_nlink", "st_mode", "st_size",
        "st_mtime_ns", "st_ctime_ns",
    )

    def owned(actual):
        metadata = {field: getattr(actual, field) for field in fields}
        metadata["st_uid"] = 0
        return SimpleNamespace(**metadata)

    monkeypatch.setattr(runtime.os, "fstat", lambda descriptor: owned(fstat(descriptor)))
    monkeypatch.setattr(Path, "lstat", lambda path, *a, **k: owned(lstat(path, *a, **k)))


@pytest.mark.skipif(os.name == "nt", reason="Native no-follow bounded manifest descriptor contract")
@pytest.mark.parametrize("fault", [
    "valid", "oversize", "writable", "wrong_owner", "hardlink", "fifo", "replaced", "inplace",
])
def test_reviewed_manifest_bound_descriptor_and_metadata(
    tmp_path, monkeypatch, synthetic_root_metadata, fault,
):
    path = tmp_path / "manifest.json"
    path.write_text('{"schema":1}')
    if fault == "oversize":
        path.write_bytes(b" " * 131073)
    elif fault == "writable":
        path.chmod(0o666)
    elif fault == "wrong_owner":
        fstat = runtime.os.fstat

        def wrong_owner(descriptor):
            actual = fstat(descriptor)
            actual.st_uid = 9876
            return actual

        monkeypatch.setattr(runtime.os, "fstat", wrong_owner)
    elif fault == "hardlink":
        os.link(path, tmp_path / "alias")
    elif fault == "fifo":
        path.unlink()
        os.mkfifo(path)
    elif fault == "replaced":
        fdopen = runtime.os.fdopen

        def mutate_after_open(descriptor, *args, **kwargs):
            path.rename(tmp_path / "original.json")
            path.write_text('{"schema":2}')
            return fdopen(descriptor, *args, **kwargs)

        monkeypatch.setattr(runtime.os, "fdopen", mutate_after_open)
    elif fault == "inplace":
        fstat = runtime.os.fstat
        changed = False

        def mutate_after_initial_metadata(descriptor):
            nonlocal changed
            actual = fstat(descriptor)
            if not changed:
                path.write_text('{"schema":12345}')
                changed = True
            return actual

        monkeypatch.setattr(runtime.os, "fstat", mutate_after_initial_metadata)
    if fault == "valid":
        assert runtime.read_reviewed_manifest(path) == {"schema": 1}
    else:
        with pytest.raises(runtime.RuntimeBlocked):
            runtime.read_reviewed_manifest(path)


@pytest.mark.skipif(os.name == "nt", reason="Native manifest open-window symlink rejection")
def test_reviewed_manifest_rejects_symlink_inserted_inside_open_window(tmp_path, monkeypatch):
    path = tmp_path / "manifest.json"
    path.write_text('{"schema":1}')
    target = tmp_path / "synthetic-unreviewed.json"
    target.write_text('{"schema":2}')
    open_file = runtime.os.open
    descriptors = []

    def replace_inside_open(name, flags, *args, **kwargs):
        if Path(name) == path:
            path.unlink()
            path.symlink_to(target)
        descriptor = open_file(name, flags, *args, **kwargs)
        descriptors.append(descriptor)
        return descriptor

    monkeypatch.setattr(runtime.os, "open", replace_inside_open)
    with pytest.raises(OSError):
        runtime.read_reviewed_manifest(path)
    assert not descriptors
    assert target.read_text() == '{"schema":2}'
