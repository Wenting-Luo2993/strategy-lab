"""Tests for live dashboard persistence integration in the orchestrator."""

import asyncio
import sqlite3
from contextlib import closing as closing_connection
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from vibe.tests.trading_bot.test_interactive_brokers_api import terminal_broker
from vibe.trading_bot.config.settings import AppSettings
from vibe.trading_bot.core.market_schedulers import MockMarketScheduler
from vibe.trading_bot.core.orchestrator import TradingOrchestrator
from vibe.trading_bot.publishing.remote_data_publisher import RemoteDataPublisher
from vibe.trading_bot.storage.dashboard_store import EquitySnapshot, PriceBar, PublicationAcknowledgement
from vibe.common.models import AccountState, Position, Trade
from vibe.trading_bot.brokers.base import BrokerPosition, FillEvent
from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine
from vibe.common.risk import PositionSizer
from vibe.common.strategies import ORBStrategy
from vibe.common.strategies.orb import ORBStrategyConfig
from vibe.common.ruleset import RuleSetLoader
from vibe.trading_bot.execution.trade_executor import TradeExecutor


def _dashboard_config(tmp_path):
    return AppSettings(
        environment="test",
        database_path=str(tmp_path / "trades.db"),
        broker={"broker_type": "mock", "mode": "paper"},
        trading={"symbols": ["AAPL"]},
        dashboard={
            "enabled": True,
            "account_id": "DU123",
            "symbols": ["AAPL"],
            "local_price_db_path": str(tmp_path / "market_data.db"),
            "local_dashboard_db_path": str(tmp_path / "dashboard.db"),
            "local_outbox_db_path": str(tmp_path / "publish_outbox.db"),
        },
        operational_metrics={
            "enabled": True,
            "local_database_path": str(tmp_path / "operational_metrics.db"),
        },
        notifications={"discord_webhook_url": None},
    )


def _ruleset():
    return SimpleNamespace(
        name="test_ruleset",
        version="1.0",
        instruments=SimpleNamespace(symbols=["AAPL"], timeframe="5m"),
    )


def _scheduler():
    return MockMarketScheduler(
        initial_date=datetime(2026, 7, 20, 9, 35),
        timezone="America/New_York",
    )


def _synthetic_ib_execution(execution_id="separate-entry", side="buy", price=100.0):
    return {
        "execution_id": execution_id,
        "broker_order_id": execution_id,
        "account_id": "DU-SYNTHETIC",
        "symbol": "AAPL", "side": side, "quantity": 2, "price": price,
        "filled_at": datetime(2026, 7, 20, 14, 35, tzinfo=timezone.utc).isoformat(),
        "trade_currency": "USD", "commission": 0.5, "commission_currency": "USD",
        "order_metadata": {"strategy_stop_price": 95, "exit_reason": "eod" if side == "sell" else None},
    }


def _projection_bot(tmp_path, rows, *, configured="DU-SYNTHETIC", reporting=True):
    config = _dashboard_config(tmp_path)
    config.dashboard.enabled = config.operational_metrics.enabled = reporting
    bot = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    bot.config.broker.broker_type = "interactive_brokers"
    bot.config.broker.ib_account_id = configured
    bot.exchange = InteractiveBrokersExecutionEngine(SimpleNamespace(
        account_id=configured, ib=SimpleNamespace(managedAccounts=lambda: ["DU-SYNTHETIC"]),
        list_durable_executions=lambda: list(rows),
    ))
    bot.exchange.add_execution_listener(bot._ingest_durable_ib_execution)
    bot.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    bot.trade_executor = TradeExecutor(
        exchange=bot.exchange, order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_pct=0.01),
    )
    return bot


def _projection_fill(index, side, quantity, price, order_id):
    fill = _synthetic_ib_execution(f"test.fill.{index:02d}.01", side, price)
    return {
        **fill, "order_identity": order_id, "broker_order_id": "41", "quantity": quantity,
        "order_metadata": {"strategy_stop_price": 95, "exit_reason": "eod" if order_id == "sl:final" else None},
        "filled_at": (datetime.fromisoformat(fill["filled_at"]) + timedelta(seconds=index)).isoformat(),
    }


def _synthetic_publication_ack(event):
    digest = PublicationAcknowledgement.digest
    return PublicationAcknowledgement(
        outcome="applied", operation="upsert",
        publication_version=event["publication_version"], returned_version=event["publication_version"],
        event_id_sha=digest(event["event_id"]), event_sha=PublicationAcknowledgement.event_digest(event),
        payload_sha=digest(event["payload"]), identity_sha=digest(event["aggregate_id"]),
        endpoint_sha=digest("synthetic-destination"), request_sha=digest(event),
        code_revision="synthetic", validated_at=datetime.now(timezone.utc),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("missing_metrics", [False, True])
async def test_azure_publisher_start_reconciles_identified_metrics_or_refuses_missing_source(
    tmp_path, monkeypatch, caplog, missing_metrics,
):
    config = _dashboard_config(tmp_path)
    config.dashboard.remote_provider = "supabase"
    config.dashboard.supabase_url = "https://example.supabase.co"
    config.dashboard.supabase_service_key = "synthetic"
    orchestrator = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    metrics = orchestrator.operational_metrics_store
    metrics.record_metric(
        "trade", "commission", 0.75, {"commission_currency": "USD"},
        "2026-07-20T13:30:00+00:00", "synthetic-execution:commission",
    )
    metrics.record_metric("health", "historical", 1.0)
    orchestrator.azure_runtime = SimpleNamespace()
    if missing_metrics:
        orchestrator.operational_metrics_store = None
    start = AsyncMock()
    monkeypatch.setattr(RemoteDataPublisher, "start", start)
    try:
        if missing_metrics:
            with pytest.raises(ValueError, match="every source reader"):
                await orchestrator._start_dashboard_publisher()
            assert orchestrator.remote_data_publisher._producer_failed
            start.assert_not_awaited()
            assert orchestrator.dashboard_outbox_store.count_by_status("pending") == 0
        else:
            await orchestrator._start_dashboard_publisher()
            start.assert_awaited_once()
            event = orchestrator.dashboard_outbox_store.get_event("metric:synthetic-execution:commission")
            assert event["payload"]["metric_value"] == 0.75
            assert event["payload"]["metric_id"] == "synthetic-execution:commission"
            assert "preserved locally and unverified for publication" in caplog.text
            assert metrics.unidentified_publication_rows() == 1
    finally:
        for store in (
            orchestrator.trade_store, orchestrator.dashboard_store,
            orchestrator.dashboard_price_store, orchestrator.dashboard_outbox_store, metrics,
        ):
            store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("azure_enabled", [False, True])
async def test_failed_azure_initialization_never_starts_health_or_trading_loop(
    tmp_path, monkeypatch, azure_enabled,
):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path), ruleset=_ruleset(),
        market_scheduler=_scheduler(), testing_mode=True,
    )
    orchestrator.initialize = AsyncMock(return_value=False)
    orchestrator.shutdown = AsyncMock()
    if azure_enabled:
        orchestrator.azure_runtime = SimpleNamespace()
    health_start = AsyncMock(side_effect=lambda **kwargs: orchestrator._shutdown_event.set())
    monkeypatch.setattr("vibe.trading_bot.core.orchestrator.start_health_server_task", health_start)
    try:
        if azure_enabled:
            with pytest.raises(RuntimeError, match="Azure initialization failed"):
                await orchestrator.run()
            health_start.assert_not_awaited()
            assert not orchestrator._running
        else:
            await orchestrator.run()
            health_start.assert_awaited_once()
            orchestrator.shutdown.assert_awaited_once()
    finally:
        for store in (
            orchestrator.trade_store, orchestrator.dashboard_store,
            orchestrator.dashboard_price_store, orchestrator.dashboard_outbox_store,
            orchestrator.operational_metrics_store,
        ):
            store.close()


def _shutdown_driver(tmp_path, *, actual_ib_owner=False):
    driver = TradingOrchestrator(
        config=_dashboard_config(tmp_path), ruleset=_ruleset(),
        market_scheduler=_scheduler(), testing_mode=True,
    )
    driver.azure_runtime = SimpleNamespace(
        close=AsyncMock(), invalidate_admission=Mock(),
        session_finished=Mock(return_value=False),
    )
    runtime = driver.azure_runtime
    runtime.begin_close = Mock(
        side_effect=lambda: runtime.invalidate_admission("stopping"),
    )
    driver.initialize = AsyncMock(return_value=True)
    driver._warmup_ready = True
    driver._check_and_send_daily_summary = AsyncMock()
    driver._calculate_sleep_interval = lambda: 0
    driver.exchange = SimpleNamespace(close=AsyncMock())
    driver.trade_executor = SimpleNamespace(order_manager=SimpleNamespace(
        stop_local_producers=AsyncMock(), shutdown=AsyncMock(),
    ))
    driver.remote_data_publisher = SimpleNamespace(close=AsyncMock(), stop=AsyncMock())
    if not actual_ib_owner:
        driver._close_exchange_owner = AsyncMock(side_effect=driver.exchange.close)
        driver._require_azure_stop_owner = Mock()
    return driver


def _close_driver_stores(driver):
    for store in (
        driver.trade_store, driver.dashboard_store, driver.dashboard_price_store,
        driver.dashboard_outbox_store, driver.operational_metrics_store,
    ):
        store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [
    None, "nonflat", "wrong_owner", "foreign_adoption", "projection", "runtime_replaced",
])
async def test_application_shutdown_requires_actual_owning_ib_terminal_boundary(
    tmp_path, monkeypatch, terminal_broker, failure,
):
    from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider
    from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine

    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    driver.config.broker.ib_account_id = api.account_id
    driver.config.broker.ib_client_id = api.client_id
    driver._shared_ib_broker = api if failure != "wrong_owner" else None
    driver.exchange = InteractiveBrokersExecutionEngine(api)
    driver.exchange.add_execution_listener(driver._ingest_durable_ib_execution)
    driver.azure_runtime.entry_guard = api.entry_guard = object()
    driver.azure_runtime._startup_broker = object() if failure == "foreign_adoption" else api
    driver.active_provider = InteractiveBrokersDataProvider(api, owns_broker_lifecycle=False)
    destination = SimpleNamespace(publish=AsyncMock(side_effect=AssertionError("No remote service")))
    if failure is None:
        destination.publish.side_effect = _synthetic_publication_ack
        driver.remote_data_publisher = RemoteDataPublisher(driver.dashboard_outbox_store, destination)
        driver.dashboard_price_store.upsert_bar(PriceBar(
            "AAPL", "5m", "2026-07-20T14:30:00+00:00", 100, 101, 99, 100, 1000,
            "synthetic", "2026-07-20T14:35:00+00:00",
        ))
        driver.operational_metrics_store.record_metric(
            "trade", "commission", .75, timestamp="2026-07-20T14:35:00+00:00",
            idempotency_key="synthetic:enqueue-gap",
        )
        assert driver.dashboard_outbox_store.get_event("metric:synthetic:enqueue-gap") is None
    api.execution_store.upsert_execution(_synthetic_ib_execution())
    if failure == "nonflat":
        monkeypatch.setattr(api.ib, "reqPositionsAsync", AsyncMock(return_value=[
            SimpleNamespace(account=api.account_id, position=1),
        ]))
    if failure == "projection":
        monkeypatch.setattr(
            driver, "_recover_durable_execution_projections",
            Mock(side_effect=RuntimeError("Synthetic final projection failure")),
        )
    closing = asyncio.create_task(driver.shutdown())
    try:
        if failure in {"nonflat", "wrong_owner", "foreign_adoption"}:
            with pytest.raises(RuntimeError, match="unsafe|owning IB"):
                await closing
            assert not transport.close_started.is_set()
            assert api.ib.isConnected()
        else:
            await asyncio.wait_for(transport.close_started.wait(), 2)
            assert not closing.done()
            if failure is None:
                assert not driver.remote_data_publisher._closing
            else:
                driver.remote_data_publisher.close.assert_not_awaited()
            assert getattr(driver, "_azure_broker_closure", None) is None
            if failure == "runtime_replaced":
                driver.azure_runtime = SimpleNamespace(**vars(driver.azure_runtime))
            transport.finish()
            if failure in {"projection", "runtime_replaced"}:
                with pytest.raises(RuntimeError, match="final projection failure|owning IB|stop ownership"):
                    await closing
            else:
                await closing
                evidence = driver._azure_broker_closure
                api.assert_closure_current(evidence)
                assert evidence.observation.flat_and_settled
                with closing_connection(sqlite3.connect(
                    driver.dashboard_outbox_store.db_path.absolute().as_uri() + "?mode=ro", uri=True,
                )) as readback:
                    assert readback.execute(
                        "SELECT status FROM publish_outbox WHERE event_id = ?",
                        ("order_event:EXECUTION:separate-entry",),
                    ).fetchone()[0] == "published"
                    assert readback.execute(
                        "SELECT COUNT(*) FROM publish_outbox WHERE status NOT IN ('published', 'superseded')"
                    ).fetchone()[0] == 0
                    assert readback.execute(
                        "SELECT status FROM publish_outbox WHERE event_id = 'metric:synthetic:enqueue-gap'"
                    ).fetchone()[0] == "published"
                publisher = driver.remote_data_publisher
                assert publisher._closing and publisher._close_task.done()
                assert driver._retained_source_inventory["publication_coverage"] == "unverified"
                assert driver._retained_source_inventory["daily_fence"] == {"status": "missing_unverified"}
                assert driver._final_publication_report["outbox"]["classifications"]["applied_upsert"] > 0
                assert driver._final_publication_report["reconciled_events"] >= 2
                assert driver._final_publication_report["source_coverage"] == "unverified"
                assert destination.publish.await_count > 0
        if failure is not None:
            assert getattr(driver, "_azure_broker_closure", None) is None
            driver.remote_data_publisher.close.assert_not_awaited()
        api.ib.cancelOrder.assert_not_called()
        api.ib.placeOrder.assert_not_called()
    finally:
        transport.finish()
        await asyncio.gather(closing, return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_shutdown_joins_active_main_body_once_and_keeps_final_projection_sink_alive(tmp_path, monkeypatch):
    driver = _shutdown_driver(tmp_path)
    entered, release = asyncio.Event(), asyncio.Event()
    sequence = []

    async def cycle():
        entered.set()
        await release.wait()
        sequence.append("cycle")
        return True

    async def exchange_close():
        driver._ingest_durable_ib_execution(_synthetic_ib_execution())
        sequence.append("exchange")

    async def publisher_close(timeout_seconds):
        assert timeout_seconds == driver.config.shutdown_timeout_seconds
        assert driver.dashboard_outbox_store.get_event("order_event:EXECUTION:separate-entry")
        sequence.append("publisher")

    driver._trading_cycle = cycle
    driver.exchange.close.side_effect = exchange_close
    driver.remote_data_publisher.close.side_effect = publisher_close
    monkeypatch.setattr("vibe.trading_bot.core.orchestrator.start_health_server_task", AsyncMock(return_value=None))
    running = asyncio.create_task(driver.run())
    stopping = []
    try:
        await entered.wait()
        stopping = [asyncio.create_task(driver.shutdown()), asyncio.create_task(driver.shutdown())]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not any(task.done() for task in stopping)
        driver.exchange.close.assert_not_awaited()
        assert driver._main_task is running and not running.cancelled()
        driver.azure_runtime.invalidate_admission.assert_called()
        release.set()
        await asyncio.wait_for(asyncio.gather(running, *stopping), 2)
        assert sequence == ["cycle", "exchange", "publisher"]
        driver.azure_runtime.close.assert_awaited_once()
        driver.trade_executor.order_manager.stop_local_producers.assert_awaited_once()
        driver.trade_executor.order_manager.shutdown.assert_not_awaited()
        driver.exchange.close.assert_awaited_once()
        driver.remote_data_publisher.stop.assert_not_awaited()
    finally:
        release.set()
        driver._shutdown_event.set()
        await asyncio.gather(running, *stopping, return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("waiter_failure", ["cancelled", "timeout"])
async def test_shutdown_waiter_failure_retains_the_same_live_cleanup(tmp_path, waiter_failure):
    driver = _shutdown_driver(tmp_path)
    driver.config.shutdown_timeout_seconds = 1
    entered, release = asyncio.Event(), asyncio.Event()

    async def close_runtime():
        entered.set()
        await release.wait()

    driver.azure_runtime.close.side_effect = close_runtime
    first = asyncio.create_task(driver.shutdown())
    try:
        await entered.wait()
        if waiter_failure == "cancelled":
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        else:
            with pytest.raises(RuntimeError, match="retained cleanup"):
                await asyncio.wait_for(first, 1.2)
        retained = getattr(driver, "_shutdown_task", None)
        assert retained is not None and not retained.done()
        second = asyncio.create_task(driver.shutdown())
        await asyncio.sleep(0)
        assert driver._shutdown_task is retained and not second.done()
        release.set()
        await asyncio.wait_for(second, 2)
        driver.azure_runtime.close.assert_awaited_once()
        driver.exchange.close.assert_awaited_once()
    finally:
        release.set()
        await asyncio.gather(first, return_exceptions=True)
        task = getattr(driver, "_shutdown_task", None)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_failed_exchange_close_is_retained_and_does_not_close_the_final_sink(tmp_path):
    driver = _shutdown_driver(tmp_path)
    driver._running = True
    driver.exchange.close.side_effect = RuntimeError("Synthetic exchange close failure")
    try:
        for _ in range(2):
            with pytest.raises(RuntimeError, match="exchange close failure"):
                await driver.shutdown()
        driver.exchange.close.assert_awaited_once()
        driver.remote_data_publisher.close.assert_not_awaited()
        driver.remote_data_publisher.stop.assert_not_awaited()
    finally:
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", ["removed", "same_guard_clone"])
async def test_shutdown_retains_first_runtime_owner_across_pre_broker_join(tmp_path, replacement):
    driver = _shutdown_driver(tmp_path)
    original = driver.azure_runtime
    entered, release = asyncio.Event(), asyncio.Event()

    async def close_runtime():
        entered.set()
        await release.wait()

    original.close.side_effect = close_runtime
    closing = asyncio.create_task(driver.shutdown())
    try:
        await entered.wait()
        driver.azure_runtime = None if replacement == "removed" else SimpleNamespace(**vars(original))
        release.set()
        with pytest.raises(RuntimeError, match="stop ownership"):
            await closing
        assert driver._shutdown_owner.runtime is original
        assert driver._shutdown_task.done() and not driver._shutdown_task.cancelled()
        with pytest.raises(RuntimeError, match="stop ownership"):
            await driver.shutdown()
        original.close.assert_awaited_once()
        driver.exchange.close.assert_not_awaited()
        driver.remote_data_publisher.close.assert_not_awaited()
    finally:
        release.set()
        await asyncio.gather(closing, return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [
    "broker_exchange", "exchange_broker", "guard", "account", "client",
    "provider", "primary_provider", "provider_lifecycle", "provider_broker",
    "adoption_removed", "runtime_removed", "runtime_clone", "legacy_replaced",
])
async def test_first_stop_preserves_broker_and_provider_owner_before_main_body_barrier(
    tmp_path, monkeypatch, terminal_broker, changed,
):
    from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI
    from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider
    from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine

    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    driver.config.broker.ib_account_id, driver.config.broker.ib_client_id = api.account_id, api.client_id
    driver._shared_ib_broker = driver.azure_runtime._startup_broker = api
    driver.exchange = InteractiveBrokersExecutionEngine(api)
    driver.azure_runtime.entry_guard = api.entry_guard = object()
    provider = InteractiveBrokersDataProvider(api, owns_broker_lifecycle=False)
    assert await provider.connect()
    driver.primary_provider = driver.active_provider = provider
    provider.disconnect = AsyncMock(wraps=provider.disconnect)
    original_runtime = driver.azure_runtime
    if changed == "legacy_replaced":
        driver.azure_runtime = None
    entered, release = asyncio.Event(), asyncio.Event()

    async def cycle():
        entered.set()
        await release.wait()
        return True

    driver._trading_cycle = cycle
    monkeypatch.setattr("vibe.trading_bot.core.orchestrator.start_health_server_task", AsyncMock(return_value=None))
    running = asyncio.create_task(driver.run())
    stopping, foreign = None, None
    replacement = None
    try:
        await asyncio.wait_for(entered.wait(), 2)
        stopping = asyncio.create_task(driver.shutdown())
        await asyncio.sleep(0)
        assert not driver._run_body_finished.is_set() and not stopping.done()
        if changed in {"broker_exchange", "exchange_broker", "provider_broker"}:
            foreign = InteractiveBrokersAPI(
                account_id=api.account_id, client_id=api.client_id,
                execution_db_path=str(tmp_path / "foreign.sqlite3"),
            )
            foreign.entry_guard = driver.azure_runtime.entry_guard
            if changed == "broker_exchange":
                driver._shared_ib_broker = driver.azure_runtime._startup_broker = foreign
                driver.exchange = InteractiveBrokersExecutionEngine(foreign)
            elif changed == "exchange_broker":
                driver.exchange.broker = foreign
            else:
                provider.broker = foreign
        elif changed == "guard":
            driver.azure_runtime.entry_guard = api.entry_guard = object()
        elif changed == "account":
            driver.config.broker.ib_account_id = api.account_id = "DU-OTHER-SYNTHETIC"
        elif changed == "client":
            driver.config.broker.ib_client_id = api.client_id = api.client_id + 1
        elif changed in {"provider", "primary_provider"}:
            replacement = InteractiveBrokersDataProvider(api, owns_broker_lifecycle=True)
            replacement.disconnect = AsyncMock(wraps=replacement.disconnect)
            if changed == "provider":
                driver.active_provider = replacement
            else:
                driver.primary_provider = replacement
        elif changed == "provider_lifecycle":
            provider._owns_broker_lifecycle = True
        elif changed == "adoption_removed":
            driver.azure_runtime._startup_broker = None
        elif changed == "legacy_replaced":
            driver.azure_runtime = original_runtime
        else:
            driver.azure_runtime = None if changed == "runtime_removed" else SimpleNamespace(**vars(driver.azure_runtime))
        release.set()
        for task in (running, stopping):
            with pytest.raises(RuntimeError, match="stop ownership"):
                await asyncio.wait_for(task, 2)
        provider.disconnect.assert_not_awaited()
        if replacement is not None:
            replacement.disconnect.assert_not_awaited()
        assert not transport.close_started.is_set()
        driver.remote_data_publisher.close.assert_not_awaited()
        api.ib.cancelOrder.assert_not_called()
        api.ib.placeOrder.assert_not_called()
    finally:
        release.set()
        driver._shutdown_event.set()
        transport.finish()
        await asyncio.gather(running, *([stopping] if stopping is not None else []), return_exceptions=True)
        if foreign is not None:
            foreign.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("unsupported", ["owning", "foreign", "non_ib"])
async def test_azure_shutdown_preflights_all_provider_owners_before_any_disconnect(
    tmp_path, terminal_broker, unsupported,
):
    from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI
    from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider
    from vibe.trading_bot.data.providers.types import RESTDataProvider
    from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine

    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    driver.config.broker.ib_account_id, driver.config.broker.ib_client_id = api.account_id, api.client_id
    driver._shared_ib_broker = driver.azure_runtime._startup_broker = api
    driver.exchange = InteractiveBrokersExecutionEngine(api)
    driver.azure_runtime.entry_guard = api.entry_guard = object()
    active = InteractiveBrokersDataProvider(api, owns_broker_lifecycle=False)
    active.disconnect = AsyncMock(wraps=active.disconnect)
    driver.primary_provider = driver.active_provider = active
    foreign = None
    if unsupported == "foreign":
        foreign = InteractiveBrokersAPI(
            account_id=api.account_id, client_id=api.client_id,
            execution_db_path=str(tmp_path / "foreign-provider.sqlite3"),
        )
        secondary = InteractiveBrokersDataProvider(foreign, owns_broker_lifecycle=False)
    elif unsupported == "owning":
        secondary = InteractiveBrokersDataProvider(api, owns_broker_lifecycle=True)
    else:
        secondary = Mock(spec=RESTDataProvider)
    secondary.disconnect = AsyncMock(wraps=secondary.disconnect)
    driver.secondary_provider = secondary
    try:
        with pytest.raises(RuntimeError, match="borrowed IB provider ownership"):
            await driver.shutdown()
        active.disconnect.assert_not_awaited()
        secondary.disconnect.assert_not_awaited()
        assert not transport.close_started.is_set()
        assert driver._azure_broker_closure is None
        driver.remote_data_publisher.close.assert_not_awaited()
        api.ib.cancelOrder.assert_not_called()
        api.ib.placeOrder.assert_not_called()
    finally:
        transport.finish()
        if foreign is not None:
            foreign.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_initialization_exception_still_joins_application_cleanup(tmp_path, monkeypatch):
    driver = _shutdown_driver(tmp_path)
    driver.initialize.side_effect = RuntimeError("Synthetic initialization failure")
    health = AsyncMock()
    monkeypatch.setattr("vibe.trading_bot.core.orchestrator.start_health_server_task", health)
    try:
        with pytest.raises(RuntimeError, match="initialization failure"):
            await driver.run()
        health.assert_not_awaited()
        driver.azure_runtime.close.assert_awaited_once()
        driver.exchange.close.assert_awaited_once()
        driver.trade_executor.order_manager.shutdown.assert_not_awaited()
    finally:
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["initialize", "health_start"])
async def test_shutdown_during_startup_cannot_create_or_resurrect_main_producers(tmp_path, monkeypatch, phase):
    driver = _shutdown_driver(tmp_path)
    entered, release = asyncio.Event(), asyncio.Event()

    async def blocked(**kwargs):
        entered.set()
        await release.wait()
        return True if phase == "initialize" else None

    health = AsyncMock(return_value=None)
    if phase == "initialize":
        driver.initialize.side_effect = blocked
    else:
        health.side_effect = blocked
    driver._trading_cycle = AsyncMock(return_value=True)
    monkeypatch.setattr("vibe.trading_bot.core.orchestrator.start_health_server_task", health)
    running = asyncio.create_task(driver.run())
    stopping = None
    try:
        await entered.wait()
        driver.request_shutdown()
        stopping = asyncio.create_task(driver.shutdown())
        await asyncio.sleep(0)
        assert not stopping.done()
        release.set()
        await asyncio.wait_for(asyncio.gather(running, stopping), 2)
        assert not driver._running
        driver._trading_cycle.assert_not_awaited()
        assert health.await_count == (1 if phase == "health_start" else 0)
        driver.exchange.close.assert_awaited_once()
    finally:
        release.set()
        driver._shutdown_event.set()
        await asyncio.gather(running, *([stopping] if stopping is not None else []), return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_shutdown_joins_actual_poll_loop_without_canceling_inflight_source_work(tmp_path):
    from vibe.trading_bot.data.providers.types import RESTDataProvider

    driver = _shutdown_driver(tmp_path)
    entered, release = asyncio.Event(), asyncio.Event()

    async def bars(**kwargs):
        entered.set()
        await release.wait()
        driver.operational_metrics_store.record_metric(
            "health", "final-poll", 1.0, idempotency_key="synthetic:final-poll",
        )
        return {}

    provider = Mock(spec=RESTDataProvider)
    provider.provider_name = "synthetic-rest"
    provider.get_multiple_latest_bars = AsyncMock(side_effect=bars)
    provider.disconnect = AsyncMock()
    driver.active_provider = provider
    driver._report_dependency_failure = AsyncMock()
    driver._running = True
    polling = driver._polling_task = asyncio.create_task(driver._start_rest_polling())
    stopping = None
    try:
        await entered.wait()
        stopping = asyncio.create_task(driver.shutdown())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not stopping.done() and not polling.done()
        provider.disconnect.assert_not_awaited()
        release.set()
        await asyncio.wait_for(stopping, 2)
        assert not polling.cancelled()
        assert driver.operational_metrics_store.get_metrics(metric_name="final-poll")[0]["metric_value"] == 1.0
        provider.disconnect.assert_awaited_once()
        provider.get_multiple_latest_bars.assert_awaited_once()
    finally:
        release.set()
        driver._shutdown_event.set()
        driver._running = False
        await asyncio.gather(polling, *([stopping] if stopping is not None else []), return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["complete", "failed", "cancelled"])
async def test_shutdown_joins_health_producer_before_resources_and_retains_failure(tmp_path, outcome):
    driver = _shutdown_driver(tmp_path)
    entered, release = asyncio.Event(), asyncio.Event()

    async def health_work():
        entered.set()
        await release.wait()
        if outcome == "failed":
            raise RuntimeError("Synthetic health producer failure")
        driver.operational_metrics_store.record_metric(
            "health", "final-request", 1.0, idempotency_key="synthetic:final-request",
        )

    server = driver._health_server_task = asyncio.create_task(health_work())
    stopping = None
    try:
        await entered.wait()
        stopping = asyncio.create_task(driver.shutdown())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not stopping.done() and not server.done()
        driver.exchange.close.assert_not_awaited()
        if outcome == "cancelled":
            server.cancel()
        else:
            release.set()
        if outcome == "complete":
            await asyncio.wait_for(stopping, 2)
            assert not server.cancelled()
            assert driver.operational_metrics_store.get_metrics(metric_name="final-request")
            driver.exchange.close.assert_awaited_once()
        else:
            for _ in range(2):
                with pytest.raises(RuntimeError, match="health producer|Health server"):
                    await driver.shutdown()
            driver.exchange.close.assert_not_awaited()
            driver.remote_data_publisher.close.assert_not_awaited()
    finally:
        release.set()
        await asyncio.gather(server, *([stopping] if stopping is not None else []), return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["none", "cancel", "timeout", "worker_failure"])
async def test_application_shutdown_runs_actual_publisher_close_after_final_projection(
    tmp_path, monkeypatch, interruption,
):
    driver = _shutdown_driver(tmp_path)
    started, release, closing = (asyncio.Event() for _ in range(3))

    class Destination:
        async def publish(self, event):
            assert event["event_id"] == "order_event:EXECUTION:separate-entry"
            started.set()
            await release.wait()
            if interruption == "worker_failure":
                raise RuntimeError("Synthetic destination failure")
            # A legacy synthetic outcome tests joining, not strict delivery.
            return None

    publisher = RemoteDataPublisher(
        driver.dashboard_outbox_store, Destination(), wake_event=driver.dashboard_publish_wake_event,
    )
    driver.remote_data_publisher = publisher
    actual_close_worker = publisher._close_owned

    async def observed_close_worker():
        assert driver.dashboard_outbox_store.get_event("order_event:EXECUTION:separate-entry")
        closing.set()
        await actual_close_worker()

    monkeypatch.setattr(publisher, "_close_owned", observed_close_worker)
    if interruption == "worker_failure":
        def failure_history(*_args, **_kwargs):
            raise OSError("Synthetic failure-history writer failed")
        monkeypatch.setattr(driver.dashboard_outbox_store, "record_failure", failure_history)
    actual_trade_close = driver.trade_store.close
    trade_close = Mock(wraps=actual_trade_close)
    monkeypatch.setattr(driver.trade_store, "close", trade_close)

    async def exchange_close():
        driver._ingest_durable_ib_execution(_synthetic_ib_execution())
        if interruption == "timeout":
            # Outlive the first caller's already-captured one-second wait.
            driver.config.shutdown_timeout_seconds = 5
        await publisher.start()
        await started.wait()

    driver.exchange.close.side_effect = exchange_close
    if interruption == "timeout":
        driver.config.shutdown_timeout_seconds = 1
    first = asyncio.create_task(driver.shutdown())
    close_wait = asyncio.create_task(closing.wait())
    try:
        done, _ = await asyncio.wait({first, close_wait}, timeout=2, return_when=asyncio.FIRST_COMPLETED)
        if first in done:
            await first
        assert close_wait in done and publisher._closing
        trade_close.assert_not_called()
        assert publisher._close_task is not None and not publisher._close_task.done()
        retained = driver._shutdown_task
        if interruption == "cancel":
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        elif interruption == "timeout":
            with pytest.raises(RuntimeError, match="retained cleanup"):
                await first
        release.set()
        if interruption == "worker_failure":
            for _ in range(2):
                with pytest.raises(RuntimeError, match="publisher worker failed"):
                    await driver.shutdown()
            trade_close.assert_not_called()
            assert publisher._producer_failed
        else:
            await driver.shutdown()
            assert driver._shutdown_task is retained and not retained.cancelled()
            assert publisher._close_task.done() and not publisher._close_task.cancelled()
            assert not publisher._loop_tasks and not publisher._flush_tasks
            trade_close.assert_called_once()
            assert driver.dashboard_outbox_store.publication_evidence_report()["classifications"]["published_unverified"] == 1
        driver.exchange.close.assert_awaited_once()
    finally:
        release.set()
        close_wait.cancel()
        tasks = [first, close_wait]
        if driver._shutdown_task is not None:
            tasks.append(driver._shutdown_task)
        await asyncio.gather(*tasks, return_exceptions=True)
        try:
            await publisher.close(2)
        except RuntimeError:
            if interruption != "worker_failure":
                raise
        _close_driver_stores(driver)


@pytest.mark.parametrize("configured_broker", [None, "DU-SYNTHETIC"])
def test_distinct_broker_account_does_not_replace_reporting_fill_identity(tmp_path, configured_broker):
    config = _dashboard_config(tmp_path)
    config.broker.ib_account_id = configured_broker
    orchestrator = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    execution = _synthetic_ib_execution()
    orchestrator._ingest_durable_ib_execution(execution)
    row = orchestrator.dashboard_store.get_row("order_events", "event_id", "EXECUTION:separate-entry")
    event = next(
        event for event in orchestrator.dashboard_outbox_store.claim_pending(limit=20, claimed_by="synthetic")
        if event["aggregate_type"] == "order_event"
    )
    assert row["account_id"] == "DU123"
    assert event["payload"]["account_id"] == "DU123"
    assert execution["account_id"] == "DU-SYNTHETIC"


@pytest.mark.asyncio
async def test_distinct_broker_account_replay_uses_existing_reporting_trade_scope(tmp_path):
    config = _dashboard_config(tmp_path)
    config.broker.ib_account_id = "DU-SYNTHETIC"
    orchestrator = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    executions = [_synthetic_ib_execution(), _synthetic_ib_execution("separate-exit", "sell", 101)]
    orchestrator.exchange = SimpleNamespace(list_durable_executions=lambda: executions)
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange, order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_pct=0.01),
    )
    await orchestrator._recover_durable_lifecycle_projections()
    await orchestrator._recover_durable_lifecycle_projections()
    rows = orchestrator.trade_store.get_trades(account_id="DU123", status="closed")
    assert len(rows) == 1 and rows[0]["pnl"] == pytest.approx(2.0)
    assert orchestrator.trade_store.get_trades(account_id="DU-SYNTHETIC") == []
    assert executions[0]["account_id"] == "DU-SYNTHETIC"


def test_historical_projection_identity_conflict_is_retained_and_blocks_strict_recovery(tmp_path):
    from vibe.trading_bot.storage.dashboard_store import OrderEvent

    config = _dashboard_config(tmp_path)
    config.broker.ib_account_id = "DU-SYNTHETIC"
    orchestrator = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    orchestrator.dashboard_store.upsert_order_event(OrderEvent(
        event_id="EXECUTION:separate-entry", execution_id="separate-entry",
        account_id="historical-report", broker="interactive_brokers",
        broker_order_id="separate-entry", event_type="ORDER_FILLED",
        symbol="AAPL", side="buy", quantity=2, price=100,
        occurred_at=datetime(2026, 7, 20, 14, 35, tzinfo=timezone.utc),
    ))
    with pytest.raises(RuntimeError, match="reporting identity"):
        orchestrator._ingest_durable_ib_execution(_synthetic_ib_execution(), strict=True)
    row = orchestrator.dashboard_store.get_row("order_events", "event_id", "EXECUTION:separate-entry")
    assert row["account_id"] == "historical-report"
    assert orchestrator.dashboard_outbox_store.count_by_status("pending") == 0


def test_foreign_execution_does_not_enter_reporting_scope_or_poison_account_cache(tmp_path):
    config = _dashboard_config(tmp_path)
    config.broker.ib_account_id = "DU-EXPECTED"
    orchestrator = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    execution = _synthetic_ib_execution()
    orchestrator.exchange = SimpleNamespace(list_durable_executions=lambda: [execution])
    orchestrator._recover_durable_execution_projections(strict=True)
    assert orchestrator.dashboard_store.get_row("order_events", "event_id", "EXECUTION:separate-entry") is None
    assert orchestrator.dashboard_outbox_store.count_by_status("pending") == 0
    assert orchestrator._resolved_dashboard_account_id is None


@pytest.mark.parametrize("failure", ["metric_write", "outbox_write", "missing_account"])
def test_strict_execution_recovery_surfaces_nested_failures_and_can_replay(tmp_path, monkeypatch, failure):
    config = _dashboard_config(tmp_path)
    config.broker.ib_account_id = "DU-SYNTHETIC"
    orchestrator = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    execution = _synthetic_ib_execution()
    orchestrator.exchange = SimpleNamespace(list_durable_executions=lambda: [execution])

    def reject(*args, **kwargs):
        raise OSError("synthetic durable write failure")

    with monkeypatch.context() as faults:
        if failure == "metric_write":
            faults.setattr(orchestrator.operational_metrics_store, "record_metric", reject)
        elif failure == "outbox_write":
            faults.setattr(orchestrator.dashboard_outbox_store, "enqueue_event", reject)
        else:
            faults.setitem(execution, "account_id", "")
        with pytest.raises((OSError, RuntimeError)):
            orchestrator._recover_durable_execution_projections(strict=True)
        assert "separate-entry" in orchestrator._execution_projection_failures
    orchestrator._recover_durable_execution_projections(strict=True)
    orchestrator._recover_durable_execution_projections(strict=True)
    assert orchestrator._execution_projection_failures == set()
    row = orchestrator.dashboard_store.get_row("order_events", "event_id", "EXECUTION:separate-entry")
    assert row["account_id"] == "DU123"


@pytest.mark.asyncio
async def test_historical_trade_watermark_identity_is_preserved_on_recovery_conflict(tmp_path):
    config = _dashboard_config(tmp_path)
    config.broker.ib_account_id = "DU-SYNTHETIC"
    orchestrator = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    execution = _synthetic_ib_execution()
    row, _ = orchestrator.trade_store.apply_entry_execution_projection(
        execution_id=execution["execution_id"], broker_order_id=execution["broker_order_id"],
        account_id="historical-report", symbol="AAPL", side="buy", quantity=2,
        price=100, entry_time=datetime.fromisoformat(execution["filled_at"]),
        pnl_currency="USD", strategy="test",
    )
    orchestrator.exchange = SimpleNamespace(list_durable_executions=lambda: [execution])
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange, order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_pct=0.01),
    )
    with pytest.raises(RuntimeError, match="reporting identity"):
        await orchestrator._recover_durable_lifecycle_projections()
    rows = orchestrator.trade_store.get_trades(account_id="historical-report")
    assert len(rows) == 1 and rows[0]["id"] == row["id"]
    assert orchestrator.trade_store.get_trades(account_id="DU123") == []


def test_completed_bar_persists_price_bar_and_outbox_event(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
        bar_interval="5m",
    )
    orchestrator.active_provider = SimpleNamespace(provider_name="interactive_brokers")
    bar_start = datetime(2026, 7, 20, 9, 30)

    orchestrator._handle_completed_bar("AAPL", {
        "timestamp": bar_start,
        "open": 100.0,
        "high": 101.0,
        "low": 99.5,
        "close": 100.5,
        "volume": 1200,
    })

    stored_bar = orchestrator.dashboard_price_store.get_bar("AAPL", "5m", bar_start)

    assert stored_bar["close"] == 100.5
    assert stored_bar["provider"] == "interactive_brokers"
    assert orchestrator.dashboard_outbox_store.count_by_status("pending") == 1
    assert orchestrator.dashboard_publish_wake_event.is_set()
    orchestrator.dashboard_price_store.close()
    orchestrator.dashboard_store.close()
    orchestrator.dashboard_outbox_store.close()
    orchestrator.trade_store.close()


@pytest.mark.asyncio
async def test_rest_polling_reports_missing_symbol_then_clears_on_recovery(tmp_path, monkeypatch):
    from vibe.trading_bot.api.health import HealthState, get_health_state
    from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider

    monkeypatch.setattr("vibe.trading_bot.api.health._health_state", HealthState())
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path), ruleset=_ruleset(),
        market_scheduler=_scheduler(), testing_mode=True,
    )
    provider = InteractiveBrokersDataProvider(SimpleNamespace())
    provider.get_multiple_latest_bars = AsyncMock(side_effect=[
        {}, {"AAPL": {"timestamp": datetime(2026, 7, 20, 9, 35, tzinfo=timezone.utc),
                      "close": 100.0, "volume": 1}},
    ])
    orchestrator.active_provider = provider
    orchestrator._running = True
    notify = AsyncMock()
    monkeypatch.setattr(orchestrator, "_send_operator_alert", notify)
    states = []

    async def next_poll(_seconds, *, wake_for_stop=True):
        assert not wake_for_stop
        states.append(dict(get_health_state().readiness_blockers))
        if len(states) == 2:
            orchestrator._running = False

    monkeypatch.setattr(orchestrator, "_sleep_until_shutdown", next_poll)
    try:
        await orchestrator._start_rest_polling()
        assert "market_data:AAPL" in states[0]
        assert "market_data:AAPL" not in states[1]
        assert notify.await_count == 1
    finally:
        orchestrator.dashboard_price_store.close()
        orchestrator.dashboard_store.close()
        orchestrator.dashboard_outbox_store.close()
        orchestrator.trade_store.close()


def test_paper_ruleset_builds_directional_stop_entry_intents(tmp_path):
    ruleset = RuleSetLoader.from_name("orb_exp073_paper_burn_in")
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=ruleset,
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    signal_bar = {
        "timestamp": datetime(2026, 7, 20, 9, 40, tzinfo=timezone.utc),
        "open": 99.5,
        "high": 101.0,
        "low": 99.0,
        "close": 100.5,
    }

    long_intent = orchestrator._build_entry_order_intent(
        signal_value=1,
        current_bar=signal_bar,
        trading_date=datetime(2026, 7, 20).date(),
    )
    short_intent = orchestrator._build_entry_order_intent(
        signal_value=-1,
        current_bar=signal_bar,
        trading_date=datetime(2026, 7, 20).date(),
    )

    assert long_intent.order_type == "stop"
    assert long_intent.trigger_price == 101.1
    assert short_intent.trigger_price == 98.9
    assert long_intent.expiry_bars == 3
    assert long_intent.bar_interval_seconds == 300



@pytest.mark.asyncio
async def test_order_fill_persists_order_account_position_and_outbox_events(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()
    orchestrator.exchange.partial_fill_probability = 0.0
    await orchestrator.exchange.set_price("AAPL", 100.0)

    response = await orchestrator.exchange.submit_order(
        symbol="AAPL",
        side="buy",
        quantity=10,
        order_type="market",
        price=100.0,
    )

    await orchestrator._on_order_created(response.order_id)
    initial_sent_event = orchestrator.dashboard_store.get_row(
        "order_events",
        "event_id",
        f"ORDER_SENT:{response.order_id}",
    )
    orchestrator.market_scheduler.advance_time(seconds=2)
    await orchestrator._persist_dashboard_trade_entry(
        symbol="AAPL",
        order_id=response.order_id,
        signal_value=1,
        quantity=response.filled_qty,
        entry_price=response.avg_price,
        entry_time=datetime(2026, 7, 20, 9, 35),
    )
    await orchestrator._on_order_filled(response.order_id)

    sent_event = orchestrator.dashboard_store.get_row(
        "order_events",
        "event_id",
        f"ORDER_SENT:{response.order_id}",
    )
    filled_event = orchestrator.dashboard_store.get_row(
        "order_events",
        "event_id",
        f"EXECUTION:{(await orchestrator.exchange.get_order(response.order_id)).execution_id}",
    )
    position = orchestrator.dashboard_store.get_row("positions", "position_id", "DU123:AAPL")
    trade = orchestrator.trade_store.get_trades(symbol="AAPL", status="open")[0]
    metrics = orchestrator.operational_metrics_store.get_metrics(metric_type="trade")
    trade_id = f"DU123:{response.order_id}"

    assert sent_event["symbol"] == "AAPL"
    assert sent_event["trade_id"] == trade_id
    assert sent_event["price"] == 100.0
    assert sent_event["slippage_bps"] is None
    assert sent_event["occurred_at"] == initial_sent_event["occurred_at"]
    assert filled_event["price"] == response.avg_price
    assert filled_event["slippage_bps"] is not None
    assert filled_event["latency_ms"] >= 0.0
    assert filled_event["slippage_version"] == 2
    assert filled_event["slippage_valid"] == 1
    assert filled_event["trade_id"] == trade_id
    assert filled_event["commission_currency"] == "USD"
    assert filled_event["trade_currency"] == "USD"
    assert orchestrator.dashboard_store._get_connection().execute(
        "SELECT COUNT(*) FROM order_events WHERE execution_id = ?",
        (filled_event["execution_id"],),
    ).fetchone()[0] == 1
    assert trade["trade_id"] == trade_id
    assert trade["broker_order_id"] == response.order_id
    assert orchestrator.trade_store.has_execution_lifecycle_projection(
        filled_event["execution_id"]
    )
    assert orchestrator.dashboard_store.count_rows("accounts") == 1
    assert orchestrator.dashboard_store.count_rows("equity_snapshots") == 1
    assert position["quantity"] == 10
    assert {metric["metric_name"] for metric in metrics} >= {
        "actual_fill_price",
        "fill_quantity",
        "commission",
        "expected_fill_price",
        "latency_ms",
        "slippage_bps",
    }
    assert orchestrator.dashboard_outbox_store.count_by_status("pending") >= 12
    assert orchestrator.dashboard_publish_wake_event.is_set()
    orchestrator.operational_metrics_store.close()
    orchestrator.dashboard_price_store.close()
    orchestrator.dashboard_store.close()
    orchestrator.dashboard_outbox_store.close()
    orchestrator.trade_store.close()


@pytest.mark.asyncio
async def test_trade_close_updates_trade_and_links_trade_closed_event(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()
    orchestrator.exchange.partial_fill_probability = 0.0
    await orchestrator.exchange.set_price("AAPL", 100.0)

    entry_response = await orchestrator.exchange.submit_order(
        symbol="AAPL",
        side="buy",
        quantity=10,
        order_type="market",
        price=100.0,
    )
    await orchestrator._persist_dashboard_trade_entry(
        symbol="AAPL",
        order_id=entry_response.order_id,
        signal_value=1,
        quantity=entry_response.filled_qty,
        entry_price=entry_response.avg_price,
        entry_time=datetime(2026, 7, 20, 9, 35),
    )

    await orchestrator.exchange.set_price("AAPL", 102.0)
    exit_response = await orchestrator.exchange.submit_order(
        symbol="AAPL",
        side="sell",
        quantity=10,
        order_type="market",
        price=102.0,
    )
    await orchestrator._persist_dashboard_trade_exit(
        symbol="AAPL",
        order_id=exit_response.order_id,
        exit_price=exit_response.avg_price,
        exit_time=datetime(2026, 7, 20, 10, 0),
        exit_reason="take_profit",
    )

    trade_id = f"DU123:{entry_response.order_id}"
    trade = orchestrator.trade_store.get_trades(symbol="AAPL", status="closed")[0]
    closed_event = orchestrator.dashboard_store.get_row(
        "order_events",
        "event_id",
        f"TRADE_CLOSED:{exit_response.order_id}",
    )

    assert trade["trade_id"] == trade_id
    assert trade["exit_reason"] == "take_profit"
    assert trade["pnl"] > 0
    assert closed_event["trade_id"] == trade_id
    assert closed_event["price"] == exit_response.avg_price
    assert len(orchestrator.operational_metrics_store.get_metrics(metric_name="slippage_bps")) == 2
    assert closed_event["execution_id"] is None
    assert closed_event["slippage_valid"] == 0
    orchestrator.dashboard_price_store.close()
    orchestrator.dashboard_store.close()
    orchestrator.dashboard_outbox_store.close()
    orchestrator.trade_store.close()
    orchestrator.operational_metrics_store.close()


@pytest.mark.asyncio
async def test_trade_close_recovers_open_trade_after_restart(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()
    orchestrator.exchange.partial_fill_probability = 0.0
    await orchestrator.exchange.set_price("AAPL", 100.0)

    entry_response = await orchestrator.exchange.submit_order(
        symbol="AAPL",
        side="buy",
        quantity=10,
        order_type="market",
        price=100.0,
    )
    await orchestrator._persist_dashboard_trade_entry(
        symbol="AAPL",
        order_id=entry_response.order_id,
        signal_value=1,
        quantity=entry_response.filled_qty,
        entry_price=entry_response.avg_price,
        entry_time=datetime(2026, 7, 20, 9, 35),
    )
    orchestrator._dashboard_symbol_trade_ids.clear()
    orchestrator._dashboard_trade_row_ids.clear()

    await orchestrator.exchange.set_price("AAPL", 102.0)
    exit_response = await orchestrator.exchange.submit_order(
        symbol="AAPL",
        side="sell",
        quantity=10,
        order_type="market",
        price=102.0,
    )
    await orchestrator._persist_dashboard_trade_exit(
        symbol="AAPL",
        order_id=exit_response.order_id,
        exit_price=exit_response.avg_price,
        exit_time=datetime(2026, 7, 20, 10, 0),
        exit_reason="take_profit",
    )

    trade = orchestrator.trade_store.get_trades(symbol="AAPL", status="closed")[0]
    closed_event = orchestrator.dashboard_store.get_row(
        "order_events",
        "event_id",
        f"TRADE_CLOSED:{exit_response.order_id}",
    )

    assert trade["trade_id"] == f"DU123:{entry_response.order_id}"
    assert trade["exit_reason"] == "take_profit"
    assert closed_event["trade_id"] == trade["trade_id"]
    orchestrator.dashboard_price_store.close()
    orchestrator.dashboard_store.close()
    orchestrator.dashboard_outbox_store.close()
    orchestrator.trade_store.close()
    orchestrator.operational_metrics_store.close()


def test_orb_levels_persist_strategy_annotations_and_outbox_events(tmp_path):
    scheduler = _scheduler()
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=scheduler,
        testing_mode=True,
    )
    trading_day = datetime.now(scheduler.timezone).date()
    trading_day_text = trading_day.isoformat()

    orchestrator._update_daily_stats("AAPL", 0, {
        "orb_high": 101.25,
        "orb_low": 99.75,
        "orb_range": 1.5,
        "orb_trading_date": trading_day,
        "current_bar": {"open": 100.0, "close": 101.0, "high": 101.25, "low": 99.75},
    })

    annotation = orchestrator.dashboard_store.get_row(
        "strategy_annotations",
        "annotation_id",
        f"DU123:AAPL:{trading_day_text}:orb_high",
    )

    assert annotation["key"] == "orb_high"
    assert annotation["value_json"]["price"] == 101.25
    assert orchestrator.dashboard_store.count_rows("strategy_annotations") == 3
    assert orchestrator.dashboard_outbox_store.count_by_status("pending") == 3
    assert orchestrator.dashboard_publish_wake_event.is_set()
    orchestrator.dashboard_price_store.close()
    orchestrator.dashboard_store.close()
    orchestrator.dashboard_outbox_store.close()
    orchestrator.trade_store.close()
    orchestrator.operational_metrics_store.close()


@pytest.mark.asyncio
async def test_account_position_poll_publishes_flat_snapshot_when_no_position(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()

    await orchestrator._persist_dashboard_account_and_positions(reason="poll")

    position = orchestrator.dashboard_store.get_row("positions", "position_id", "DU123:AAPL")
    outbox_events = orchestrator.dashboard_outbox_store.claim_pending(limit=10, claimed_by="test")
    outbox_event = next(event for event in outbox_events if event["aggregate_type"] == "position")

    assert position["quantity"] == 0
    assert position["side"] == "flat"
    assert outbox_event["payload"]["quantity"] == 0.0
    assert outbox_event["payload"]["side"] == "flat"
    orchestrator.dashboard_price_store.close()
    orchestrator.dashboard_store.close()
    orchestrator.dashboard_outbox_store.close()
    orchestrator.trade_store.close()


@pytest.mark.asyncio
async def test_repeated_flat_poll_does_not_publish_duplicate_position(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()

    await orchestrator._persist_dashboard_account_and_positions(reason="poll")
    orchestrator.market_scheduler.advance_time(minutes=1)
    await orchestrator._persist_dashboard_account_and_positions(reason="poll")

    events = orchestrator.dashboard_outbox_store.claim_pending(limit=20, claimed_by="test")
    position_events = [event for event in events if event["aggregate_type"] == "position"]
    assert len(position_events) == 1
    assert orchestrator.dashboard_store.count_rows("positions") == 1
    orchestrator.dashboard_price_store.close()
    orchestrator.dashboard_store.close()
    orchestrator.dashboard_outbox_store.close()
    orchestrator.trade_store.close()


@pytest.mark.asyncio
async def test_restart_always_publishes_first_position_observation_once(tmp_path):
    config = _dashboard_config(tmp_path)
    first = TradingOrchestrator(
        config=config,
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await first.exchange.initialize()
    await first._persist_dashboard_account_and_positions(reason="poll")

    class Destination:
        async def publish(self, event):
            return None

    publisher = RemoteDataPublisher(first.dashboard_outbox_store, Destination())
    await publisher.flush_pending(timeout_seconds=5, max_batches=20)
    publisher.reconcile_sources(
        [first.dashboard_store],
        first.market_scheduler.now().date().isoformat(),
    )
    assert first.dashboard_outbox_store._get_connection().execute(
        """
        SELECT COUNT(*) FROM publish_outbox
        WHERE aggregate_type = 'equity_snapshot' AND status = 'pending'
        """
    ).fetchone()[0] == 0
    first.dashboard_price_store.close()
    first.dashboard_store.close()
    first.dashboard_outbox_store.close()
    first.trade_store.close()
    first.operational_metrics_store.close()

    restarted = TradingOrchestrator(
        config=config,
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await restarted.exchange.initialize()
    await restarted._persist_dashboard_account_and_positions(reason="poll")
    startup_event_id = (
        f"position-startup:{restarted._position_publication_process_id}:DU123:AAPL"
    )
    assert restarted.dashboard_outbox_store.get_event(startup_event_id)["status"] == "pending"

    await restarted._persist_dashboard_account_and_positions(reason="poll")
    assert restarted.dashboard_outbox_store._get_connection().execute(
        "SELECT COUNT(*) FROM publish_outbox WHERE event_id = ?",
        (startup_event_id,),
    ).fetchone()[0] == 1
    reconciled_position = next(
        event
        for event in restarted.dashboard_store.iter_publish_events()
        if event.aggregate_type == "position"
    )
    assert reconciled_position.payload["updated_at"]


@pytest.mark.asyncio
async def test_initialize_publishes_first_position_observation(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=None,
        market_scheduler=_scheduler(),
        testing_mode=True,
    )

    assert await orchestrator.initialize()

    events = orchestrator.dashboard_outbox_store.claim_pending(
        limit=20,
        claimed_by="test",
    )
    position_events = [
        event for event in events if event["aggregate_type"] == "position"
    ]
    assert position_events
    assert len({event["aggregate_id"] for event in position_events}) == len(
        position_events
    )
    assert all(event["payload"]["quantity"] == 0.0 for event in position_events)


@pytest.mark.asyncio
async def test_restart_recovers_dirty_position_without_duplicate_startup_event(tmp_path, monkeypatch):
    config = _dashboard_config(tmp_path)
    first = TradingOrchestrator(
        config=config,
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await first.exchange.initialize()
    first.exchange.partial_fill_probability = 0.0
    await first._persist_dashboard_account_and_positions(reason="poll")
    await first.exchange.set_price("AAPL", 100.0)
    await first.exchange.submit_order("AAPL", "buy", 1, "market", price=100.0)

    original_enqueue = first.dashboard_outbox_store.enqueue_event

    def fail_position(event):
        if event.aggregate_type == "position":
            raise RuntimeError("remote queue unavailable")
        return original_enqueue(event)

    monkeypatch.setattr(first.dashboard_outbox_store, "enqueue_event", fail_position)
    await first._persist_dashboard_account_and_positions(reason="order_filled")
    assert first.dashboard_store.position_needs_publication("DU123:AAPL")
    first.dashboard_price_store.close()
    first.dashboard_store.close()
    first.dashboard_outbox_store.close()
    first.trade_store.close()
    first.operational_metrics_store.close()

    restarted = TradingOrchestrator(
        config=config,
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await restarted.exchange.initialize()
    restarted.exchange.partial_fill_probability = 0.0
    await restarted.exchange.set_price("AAPL", 100.0)
    await restarted.exchange.submit_order("AAPL", "buy", 1, "market", price=100.0)
    await restarted._persist_dashboard_account_and_positions(reason="poll")

    recovered = restarted.dashboard_outbox_store.get_event("position:DU123:AAPL")
    assert recovered["payload"]["quantity"] == 1
    assert not restarted.dashboard_store.position_needs_publication("DU123:AAPL")
    startup_prefix = (
        f"position-startup:{restarted._position_publication_process_id}:"
    )
    assert restarted.dashboard_outbox_store._get_connection().execute(
        "SELECT COUNT(*) FROM publish_outbox WHERE event_id LIKE ?",
        (f"{startup_prefix}%",),
    ).fetchone()[0] == 0


@pytest.mark.asyncio
async def test_mixed_currency_positions_preserve_broker_instrument_currency(tmp_path):
    config = _dashboard_config(tmp_path)
    config.trading.symbols = ["AAPL", "SHOP"]
    config.dashboard.symbols = ["AAPL", "SHOP"]
    config.broker.ib_currency = "USD"
    ruleset = _ruleset()
    ruleset.instruments.symbols = ["AAPL", "SHOP"]
    orchestrator = TradingOrchestrator(
        config=config,
        ruleset=ruleset,
        market_scheduler=_scheduler(),
        testing_mode=True,
    )

    class MixedCurrencyExchange:
        async def get_account(self):
            return AccountState(
                cash=1000,
                equity=2000,
                buying_power=3000,
                portfolio_value=2000,
                base_currency="USD",
                timestamp=datetime.now(timezone.utc),
            )

        async def get_position(self, symbol):
            currency = {"AAPL": "EUR", "SHOP": "CAD"}[symbol]
            return Position(
                symbol=symbol,
                side="long",
                quantity=2,
                entry_price=100,
                current_price=101,
                instrument_currency=currency,
                unrealized_pnl_currency=currency,
            )

    orchestrator.exchange = MixedCurrencyExchange()
    await orchestrator._persist_dashboard_account_and_positions(reason="poll")

    aapl = orchestrator.dashboard_store.get_row("positions", "position_id", "DU123:AAPL")
    shop = orchestrator.dashboard_store.get_row("positions", "position_id", "DU123:SHOP")
    assert (aapl["instrument_currency"], aapl["unrealized_pnl_currency"]) == ("EUR", "EUR")
    assert (shop["instrument_currency"], shop["unrealized_pnl_currency"]) == ("CAD", "CAD")


@pytest.mark.asyncio
async def test_entry_retry_fill_updates_same_trade_weighted_quantity_and_price(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()
    orchestrator.exchange.partial_fill_probability = 0.0
    await orchestrator.exchange.set_price("AAPL", 100.0)
    first = await orchestrator.exchange.submit_order("AAPL", "buy", 4, "market", price=100.0)
    await orchestrator._persist_dashboard_trade_entry(
        symbol="AAPL",
        order_id=first.order_id,
        signal_value=1,
        quantity=first.filled_qty,
        entry_price=first.avg_price,
        entry_time=datetime.now(timezone.utc),
    )

    await orchestrator.exchange.set_price("AAPL", 110.0)
    retry = await orchestrator.exchange.submit_order("AAPL", "buy", 6, "market", price=110.0)
    await orchestrator._on_order_filled(retry.order_id)

    trade = orchestrator.trade_store.get_trades(symbol="AAPL", status="open")
    position = await orchestrator.exchange.get_position("AAPL")
    assert len(trade) == 1
    assert trade[0]["quantity"] == 10
    assert trade[0]["entry_price"] == pytest.approx(position.entry_price)
    assert orchestrator._dashboard_order_trade_ids[retry.order_id] == trade[0]["trade_id"]


@pytest.mark.asyncio
async def test_partial_close_pipeline_retains_state_and_dashboard_pnl_until_flat(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()
    orchestrator.exchange.partial_fill_probability = 0.0
    await orchestrator.exchange.set_price("AAPL", 100.0)
    entry = await orchestrator.exchange.submit_order("AAPL", "buy", 10, "market", price=100.0)
    entry_time = datetime.now(timezone.utc)
    await orchestrator._persist_dashboard_trade_entry(
        symbol="AAPL",
        order_id=entry.order_id,
        signal_value=1,
        quantity=entry.filled_qty,
        entry_price=entry.avg_price,
        entry_time=entry_time,
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.strategy.track_position(
        "AAPL",
        "buy",
        entry.avg_price,
        120.0,
        95.0,
        entry_time,
        quantity=10,
    )

    class SequencedCloseManager:
        def __init__(self, exchange):
            self.exchange = exchange
            self.fill_quantities = [4, 6]

        async def submit_order(self, **kwargs):
            fill_quantity = self.fill_quantities.pop(0)
            return await self.exchange.submit_order(
                symbol=kwargs["symbol"],
                side=kwargs["side"],
                quantity=fill_quantity,
                order_type=kwargs["order_type"],
                price=kwargs["price"],
            )

    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange,
        order_manager=SequencedCloseManager(orchestrator.exchange),
        position_sizer=PositionSizer(risk_per_trade=100),
    )

    await orchestrator.exchange.set_price("AAPL", 102.0)
    tracked = orchestrator.strategy.get_position("AAPL")
    await orchestrator._close_position_with_notification("AAPL", tracked, 102.0, "target")

    partial = orchestrator.trade_store.get_trades(symbol="AAPL", status="open")[0]
    assert partial["quantity"] == 6
    assert partial["closed_quantity"] == 4
    assert partial["pnl"] == pytest.approx(
        (partial["exit_price"] - partial["entry_price"]) * 4
    )
    latest_equity = orchestrator.dashboard_store._get_connection().execute(
        "SELECT * FROM equity_snapshots ORDER BY timestamp DESC LIMIT 1"
    ).fetchone()
    assert latest_equity["local_realized_pnl"] == pytest.approx(partial["pnl"])
    assert orchestrator.strategy.get_position("AAPL")["quantity"] == 6
    assert orchestrator.trade_executor.get_open_trades()["AAPL"].position_size == 6

    await orchestrator.exchange.set_price("AAPL", 103.0)
    retry_close = await orchestrator.exchange.submit_order(
        "AAPL",
        "sell",
        6,
        "market",
        price=103.0,
    )
    await orchestrator._on_order_filled(retry_close.order_id)

    closed = orchestrator.trade_store.get_trades(symbol="AAPL", status="closed")[0]
    assert closed["quantity"] == 10
    assert closed["closed_quantity"] == 10
    assert closed["pnl"] == pytest.approx(
        (closed["exit_price"] - closed["entry_price"]) * 10
    )
    assert orchestrator.strategy.get_position("AAPL") is None
    assert "AAPL" not in orchestrator.trade_executor.get_open_trades()


def test_supabase_metric_migration_keeps_legacy_and_durable_unique_keys():
    migration = (
        Path(__file__).parents[3]
        / "docs"
        / "trading-bot-mvp"
        / "dashboards"
        / "supabase-read-model.sql"
    ).read_text(encoding="utf-8")
    backfill = migration.index("add column if not exists legacy_row_id")
    compatibility_default = migration.index(
        "operational_metrics_legacy_metric_id_seq"
    )
    validation = migration.index("Duplicate operational metric IDs remain")
    durable_key = migration.index(
        "operational_metrics_metric_id_key"
    )
    legacy_key = migration.index(
        "operational_metrics_legacy_name_timestamp_key"
    )
    assert "'legacy:id:' || id::text || ':row:' || legacy_row_id::text" in migration
    assert "row_number() over" in migration
    assert "drop constraint" not in migration
    assert backfill < compatibility_default < validation < durable_key < legacy_key


@pytest.mark.asyncio
async def test_delayed_entry_fill_creates_strategy_and_dashboard_projection(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    order = SimpleNamespace(
        order_id="late-entry",
        symbol="AAPL",
        side="buy",
        filled_qty=3,
        avg_price=101.0,
        price=101.0,
        filled_at=datetime.now(timezone.utc),
        trade_currency="CAD",
    )

    class LateFillExchange:
        async def get_position(self, symbol):
            assert symbol == "AAPL"
            return Position(
                symbol="AAPL",
                side="long",
                quantity=3,
                entry_price=101.0,
                current_price=102.0,
                instrument_currency="CAD",
            )

        async def get_order(self, order_id):
            assert order_id == "late-entry"
            return order

    orchestrator.exchange = LateFillExchange()
    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange,
        order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_per_trade=100),
    )
    orchestrator.trade_executor._pending_entries[order.order_id] = {
        "symbol": "AAPL",
        "side": "buy",
        "stop_price": 95.0,
        "take_profit": 110.0,
        "strategy_name": "test",
    }

    await orchestrator._sync_open_trade_after_entry_fill(order)

    trade = orchestrator.trade_store.get_trades(symbol="AAPL", status="open")
    assert len(trade) == 1
    assert trade[0]["quantity"] == 3
    assert trade[0]["entry_price"] == 101.0
    assert trade[0]["pnl_currency"] == "CAD"
    assert orchestrator.strategy.get_position("AAPL")["quantity"] == 3
    assert orchestrator.trade_executor.get_pending_entry(order.order_id) is None


@pytest.mark.asyncio
async def test_async_exit_fill_clears_strategy_when_dashboard_disabled(tmp_path):
    config = _dashboard_config(tmp_path)
    config.dashboard.enabled = False
    orchestrator = TradingOrchestrator(
        config=config,
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.strategy.track_position(
        "AAPL",
        "buy",
        100.0,
        110.0,
        95.0,
        datetime.now(timezone.utc),
        quantity=5,
    )
    orchestrator._pending_exit_reasons["AAPL"] = "target"

    class FlatExchange:
        async def get_position(self, symbol):
            return None

    orchestrator.exchange = FlatExchange()
    await orchestrator._sync_open_trade_after_exit_fill(
        SimpleNamespace(
            symbol="AAPL",
            side="sell",
            filled_qty=5,
            avg_price=105.0,
            price=105.0,
            filled_at=datetime.now(timezone.utc),
        )
    )

    assert orchestrator.strategy.get_position("AAPL") is None
    assert "AAPL" not in orchestrator._pending_exit_reasons


@pytest.mark.parametrize("exit_reason", ["stop_loss", "take_profit", "eod"])
@pytest.mark.asyncio
async def test_delayed_exit_fill_preserves_reason_until_projection(
    tmp_path,
    exit_reason,
):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.strategy.track_position(
        "AAPL",
        "buy",
        100.0,
        110.0,
        95.0,
        datetime.now(timezone.utc),
        quantity=5,
    )
    trade_id = "DU123:entry"
    row_id = orchestrator.trade_store.insert_trade(Trade(
        trade_id=trade_id,
        symbol="AAPL",
        side="buy",
        quantity=5,
        entry_price=100,
        entry_time=datetime.now(timezone.utc),
        pnl_currency="USD",
        strategy="test",
    ))
    orchestrator.trade_store.update_trade(
        row_id,
        account_id="DU123",
        status="open",
    )
    orchestrator._dashboard_symbol_trade_ids["AAPL"] = trade_id
    orchestrator._dashboard_trade_row_ids[trade_id] = row_id
    orchestrator._pending_exit_reasons["AAPL"] = exit_reason
    order = SimpleNamespace(
        order_id="late-close",
        symbol="AAPL",
        side="sell",
        quantity=5,
        filled_qty=5,
        avg_price=105.0,
        price=105.0,
        filled_at=datetime.now(timezone.utc),
        executions=[],
        execution_id=None,
        permanent_order_id=None,
        account_id="DU123",
        trade_currency="USD",
        commission=0.0,
        commission_currency=None,
        submitted_at=None,
        decision_at=None,
        benchmark_price=None,
        benchmark_valid=False,
    )

    class FlatExchange:
        async def get_position(self, symbol):
            return None

        async def get_order(self, order_id):
            return order

    orchestrator.exchange = FlatExchange()
    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange,
        order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_per_trade=100),
    )

    await orchestrator._sync_open_trade_after_exit_fill(order)

    projected = orchestrator.trade_store.get_trade_by_id(row_id)
    assert projected["status"] == "closed"
    assert projected["exit_reason"] == exit_reason
    assert "AAPL" not in orchestrator._pending_exit_reasons


@pytest.mark.asyncio
async def test_delayed_exit_fill_closes_trade_when_broker_position_snapshot_is_stale(
    tmp_path,
):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.strategy.track_position(
        "AAPL",
        "buy",
        100.0,
        110.0,
        95.0,
        datetime.now(timezone.utc),
        quantity=6,
    )
    row_id = orchestrator.trade_store.insert_trade(Trade(
        trade_id="DU123:entry",
        symbol="AAPL",
        side="buy",
        quantity=6,
        entry_price=100,
        entry_time=datetime.now(timezone.utc),
        pnl_currency="USD",
        strategy="test",
    ))
    orchestrator.trade_store.update_trade(row_id, account_id="DU123", status="open")
    orchestrator._pending_exit_reasons["AAPL"] = "stop_loss"
    order = SimpleNamespace(
        order_id="close",
        symbol="AAPL",
        side="sell",
        quantity=6,
        filled_qty=6,
        avg_price=99.0,
        price=99.0,
        filled_at=datetime.now(timezone.utc),
        executions=[],
        execution_id=None,
        permanent_order_id=None,
        account_id="DU123",
        trade_currency="USD",
        commission=0.0,
        commission_currency=None,
        submitted_at=None,
        decision_at=None,
        benchmark_price=None,
        benchmark_valid=False,
    )

    class StalePositionExchange:
        async def get_position(self, symbol):
            return SimpleNamespace(quantity=6, entry_price=100.0)

        async def get_order(self, order_id):
            return order

    orchestrator.exchange = StalePositionExchange()
    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange,
        order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_per_trade=100),
    )

    await orchestrator._sync_open_trade_after_exit_fill(order)

    projected = orchestrator.trade_store.get_trade_by_id(row_id)
    assert projected["status"] == "closed"
    assert projected["closed_quantity"] == 6
    assert orchestrator.strategy.get_position("AAPL") is None
    assert "AAPL" not in orchestrator._pending_exit_reasons


@pytest.mark.asyncio
async def test_partial_exit_fill_stays_open_when_broker_snapshot_is_temporarily_flat(
    tmp_path,
):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.strategy.track_position(
        "AAPL",
        "buy",
        100.0,
        110.0,
        95.0,
        datetime.now(timezone.utc),
        quantity=6,
    )
    row_id = orchestrator.trade_store.insert_trade(Trade(
        trade_id="DU123:entry",
        symbol="AAPL",
        side="buy",
        quantity=6,
        entry_price=100,
        entry_time=datetime.now(timezone.utc),
        pnl_currency="USD",
        strategy="test",
    ))
    orchestrator.trade_store.update_trade(row_id, account_id="DU123", status="open")
    orchestrator._pending_exit_reasons["AAPL"] = "stop_loss"
    order = SimpleNamespace(
        order_id="partial-close",
        symbol="AAPL",
        side="sell",
        quantity=6,
        filled_qty=2,
        avg_price=99.0,
        price=99.0,
        filled_at=datetime.now(timezone.utc),
        executions=[],
        execution_id=None,
        permanent_order_id=None,
        account_id="DU123",
        trade_currency="USD",
        commission=0.0,
        commission_currency=None,
        submitted_at=None,
        decision_at=None,
        benchmark_price=None,
        benchmark_valid=False,
    )

    class TemporarilyFlatExchange:
        async def get_position(self, symbol):
            return None

        async def get_order(self, order_id):
            return order

    orchestrator.exchange = TemporarilyFlatExchange()
    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange,
        order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_per_trade=100),
    )

    await orchestrator._sync_open_trade_after_exit_fill(order)

    projected = orchestrator.trade_store.get_trade_by_id(row_id)
    assert projected["status"] == "open"
    assert projected["quantity"] == 4
    assert projected["closed_quantity"] == 2
    assert orchestrator.strategy.get_position("AAPL")["quantity"] == 4
    assert orchestrator._pending_exit_reasons["AAPL"] == "stop_loss"

    order.filled_qty = 4
    order.avg_price = 98.5
    await orchestrator._sync_open_trade_after_exit_fill(order)

    projected = orchestrator.trade_store.get_trade_by_id(row_id)
    assert projected["status"] == "open"
    assert projected["quantity"] == 2
    assert projected["closed_quantity"] == 4
    assert orchestrator.strategy.get_position("AAPL")["quantity"] == 2


@pytest.mark.asyncio
async def test_accepted_zero_fill_close_retains_pending_exit_reason(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    position = {
        "entry_price": 100.0,
        "side": "buy",
        "quantity": 2,
    }

    class AcceptedClose:
        async def _close_position(self, symbol, exit_reason=None):
            assert exit_reason == "stop_loss"
            return SimpleNamespace(
                success=False,
                order_id="accepted-close",
                reason="Close order not filled (status=SUBMITTED)",
            )

    orchestrator.trade_executor = AcceptedClose()
    await orchestrator._close_position_with_notification(
        "AAPL",
        position,
        95.0,
        "stop_loss",
    )

    assert orchestrator._pending_exit_reasons["AAPL"] == "stop_loss"


@pytest.mark.asyncio
async def test_restart_replays_entry_and_partial_then_full_close(tmp_path):
    now = datetime.now(timezone.utc)
    entry = {
        "execution_id": "entry-1",
        "broker_order_id": "entry-order",
        "account_id": "DU123",
        "symbol": "AAPL",
        "side": "buy",
        "quantity": 10,
        "price": 100,
        "filled_at": now.isoformat(),
        "trade_currency": "USD",
        "order_metadata": {
            "strategy_name": "test",
            "stop_price": 95,
            "take_profit": 110,
        },
    }
    partial = {
        "execution_id": "close-1",
        "broker_order_id": "close-order",
        "account_id": "DU123",
        "symbol": "AAPL",
        "side": "sell",
        "quantity": 4,
        "price": 108,
        "filled_at": (now + timedelta(seconds=1)).isoformat(),
        "trade_currency": "USD",
        "order_metadata": {"exit_reason": "take_profit"},
    }
    final = {
        "execution_id": "close-2",
        "broker_order_id": "close-order",
        "account_id": "DU123",
        "symbol": "AAPL",
        "side": "sell",
        "quantity": 6,
        "price": 109,
        "filled_at": (now + timedelta(seconds=2)).isoformat(),
        "trade_currency": "USD",
        "order_metadata": {"exit_reason": "take_profit"},
    }

    async def recover(executions):
        instance = TradingOrchestrator(
            config=_dashboard_config(tmp_path),
            ruleset=_ruleset(),
            market_scheduler=_scheduler(),
            testing_mode=True,
        )
        instance.exchange = SimpleNamespace(
            list_durable_executions=lambda: executions
        )
        instance.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
        instance.trade_executor = TradeExecutor(
            exchange=instance.exchange,
            order_manager=SimpleNamespace(),
            position_sizer=PositionSizer(risk_per_trade=100),
        )
        await instance._recover_durable_lifecycle_projections()
        return instance

    after_entry = await recover([entry])
    entry_trade = after_entry.trade_store.get_trades(symbol="AAPL")[0]
    assert entry_trade["quantity"] == 10
    assert after_entry.strategy.get_position("AAPL")["quantity"] == 10
    assert after_entry.trade_executor.get_open_trades()["AAPL"].position_size == 10
    after_entry.trade_store.close()
    after_entry.dashboard_store.close()
    after_entry.dashboard_outbox_store.close()
    after_entry.dashboard_price_store.close()

    after_partial = await recover([entry, partial])
    partial_trade = after_partial.trade_store.get_trades(symbol="AAPL")[0]
    assert partial_trade["status"] == "open"
    assert partial_trade["quantity"] == 6
    assert partial_trade["closed_quantity"] == 4
    assert after_partial.strategy.get_position("AAPL")["quantity"] == 6
    after_partial.trade_store.close()
    after_partial.dashboard_store.close()
    after_partial.dashboard_outbox_store.close()
    after_partial.dashboard_price_store.close()

    after_full = await recover([entry, partial, final])
    closed_trade = after_full.trade_store.get_trades(symbol="AAPL")[0]
    assert closed_trade["status"] == "closed"
    assert closed_trade["quantity"] == 10
    assert closed_trade["closed_quantity"] == 10
    assert closed_trade["exit_reason"] == "take_profit"
    assert after_full.strategy.get_position("AAPL") is None
    assert after_full.trade_executor.get_open_trades() == {}

    await after_full._recover_durable_lifecycle_projections()
    rerun_trade = after_full.trade_store.get_trades(symbol="AAPL")[0]
    assert rerun_trade["closed_quantity"] == 10


@pytest.mark.asyncio
async def test_restart_orders_mixed_offset_execution_timestamps_by_instant(
    tmp_path,
):
    executions = [
        {
            "execution_id": "entry-offset",
            "broker_order_id": "entry-offset-order",
            "account_id": "DU123",
            "symbol": "AAPL",
            "side": "buy",
            "quantity": 1,
            "price": 100,
            # 2026-01-01 22:30 UTC
            "filled_at": "2026-01-02T00:30:00+02:00",
            "trade_currency": "USD",
            "order_metadata": {"strategy_stop_price": 95},
        },
        {
            "execution_id": "close-offset",
            "broker_order_id": "close-offset-order",
            "account_id": "DU123",
            "symbol": "AAPL",
            "side": "sell",
            "quantity": 1,
            "price": 101,
            # Lexically earlier date, but later instant.
            "filled_at": "2026-01-01T23:00:00+00:00",
            "trade_currency": "USD",
            "order_metadata": {"exit_reason": "eod"},
        },
    ]
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    orchestrator.exchange = SimpleNamespace(
        list_durable_executions=lambda: executions
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange,
        order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_per_trade=100),
    )

    await orchestrator._recover_durable_lifecycle_projections()

    trade = orchestrator.trade_store.get_trades(symbol="AAPL")[0]
    assert trade["status"] == "closed"
    assert trade["exit_reason"] == "eod"


@pytest.mark.asyncio
async def test_restart_ignores_durable_executions_from_other_accounts(tmp_path):
    execution = {
        "execution_id": "foreign-entry",
        "broker_order_id": "foreign-order",
        "account_id": "OTHER",
        "symbol": "AAPL",
        "side": "buy",
        "quantity": 10,
        "price": 100,
        "filled_at": datetime.now(timezone.utc).isoformat(),
        "trade_currency": "USD",
        "order_metadata": {"strategy_stop_price": 95},
    }
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    orchestrator.exchange = SimpleNamespace(
        list_durable_executions=lambda: [execution]
    )
    orchestrator.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    orchestrator.trade_executor = TradeExecutor(
        exchange=orchestrator.exchange,
        order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_per_trade=100),
    )

    await orchestrator._recover_durable_lifecycle_projections()

    assert orchestrator.trade_store.get_trades() == []
    assert orchestrator.strategy.get_position("AAPL") is None
    assert orchestrator.trade_executor.get_open_trades() == {}


@pytest.mark.asyncio
async def test_trade_executor_blocks_duplicate_pending_entry_and_close():
    executor = TradeExecutor(
        exchange=SimpleNamespace(),
        order_manager=SimpleNamespace(),
        position_sizer=PositionSizer(risk_per_trade=100),
    )
    executor._pending_entries["entry-1"] = {
        "symbol": "AAPL",
        "side": "buy",
        "stop_price": 95.0,
        "take_profit": 110.0,
        "strategy_name": "test",
    }

    duplicate_entry = await executor.execute_signal(
        "AAPL",
        1,
        entry_price=100.0,
        stop_price=95.0,
    )
    executor._pending_closes["AAPL"] = "close-1"
    duplicate_close = await executor.execute_signal(
        "AAPL",
        0,
        entry_price=100.0,
        stop_price=95.0,
    )

    assert not duplicate_entry.success
    assert duplicate_entry.order_id == "entry-1"
    assert "already pending" in duplicate_entry.reason
    assert not duplicate_close.success
    assert duplicate_close.order_id == "close-1"


@pytest.mark.asyncio
async def test_position_open_to_flat_retries_after_enqueue_failure(tmp_path, monkeypatch):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()
    orchestrator.exchange.partial_fill_probability = 0.0
    await orchestrator.exchange.set_price("AAPL", 100.0)
    await orchestrator.exchange.submit_order("AAPL", "buy", 1, "market", price=100.0)
    await orchestrator._persist_dashboard_account_and_positions(reason="poll")

    await orchestrator.exchange.submit_order("AAPL", "sell", 1, "market", price=100.0)
    original_enqueue = orchestrator.dashboard_outbox_store.enqueue_event
    failed = False

    def fail_flat_once(event):
        nonlocal failed
        if event.aggregate_type == "position" and event.payload["quantity"] == 0 and not failed:
            failed = True
            raise sqlite3.OperationalError("simulated enqueue failure")
        return original_enqueue(event)

    import sqlite3
    monkeypatch.setattr(orchestrator.dashboard_outbox_store, "enqueue_event", fail_flat_once)
    await orchestrator._persist_dashboard_account_and_positions(reason="poll")
    assert orchestrator.dashboard_store.position_needs_publication("DU123:AAPL")
    assert orchestrator.dashboard_outbox_store.get_event("position:DU123:AAPL")["payload"]["quantity"] == 1

    await orchestrator._persist_dashboard_account_and_positions(reason="poll")
    position_event = orchestrator.dashboard_outbox_store.get_event("position:DU123:AAPL")
    assert position_event["payload"]["quantity"] == 0
    assert not orchestrator.dashboard_store.position_needs_publication("DU123:AAPL")


def test_execution_metric_recovery_repairs_crash_boundary(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    from vibe.trading_bot.storage.dashboard_store import OrderEvent

    now = datetime.now(timezone.utc)
    orchestrator.dashboard_store.upsert_order_event(OrderEvent(
        event_id="EXECUTION:crash",
        execution_id="crash",
        account_id="DU123",
        broker="interactive_brokers",
        broker_order_id="1001",
        event_type="ORDER_FILLED",
        symbol="AAPL",
        side="buy",
        quantity=2,
        price=100.1,
        benchmark_type="executable_quote",
        benchmark_price=100.0,
        submitted_at=now - timedelta(milliseconds=50),
        filled_at=now,
        slippage_amount=0.1,
        slippage_bps=10.0,
        slippage_version=2,
        slippage_valid=True,
        occurred_at=now,
    ))

    orchestrator._recover_durable_execution_projections()
    orchestrator._recover_durable_execution_projections()

    metrics = orchestrator.operational_metrics_store.get_metrics(metric_type="trade")
    assert {item["metric_name"] for item in metrics} == {
        "actual_fill_price",
        "fill_quantity",
        "expected_fill_price",
        "slippage",
        "slippage_bps",
        "latency_ms",
    }
    assert len(metrics) == 6


def test_corrected_fill_retracts_superseded_fee_until_replacement_report(tmp_path, monkeypatch):
    config = _dashboard_config(tmp_path)
    config.broker.ib_account_id = "DU-SYNTHETIC"
    bot = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    execution = _synthetic_ib_execution("test.buy.01.01")
    bot.exchange = SimpleNamespace(list_durable_executions=lambda: [execution])
    metrics = bot.operational_metrics_store
    outbox = bot.dashboard_outbox_store
    event_id = "metric:test.buy.01.01:commission"
    execution.update(execution_revision=1, commission=None, commission_currency=None)
    bot._ingest_durable_ib_execution(execution, strict=True)
    assert outbox.get_event(event_id) is None
    execution.update(commission=0.11, commission_currency="USD")
    bot._ingest_durable_ib_execution(execution, strict=True)
    original = outbox.get_event(event_id)

    execution.update(execution_revision=2, price=99.95, commission=None, commission_currency=None)
    enqueue = outbox.enqueue_event

    def interrupt_fee(event):
        if event.event_id == event_id:
            raise OSError("interrupted fee publication")
        return enqueue(event)

    with monkeypatch.context() as faults:
        faults.setattr(outbox, "enqueue_event", interrupt_fee)
        with pytest.raises(OSError, match="interrupted fee publication"):
            bot._ingest_durable_ib_execution(execution, strict=True)
    assert metrics.aggregate_metrics("trade", "commission") is None
    pending = next(e for e in metrics.iter_publish_events() if e.event_id == event_id)
    assert pending.payload["metric_name"] == "commission_pending"
    assert pending.payload["metric_value"] == 1
    bot._recover_durable_execution_projections(strict=True)
    bot._recover_durable_execution_projections(strict=True)
    previous, current = outbox.get_event_successors(event_id)
    assert previous["status"] == "superseded" and previous["payload"] == original["payload"]
    assert current["payload"] == pending.payload
    assert current["publication_version"] > original["publication_version"]

    execution.update(commission=0.0, commission_currency="USD")
    bot._ingest_durable_ib_execution(execution, strict=True)
    assert metrics.aggregate_metrics("trade", "commission") == 0.0
    assert not metrics.get_metrics(metric_name="commission_pending")
    settled = outbox.get_event(event_id)
    assert settled["payload"]["metric_name"] == "commission"
    assert settled["payload"]["metric_value"] == 0.0
    assert settled["publication_version"] > current["publication_version"]


@pytest.mark.asyncio
async def test_submit_canonicalizes_callback_revisions_before_trade_and_notification_projection(tmp_path):
    now = datetime(2026, 7, 20, 14, 35, tzinfo=timezone.utc)
    order_id = "sl:entry"
    original = _synthetic_ib_execution("test.buy.01.01")
    original.update(broker_order_id="41", permanent_order_id="9001", order_identity=order_id, commission=0.11)
    correction = {
        **original, "execution_id": "test.buy.01.02", "price": 99.95,
        "commission": 0.17,
    }

    class CallbackBroker:
        def __init__(self):
            self.listener = None
            self.rows = [original, correction]
            self.ib = SimpleNamespace(managedAccounts=lambda: ["DU-SYNTHETIC"])
            self.account_id = None
            self.submitted = None

        def add_execution_listener(self, listener):
            self.listener = listener

        def list_durable_executions(self):
            return list(self.rows)

        async def submit_order(self, order):
            self.submitted = replace(
                order, broker_order_id="41", order_identity=order_id,
                permanent_order_id="9001", account_id="DU-SYNTHETIC",
            )
            return "41"

        def get_submitted_order(self, broker_order_id):
            return self.submitted

        async def wait_for_fill(self, broker_order_id, timeout_seconds=60):
            self.listener(original)
            self.listener(correction)
            return FillEvent(
                broker_order_id="41", symbol="AAPL", side="buy", quantity=4,
                avg_fill_price=99.975, expected_price=99.95,
                submitted_at=now - timedelta(seconds=1), filled_at=now,
                commission=0.11, execution_id=original["execution_id"],
                permanent_order_id="9001", account_id="DU-SYNTHETIC",
                instrument_currency="USD", commission_currency="USD",
                executions=(original, {**correction, "commission": None}),
            )

    config = _dashboard_config(tmp_path)
    config.broker.broker_type = "interactive_brokers"
    config.broker.ib_account_id = None
    broker = CallbackBroker()
    engine = InteractiveBrokersExecutionEngine(broker)
    bot = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    bot.exchange = engine
    bot.strategy = ORBStrategy(ORBStrategyConfig(name="test"))
    engine.add_execution_listener(bot._ingest_durable_ib_execution)

    response = await engine.submit_order(
        "AAPL", "buy", 2, "limit", limit_price=99.95,
    )
    order = await engine.get_order(response.order_id)
    broker.listener(original)

    assert response.filled_qty == 2
    assert order.filled_qty == 2
    assert order.avg_price == pytest.approx(99.95)
    assert order.commission == pytest.approx(0.17)
    assert [item["execution_id"] for item in order.executions] == ["test.buy.01.01"]
    assert order.executions[0]["execution_revision"] == 2
    assert bot.dashboard_store.get_row(
        "order_events", "event_id", "EXECUTION:test.buy.01.01",
    )["commission"] == pytest.approx(0.17)

    trade_id = await bot._persist_dashboard_trade_entry(
        symbol="AAPL", order_id=order_id, signal_value=1, quantity=2,
        entry_price=99.95, entry_time=now,
    )
    trade = bot.trade_store.get_trades(account_id="DU123", status="open")[0]
    event = bot.dashboard_store.get_row(
        "order_events", "event_id", "EXECUTION:test.buy.01.01",
    )
    assert trade["quantity"] == 2
    assert trade["entry_price"] == pytest.approx(99.95)
    assert trade_id and event["trade_id"] == trade_id
    assert event["commission"] == pytest.approx(0.17)
    _close_driver_stores(bot)


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [
    "missing", "blank", "unverified", "azure", "foreign", "broker_conflict", "order_conflict",
])
async def test_ib_projection_requires_execution_owner_before_any_write(tmp_path, fault):
    fill = _projection_fill(1, "buy", 2, 100, "sl:entry")
    if fault == "missing":
        fill.pop("account_id")
    elif fault == "blank":
        fill["account_id"] = "  "
    elif fault == "foreign":
        fill["account_id"] = "DU-OTHER"
    bot = _projection_bot(
        tmp_path, [fill], configured=None if fault in ("unverified", "azure") else "DU-SYNTHETIC",
    )
    if fault == "unverified":
        bot.exchange.broker.ib = None
    if fault == "azure":
        bot.azure_runtime = SimpleNamespace()
    if fault == "broker_conflict":
        bot.exchange.broker.account_id = "DU-OTHER"
    if fault == "order_conflict":
        fill["order_metadata"]["account_id"] = "DU-OTHER"
    bot.exchange._on_broker_execution(fill)
    bot._recover_durable_execution_projections()
    assert bot.dashboard_store.get_row("order_events", "event_id", f"EXECUTION:{fill['execution_id']}") is None
    assert bot.operational_metrics_store.get_metrics(metric_type="trade") == []
    assert bot._resolved_dashboard_account_id is None
    assert bot._execution_projection_failures == (set() if fault == "foreign" else {fill["execution_id"]})
    if fault == "foreign":
        await bot._recover_durable_lifecycle_projections()
    else:
        with pytest.raises(RuntimeError, match="account"):
            await bot._recover_durable_lifecycle_projections()
    with pytest.raises(RuntimeError, match="account|matching durable"):
        await bot._on_order_filled("sl:entry")
    assert await bot._persist_dashboard_trade_entry(
        symbol="AAPL", order_id="sl:entry", signal_value=1, quantity=2, entry_price=100,
        entry_time=datetime.fromisoformat(fill["filled_at"]),
    ) is None
    assert bot.trade_store.get_trades() == []
    assert bot.trade_executor.get_open_trades() == {}
    assert bot.strategy.get_position("AAPL") is None
    assert bot.dashboard_outbox_store.count_by_status("pending") == 0
    _close_driver_stores(bot)


@pytest.mark.asyncio
async def test_ib_projection_late_entry_reprices_once_on_restart(tmp_path):
    original = _projection_fill(1, "buy", 2, 100, "sl:entry")
    rows = [original]
    bot = _projection_bot(tmp_path, rows, configured=None)
    bot.exchange._on_broker_execution(original)
    assert bot._resolved_dashboard_account_id == "DU-SYNTHETIC"
    trade_id = await bot._persist_dashboard_trade_entry(
        symbol="AAPL", order_id="sl:entry", signal_value=1, quantity=2, entry_price=100,
        entry_time=datetime.fromisoformat(original["filled_at"]),
    )
    assert trade_id == "DU123:sl:entry"
    _close_driver_stores(bot)

    rows.append({**original, "execution_id": "test.fill.01.02", "price": 99.95})
    restarted = _projection_bot(tmp_path, rows, configured=None)
    await restarted._recover_durable_lifecycle_projections()
    trade, = restarted.trade_store.get_trades()
    assert trade["trade_id"] == trade_id and trade["quantity"] == 2
    assert trade["entry_price"] == pytest.approx(99.95)
    assert restarted.strategy.get_position("AAPL")["entry_price"] == pytest.approx(99.95)
    await restarted._recover_durable_lifecycle_projections()
    assert restarted.trade_store.get_trades() == [trade]
    assert restarted.trade_executor.risk_manager._open_positions == 1
    _close_driver_stores(restarted)


@pytest.mark.asyncio
async def test_ib_correction_recovers_interrupted_trade_publication_on_cold_start(tmp_path, monkeypatch):
    entry = _projection_fill(1, "buy", 2, 100, "sl:entry")
    rows = [entry, _projection_fill(2, "sell", 2, 101, "sl:exit")]
    bot = _projection_bot(tmp_path, rows)
    await bot._recover_durable_lifecycle_projections()
    original, = bot.trade_store.get_trades()
    trade_id = original["trade_id"]
    event_id = f"trade:{trade_id}"
    bot._enqueue_trade_row(trade_id, original["exit_time"])
    previous = bot.dashboard_outbox_store.get_event(event_id)
    assert previous["payload"]["pnl"] == 2

    rows.append({**entry, "execution_id": "test.fill.01.02", "price": 99.95})
    enqueue = bot.dashboard_outbox_store.enqueue_event

    def interrupt(event):
        if event.event_id == event_id:
            raise OSError("synthetic trade outbox failure")
        return enqueue(event)

    with monkeypatch.context() as faults:
        faults.setattr(bot.dashboard_outbox_store, "enqueue_event", interrupt)
        bot.exchange._on_broker_execution(rows[-1])
    corrected, = bot.trade_store.get_trades()
    assert corrected["pnl"] == pytest.approx(2.10)
    assert bot.dashboard_outbox_store.get_event(event_id) == previous
    _close_driver_stores(bot)

    restarted = _projection_bot(tmp_path, rows)
    restarted.azure_runtime = SimpleNamespace()
    restarted.config.dashboard.remote_provider = "supabase"
    restarted.config.dashboard.supabase_url = "https://example.supabase.co"
    restarted.config.dashboard.supabase_service_key = "synthetic"
    monkeypatch.setattr(RemoteDataPublisher, "start", AsyncMock())
    restarted._recover_durable_execution_projections(strict=True)
    await restarted._recover_durable_lifecycle_projections()
    await restarted._start_dashboard_publisher()
    successor = restarted.dashboard_outbox_store.get_event(event_id)
    assert successor["publication_version"] == previous["publication_version"] + 1
    assert successor["payload"]["pnl"] == pytest.approx(2.10)
    assert successor["payload"]["quantity"] == 2
    assert restarted.trade_store.get_trades() == [corrected]
    _close_driver_stores(restarted)


@pytest.mark.asyncio
async def test_ib_projection_without_dashboard_requires_owner_and_ignores_fee_only_revision(tmp_path):
    first = _projection_fill(1, "buy", 2, 100, "sl:entry")
    first["filled_at"] = datetime(2026, 7, 20, 14, 35)
    rows = [first]
    bot = _projection_bot(tmp_path, rows, configured=None, reporting=False)
    await bot._recover_durable_lifecycle_projections()
    original, = bot.trade_store.get_trades()
    assert original["account_id"] == "DU-SYNTHETIC"
    bot._ingest_durable_ib_execution({**first, "account_id": None})
    assert bot._execution_projection_failures == {first["execution_id"]}
    bot._ingest_durable_ib_execution({**first, "execution_id": "test.fill.01.02", "commission": 1.1})
    assert bot._execution_projection_failures == set()
    assert bot.trade_store.get_trades() == [original]
    bot._ingest_durable_ib_execution({**first, "execution_id": "test.fill.01.03", "price": 99.95})
    assert bot.trade_store.get_trades()[0]["entry_price"] == pytest.approx(99.95)
    bot.trade_store.close()


@pytest.mark.asyncio
async def test_ib_projection_recovery_never_infers_ownership_from_stored_event(tmp_path):
    entry = _projection_fill(1, "buy", 2, 100, "sl:entry")
    bot = _projection_bot(tmp_path, [entry])
    bot._ingest_durable_ib_execution(entry, strict=True)
    bot.operational_metrics_store.record_metric = Mock()
    entry.pop("account_id")
    bot._recover_durable_execution_projections()
    bot.operational_metrics_store.record_metric.assert_not_called()
    entry["account_id"] = "DU-SYNTHETIC"
    bot.config.dashboard.account_id = "new-report"
    with pytest.raises(RuntimeError, match="reporting identity"):
        bot._recover_durable_execution_projections(strict=True)
    bot.exchange = SimpleNamespace()
    with pytest.raises(RuntimeError, match="journal"):
        bot._ib_order_executions("sl:entry", "AAPL")
    _close_driver_stores(bot)


@pytest.mark.asyncio
async def test_ib_projection_live_close_and_late_callback_use_canonical_fills(tmp_path):
    entry = _projection_fill(1, "buy", 2, 100, "sl:entry")
    rows = [entry]
    bot = _projection_bot(tmp_path, rows)
    await bot._recover_durable_lifecycle_projections()
    rows.append({**entry, "execution_id": "test.fill.01.02", "price": 99.95})
    bot.exchange._on_broker_execution(rows[-1])
    assert bot.strategy.get_position("AAPL")["entry_price"] == pytest.approx(99.95)
    assert bot.trade_executor.get_open_trades()["AAPL"].avg_price == pytest.approx(99.95)

    for index in (2, 3):
        fill = _projection_fill(index, "sell", 1, 101, "sl:exit")
        rows.append(fill)
        bot.exchange._on_broker_execution(fill)
        await bot._persist_dashboard_trade_exit(
            symbol="AAPL", order_id="sl:exit", exit_price=101, exit_reason="eod",
            exit_time=datetime.fromisoformat(fill["filled_at"]), filled_quantity=index - 1,
            remaining_quantity=3 - index,
        )
    closed, = bot.trade_store.get_trades(status="closed")
    assert closed["pnl"] == pytest.approx(2.10)
    revised = {**fill, "execution_id": "test.fill.03.02", "price": 102}
    rows.append(revised)
    bot.exchange._on_broker_execution(revised)
    corrected, = bot.trade_store.get_trades()
    assert corrected["id"] == closed["id"] and corrected["quantity"] == 2
    assert corrected["pnl"] == pytest.approx(3.10)
    assert bot.trade_store.get_exit_projection("sl:exit")["applied_notional"] == 203
    trade_event = bot.dashboard_outbox_store.get_event(f"trade:{closed['trade_id']}")
    assert trade_event["payload"]["pnl"] == pytest.approx(3.10)
    bot.exchange._on_broker_execution(fill)  # stale .01
    bot.exchange._on_broker_execution({**revised, "commission": 0.21})
    bot._recover_durable_execution_projections(strict=True)
    await bot._recover_durable_lifecycle_projections()
    assert bot.trade_store.get_trades() == [corrected]
    assert bot._execution_projection_failures == set()
    assert bot.strategy.get_position("AAPL") is None
    assert bot.trade_executor.risk_manager._open_positions == 0
    _close_driver_stores(bot)


@pytest.mark.asyncio
@pytest.mark.parametrize("entry_side,sign", [("buy", 1), ("sell", -1)])
async def test_ib_projection_late_partial_and_closed_corrections(tmp_path, entry_side, sign):
    exit_side = "sell" if entry_side == "buy" else "buy"
    first = _projection_fill(1, entry_side, 2, 100, "sl:entry")
    partial = _projection_fill(3, exit_side, 1, 105, "sl:exit")
    rows = [first, _projection_fill(2, entry_side, 2, 102, "sl:entry"), partial]
    bot = _projection_bot(tmp_path, rows)
    await bot._recover_durable_lifecycle_projections()
    before, = bot.trade_store.get_trades()
    assert before["quantity"] == 3 and before["pnl"] == pytest.approx(sign * 4)
    rows.append({**partial, "execution_id": "test.fill.03.02", "price": 106})
    await bot._recover_durable_lifecycle_projections()
    updated, = bot.trade_store.get_trades()
    assert updated["quantity"] == 3 and updated["closed_quantity"] == 1
    assert updated["pnl"] == pytest.approx(sign * 5)
    assert bot.trade_store.get_exit_projection("sl:exit")["applied_notional"] == 106
    rows.extend([
        _projection_fill(4, exit_side, 2, 107, "sl:exit"),
        _projection_fill(5, exit_side, 1, 108, "sl:final"),
        _projection_fill(6, entry_side, 1, 120, "sl:next"),
    ])
    await bot._recover_durable_lifecycle_projections()
    _close_driver_stores(bot)

    rows.extend([
        {**first, "execution_id": "test.fill.01.02", "price": 99},
        {**partial, "execution_id": "test.fill.03.03", "price": 110},
    ])
    restarted = _projection_bot(tmp_path, rows)
    await restarted._recover_durable_lifecycle_projections()
    closed, = restarted.trade_store.get_trades(status="closed")
    assert closed["id"] == before["id"] and closed["trade_id"] == before["trade_id"]
    assert closed["quantity"] == closed["closed_quantity"] == 4
    assert closed["entry_price"] == pytest.approx(100.5)
    assert closed["exit_price"] == pytest.approx(108)
    assert closed["pnl"] == pytest.approx(sign * 30)
    assert closed["pnl_pct"] == pytest.approx(sign * 7.5 / 100.5 * 100)
    assert closed["broker_order_id"] == "sl:final" and closed["exit_reason"] == "eod"
    progress = restarted.trade_store.get_exit_projection("sl:exit")
    assert progress["applied_quantity"] == 3 and progress["applied_notional"] == 324
    current, = restarted.trade_store.get_trades(status="open")
    assert current["entry_price"] == 120 and current["quantity"] == 1
    assert restarted._dashboard_order_trade_ids["sl:exit"] == closed["trade_id"]
    await restarted._recover_durable_lifecycle_projections()
    assert restarted.trade_store.get_trades(status="closed") == [closed]
    assert restarted.trade_store.get_exit_projection("sl:exit") == progress
    _close_driver_stores(restarted)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    {"quantity": 3}, {"side": "sell"}, {"order_identity": "sl:other"}, {"symbol": "MSFT"},
    {"account_id": "DU-OTHER"}, {"trade_currency": "CAD"}, {"permanent_order_id": "987"},
    {"filled_at": "2026-07-21T14:35:00+00:00"}, {"execution_id": "test.fill.01.01"},
    {"price": float("nan")},
])
async def test_ib_projection_rejects_unsafe_correction_without_mutation(tmp_path, change):
    original = _projection_fill(1, "buy", 2, 100, "sl:entry")
    rows = [original]
    bot = _projection_bot(tmp_path, rows)
    await bot._recover_durable_lifecycle_projections()
    before = bot.trade_store.get_trades()
    rows.append({**original, "execution_id": "test.fill.01.02", "price": 99, **change})
    if "account_id" in change:
        bot.config.broker.ib_account_id = bot.exchange.broker.account_id = change["account_id"]
    with pytest.raises(RuntimeError, match="conflict|correction|Invalid IB execution"):
        await bot._recover_durable_lifecycle_projections()
    assert bot.trade_store.get_trades() == before
    _close_driver_stores(bot)


@pytest.mark.asyncio
@pytest.mark.parametrize("index,damage,reason", [
    (2, "UPDATE trades SET account_id = 'other'", "reporting identity"),
    (2, "UPDATE trades SET exit_price = NULL", "Missing exit price"),
    (2, "UPDATE trades SET exit_price = 111", "aggregate economics"),
    (2, "DELETE FROM trade_lifecycle_projections", "Missing close watermark"),
    (2, "UPDATE trade_lifecycle_projections SET applied_notional = 10", "aggregate economics"),
    (2, "DELETE FROM execution_lifecycle_watermarks WHERE action = 'exit'", "legacy aggregate close"),
    (1, "DELETE FROM execution_lifecycle_watermarks WHERE action = 'entry'", "Unmatched IB correction"),
    (2, "DELETE FROM execution_lifecycle_watermarks WHERE action = 'exit'; "
        "DELETE FROM trade_lifecycle_projections", "legacy close"),
])
async def test_ib_projection_rejects_unproven_closed_correction(tmp_path, index, damage, reason):
    exit_fill = _projection_fill(2, "sell", 2, 101, "sl:exit")
    rows = [_projection_fill(1, "buy", 2, 100, "sl:entry"), exit_fill]
    bot = _projection_bot(tmp_path, rows)
    await bot._recover_durable_lifecycle_projections()
    with closing_connection(sqlite3.connect(tmp_path / "trades.db")) as db:
        db.executescript(damage)
    before = bot.trade_store.get_trades()
    progress = bot.trade_store.get_exit_projection("sl:exit")
    rows.append({**rows[index - 1], "execution_id": f"test.fill.{index:02d}.02", "price": 103})
    with pytest.raises(RuntimeError, match=reason):
        await bot._recover_durable_lifecycle_projections()
    assert bot.trade_store.get_trades() == before
    assert bot.trade_store.get_exit_projection("sl:exit") == progress
    _close_driver_stores(bot)


@pytest.mark.asyncio
async def test_ib_projection_rejects_correction_across_intervening_partial_exit(tmp_path):
    entry = _projection_fill(1, "buy", 2, 100, "sl:entry")
    rows = [entry, _projection_fill(2, "sell", 1, 102, "sl:exit"),
            _projection_fill(3, "buy", 1, 103, "sl:retry")]
    bot = _projection_bot(tmp_path, rows)
    await bot._recover_durable_lifecycle_projections()
    before = bot.trade_store.get_trades()
    rows.append({**entry, "execution_id": "test.fill.01.02", "price": 99})
    with pytest.raises(RuntimeError, match="intervening exit"):
        await bot._recover_durable_lifecycle_projections()
    assert bot.trade_store.get_trades() == before
    _close_driver_stores(bot)


@pytest.mark.asyncio
async def test_ib_projection_shared_reporting_label_never_combines_broker_accounts(tmp_path):
    rows = [_projection_fill(1, "buy", 2, 100, "sl:entry")]
    bot = _projection_bot(tmp_path, rows)
    await bot._recover_durable_lifecycle_projections()
    before = bot.trade_store.get_trades()
    _close_driver_stores(bot)
    rows.append({**_projection_fill(2, "buy", 3, 110, "sl:other"), "account_id": "DU-OTHER"})
    restarted = _projection_bot(tmp_path, rows, configured="DU-OTHER")
    with pytest.raises(RuntimeError, match="broker account"):
        await restarted._recover_durable_lifecycle_projections()
    assert restarted.trade_store.get_trades() == before
    assert not restarted.trade_store.has_execution_lifecycle_projection(rows[-1]["execution_id"])
    _close_driver_stores(restarted)


@pytest.mark.asyncio
async def test_ib_projection_migrates_id_only_watermark_but_refuses_unproven_correction(tmp_path):
    entry = _projection_fill(1, "buy", 2, 100, "sl:entry")
    rows = [entry]
    with closing_connection(sqlite3.connect(tmp_path / "trades.db")) as db:
        db.execute("""CREATE TABLE execution_lifecycle_watermarks (
            execution_id TEXT PRIMARY KEY, action TEXT NOT NULL, trade_id TEXT NOT NULL,
            trade_row_id INTEGER NOT NULL, applied_at TEXT NOT NULL)""")
    bot = _projection_bot(tmp_path, rows)
    bot.trade_store.apply_entry_execution_projection(
        execution_id=entry["execution_id"], broker_order_id="sl:entry", account_id="DU123",
        symbol="AAPL", side="buy", quantity=2, price=100, entry_time=datetime.fromisoformat(entry["filled_at"]),
        pnl_currency="USD", strategy="test",
    )
    before = bot.trade_store.get_trades()
    await bot._recover_durable_lifecycle_projections()
    rows.append({**entry, "execution_id": "test.fill.01.02", "price": 99.95})
    with pytest.raises(RuntimeError, match="original fill economics"):
        await bot._recover_durable_lifecycle_projections()
    assert bot.trade_store.get_trades() == before
    _close_driver_stores(bot)


@pytest.mark.asyncio
async def test_ib_projection_rolls_back_repricing_before_retry(tmp_path):
    exit_fill = _projection_fill(2, "sell", 2, 101, "sl:exit")
    rows = [_projection_fill(1, "buy", 2, 100, "sl:entry"), exit_fill]
    bot = _projection_bot(tmp_path, rows)
    await bot._recover_durable_lifecycle_projections()
    before = bot.trade_store.get_trades()
    progress = bot.trade_store.get_exit_projection("sl:exit")
    rows.append({**exit_fill, "execution_id": "test.fill.02.02", "price": 102})
    with closing_connection(sqlite3.connect(tmp_path / "trades.db")) as db:
        db.execute("""CREATE TRIGGER interrupt BEFORE UPDATE ON execution_lifecycle_watermarks
                      BEGIN SELECT RAISE(ABORT, 'interrupted correction'); END""")
        with pytest.raises(sqlite3.IntegrityError, match="interrupted correction"):
            await bot._recover_durable_lifecycle_projections()
        assert bot.trade_store.get_trades() == before
        assert bot.trade_store.get_exit_projection("sl:exit") == progress
        db.execute("DROP TRIGGER interrupt")
    await bot._recover_durable_lifecycle_projections()
    assert bot.trade_store.get_trades()[0]["pnl"] == pytest.approx(4)
    assert bot.trade_store.get_exit_projection("sl:exit")["applied_notional"] == 204
    _close_driver_stores(bot)


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["foreign", "ambiguous", "azure"])
async def test_implicit_ib_account_notification_refuses_unverified_execution(tmp_path, fault):
    config = _dashboard_config(tmp_path)
    config.broker.broker_type = "interactive_brokers"
    config.broker.ib_account_id = None
    execution = _synthetic_ib_execution()
    execution["order_identity"] = "sl:entry"
    accounts = ["DU-SYNTHETIC"]
    if fault == "foreign":
        execution["account_id"] = "DU-FOREIGN"
    elif fault == "ambiguous":
        accounts.append("DU-OTHER")
    broker = SimpleNamespace(
        account_id=None,
        ib=SimpleNamespace(managedAccounts=lambda: accounts),
        list_durable_executions=lambda: [execution],
        add_execution_listener=lambda listener: None,
    )
    bot = TradingOrchestrator(
        config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
    )
    bot.exchange = InteractiveBrokersExecutionEngine(broker)
    if fault == "azure":
        bot.azure_runtime = SimpleNamespace()

    await bot._record_dashboard_order_event("ORDER_FILLED", "sl:entry")

    assert bot._execution_projection_failures == (set() if fault == "foreign" else {"separate-entry"})
    assert bot.dashboard_store.get_row(
        "order_events", "event_id", "EXECUTION:separate-entry",
    ) is None
    assert bot.dashboard_outbox_store.count_by_status("pending") == 0
    assert bot._resolved_dashboard_account_id is None
    _close_driver_stores(bot)


@pytest.mark.asyncio
async def test_raw_ib_fill_notification_reuses_authoritative_corrected_execution_after_restart(tmp_path):
    config = _dashboard_config(tmp_path)
    config.broker.broker_type = "interactive_brokers"
    config.broker.ib_account_id = "DU-SYNTHETIC"
    config.dashboard.account_id = "DU-SYNTHETIC"
    order_id = "sl:entry"
    original = _synthetic_ib_execution("test.buy.01.01")
    original.update(order_identity=order_id, broker_order_id="41", commission=0.11)
    correction = {**original, "execution_id": "test.buy.01.02", "price": 99.95,
                  "commission": None, "commission_currency": None}
    partial = {**original, "execution_id": "test.buy.02.01", "commission": 0.05}
    rows = [original, partial]
    order = SimpleNamespace(avg_price=100.0, side="buy", status="FILLED", executions=rows)

    def open_bot():
        bot = TradingOrchestrator(
            config=config, ruleset=_ruleset(), market_scheduler=_scheduler(), testing_mode=True,
        )
        bot.exchange = InteractiveBrokersExecutionEngine(SimpleNamespace(list_durable_executions=lambda: rows))
        bot.exchange.get_order = AsyncMock(return_value=order)
        return bot

    bot = open_bot()
    fee_event_id = "metric:test.buy.01.01:commission"
    bot._recover_durable_execution_projections(strict=True)
    rows.append(correction)
    bot._recover_durable_execution_projections(strict=True)
    pending = bot.dashboard_outbox_store.get_event(fee_event_id)
    await bot._record_dashboard_order_event("ORDER_FILLED", order_id)
    assert bot.operational_metrics_store.aggregate_metrics("trade", "commission") == 0.05
    assert len(bot.operational_metrics_store.get_metrics(metric_name="commission_pending")) == 1
    assert bot.dashboard_outbox_store.get_event(fee_event_id)["publication_version"] == pending["publication_version"]

    correction.update(commission=0.17, commission_currency="USD")
    await bot._record_dashboard_order_event("ORDER_FILLED", order_id)
    settled = bot.dashboard_outbox_store.get_event(fee_event_id)
    assert settled["payload"]["metric_value"] == 0.17
    assert settled["publication_version"] > pending["publication_version"]
    _close_driver_stores(bot)

    restarted = open_bot()
    restarted._recover_durable_execution_projections(strict=True)
    await restarted._record_dashboard_order_event("ORDER_FILLED", order_id)
    fees = restarted.operational_metrics_store.get_metrics(metric_name="commission")
    assert sorted(row["metric_value"] for row in fees) == [0.05, 0.17]
    assert not restarted.operational_metrics_store.get_metrics(metric_name="commission_pending")
    assert restarted.dashboard_outbox_store.get_event("metric:test.buy.01.02:commission") is None
    replayed = restarted.dashboard_outbox_store.get_event(fee_event_id)
    assert replayed["payload"] == settled["payload"]
    assert replayed["publication_version"] == settled["publication_version"]
    _close_driver_stores(restarted)


def test_durable_ib_metrics_record_when_dashboard_is_disabled(tmp_path):
    config = _dashboard_config(tmp_path)
    config.dashboard.enabled = False
    orchestrator = TradingOrchestrator(
        config=config,
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    filled_at = datetime.now(timezone.utc)
    orchestrator._ingest_durable_ib_execution({
        "execution_id": "metrics-only",
        "broker_order_id": "1001",
        "account_id": "DU123",
        "symbol": "AAPL",
        "side": "buy",
        "quantity": 1,
        "price": 100.1,
        "filled_at": filled_at.isoformat(),
        "trade_currency": "USD",
        "commission": None,
        "commission_currency": None,
        "order_metadata": {
            "submitted_at": (filled_at - timedelta(milliseconds=10)).isoformat(),
            "benchmark_version": 2,
            "benchmark_price": 100.0,
            "benchmark_type": "executable_quote",
        },
    })

    metrics = orchestrator.operational_metrics_store.get_metrics(metric_type="trade")
    assert {item["metric_name"] for item in metrics} >= {
        "actual_fill_price",
        "fill_quantity",
        "slippage_bps",
    }


def test_restart_execution_recovery_preserves_existing_trade_link(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    now = datetime.now(timezone.utc)
    from vibe.trading_bot.storage.dashboard_store import OrderEvent
    orchestrator.dashboard_store.upsert_order_event(OrderEvent(
        event_id="EXECUTION:linked",
        execution_id="linked",
        account_id="DU123",
        broker="interactive_brokers",
        broker_order_id="1001",
        trade_id="trade-existing",
        event_type="ORDER_FILLED",
        symbol="AAPL",
        side="buy",
        quantity=1,
        price=100.0,
        occurred_at=now,
    ))

    orchestrator._ingest_durable_ib_execution({
        "execution_id": "linked",
        "broker_order_id": "1001",
        "account_id": "DU123",
        "symbol": "AAPL",
        "side": "buy",
        "quantity": 1,
        "price": 100.0,
        "filled_at": now.isoformat(),
        "trade_currency": "USD",
        "commission": 1.0,
        "commission_currency": "USD",
        "order_metadata": {"benchmark_version": 1},
    })

    recovered = orchestrator.dashboard_store.get_row(
        "order_events", "event_id", "EXECUTION:linked"
    )
    assert recovered["trade_id"] == "trade-existing"


@pytest.mark.asyncio
async def test_equity_retention_waits_for_remote_upsert_and_delete(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    observed = datetime(2026, 1, 1, tzinfo=timezone.utc)
    raw_id = f"DU123:{observed.isoformat()}"
    orchestrator.dashboard_store.upsert_equity_snapshot(EquitySnapshot(
        snapshot_id=raw_id,
        account_id="DU123",
        timestamp=observed,
        net_liquidation=100.0,
        granularity="raw",
        event_type="poll",
        source="ib",
    ))
    orchestrator.dashboard_store.downsample_equity_snapshots(
        now=observed + timedelta(days=20)
    )

    class RecordingDestination:
        def __init__(self):
            self.events = []

        async def publish(self, event):
            self.events.append(event)

    destination = RecordingDestination()
    publisher = RemoteDataPublisher(orchestrator.dashboard_outbox_store, destination)
    orchestrator.remote_data_publisher = publisher

    assert orchestrator._advance_equity_retention_jobs() == 0
    assert orchestrator.dashboard_store.get_row("equity_snapshots", "snapshot_id", raw_id)
    await publisher.flush_pending(timeout_seconds=5, max_batches=5)

    assert orchestrator._advance_equity_retention_jobs() == 0
    await publisher.flush_pending(timeout_seconds=5, max_batches=5)
    assert destination.events[-1]["aggregate_type"] == "equity_snapshot_delete"
    assert orchestrator.dashboard_store.get_row("equity_snapshots", "snapshot_id", raw_id)

    assert orchestrator._advance_equity_retention_jobs() == 1
    assert orchestrator.dashboard_store.get_row("equity_snapshots", "snapshot_id", raw_id) is None
    jobs = orchestrator.dashboard_store.pending_equity_retention_jobs()
    assert jobs == []


@pytest.mark.asyncio
async def test_account_position_poll_publishes_equity_unrealized_pnl(tmp_path):
    orchestrator = TradingOrchestrator(
        config=_dashboard_config(tmp_path),
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )
    await orchestrator.exchange.initialize()
    orchestrator.exchange.partial_fill_probability = 0.0
    await orchestrator.exchange.set_price("AAPL", 100.0)
    await orchestrator.exchange.submit_order(
        symbol="AAPL",
        side="buy",
        quantity=10,
        order_type="market",
        price=100.0,
    )
    await orchestrator.exchange.set_price("AAPL", 102.0)

    await orchestrator._persist_dashboard_account_and_positions(reason="poll")

    equity_row = orchestrator.dashboard_store._get_connection().execute(
        """
        SELECT unrealized_pnl, unrealized_pnl_provenance, pnl_version
        FROM equity_snapshots ORDER BY timestamp DESC LIMIT 1
        """
    ).fetchone()
    outbox_events = orchestrator.dashboard_outbox_store.claim_pending(limit=10, claimed_by="test")
    equity_event = next(event for event in outbox_events if event["aggregate_type"] == "equity_snapshot")

    assert equity_row["unrealized_pnl"] > 0
    assert equity_row["unrealized_pnl_provenance"] == "broker"
    assert equity_row["pnl_version"] == 2
    assert equity_event["payload"]["unrealized_pnl"] == pytest.approx(equity_row["unrealized_pnl"])
    assert equity_event["payload"]["unrealized_pnl_provenance"] == "broker"
    orchestrator.dashboard_price_store.close()
    orchestrator.dashboard_store.close()
    orchestrator.dashboard_outbox_store.close()
    orchestrator.trade_store.close()


@pytest.mark.asyncio
async def test_position_poll_does_not_infer_missing_instrument_currency(
    tmp_path,
):
    config = _dashboard_config(tmp_path)
    config.broker.ib_currency = "USD"
    orchestrator = TradingOrchestrator(
        config=config,
        ruleset=_ruleset(),
        market_scheduler=_scheduler(),
        testing_mode=True,
    )

    class MissingCurrencyExchange:
        async def get_account(self):
            return AccountState(
                account_id="DU123",
                cash=1000,
                equity=1000,
                buying_power=1000,
                portfolio_value=1000,
                base_currency="CAD",
            )

        async def get_position_snapshot(self, symbol):
            return BrokerPosition(
                symbol=symbol,
                quantity=1,
                avg_cost=100,
                market_price=101,
                unrealized_pnl=1,
                instrument_currency=None,
                unrealized_pnl_currency=None,
            )

    orchestrator.exchange = MissingCurrencyExchange()
    await orchestrator._persist_dashboard_account_and_positions()

    position = orchestrator.dashboard_store.get_row(
        "positions", "position_id", "DU123:AAPL"
    )
    assert position["instrument_currency"] is None
    assert position["unrealized_pnl_currency"] is None