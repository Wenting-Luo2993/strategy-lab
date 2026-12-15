"""Synthetic callback replay and native privacy contracts."""

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from vibe.trading_bot.core import account_capture as capture
from vibe.trading_bot.core import commission_probe as probe
from vibe.trading_bot.brokers.account_updates import OwnedAccountUpdates
from vibe.common.risk.valuation import FxQuote


NATIVE = pytest.mark.skipif(os.name != "posix", reason="Native owner/mode/no-follow capture contract")


@pytest.fixture(autouse=True)
def restore_process_logging_after_cli():
    previous = logging.root.manager.disable
    try:
        yield
    finally:
        logging.disable(previous)


def fixture():
    now = datetime.now(timezone.utc)
    owner = OwnedAccountUpdates("DU-SYNTHETIC", "CAD", 0)
    for tag, currency, amount in [
        ("CashBalance", "USD", "60000"), ("CashBalance", "CAD", "20000"),
        ("NetLiquidationByCurrency", "USD", "60000"), ("NetLiquidationByCurrency", "CAD", "20000"),
        ("AccountReady", "", "true"),
    ]:
        owner.value(tag, amount, currency, "DU-SYNTHETIC")
    owner.end("DU-SYNTHETIC")
    evidence = owner.snapshot()
    rows = [
        {"key": metric.tag, "value": str(metric.value), "currency": metric.currency,
         "account": evidence.account_id, "received_at": metric.received_at.isoformat()}
        for metric in evidence.metrics
    ] + [{"key": "AccountReady", "value": "true", "currency": "", "account": evidence.account_id,
          "received_at": evidence.download_completed_at.isoformat()}]
    now = datetime.now(timezone.utc)
    return {
        "schema": 1, "account_id": "DU-SYNTHETIC", "generation": 0,
        "account_evidence": evidence.model_dump(mode="json"),
        "account_updates": rows, "summary_completed": True, "positions": [], "open_orders": [],
        "fx": FxQuote("CAD", "USD", .75, .75, now, now, 123).to_dict(),
        "summary": [
            {"account": "DU-SYNTHETIC", "tag": "NetLiquidation", "value": "100000", "currency": c}
            for c in ("BASE", "CAD")
        ],
        "decision_at": datetime.now(timezone.utc).isoformat(),
    }


def test_replay_matches_independently_calculated_synthetic_units_not_cash_substitutes():
    assert capture.replay(fixture()) == {
        "account_total": {"selected_usd": "75000.00"},
        "usd_equity": {"selected_usd": "60000"},
        "cad_equity": {"selected_usd": "15000.00"},
    }
    bad = fixture()
    bad["summary"][0]["value"] = "99999"
    with pytest.raises(ValueError, match="Unambiguous"):
        capture.replay(bad)


@pytest.mark.parametrize("fault", ["partial", "generation", "position", "order", "raw-normalized"])
def test_replay_requires_actual_completed_flat_original_raw_evidence(fault):
    data = fixture()
    if fault == "partial":
        data["summary_completed"] = False
    elif fault == "generation":
        data["generation"] = 1
    elif fault == "position":
        data["positions"] = [{"synthetic": True}]
    elif fault == "order":
        data["open_orders"] = [{"synthetic": True}]
    else:
        data["account_updates"][0]["value"] = "99999"
    with pytest.raises(ValueError):
        capture.replay(data)


def test_capability_report_is_allowlisted_and_never_treats_documentation_as_observation():
    data = fixture()
    report = capture.capabilities(data)
    assert report["cad_currency_equity"] is True and report["usd_currency_equity"] is True
    assert report["usd_settlement_schedule"] is False and report["current_entry_debit_bounded"] is False
    assert set(report.values()) <= {1, True, False}
    data["account_evidence"] = None
    assert capture.capabilities(data) == {"schema": 1, "ready_completed_account_evidence": False}


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [False, True])
async def test_completed_summary_owns_request_and_always_unsubscribes(timeout):
    wrapper = SimpleNamespace(accountSummary=Mock())
    original = wrapper.accountSummary
    loop = asyncio.get_running_loop()
    wrapper.startReq = Mock(return_value=loop.create_future())

    def request(req_id, group, tags):
        wrapper.accountSummary(req_id + 1, "DU-SYNTHETIC", "NetLiquidation", "99999", "CAD")
        wrapper.accountSummary(req_id, "DU-OTHER", "NetLiquidation", "99999", "CAD")
        wrapper.accountSummary(req_id, "DU-SYNTHETIC", "NetLiquidation", "100000", "CAD")
        if not timeout:
            wrapper.startReq.return_value.set_result([])

    ib = SimpleNamespace(wrapper=wrapper, client=SimpleNamespace(
        getReqId=lambda: 17, reqAccountSummary=request, cancelAccountSummary=Mock(),
    ))
    if timeout:
        with pytest.raises(TimeoutError):
            await capture.completed_summary(ib, "DU-SYNTHETIC", .001, "$LEDGER:ALL")
    else:
        rows = await capture.completed_summary(ib, "DU-SYNTHETIC", .001, "$LEDGER:ALL")
        assert [row.value for row in rows] == ["100000"]
    assert wrapper.accountSummary is original
    ib.client.cancelAccountSummary.assert_called_once_with(17)


@NATIVE
@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [None, "orders", "disconnect"])
async def test_native_owning_probe_collects_raw_callbacks_file_only_and_always_disconnects(
    tmp_path, monkeypatch, capsys, fault,
):
    from eventkit import Event

    tmp_path.chmod(0o700)
    wrapper = SimpleNamespace(updateAccountValue=Mock(), accountDownloadEnd=Mock(), accountSummary=Mock())
    old_value, old_end = wrapper.updateAccountValue, wrapper.accountDownloadEnd
    ib = SimpleNamespace(wrapper=wrapper, disconnectedEvent=Event(), disconnect=Mock())

    async def connect(*args, **kwargs):
        assert kwargs["readonly"] is True
        for key, currency, value in [
            ("NetLiquidationByCurrency", "USD", "60000"), ("NetLiquidationByCurrency", "CAD", "20000"),
            ("CashBalance", "USD", "60000"), ("CashBalance", "CAD", "20000"), ("AccountReady", "", "true"),
        ]:
            wrapper.updateAccountValue(key, value, currency, "DU-SYNTHETIC")
        wrapper.accountDownloadEnd("DU-SYNTHETIC")

    def summary(req_id, group, tags):
        wrapper.accountSummary(req_id, "DU-SYNTHETIC", "NetLiquidation", "100000", "CAD")
        future[0].set_result([])

    future = []

    def start(req_id):
        future.append(asyncio.get_running_loop().create_future())
        return future[-1]

    wrapper.startReq = start
    ib.client = SimpleNamespace(
        getReqId=lambda: 17, reqAccountSummary=summary, cancelAccountSummary=Mock(), serverVersion=lambda: 180,
    )
    ib.connectAsync = connect
    ib.managedAccounts = lambda: ["DU-SYNTHETIC"]
    ib.reqPositionsAsync = AsyncMock(return_value=[])
    ib.reqAllOpenOrdersAsync = AsyncMock(return_value=[SimpleNamespace()] if fault == "orders" else [])

    async def quote(_):
        if fault == "disconnect":
            ib.disconnectedEvent.emit()
        now = datetime.now(timezone.utc)
        return FxQuote("CAD", "USD", .75, .75, now, now, 123).to_dict(), None

    monkeypatch.setattr(capture, "capture_fx", quote)
    settings = SimpleNamespace(broker=SimpleNamespace(
        ib_account_id="DU-SYNTHETIC", ib_account_base_currency="CAD", ib_host="synthetic", ib_port=4004,
    ))
    if fault is None:
        public = await probe.observe(ib, settings, tmp_path)
        data = capture.read_private(tmp_path / "account-capture.json")
        assert capture.replay(data)["cad_equity"] == {"selected_usd": "15000.00"}
        assert "60000" not in json.dumps(public) and "DU-SYNTHETIC" not in json.dumps(public)
    else:
        with pytest.raises(probe.LifecycleBlocked):
            await probe.observe(ib, settings, tmp_path)
        assert not (tmp_path / "account-capture.json").exists()
    ib.disconnect.assert_called_once()
    assert wrapper.updateAccountValue is old_value and wrapper.accountDownloadEnd is old_end
    assert capsys.readouterr().out == ""


@NATIVE
def test_native_capture_roundtrip_private_permissions_and_no_clobber(tmp_path, capsys):
    tmp_path.chmod(0o700)
    data = fixture()
    capture.write_capture(tmp_path, data)
    path = tmp_path / "account-capture.json"
    assert path.stat().st_mode & 0o777 == 0o600
    assert capture.read_private(path) == data
    with pytest.raises(FileExistsError):
        capture.write_capture(tmp_path, data)
    assert capsys.readouterr().out == ""


@NATIVE
@pytest.mark.parametrize("fault", ["public-directory", "symlink-directory", "symlink-file", "hardlink-file", "public-file"])
def test_native_capture_refuses_aliases_and_public_paths(tmp_path, fault):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    if fault == "public-directory":
        directory.chmod(0o755)
        with pytest.raises(ValueError):
            capture.write_capture(directory, fixture())
        return
    if fault == "symlink-directory":
        alias = tmp_path / "alias"
        alias.symlink_to(directory, target_is_directory=True)
        with pytest.raises(ValueError):
            capture.write_capture(alias, fixture())
        return
    capture.write_capture(directory, fixture())
    path = directory / "account-capture.json"
    if fault == "symlink-file":
        original = directory / "original.json"
        path.rename(original)
        path.symlink_to(original)
    elif fault == "hardlink-file":
        os.link(path, directory / "alias.json")
    elif fault == "public-file":
        path.chmod(0o644)
    with pytest.raises(ValueError):
        capture.read_private(path)


@NATIVE
@pytest.mark.parametrize("matches", [True, False])
def test_native_offline_replay_stdout_never_exposes_account_or_amounts(tmp_path, monkeypatch, capsys, matches):
    import sys

    tmp_path.chmod(0o700)
    data = fixture()
    capture.write_capture(tmp_path, data)
    expected = tmp_path / "expected.json"
    expected.write_text(json.dumps(capture.replay(data) if matches else {}))
    expected.chmod(0o600)
    monkeypatch.setattr(sys, "argv", ["replay", "--capture", str(tmp_path / "account-capture.json"), "--expected", str(expected)])
    assert capture.main() == (0 if matches else 1)
    output = capsys.readouterr()
    assert "DU-SYNTHETIC" not in output.out + output.err
    assert "60000" not in output.out + output.err and "15000" not in output.out + output.err
    assert json.loads(output.out)["replay_matches_expected"] is matches
