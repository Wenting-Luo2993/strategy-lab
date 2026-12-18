"""Actual settings/calendar computation with a strictly read-only synthetic IB transport."""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from vibe.trading_bot.config.settings import AppSettings
from vibe.trading_bot.core import commission_probe as probe
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, digest


def settings():
    actual = AppSettings(_env_file=None)
    symbols = ["QQQ", "AMZN", "GOOGL", "MSFT", "TSLA"]
    actual.active_ruleset = "orb_resting_stop_paper_5sym"
    actual.trading.symbols = symbols
    actual.data.primary_provider = "interactive_brokers"
    actual.data.secondary_provider = None
    actual.broker.broker_type = "interactive_brokers"
    actual.broker.mode = "paper"
    actual.broker.ib_host = "ib-gateway"
    actual.broker.ib_port = 4004
    actual.broker.ib_client_id = 201
    actual.broker.ib_account_id = "DU-SYNTHETIC"
    actual.broker.ib_account_base_currency = "CAD"
    actual.dashboard.enabled = True
    actual.dashboard.remote_provider = "supabase"
    actual.dashboard.account_id = "synthetic-dashboard"
    actual.dashboard.symbols = symbols
    actual.dashboard.supabase_url = "https://synthetic.supabase.example"
    actual.dashboard.supabase_service_key = "synthetic-service"
    actual.operational_metrics.remote_enabled = True
    actual.operational_metrics.supabase_url = actual.dashboard.supabase_url
    actual.operational_metrics.supabase_anon_key = "synthetic-anon"
    return actual


@pytest.mark.skipif(sys.platform != "linux", reason="Native Linux configuration worker")
@pytest.mark.parametrize("fault", [None, "changed-active", "wrong-active-runtime", "changed-source"])
def test_frozen_postroot_worker_checks_actual_full_active_model_before_historical_reconstruction(
    tmp_path, monkeypatch, capsys, fault,
):
    import copy
    import json
    import logging
    import os
    import signal

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "deploy" / "ibkr-docker"))
    import first_session_review as review_builder
    import missed_first_session as rollover

    monkeypatch.chdir(tmp_path)
    roots = {name.upper() for name in AppSettings.model_fields}
    for name in os.environ:
        if name.upper().split("__")[0] in roots:
            monkeypatch.delenv(name)
    source_body = settings().model_dump(mode="json")
    source_body["broker"]["observed_cad_acceptance"] = {
        "account_id": "DU-SYNTHETIC", "policy": "SUPERVISED_PAPER_OBSERVED_CAD_V1_UNBOUNDED_MARK_ERROR",
        "session_date": "2026-12-16", "accepted_at": "2026-12-16T02:00:00+00:00",
        "expires_at": "2026-12-17T02:00:00+00:00",
    }
    source = AppSettings.model_validate(source_body)
    source_body = source.model_dump(mode="json")
    active_body = copy.deepcopy(source_body)
    active_body["broker"]["observed_cad_acceptance"].update(
        session_date="2026-12-17", accepted_at="2026-12-17T02:00:00+00:00",
        expires_at="2026-12-18T02:00:00+00:00")
    active = AppSettings.model_validate(active_body)
    request = {
        "release_sha": rollover.PREDECESSOR, "storage": "syntheticstorage",
        "vm_id": "/subscriptions/synthetic/virtualMachines/paper", "data_uuid": "synthetic",
        "bot_image_sha": "b" * 64, "calendar_first": "2026-12-16", "calendar_last": "2026-12-18",
    }
    image_checks = []
    monkeypatch.setattr(probe, "require_image_release", lambda value: image_checks.append(value))
    source_runtime, active_runtime = (probe.configuration(request, row) for row in (source, active))
    for name, value in active.model_dump(mode="json").items():
        monkeypatch.setenv(name.upper(), value if isinstance(value, str) else json.dumps(value))
    document = {
        "request": request, "source_runtime": source_runtime,
        "target_acceptance": {"session_date": "2026-12-18", "accepted_at": "2026-12-17T22:00:00+00:00",
                              "expires_at": "2026-12-19T02:00:00+00:00"},
        "retired": {"selected_settings": active.model_dump(mode="json"), "selected_runtime": active_runtime,
                    "source_settings": source_body},
    }
    if fault == "changed-active":
        monkeypatch.setenv("SHUTDOWN_TIMEOUT_SECONDS", "31")
    elif fault == "wrong-active-runtime":
        document["retired"]["selected_runtime"] = {**active_runtime, "settings_sha": "0" * 64}
    elif fault == "changed-source":
        document["retired"]["source_settings"] = {**source_body, "shutdown_timeout_seconds": 31}
    path, output = tmp_path / "request.json", tmp_path / "models.json"
    path.write_bytes(rollover.raw(document))
    path.chmod(0o600)
    monkeypatch.setattr(signal, "alarm", lambda *args: None)
    monkeypatch.setattr(signal, "signal", lambda *args: None)
    monkeypatch.setattr(logging, "disable", lambda *args: None)
    script = review_builder.MODEL_SCRIPT.replace('Path("/review-request.json")', f"Path({str(path)!r})").replace(
        'Path("/review-output/models.json")', f"Path({str(output)!r})")
    if fault:
        with pytest.raises(ValueError, match="configuration changed|settings/runtime mismatch"):
            exec(compile(script, "frozen-retained-models.py", "exec"), {})
        assert not output.exists()
    else:
        exec(compile(script, "frozen-retained-models.py", "exec"), {})
        result = json.loads(output.read_bytes())
        assert result["source_settings"] == source_body != active.model_dump(mode="json")
        assert result["observed_active_settings_sha"] == active_runtime["settings_sha"]
        assert result["target_runtime"]["settings_sha"] == digest(result["target_settings"])
        assert result["target_settings"]["broker"]["observed_cad_acceptance"]["session_date"] == "2026-12-18"
        assert output.stat().st_mode & 0o777 == 0o600
    assert set(image_checks) == {rollover.PREDECESSOR}
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("fault", [None, "image", "symbols", "ruleset", "live", "account"])
def test_probe_derives_actual_settings_ruleset_calendar_and_rejects_conflicting_inputs(monkeypatch, fault):
    actual = settings()
    request = {
        "release_sha": "a" * 40, "bot_image_sha": "b" * 64, "storage": "syntheticstorage",
        "vm_id": "/subscriptions/synthetic/virtualMachines/paper", "data_uuid": "synthetic",
        "calendar_first": "2026-11-26", "calendar_last": "2026-11-30",
    }

    def image(expected):
        assert expected == request["release_sha"]
        if fault == "image":
            raise LifecycleBlocked("unverified image")

    monkeypatch.setattr(probe, "require_image_release", image)
    if fault == "symbols":
        actual.trading.symbols = ["QQQ"]
    elif fault == "ruleset":
        actual.active_ruleset = "orb_conservative"
    elif fault == "live":
        actual.broker.mode = "live"
    elif fault == "account":
        actual.broker.ib_account_id = "U-SYNTHETIC"
    if fault is None:
        result = probe.configuration(request, actual)
        assert result["settings_sha"] == digest(actual.model_dump(mode="json"))
        assert result["calendar"]["sessions"]["2026-11-26"] is None
        assert result["calendar"]["sessions"]["2026-11-27"]["early_close"] is True
        assert result["calendar"]["sessions"]["2026-11-28"] is None
        assert result["calendar"]["sessions"]["2026-11-30"]["early_close"] is False
        assert "synthetic-service" not in str(result) and "DU-SYNTHETIC" not in str(result)
    else:
        with pytest.raises(LifecycleBlocked):
            probe.configuration(request, actual)


@pytest.mark.parametrize("fault", [None, "other-account", "positions", "orders", "no-total", "nonfinite", "timeout"])
def test_readonly_probe_never_places_cancels_or_flattens_and_always_disconnects(fault):
    actual = settings()
    ib = SimpleNamespace(
        connectAsync=AsyncMock(), managedAccounts=Mock(return_value=[actual.broker.ib_account_id]),
        accountSummaryAsync=AsyncMock(return_value=[SimpleNamespace(
            account=actual.broker.ib_account_id, tag="NetLiquidation", value="10000", currency="BASE",
        )]),
        reqPositionsAsync=AsyncMock(return_value=[]), reqAllOpenOrdersAsync=AsyncMock(return_value=[]),
        client=SimpleNamespace(serverVersion=lambda: 180), disconnect=Mock(),
    )
    if fault == "other-account":
        ib.managedAccounts.return_value = ["U-OTHER"]
    elif fault == "positions":
        ib.reqPositionsAsync.return_value = [object()]
    elif fault == "orders":
        ib.reqAllOpenOrdersAsync.return_value = [object()]
    elif fault == "no-total":
        ib.accountSummaryAsync.return_value = []
    elif fault == "nonfinite":
        ib.accountSummaryAsync.return_value[0].value = "NaN"
    elif fault == "timeout":
        ib.connectAsync.side_effect = TimeoutError("synthetic")
    if fault is None:
        proof = asyncio.run(probe.observe(ib, actual))
        assert proof["flat"] is True and proof["working_orders"] == 0
        assert "DU-SYNTHETIC" not in str(proof) and "10000" not in str(proof)
    else:
        with pytest.raises((LifecycleBlocked, TimeoutError)):
            asyncio.run(probe.observe(ib, actual))
    ib.connectAsync.assert_awaited_once_with("ib-gateway", 4004, clientId=299, timeout=30, readonly=True)
    ib.disconnect.assert_called_once()


def test_probe_has_no_trading_application_entrypoint_or_order_methods():
    source = Path(probe.__file__).read_text()
    assert "TradingOrchestrator" not in source and "vibe.trading_bot.main" not in source
    assert "placeOrder" not in source and "cancelOrder" not in source and "reqGlobalCancel" not in source
