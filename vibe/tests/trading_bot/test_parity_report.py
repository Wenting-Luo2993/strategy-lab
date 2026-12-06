"""Stage 4: daily live-vs-backtest parity and slippage report."""

from __future__ import annotations

import json
import asyncio
import threading
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from vibe.common.ruleset.loader import RuleSetLoader
from vibe.common.ruleset.models import StrategyRuleSet
from vibe.trading_bot.core.market_schedulers import MockMarketScheduler
from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager
from vibe.trading_bot.core.orchestrator import TradingOrchestrator
from vibe.trading_bot.notifications.formatter import DiscordNotificationFormatter
from vibe.trading_bot.notifications.payloads import ParityReportPayload
from vibe.trading_bot.parity.report import (
    FILL_LATE_PLACEMENT,
    FILL_MARKET_GAP,
    FILL_NORMAL,
    MISMATCH_KINDS,
    LiveTrade,
    backtest_session,
    build_report,
    compare_symbol,
    dedupe_executions,
    live_trades_from_executions,
)

ET = ZoneInfo("America/New_York")
DAY = date(2026, 7, 20)
E0 = 100_000.0


def _ruleset(symbols=("AAA",)) -> StrategyRuleSet:
    data = RuleSetLoader.from_name("orb_resting_stop_paper").model_dump()
    data["instruments"]["symbols"] = list(symbols)
    data["portfolio"]["symbol_priority"] = list(symbols)
    return StrategyRuleSet.model_validate(data)


def _ts(hhmm: str, day: date = DAY) -> pd.Timestamp:
    h, m = map(int, hhmm.split(":"))
    return pd.Timestamp(datetime(day.year, day.month, day.day, h, m, tzinfo=ET))


def session_minutes(day: date = DAY, park: float = 102.0) -> pd.DataFrame:
    """OR 99-101, a long breakout in the 09:40 minute, then parked."""
    idx = pd.date_range(_ts("09:30", day), _ts("15:59", day), freq="1min")
    df = pd.DataFrame(
        {"open": 100.0, "high": 100.2, "low": 99.8, "close": 100.0, "volume": 10_000.0},
        index=idx,
    )
    df.loc[_ts("09:31", day), "high"] = 101.0
    df.loc[_ts("09:33", day), "low"] = 99.0
    df.loc[_ts("09:40", day), ["open", "high", "low", "close"]] = [100.9, 101.5, 100.9, 101.4]
    after = df.index > _ts("09:40", day)
    df.loc[after, ["open", "close"]] = park
    df.loc[after, "high"] = park + 0.05
    df.loc[after, "low"] = park - 0.05
    return df


@pytest.fixture(scope="module")
def replay():
    return backtest_session(_ruleset(), "AAA", session_minutes(), E0, DAY)


@pytest.fixture(scope="module")
def backtest_trade(replay):
    (trade,) = replay.trades
    return trade


# Live sizes at its 101.00 trigger: the 20% symbol cap gives floor(20000 / 101.00)
# = 198 shares. The backtest sizes at its 101.02 fill: floor(20000 / 101.02) = 197.
LIVE_QTY = 198


def _live_like(trade) -> LiveTrade:
    """A live round trip doing what the backtest did, sized as live sizes."""
    stop = 99.0
    return LiveTrade(
        symbol="AAA",
        side=trade.side,
        entry_time=trade.entry_time + timedelta(seconds=12),
        entry_price=trade.entry_price,
        quantity=LIVE_QTY,
        stop_price=stop,
        exit_time=trade.exit_time,
        exit_price=trade.exit_price,
        exit_reason="EOD",
        trigger_price=101.0,
        gap_fill=False,
        placement_latency_s=3.0,
        capped_by="max_symbol_exposure",
        submitted_at=_ts("09:35") + timedelta(seconds=3),
    )


def _report(live, replays, symbols=("AAA",), errors=None):
    return build_report(
        DAY, list(symbols), live, replays, errors, ruleset=_ruleset(), session_equity=E0
    )


def test_synthetic_day_matches(replay, backtest_trade):
    assert backtest_trade.side == "buy"
    assert backtest_trade.entry_price == pytest.approx(101.02)
    assert backtest_trade.exit_reason == "EOD"
    assert backtest_trade.quantity == 197
    assert replay.sizing_caps == {"max_symbol_exposure": 1}
    assert (replay.or_high, replay.or_low) == (101.0, 99.0)

    report = _report([_live_like(backtest_trade)], {"AAA": replay})

    assert report.matched == 1 and report.mismatched == []
    details = report.symbols[0].details
    assert details["expected_live_qty"] == LIVE_QTY and details["backtest_qty"] == 197
    assert report.entry_slippage_ticks == [pytest.approx(2.0)]
    assert report.mean_slippage_ticks == pytest.approx(2.0)


@pytest.mark.parametrize(
    "kind, change",
    [
        ("side", lambda t: replace(t, side="sell")),
        ("entry_minute", lambda t: replace(t, entry_time=t.entry_time + timedelta(minutes=3))),
        ("entry_price", lambda t: replace(t, entry_price=t.entry_price + 0.25)),
        ("qty", lambda t: replace(t, quantity=t.quantity - 5)),
        ("exit_reason", lambda t: replace(t, exit_reason="STOP")),
        ("r", lambda t: replace(t, exit_price=t.exit_price - 1.0)),
    ],
)
def test_each_mismatch_kind_is_reported(replay, backtest_trade, kind, change):
    live = change(_live_like(backtest_trade))

    result = compare_symbol(
        "AAA", live, backtest_trade, replay=replay, ruleset=_ruleset(), session_equity=E0,
    )

    assert not result.matched
    assert kind in result.mismatches


def test_taken_on_one_side_only_is_reported(backtest_trade):
    live_only = compare_symbol("AAA", _live_like(backtest_trade), None)
    backtest_only = compare_symbol("AAA", None, backtest_trade)
    neither = compare_symbol("AAA", None, None)

    assert live_only.mismatches == ["taken_live_only"]
    assert backtest_only.mismatches == ["taken_backtest_only"]
    assert neither.matched and neither.details == {"traded": False}
    assert set(MISMATCH_KINDS) >= {"taken_live_only", "taken_backtest_only"}


def _execution(eid, side, qty, price, hhmm, metadata, symbol="AAA"):
    return {
        "execution_id": eid,
        "broker_order_id": eid,
        "symbol": symbol,
        "side": side,
        "quantity": qty,
        "price": price,
        "filled_at": _ts(hhmm).astimezone(timezone.utc).isoformat(),
        "order_metadata": metadata,
    }


def test_live_trades_rebuilt_from_executions():
    entry_meta = {
        "order_role": "entry", "benchmark_price": 101.0, "strategy_stop_price": 99.0,
        "gap_fill": 1, "oca_group": "ORB-AAA-1",
        "submitted_at": "2026-07-20T13:35:02.500000+00:00",
    }
    stop_meta = {"order_role": "protective_stop", "benchmark_price": 99.0}
    executions = [
        _execution("e1", "buy", 30, 101.03, "09:40", entry_meta),
        _execution("e2", "buy", 20, 101.05, "09:40", entry_meta),
        _execution("x1", "sell", 50, 98.97, "11:02", stop_meta),
        _execution("o1", "buy", 5, 50.0, "10:00", {}, symbol="ZZZ"),  # not a resting entry
    ]
    yesterday = dict(executions[0], execution_id="old", filled_at="2026-07-17T14:00:00+00:00")

    (trade,) = live_trades_from_executions(executions + [yesterday], DAY)

    assert trade.symbol == "AAA" and trade.side == "buy" and trade.quantity == 50
    assert trade.entry_price == pytest.approx((30 * 101.03 + 20 * 101.05) / 50)
    assert trade.entry_slippage_ticks == pytest.approx(3.8)
    assert trade.gap_fill is True
    assert trade.submitted_at == datetime(2026, 7, 20, 13, 35, 2, 500000, tzinfo=timezone.utc)
    assert trade.exit_reason == "STOP"
    assert trade.r_multiple == pytest.approx((98.97 - trade.entry_price) / (trade.entry_price - 99.0))


def test_report_headline_counts_normal_fills_only(replay, backtest_trade):
    fast = _live_like(backtest_trade)
    # BBB's order reached IBKR after the 09:40 minute that first traded the
    # level: it was not resting at the breakout, so it is a late placement.
    late = replace(
        fast, symbol="BBB", entry_price=101.30,
        submitted_at=_ts("09:41") + timedelta(seconds=5),
        entry_time=_ts("09:41") + timedelta(seconds=5.2),
    )
    report = _report(
        [fast, late], {"AAA": replay, "BBB": replay}, symbols=("AAA", "BBB", "CCC"),
        errors={"CCC": "no bars"},
    )

    assert report.entry_slippage_ticks == [pytest.approx(2.0)]
    assert report.median_slippage_ticks == pytest.approx(2.0)
    assert report.gap_fills == 0 and report.late_placements == 1
    assert report.late_placement_slippage_ticks == [pytest.approx(30.0)]
    assert report.errors == {"CCC": "no bars"}
    assert report.to_dict()["mismatch_counts"] == {"entry_price": 1, "entry_minute": 1}


def test_parity_embed_follows_notification_standard():
    payload = ParityReportPayload(
        event_type="PARITY_REPORT",
        timestamp=datetime(2026, 7, 20, 16, 5, tzinfo=ET),
        session_date="2026-07-20",
        matched=4, mismatched=1, mismatch_counts={"qty": 1},
        mismatch_lines=["TSLA: qty (live buy 40 @ 250.1, backtest buy 44 @ 250.08)"],
        entry_fills=5, mean_slippage_ticks=2.6, median_slippage_ticks=2.0,
        modelled_slippage_ticks=2, gap_fills=1, version="v9.9.9",
    )
    embed = DiscordNotificationFormatter().format_parity_report(payload)["embeds"][0]

    assert embed["color"] == 0xF39C12
    assert embed["footer"]["text"] == "Trading Bot v9.9.9"
    assert any("modelled +2" in f["value"] for f in embed["fields"])
    with pytest.raises(ValueError):
        ParityReportPayload(**{**payload.__dict__, "event_type": "NOPE"})


@pytest.mark.asyncio
@pytest.mark.parametrize("equity_currency,native_currency", [
    ("USD", "USD"), ("USD", "CAD"), ("CAD", "CAD"), (None, None),
])
async def test_cooldown_runs_records_and_sends_the_report(
    backtest_trade, monkeypatch, tmp_path, equity_currency, native_currency,
):
    import vibe.trading_bot.core.phases.cooldown as cooldown_module

    sent = []

    class FakeNotifier:
        async def send_parity_report(self, payload):
            sent.append(payload)
            return True

    @asynccontextmanager
    async def fake_context(_url):
        yield FakeNotifier()

    monkeypatch.setattr(cooldown_module, "discord_notification_context", fake_context)

    live = _live_like(backtest_trade)
    executions = [
        {
            "execution_id": "e1", "broker_order_id": "1", "symbol": "AAA", "side": "buy",
            "quantity": live.quantity, "price": live.entry_price,
            "filled_at": live.entry_time.astimezone(timezone.utc).isoformat(),
            "order_metadata": {
                "order_role": "entry", "benchmark_price": 101.0,
                "strategy_stop_price": 99.0, "gap_fill": 0,
            },
        },
        {
            "execution_id": "x1", "broker_order_id": "2", "symbol": "AAA", "side": "sell",
            "quantity": live.quantity, "price": live.exit_price,
            "filled_at": live.exit_time.astimezone(timezone.utc).isoformat(),
            "order_metadata": {"order_role": "eod", "exit_reason": "time_exit"},
        },
    ]

    class Exchange:
        def list_durable_executions(self):
            return executions

        async def fetch_session_minute_bars(self, symbol, session_date):
            if symbol == "BBB":
                raise TimeoutError("historical data timed out")
            return session_minutes()

    recorded = []
    orchestrator = SimpleNamespace(
        _testing_mode=True,
        config=SimpleNamespace(
            notifications=SimpleNamespace(discord_webhook_url="https://x"),
            database_path=str(tmp_path / "trades.db"),
        ),
        market_scheduler=MockMarketScheduler(
            initial_date=datetime(2026, 7, 20, 16, 5), timezone="America/New_York"
        ),
        ruleset=_ruleset(("AAA", "BBB")),
        exchange=Exchange(),
        portfolio_risk_manager=SimpleNamespace(
            session_equity=E0, snapshot=SimpleNamespace(
                equity_currency=equity_currency, native_equity_currency=native_currency,
            )
        ),
        active_symbols=["AAA", "BBB"],
        record_parity_report=recorded.append,
    )

    report = await CooldownPhaseManager(orchestrator)._run_parity_report()

    supported = equity_currency == "USD" and native_currency == "USD"
    assert report.matched == (1 if supported else 0)
    assert report.mismatched == []
    assert report.errors["BBB"] == "historical data timed out"
    if not supported:
        assert "USD-only" in report.errors["AAA"]
        assert "USD-only" in report.errors["session_equity"]
        assert report.to_dict()["fills"][0]["instrument_currency"] is None
        assert report.to_dict()["fills"][0]["price_r"] == pytest.approx(live.r_multiple)
    else:
        assert report.errors == {"BBB": "historical data timed out"}
    assert recorded == [report]
    assert len(sent) == 1 and sent[0].matched == report.matched and sent[0].entry_fills == 1
    assert sent[0].normal_fills == (1 if supported else 0)
    assert sent[0].late_placements == 0
    saved = tmp_path / "parity_reports" / "bars" / "AAA_2026-07-20.csv"
    assert saved.is_file() and len(pd.read_csv(saved)) == len(session_minutes())

def test_usd_normalized_e0_does_not_make_cad_cash_backtest_supported():
    with pytest.raises(ValueError, match="CAD cash/FX"):
        backtest_session(
            _ruleset(), "AAA", session_minutes(), E0, DAY,
            session_equity_currency="USD", account_base_currency="CAD",
        )


@pytest.mark.asyncio
async def test_cooldown_skips_rulesets_without_resting_stops():
    orchestrator = SimpleNamespace(
        _testing_mode=True,
        ruleset=RuleSetLoader.from_name("orb_production"),
        exchange=SimpleNamespace(),
    )
    assert await CooldownPhaseManager(orchestrator)._run_parity_report() is None


def test_orchestrator_persists_report_file_and_metrics(tmp_path, backtest_trade):
    from vibe.trading_bot.config.settings import AppSettings

    orchestrator = TradingOrchestrator(
        config=AppSettings(
            environment="test",
            database_path=str(tmp_path / "trades.db"),
            broker={"broker_type": "mock", "mode": "paper"},
            trading={"symbols": ["AAA"]},
            dashboard={"enabled": False},
            operational_metrics={"enabled": False},
        ),
        ruleset=_ruleset(),
        market_scheduler=MockMarketScheduler(
            initial_date=datetime(2026, 7, 20, 16, 5), timezone="America/New_York"
        ),
        testing_mode=True,
    )
    metrics = []
    orchestrator.operational_metrics_store = SimpleNamespace(
        record_metric=lambda **kwargs: metrics.append(kwargs)
    )
    report = build_report(DAY, ["AAA", "BBB"], [_live_like(backtest_trade)], {"AAA": [backtest_trade]})

    orchestrator.record_parity_report(report)

    saved = json.loads((tmp_path / "parity_reports" / "2026-07-20.json").read_text(encoding="utf-8"))
    assert saved["matched"] == 1
    names = {m["metric_name"]: m for m in metrics}
    assert names["parity_matched"]["metric_value"] == 1.0
    assert names["parity_errors"]["metric_value"] == 0.0
    assert names["parity_entry_slippage_ticks_mean"]["metric_value"] == pytest.approx(2.0)
    symbol_rows = [m for m in metrics if m["metric_name"] == "parity_symbol_matched"]
    # BBB traded on neither side: no per-symbol row.
    assert [m["dimensions"]["symbol"] for m in symbol_rows] == ["AAA"]
    assert len({m["idempotency_key"] for m in metrics}) == len(metrics)

    metrics.clear()
    errored = build_report(DAY, ["AAA"], [], {}, errors={"AAA": "no bars"})
    orchestrator.record_parity_report(errored)
    names = {m["metric_name"]: m for m in metrics}
    assert names["parity_errors"]["metric_value"] == 1.0
    assert "parity_symbol_matched" not in names
    orchestrator.trade_store.close()


def _terminal_report_manager(tmp_path):
    from unittest.mock import AsyncMock
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import (
        _shutdown_driver, _synthetic_publication_ack,
    )
    from vibe.trading_bot.core.azure_session import AzureSessionRuntime
    from vibe.trading_bot.publishing.remote_data_publisher import RemoteDataPublisher

    driver = _shutdown_driver(tmp_path)
    driver.azure_runtime = AzureSessionRuntime()
    driver.azure_runtime.identity = SimpleNamespace(session=DAY.isoformat())
    driver.ruleset = _ruleset()
    driver.exchange = SimpleNamespace(
        list_durable_executions=lambda: [],
        fetch_session_minute_bars=AsyncMock(return_value=session_minutes()),
    )
    driver.portfolio_risk_manager = SimpleNamespace(
        session_equity=E0, snapshot=SimpleNamespace(
            equity_currency="USD", native_equity_currency="USD",
        ),
    )
    driver.remote_data_publisher = RemoteDataPublisher(
        driver.dashboard_outbox_store, SimpleNamespace(publish=AsyncMock(side_effect=_synthetic_publication_ack)),
    )
    driver.cooldown_manager = CooldownPhaseManager(driver)
    return driver.cooldown_manager


async def _dispose_report_manager(manager):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores

    driver = manager.orchestrator
    try:
        await driver.remote_data_publisher.close(2)
    finally:
        await driver.azure_runtime.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary", ["report_file", "metric"])
async def test_terminal_report_context_rechecks_inside_actual_file_and_metric_writer(
    tmp_path, monkeypatch, boundary,
):
    manager = _terminal_report_manager(tmp_path)
    driver, runtime = manager.orchestrator, manager.orchestrator.azure_runtime
    monkeypatch.setattr("vibe.trading_bot.parity.report.backtest_session", lambda *args, **kwargs: [])
    if boundary == "report_file":
        writing = Path.write_text

        def mutate_after_file(path, *args, **kwargs):
            result = writing(path, *args, **kwargs)
            if path.name == f"{DAY}.json":
                driver.azure_runtime = None
            return result

        monkeypatch.setattr(Path, "write_text", mutate_after_file)
    else:
        writing = driver.operational_metrics_store.record_metric

        def mutate_after_metric(*args, **kwargs):
            result = writing(*args, **kwargs)
            driver.azure_runtime = None
            return result

        monkeypatch.setattr(driver.operational_metrics_store, "record_metric", mutate_after_metric)
    try:
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await manager.finalize_reports_for_stop(2)
        assert manager._is_azure_session()
        assert driver.dashboard_outbox_store.status_counts() == {}
        driver.remote_data_publisher.destination.publish.assert_not_called()
        driver.azure_runtime = runtime
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await manager.finalize_reports_for_stop(2)
        with pytest.raises(RuntimeError, match="unverified"):
            manager._source_work.assert_closed()
    finally:
        driver.azure_runtime = runtime
        await _dispose_report_manager(manager)


@pytest.mark.asyncio
async def test_failed_terminal_report_context_capture_cannot_rebind_after_identity_repair(tmp_path):
    manager = _terminal_report_manager(tmp_path)
    driver, runtime = manager.orchestrator, manager.orchestrator.azure_runtime
    original = runtime.identity
    runtime.identity = None
    try:
        with pytest.raises(AttributeError):
            await manager.finalize_reports_for_stop(2)
        runtime.identity = original
        with pytest.raises(RuntimeError, match="First terminal report context capture failed"):
            await manager.finalize_reports_for_stop(2)
        assert manager._finalize_task is None and manager._source_work._failed
        with pytest.raises(RuntimeError, match="cannot be reset"):
            manager.reset()
        assert driver.dashboard_outbox_store.status_counts() == {}
        driver.remote_data_publisher.destination.publish.assert_not_called()
    finally:
        runtime.identity = original
        await _dispose_report_manager(manager)


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["cancel", "timeout"])
async def test_terminal_report_retains_actual_thread_files_metrics_and_publication(
    tmp_path, monkeypatch, interruption,
):
    manager = _terminal_report_manager(tmp_path)
    driver = manager.orchestrator
    started, release = asyncio.Event(), threading.Event()
    loop = asyncio.get_running_loop()
    marker = tmp_path / "report-thread.txt"
    calls = []

    def replay(*args, **kwargs):
        calls.append((args[4], kwargs["session_equity_currency"]))
        loop.call_soon_threadsafe(started.set)
        assert release.wait(3)
        marker.write_text("joined original thread", encoding="utf-8")
        return []

    monkeypatch.setattr("vibe.trading_bot.parity.report.backtest_session", replay)
    driver.market_scheduler.set_date(2026, 7, 21, 0, 1)
    waiting = asyncio.create_task(manager.finalize_reports_for_stop(.02 if interruption == "timeout" else 2))
    try:
        await asyncio.wait_for(started.wait(), 1)
        if interruption == "cancel":
            waiting.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiting
        else:
            with pytest.raises(RuntimeError, match="did not join"):
                await waiting
        retained = manager._finalize_task
        assert not retained.done() and manager._source_work._threads
        assert not marker.exists() and not driver.remote_data_publisher._closing
        release.set()
        report = await manager.finalize_reports_for_stop(2)
        assert manager._finalize_task is retained and calls == [(DAY, "USD")]
        manager._source_work.assert_closed()
        assert marker.read_text(encoding="utf-8") == "joined original thread"
        assert report.session_date == DAY and report.errors == {}
        assert (tmp_path / "parity_reports" / "bars" / f"AAA_{DAY}.csv").is_file()
        assert json.loads((tmp_path / "parity_reports" / f"{DAY}.json").read_text())["errors"] == {}
        assert driver.dashboard_outbox_store.get_event(f"metric:parity:{DAY}:parity_errors:all")["status"] == "published"
        with pytest.raises(RuntimeError, match="cannot be reset"):
            manager.reset()
    finally:
        release.set()
        await asyncio.gather(waiting, manager._finalize_task, return_exceptions=True)
        await _dispose_report_manager(manager)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["bars_file", "report_file", "metric", "flush", "retention"])
async def test_terminal_report_writer_failure_is_sticky_and_not_replaced(tmp_path, monkeypatch, failure):
    from unittest.mock import AsyncMock, Mock

    manager = _terminal_report_manager(tmp_path)
    driver = manager.orchestrator
    monkeypatch.setattr("vibe.trading_bot.parity.report.backtest_session", lambda *args, **kwargs: [])
    if failure == "bars_file":
        monkeypatch.setattr(pd.DataFrame, "to_csv", Mock(side_effect=OSError("synthetic bars write failure")))
    elif failure == "report_file":
        monkeypatch.setattr(Path, "write_text", Mock(side_effect=OSError("synthetic report write failure")))
    elif failure == "metric":
        monkeypatch.setattr(driver.operational_metrics_store, "record_metric", Mock(side_effect=OSError("metric write")))
    elif failure == "flush":
        monkeypatch.setattr(driver.remote_data_publisher, "flush_pending", AsyncMock(side_effect=RuntimeError("flush")))
    else:
        monkeypatch.setattr(driver, "run_dashboard_retention_maintenance", Mock(side_effect=OSError("retention")))
    try:
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await manager.finalize_reports_for_stop(2)
        retained = manager._finalize_task
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await manager.finalize_reports_for_stop(2)
        assert manager._finalize_task is retained and manager._source_work._failed
        assert not manager._source_work._threads and not manager._source_work._tasks
        with pytest.raises(RuntimeError, match="unverified"):
            manager._source_work.assert_closed()
    finally:
        await _dispose_report_manager(manager)


@pytest.mark.asyncio
async def test_cancelled_terminal_report_joins_its_original_thread_but_cannot_earn_closure(
    tmp_path, monkeypatch,
):
    manager = _terminal_report_manager(tmp_path)
    started, release = asyncio.Event(), threading.Event()
    loop = asyncio.get_running_loop()
    marker = tmp_path / "cancelled-report-thread.txt"

    def replay(*args, **kwargs):
        loop.call_soon_threadsafe(started.set)
        assert release.wait(3)
        marker.write_text("original thread joined", encoding="utf-8")
        return []

    monkeypatch.setattr("vibe.trading_bot.parity.report.backtest_session", replay)
    waiting = asyncio.create_task(manager.finalize_reports_for_stop(2))
    try:
        await asyncio.wait_for(started.wait(), 1)
        retained = manager._finalize_task
        retained.cancel()
        await asyncio.sleep(0)
        assert not retained.done() and manager._source_work._threads
        release.set()
        with pytest.raises(RuntimeError, match="Original daily reporting was cancelled"):
            await waiting
        with pytest.raises(RuntimeError, match="Original daily reporting was cancelled"):
            await manager.finalize_reports_for_stop(2)
        assert manager._finalize_task is retained and retained.cancelled()
        assert marker.is_file() and not manager._source_work._threads and not manager._source_work._tasks
        with pytest.raises(RuntimeError, match="unverified"):
            manager._source_work.assert_closed()
    finally:
        release.set()
        await asyncio.gather(waiting, manager._finalize_task, return_exceptions=True)
        await _dispose_report_manager(manager)


@pytest.mark.asyncio
async def test_terminal_report_refuses_its_own_source_join(tmp_path, monkeypatch):
    manager = _terminal_report_manager(tmp_path)
    attempted = []

    async def report():
        attempted.append(True)
        await manager.finalize_reports_for_stop(1)

    monkeypatch.setattr(manager, "_run_parity_report", report)
    try:
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await manager.finalize_reports_for_stop(2)
        assert attempted == [True] and manager._source_work._failed
        assert not manager._source_work._tasks and not manager._source_work._threads
    finally:
        await _dispose_report_manager(manager)


@pytest.mark.asyncio
async def test_terminal_report_preserves_cad_replay_error_without_running_usd_simulation(tmp_path, monkeypatch):
    from unittest.mock import Mock

    manager = _terminal_report_manager(tmp_path)
    manager.orchestrator.portfolio_risk_manager.snapshot.native_equity_currency = "CAD"
    replay = Mock(side_effect=AssertionError("CAD replay remains unsupported"))
    monkeypatch.setattr("vibe.trading_bot.parity.report.backtest_session", replay)
    try:
        report = await manager.finalize_reports_for_stop(2)
        manager._source_work.assert_closed()
        replay.assert_not_called()
        assert "USD-only" in report.errors["session_equity"] and "USD-only" in report.errors["AAA"]
        saved = json.loads((tmp_path / "parity_reports" / f"{DAY}.json").read_text())
        assert saved["errors"] == report.errors
    finally:
        await _dispose_report_manager(manager)


def _script():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "live_backtest_parity",
        Path(__file__).resolve().parents[3] / "scripts" / "live_backtest_parity.py",
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def _journal(tmp_path, backtest_trade, symbol="QQQ", extra=()):
    from vibe.trading_bot.storage.ib_execution_store import IBExecutionStore

    live = _live_like(backtest_trade)
    store = IBExecutionStore(str(tmp_path / "ib.db"))
    rows = [
        {
            "execution_id": "e1", "broker_order_id": "1", "symbol": symbol, "side": "buy",
            "quantity": live.quantity, "price": live.entry_price, "account_id": "DU1",
            "filled_at": live.entry_time.astimezone(timezone.utc).isoformat(),
            "order_metadata": {
                "order_role": "entry", "benchmark_price": 101.0, "strategy_stop_price": 99.0,
            },
        },
        {
            "execution_id": "x1", "broker_order_id": "2", "symbol": symbol, "side": "sell",
            "quantity": live.quantity, "price": live.exit_price, "account_id": "DU1",
            "filled_at": live.exit_time.astimezone(timezone.utc).isoformat(),
            "order_metadata": {"order_role": "eod", "exit_reason": "time_exit"},
        },
        *extra,
    ]
    for row in rows:
        store.upsert_execution(row)
    store.close()
    return tmp_path / "ib.db"


def _args(db, *extra):
    return [
        "--start", "2026-07-20", "--end", "2026-07-20",
        "--ruleset", "orb_resting_stop_paper",
        "--executions-db", str(db), "--session-equity", str(E0), *extra,
    ]

@pytest.mark.parametrize("currency", ["CAD", None])
def test_usd_backtest_refuses_native_or_unknown_equity(currency):
    with pytest.raises(ValueError, match="USD-only"):
        backtest_session(
            _ruleset(), "AAA", session_minutes(), E0, DAY,
            session_equity_currency=currency,
        )


@pytest.mark.parametrize("currency", ["USD", "CAD", None, "legacy"])
def test_offline_dashboard_equity_requires_its_original_usd_label(tmp_path, currency):
    import sqlite3
    path = tmp_path / "dashboard.db"
    with sqlite3.connect(path) as conn:
        if currency == "legacy":
            conn.execute("CREATE TABLE equity_snapshots (net_liquidation REAL, event_type TEXT, timestamp TEXT)")
            conn.execute("INSERT INTO equity_snapshots VALUES (?, ?, ?)", (E0, "session_start_equity", "2026-07-20"))
        else:
            conn.execute(
                "CREATE TABLE equity_snapshots (net_liquidation REAL, event_type TEXT, timestamp TEXT, "
                "net_liquidation_currency TEXT, base_currency TEXT)"
            )
            conn.execute("INSERT INTO equity_snapshots VALUES (?, ?, ?, ?, ?)", (
                E0, "session_start_equity", "2026-07-20", currency, currency,
            ))
    if currency == "USD":
        assert _script().session_equity_from_dashboard(path, DAY) == E0
    else:
        with pytest.raises(ValueError, match="unknown|USD-only"):
            _script().session_equity_from_dashboard(path, DAY)


def test_recorded_fx_sizing_diagnostic_uses_cad_e0_not_a_usd_denominator():
    from vibe.common.risk.valuation import AccountBaseValuation, FxQuote
    from vibe.trading_bot.parity.report import _sized
    now = datetime.now(timezone.utc)
    proof = AccountBaseValuation("CAD", now, FxQuote("USD", "CAD", 1.5, 1.5, now, now, 123))
    assert _sized(_ruleset(), 10000, 100, 98, proof, "CAD") == 13
    with pytest.raises(ValueError, match="Recorded decision FX"):
        _sized(_ruleset(), 10000, 100, 98, session_equity_currency="CAD")
    with pytest.raises(ValueError, match="conflict"):
        _sized(_ruleset(), 10000, 100, 98, proof, "USD")


def test_offline_script_recomputes_reports_from_parquet(tmp_path, backtest_trade, capsys):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    frame = session_minutes()
    frame.index.name = "ts_event"
    frame.to_parquet(data_dir / "QQQ.parquet")
    output = tmp_path / "parity.json"

    code = _script().main(
        _args(_journal(tmp_path, backtest_trade), "--data-dir", str(data_dir),
              "--output", str(output))
    )

    assert code == 0
    (report,) = json.loads(output.read_text(encoding="utf-8"))
    assert report["matched"] == 1 and report["mismatched"] == 0
    assert report["bars_source"] == "parquet"
    assert "not comparable to in-bot report" in report["label"]
    out = capsys.readouterr().out
    assert "matched=1" in out and "not comparable to in-bot report" in out
    assert "normal_fills=1" in out


def test_offline_script_replays_saved_ibkr_bars(tmp_path, backtest_trade, capsys):
    bars_dir = tmp_path / "bars"
    bars_dir.mkdir()
    frame = session_minutes()
    frame.index.name = "timestamp"
    frame.to_csv(bars_dir / "QQQ_2026-07-20.csv")
    output = tmp_path / "parity.json"

    code = _script().main(
        _args(_journal(tmp_path, backtest_trade), "--ib-bars-dir", str(bars_dir),
              "--output", str(output))
    )

    assert code == 0
    (report,) = json.loads(output.read_text(encoding="utf-8"))
    assert report["matched"] == 1 and report["bars_source"] == "ibkr"
    assert "label" not in report
    assert "not comparable" not in capsys.readouterr().out


def test_offline_script_requires_a_ruleset(tmp_path, backtest_trade):
    args = [a for a in _args(_journal(tmp_path, backtest_trade)) if a not in (
        "--ruleset", "orb_resting_stop_paper")]
    with pytest.raises(SystemExit):
        _script().main(args)


def test_offline_script_rejects_symbols_outside_the_ruleset(tmp_path, backtest_trade, capsys):
    foreign = {
        "execution_id": "f1", "broker_order_id": "9", "symbol": "TSLA", "side": "buy",
        "quantity": 1, "price": 250.0, "account_id": "DU1",
        "filled_at": _ts("10:00").astimezone(timezone.utc).isoformat(),
        "order_metadata": {"order_role": "entry"},
    }
    with pytest.raises(SystemExit):
        _script().main(_args(_journal(tmp_path, backtest_trade, extra=[foreign])))
    assert "TSLA" in capsys.readouterr().err


def test_offline_script_filters_by_account(tmp_path, backtest_trade, capsys):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    frame = session_minutes()
    frame.index.name = "ts_event"
    frame.to_parquet(data_dir / "QQQ.parquet")
    other = {
        "execution_id": "o1", "broker_order_id": "8", "symbol": "QQQ", "side": "buy",
        "quantity": 7, "price": 101.05, "account_id": "DU2",
        "filled_at": _ts("09:41").astimezone(timezone.utc).isoformat(),
        "order_metadata": {"order_role": "entry", "benchmark_price": 101.0},
    }
    db = _journal(tmp_path, backtest_trade, extra=[other])

    with pytest.raises(SystemExit):
        _script().main(_args(db, "--data-dir", str(data_dir)))
    assert "--account" in capsys.readouterr().err

    output = tmp_path / "parity.json"
    assert _script().main(
        _args(db, "--data-dir", str(data_dir), "--account", "DU1", "--output", str(output))
    ) == 0
    (report,) = json.loads(output.read_text(encoding="utf-8"))
    assert report["matched"] == 1


# ---------------------------------------------------------------------------
# P1: fill classes
# ---------------------------------------------------------------------------

def gapped_session() -> pd.DataFrame:
    """The 09:40 minute opens through the 101.00 OR high at 101.30."""
    df = session_minutes()
    df.loc[_ts("09:40"), ["open", "high", "low", "close"]] = [101.30, 101.5, 101.25, 101.4]
    return df


def test_market_gap_is_measured_against_the_backtest_base_and_kept_out_of_the_headline():
    replay = backtest_session(_ruleset(), "AAA", gapped_session(), E0, DAY)
    (trade,) = replay.trades
    assert trade.entry_price == pytest.approx(101.32)  # gapped open + 2 ticks
    live = replace(_live_like(trade), entry_price=101.31, gap_fill=True, quantity=197)

    report = _report([live], {"AAA": replay})

    assert report.fills == [{
        "symbol": "AAA", "fill_class": FILL_MARKET_GAP,
        "slippage_ticks": pytest.approx(1.0), "reference": "backtest_base",
    }]
    assert report.entry_slippage_ticks == [] and report.mean_slippage_ticks is None
    assert report.gap_fills == 1 and report.mean_gap_slippage_ticks == pytest.approx(1.0)


@pytest.mark.parametrize(
    "submitted, filled, gap_fill, fill_class",
    [
        ("09:41:05", "09:41:05.3", False, FILL_LATE_PLACEMENT),  # touched, filled on arrival
        ("09:40:30", "09:40:30.4", False, FILL_LATE_PLACEMENT),  # same minute, on arrival
        ("09:41:05", "09:41:08", True, FILL_LATE_PLACEMENT),  # gap-flagged, slow paper fill
        ("09:41:05", "09:43:00", False, FILL_NORMAL),  # came back and re-crossed later
        ("09:40:30", "09:40:45", False, FILL_NORMAL),  # same minute, then rested
        ("09:35:03", "09:40:12", True, FILL_NORMAL),  # rested before the touch
    ],
)
def test_late_placement_is_read_from_the_bars_not_a_latency_threshold(
    backtest_trade, replay, submitted, filled, gap_fill, fill_class
):
    def at(text):
        hhmm, seconds = text[:5], float(text[6:])
        return _ts(hhmm) + timedelta(seconds=seconds)

    # A 40 s placement latency alone does not make a fill late.
    live = replace(
        _live_like(backtest_trade), submitted_at=at(submitted), entry_time=at(filled),
        placement_latency_s=40.0, gap_fill=gap_fill,
    )

    report = _report([live], {"AAA": replay})

    assert replay.first_touch["buy"] == _ts("09:40")
    assert report.fills[0]["fill_class"] == fill_class
    assert (report.late_placements == 1) is (fill_class == FILL_LATE_PLACEMENT)
    details = report.symbols[0].details
    assert details["fill_after_submit_s"] == pytest.approx(
        (at(filled) - at(submitted)).total_seconds()
    )


def test_normal_fill_is_the_headline(backtest_trade, replay):
    report = _report([_live_like(backtest_trade)], {"AAA": replay})

    assert report.fills[0]["fill_class"] == FILL_NORMAL
    assert report.entry_slippage_ticks == [pytest.approx(2.0)]


# ---------------------------------------------------------------------------
# P2: quantity
# ---------------------------------------------------------------------------

def test_live_qty_is_checked_against_the_sizing_rule_at_its_trigger(backtest_trade, replay):
    copied = replace(_live_like(backtest_trade), quantity=backtest_trade.quantity)  # 197

    result = _report([copied], {"AAA": replay}).symbols[0]

    assert "qty" in result.mismatches  # live should have sized 198 at 101.00
    assert result.details["expected_live_qty"] == LIVE_QTY


def test_book_dependent_live_caps_skip_the_qty_check(backtest_trade, replay):
    squeezed = replace(_live_like(backtest_trade), quantity=120, capped_by="equity_headroom")

    result = _report([squeezed], {"AAA": replay}).symbols[0]

    assert "qty" not in result.mismatches
    assert result.details["live_capped_by"] == "equity_headroom"
    assert result.details["backtest_sizing_caps"] == {"max_symbol_exposure": 1}


def test_raw_qty_difference_is_not_a_mismatch_when_sizing_matches(backtest_trade, replay):
    live = _live_like(backtest_trade)  # 198 at the trigger vs backtest 197 at its fill

    result = compare_symbol(
        "AAA", live, backtest_trade, replay=replay, ruleset=_ruleset(), session_equity=E0
    )

    assert "qty" not in result.mismatches
    assert result.details["backtest_qty"] == 197


def test_without_a_ruleset_raw_qty_allows_one_share_under_the_symbol_cap(backtest_trade, replay):
    live = _live_like(backtest_trade)

    capped = compare_symbol("AAA", live, backtest_trade, replay=replay)
    uncapped = compare_symbol("AAA", replace(live, capped_by=None), backtest_trade)

    assert "qty" not in capped.mismatches
    assert "qty" in uncapped.mismatches


@pytest.mark.parametrize(
    "change",
    [
        lambda t: replace(t, trigger_price=101.03),  # trigger off the replay's OR high
        lambda t: replace(t, stop_price=98.95),  # stop off the replay's OR low
    ],
)
def test_live_levels_must_match_the_replay_opening_range(backtest_trade, replay, change):
    live = change(_live_like(backtest_trade))

    result = compare_symbol("AAA", live, backtest_trade, replay=replay)

    assert "level" in result.mismatches and "level" in MISMATCH_KINDS


def test_live_levels_within_one_tick_of_the_replay_match(backtest_trade, replay):
    live = replace(_live_like(backtest_trade), trigger_price=101.01, stop_price=98.99)

    result = compare_symbol("AAA", live, backtest_trade, replay=replay)

    assert "level" not in result.mismatches
    assert result.details["trigger_vs_replay_ticks"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# P3: bar validation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bars, message",
    [
        (session_minutes().iloc[:0], "no bars"),
        (session_minutes(day=date(2026, 7, 17)), "expected 2026-07-20"),
        (session_minutes().iloc[:300], "of 390 RTH minutes"),
        (session_minutes().drop(_ts("09:32")), "opening-range minutes missing: 09:32"),
    ],
)
def test_bad_bars_raise_instead_of_replaying_as_no_trade(bars, message):
    with pytest.raises(ValueError, match=message):
        backtest_session(_ruleset(), "AAA", bars, E0, DAY)


def test_half_day_sessions_validate_against_the_exchange_calendar():
    half_day = date(2026, 11, 27)  # day after Thanksgiving: 13:00 close
    bars = session_minutes(day=half_day)
    bars = bars[bars.index < _ts("13:00", half_day)]

    replay = backtest_session(_ruleset(), "AAA", bars, E0, half_day)

    assert len(replay.trades) == 1


# ---------------------------------------------------------------------------
# P4 / P5: OCA overfill and execution corrections
# ---------------------------------------------------------------------------

def test_oca_double_fill_is_reported_not_merged(backtest_trade, replay):
    entry_meta = {"order_role": "entry", "benchmark_price": 101.0, "strategy_stop_price": 99.0}
    short_meta = {"order_role": "entry", "benchmark_price": 99.0, "strategy_stop_price": 101.0}
    executions = [
        _execution("e1", "buy", LIVE_QTY, 101.02, "09:40", entry_meta),
        _execution("e2", "sell", 50, 98.99, "09:41", short_meta),  # sibling not cancelled in time
        _execution("x1", "sell", LIVE_QTY - 50, 102.0, "15:55",
                   {"order_role": "eod", "exit_reason": "time_exit"}),
    ]

    (trade,) = live_trades_from_executions(executions, DAY)

    assert trade.side == "buy" and trade.quantity == LIVE_QTY
    assert trade.entry_price == pytest.approx(101.02)
    assert trade.oca_overfill_qty == 50
    assert trade.exit_price == pytest.approx(102.0)  # the short entry is not an exit
    assert "oca_overfill" in _report([trade], {"AAA": replay}).symbols[0].mismatches
    assert "oca_overfill" in MISMATCH_KINDS


def test_execution_corrections_count_once():
    meta = {"order_role": "entry", "benchmark_price": 101.0, "strategy_stop_price": 99.0}
    executions = [
        _execution("0000e0d5.6577b2c1.01.01", "buy", 100, 101.05, "09:40", meta),
        _execution("0000e0d5.6577b2c1.01.02", "buy", 100, 101.03, "09:40", meta),
        _execution("0000e0d5.6577b2c1.02.01", "buy", 50, 101.04, "09:40", meta),
    ]

    deduped = dedupe_executions(executions)
    (trade,) = live_trades_from_executions(executions, DAY)

    # Each fill keeps the id of its first revision, with its latest data.
    assert [e["execution_id"] for e in deduped] == [
        "0000e0d5.6577b2c1.01.01", "0000e0d5.6577b2c1.02.01",
    ]
    assert deduped[0]["price"] == 101.03
    assert trade.quantity == 150
    assert trade.entry_price == pytest.approx((100 * 101.03 + 50 * 101.04) / 150)
