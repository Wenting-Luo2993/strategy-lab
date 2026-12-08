"""Tests for trading bot warmup phase behavior."""

from contextlib import asynccontextmanager
import hashlib
import logging
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from zoneinfo import ZoneInfo

import pytest

from vibe.common.models import Order, Position
from vibe.common.risk import PositionSizer
from vibe.common.ruleset.models import PortfolioConfig
from vibe.trading_bot.brokers.base import BrokerAccount, BrokerQuote
from vibe.trading_bot.core.phases.warmup import WarmupPhaseManager
from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider
from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine
from vibe.trading_bot.execution.portfolio_risk import (
    DAILY_LOSS_LIMIT,
    PortfolioRiskManager,
    SessionEquitySnapshot,
)
from vibe.trading_bot.execution.trade_executor import ExecutionResult


class FakeExchange:
    async def get_position(self, symbol):
        return Position(
            symbol=symbol,
            side="short",
            quantity=1,
            entry_price=100.0,
            current_price=101.0,
        )


class FakeTradeExecutor:
    def __init__(self):
        self.cancel_after_seconds = None

    async def _close_position(self, symbol, cancel_after_seconds=None):
        self.cancel_after_seconds = cancel_after_seconds
        return ExecutionResult(
            success=True,
            order_id="close-1",
            reason="closed",
            position_size=1,
            avg_price=101.0,
        )


@pytest.mark.asyncio
async def test_carryover_flatten_uses_extended_order_timeout():
    trade_executor = FakeTradeExecutor()
    orchestrator = SimpleNamespace(
        config=SimpleNamespace(
            strategy=SimpleNamespace(carryover_position_policy="flatten_at_market_open")
        ),
        active_symbols=["QQQ"],
        exchange=FakeExchange(),
        trade_executor=trade_executor,
    )
    manager = WarmupPhaseManager(orchestrator)

    result = await manager._apply_carryover_position_policy(send_notification=True)

    assert result is True
    assert trade_executor.cancel_after_seconds == manager.CARRYOVER_FLATTEN_TIMEOUT_SECONDS


@pytest.mark.asyncio
async def test_broker_health_failure_sends_critical_discord_alert(monkeypatch):
    import vibe.trading_bot.brokers.interactive_brokers as ib_module
    import vibe.trading_bot.core.phases.warmup as warmup_module

    class FailingBroker:
        def __init__(self, **kwargs):
            pass

        async def connect(self):
            raise ib_module.IBConnectionFailed("failed after 3 attempts")

        async def disconnect(self):
            return True

    sent_payloads = []

    class FakeNotifier:
        async def send_system_alert(self, payload):
            sent_payloads.append(payload)
            return True

    @asynccontextmanager
    async def fake_notification_context(webhook_url):
        assert webhook_url == "https://discord.example/webhook"
        yield FakeNotifier()

    monkeypatch.setattr(
        warmup_module,
        "discord_notification_context",
        fake_notification_context,
    )

    orchestrator = SimpleNamespace(
        config=SimpleNamespace(
            broker=SimpleNamespace(
                broker_type="interactive_brokers",
                health_check_enabled=True,
                ib_host="127.0.0.1",
                ib_port=4002,
                ib_client_id=201,
                ib_account_id="DU123",
                ib_exchange="SMART",
                ib_currency="USD",
                ib_market_data_type=1,
                ib_connect_timeout=0.01,
                ib_connect_max_retries=3,
                ib_connect_retry_delay_seconds=0,
            ),
            notifications=SimpleNamespace(
                discord_webhook_url="https://discord.example/webhook",
            ),
        ),
        exchange=SimpleNamespace(broker=FailingBroker()),
        active_symbols=["QQQ"],
        market_scheduler=SimpleNamespace(timezone=None),
    )
    manager = WarmupPhaseManager(orchestrator)
    monkeypatch.setattr(
        warmup_module,
        "get_market_now",
        lambda scheduler: warmup_module.datetime(2026, 10, 9, 9, 25),
    )

    assert await manager._verify_broker_health() is False
    assert await manager._verify_broker_health() is False
    assert len(sent_payloads) == 1
    alert = sent_payloads[0]
    assert alert.severity == "critical"
    assert alert.component == "interactive_brokers"
    assert alert.details["attempts"] == 3


@pytest.fixture
def reconnecting_warmup(monkeypatch, tmp_path):
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator

    now = datetime(2026, 11, 10, 9, 25, tzinfo=ZoneInfo("America/New_York"))
    socket = SimpleNamespace(connected=False)
    events = []

    async def reconnect():
        events.append("execution_connect")
        socket.connected = True
        return True

    async def account_info():
        events.append("account")
        if not socket.connected:
            raise ConnectionError("Not connected")
        return BrokerAccount(
            account_id="DU123",
            net_liquidation=10_000.0,
            cash=10_000.0,
            buying_power=10_000.0,
            available_funds=10_000.0,
        )

    broker = SimpleNamespace(
        ib=SimpleNamespace(isConnected=lambda: socket.connected),
        connect=AsyncMock(side_effect=reconnect),
        disconnect=AsyncMock(),
        get_account_info=AsyncMock(side_effect=account_info),
        get_market_data=AsyncMock(return_value=BrokerQuote(
            symbol="QQQ", bid=99.99, ask=100.01, last=100.0,
            market_price=100.0, timestamp=now,
        )),
        get_positions=AsyncMock(return_value=[]),
    )
    exchange = InteractiveBrokersExecutionEngine(broker)
    existing_order = Order(
        order_id="existing", symbol="QQQ", side="buy", quantity=1, price=100.0
    )
    exchange._orders[existing_order.order_id] = existing_order
    risk = PortfolioRiskManager(
        PortfolioConfig(
            sizing_equity_basis="session_start",
            max_symbol_exposure_pct=0.20,
            max_gross_leverage=1.0,
            max_open_positions=5,
            daily_loss_limit_pct=0.03,
            symbol_priority=[],
        ),
        PositionSizer(risk_pct=0.01),
        state_path=tmp_path / "session_risk_state.json",
    )
    primary_provider = InteractiveBrokersDataProvider(
        broker, owns_broker_lifecycle=False
    )
    orchestrator = SimpleNamespace(
        config=SimpleNamespace(
            broker=SimpleNamespace(
                broker_type="interactive_brokers",
                health_check_enabled=True,
                health_check_symbol="QQQ",
                ib_account_id="DU123",
                ib_connect_max_retries=3,
            ),
            strategy=SimpleNamespace(carryover_position_policy="block_new_entries"),
            notifications=SimpleNamespace(discord_webhook_url=None),
        ),
        exchange=exchange,
        trade_executor=SimpleNamespace(risk_manager=risk),
        portfolio_risk_manager=risk,
        primary_provider=primary_provider,
        secondary_provider=None,
        active_symbols=["QQQ"],
        market_scheduler=SimpleNamespace(
            timezone=now.tzinfo,
            get_open_time=lambda *args: now.replace(minute=30),
        ),
        _persist_dashboard_account_and_positions=AsyncMock(),
        _ib_upstream_error=1100,
        _dependency_failures={"ib_upstream": "Connection lost"},
        _dependency_alerted={"ib_upstream"},
    )
    orchestrator._report_dependency_failure = (
        TradingOrchestrator._report_dependency_failure.__get__(orchestrator)
    )
    manager = WarmupPhaseManager(orchestrator)
    manager._cleanup_stale_data = Mock()
    manager._prefetch_historical_data = AsyncMock(return_value=True)
    manager._verify_bar_aggregators = AsyncMock(return_value=True)
    manager._precalculate_indicators = AsyncMock()
    manager._run_health_checks = AsyncMock(return_value=({}, True))
    manager._send_critical_broker_alert = AsyncMock()
    manager._send_risk_alert = AsyncMock()
    manager._take_session_equity_snapshot = AsyncMock(
        wraps=manager._take_session_equity_snapshot
    )
    manager._apply_carryover_position_policy = AsyncMock(
        wraps=manager._apply_carryover_position_policy
    )
    monkeypatch.setattr(
        "vibe.trading_bot.core.phases.warmup.get_market_now", lambda scheduler: now
    )
    monkeypatch.setattr(
        "vibe.trading_bot.brokers.interactive_brokers.InteractiveBrokersAPI",
        Mock(side_effect=AssertionError("Must reuse the trading client")),
    )
    return SimpleNamespace(
        manager=manager, orchestrator=orchestrator, broker=broker,
        socket=socket, risk=risk, events=events,
        existing_order=existing_order, now=now, reconnect=reconnect,
    )


@pytest.mark.asyncio
async def test_warmup_reconnects_trading_client_before_account_reads(reconnecting_warmup):
    case = reconnecting_warmup
    executor = case.orchestrator.trade_executor

    assert await case.manager.execute(send_notification=False) is True

    case.broker.connect.assert_awaited_once()
    case.broker.disconnect.assert_not_awaited()
    assert case.orchestrator.primary_provider.broker is case.orchestrator.exchange.broker
    assert case.orchestrator.primary_provider.connected
    assert case.events == ["execution_connect", "account", "account"]
    assert case.socket.connected
    assert case.risk.snapshot.equity == 10_000.0
    assert case.risk.snapshot.late is False
    assert case.risk.halted_reason is None
    assert case.orchestrator.exchange._orders["existing"] is case.existing_order
    assert case.orchestrator.trade_executor is executor
    assert case.orchestrator._ib_upstream_error is None
    assert not case.orchestrator._dependency_failures
    assert not case.orchestrator._dependency_alerted


@pytest.mark.asyncio
@pytest.mark.parametrize("currency", ["CAD", "USD"])
async def test_good_e0_separates_entry_readiness_in_outcome_log_and_embed(
    reconnecting_warmup, monkeypatch, caplog, currency,
):
    from vibe.common.risk.valuation import (
        OBSERVED_USD_ADMISSION_UNCOMMISSIONED, FxQuote, SoftwareUSDValuation,
    )
    from vibe.trading_bot.notifications.formatter import DiscordNotificationFormatter
    import vibe.trading_bot.execution.portfolio_risk as risk_module
    import vibe.trading_bot.core.phases.warmup as warmup_module

    case = reconnecting_warmup
    native = 15000 if currency == "CAD" else 10000
    case.broker.get_account_info = AsyncMock(return_value=BrokerAccount(
        "DU123", native, native, native, currency=currency,
        net_liquidation_currency=currency, available_funds=native,
        available_funds_currency=currency,
    ))
    case.risk = PortfolioRiskManager(
        case.risk.config, case.risk.position_sizer, state_path=case.risk.state_path,
        require_durable_state=True, account_base_currency=currency,
        expected_account_id="DU123",
    )
    case.orchestrator.portfolio_risk_manager = case.risk
    case.orchestrator.trade_executor.risk_manager = case.risk

    def semantic_write(path, raw):
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    monkeypatch.setattr(risk_module, "atomic_write_durable", semantic_write)
    proof = SoftwareUSDValuation(
        currency, case.now,
        FxQuote("USD", "CAD", 1.5, 1.5, case.now, case.now, 123) if currency == "CAD" else None,
    )
    case.risk.record_snapshot(SessionEquitySnapshot(
        case.now.date(), 10000, case.now, "DU123", equity_currency="USD",
        native_equity=native, native_equity_currency=currency,
        risk_valuation=proof.to_dict(), account_available_at=case.now,
    ))
    case.orchestrator.config.notifications.discord_webhook_url = "https://discord.example/webhook"
    sent = []
    embeds = []

    class Notifier:
        async def send_system_status(self, payload):
            sent.append(payload)
            embeds.append(DiscordNotificationFormatter().format_system_status(payload)["embeds"][0])
            return True

    @asynccontextmanager
    async def notification_context(url):
        assert url == "https://discord.example/webhook"
        yield Notifier()

    monkeypatch.setattr(warmup_module, "discord_notification_context", notification_context)
    with caplog.at_level(logging.INFO):
        assert await case.manager.execute(send_notification=True) is True
    outcome = case.manager.last_outcome
    assert outcome.prepared and outcome.healthy and outcome.equity_ready
    assert outcome.exit_management_ready
    assert len(sent) == 1 and sent[0].warmup_completed and sent[0].equity_ready
    assert sent[0].timestamp == case.now
    assert embeds[0]["footer"]["text"] == f"Trading Bot {warmup_module.BUILD_VERSION}"
    if currency == "CAD":
        assert not outcome.entry_ready
        assert outcome.entry_blocked_reason == OBSERVED_USD_ADMISSION_UNCOMMISSIONED
        assert sent[0].overall_status == "degraded" and not sent[0].entry_ready
        assert OBSERVED_USD_ADMISSION_UNCOMMISSIONED in sent[0].details["message"]
        assert OBSERVED_USD_ADMISSION_UNCOMMISSIONED in embeds[0]["description"]
        assert "Ready for market open!" not in caplog.text
        assert "is ready for trading" not in embeds[0]["description"]
        assert "Entry Readiness Degraded" in embeds[0]["title"]
        assert any(field["name"] == "Entry Blocked Reason" for field in embeds[0]["fields"])
    else:
        assert outcome.entry_ready and outcome.entry_blocked_reason is None
        assert sent[0].overall_status == "healthy" and sent[0].entry_ready
        assert sent[0].details["message"] == "Ready for market open!"
        assert "WARM-UP COMPLETE - Ready for market open!" in caplog.text
        assert embeds[0]["title"].endswith("Market Open - Trading Bot Ready")


@pytest.mark.asyncio
async def test_azure_admission_failure_precedes_ready_log_and_notification(
    reconnecting_warmup, monkeypatch, caplog,
):
    from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked
    from vibe.trading_bot.core.phases import warmup as module

    case = reconnecting_warmup
    runtime = SimpleNamespace(
        begin_warmup=Mock(return_value=False),
        verify_startup_broker=AsyncMock(),
        admit=AsyncMock(side_effect=LifecycleBlocked("synthetic broker admission stale")),
    )
    case.orchestrator.azure_runtime = runtime
    case.orchestrator._shared_ib_broker = case.broker
    case.manager._send_discord_notification = AsyncMock()
    blocker = Mock()
    monkeypatch.setattr(module, "set_readiness_blocker", blocker)
    with caplog.at_level(logging.INFO):
        assert await case.manager.execute() is True
    runtime.verify_startup_broker.assert_awaited_once_with(case.broker)
    case.manager._apply_carryover_position_policy.assert_not_awaited()
    supplied = runtime.admit.await_args.args[2]
    assert supplied.entry_ready
    outcome = case.manager.last_outcome
    assert outcome.prepared and outcome.equity_ready and outcome.exit_management_ready
    assert not outcome.entry_ready and outcome.entry_blocked_reason == "synthetic broker admission stale"
    assert case.manager._send_discord_notification.await_args.args[0] is outcome
    assert "Ready for market open!" not in caplog.text
    assert "synthetic broker admission stale" in caplog.text
    blocker.assert_called_once_with("azure_admission", "synthetic broker admission stale")


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["exception", "false", "market_data"])
async def test_failed_recovery_defers_equity_snapshot_then_retries(
    reconnecting_warmup, failure
):
    case = reconnecting_warmup
    if failure == "exception":
        case.broker.connect.side_effect = ConnectionError("Gateway restarting")
    elif failure == "false":
        case.broker.connect.side_effect = None
        case.broker.connect.return_value = False
    else:
        case.broker.get_market_data.side_effect = TimeoutError("Quote unavailable")

    assert await case.manager.execute(send_notification=False) is False

    case.manager._apply_carryover_position_policy.assert_not_awaited()
    case.manager._take_session_equity_snapshot.assert_not_awaited()
    case.manager._send_critical_broker_alert.assert_awaited_once()
    assert case.risk.snapshot is None
    assert case.risk.halted_reason is None
    assert not case.risk.state_path.exists()

    case.broker.connect.side_effect = case.reconnect
    case.broker.get_market_data.side_effect = None
    assert await case.manager.execute(send_notification=False) is True
    assert case.risk.snapshot.equity == 10_000.0
    assert case.risk.state_path.is_file()
    assert case.risk.halted_reason is None
    case.broker.disconnect.assert_not_awaited()


@pytest.mark.asyncio
async def test_disabled_health_checks_still_reconnect_trading_client(reconnecting_warmup):
    case = reconnecting_warmup
    case.orchestrator.config.broker.health_check_enabled = False

    assert await case.manager.execute(send_notification=False) is True

    case.broker.connect.assert_awaited_once()
    case.broker.get_market_data.assert_not_awaited()
    case.broker.get_positions.assert_not_awaited()
    assert case.events == ["execution_connect", "account"]
    assert case.risk.snapshot is not None
    assert case.orchestrator._ib_upstream_error == 1100
    assert "ib_upstream" in case.orchestrator._dependency_failures


@pytest.mark.asyncio
async def test_reconnect_preserves_existing_equity_and_daily_halt(reconnecting_warmup):
    case = reconnecting_warmup
    snapshot = SessionEquitySnapshot(
        session_date=case.now.date(), equity=9_000.0, taken_at=case.now
    )
    case.risk.record_snapshot(snapshot)
    case.risk.halted_reason = DAILY_LOSS_LIMIT

    assert await case.manager.execute(send_notification=False) is True

    case.broker.connect.assert_awaited_once()
    assert case.risk.snapshot is snapshot
    assert case.risk.halted_reason == DAILY_LOSS_LIMIT
    assert case.events == ["execution_connect", "account"]


@pytest.mark.asyncio
async def test_non_ib_health_check_does_not_reconnect_exchange(reconnecting_warmup):
    case = reconnecting_warmup
    case.orchestrator.config.broker.broker_type = "mock"

    assert await case.manager._verify_broker_health() is True

    case.broker.connect.assert_not_awaited()