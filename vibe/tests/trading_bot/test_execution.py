"""
Unit tests for execution components: OrderManager and TradeExecutor.
"""

import asyncio
import pytest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from vibe.common.execution.base import OrderResponse
from vibe.common.models import Order, OrderStatus, Position
from vibe.common.risk import PositionSizer
from vibe.trading_bot.exchange.mock_exchange import MockExchange
from vibe.trading_bot.execution.order_manager import (
    OrderManager,
    OrderRetryPolicy,
    ManagedOrder,
)
from vibe.trading_bot.execution.trade_executor import (
    TradeExecutor,
    SimpleRiskManager,
    RiskCheckResult,
    ExecutionResult,
    EntryOrderIntent,
)


class TestOrderRetryPolicy:
    """Tests for OrderRetryPolicy."""

    def test_should_retry_under_limits(self):
        """Retry allowed when under limits."""
        policy = OrderRetryPolicy(max_retries=3, cancel_after_seconds=60)

        assert policy.should_retry(retry_count=0, elapsed_seconds=10)
        assert policy.should_retry(retry_count=1, elapsed_seconds=20)
        assert policy.should_retry(retry_count=2, elapsed_seconds=30)

    def test_should_retry_denied_max_retries(self):
        """Retry denied when max retries exceeded."""
        policy = OrderRetryPolicy(max_retries=3)

        assert not policy.should_retry(retry_count=3, elapsed_seconds=10)
        assert not policy.should_retry(retry_count=4, elapsed_seconds=20)

    def test_should_retry_denied_timeout(self):
        """Retry denied when timeout exceeded."""
        policy = OrderRetryPolicy(
            max_retries=10, cancel_after_seconds=60
        )

        assert not policy.should_retry(
            retry_count=0, elapsed_seconds=60
        )
        assert not policy.should_retry(
            retry_count=0, elapsed_seconds=70
        )

    def test_exponential_backoff(self):
        """Delay increases exponentially."""
        policy = OrderRetryPolicy(
            base_delay_seconds=1.0,
            backoff_multiplier=2.0,
        )

        assert policy.get_delay(0) == 1.0
        assert policy.get_delay(1) == 2.0
        assert policy.get_delay(2) == 4.0
        assert policy.get_delay(3) == 8.0

    def test_delay_capped(self):
        """Delay capped at maximum."""
        policy = OrderRetryPolicy(
            base_delay_seconds=1.0,
            max_delay_seconds=10.0,
            backoff_multiplier=2.0,
        )

        assert policy.get_delay(0) == 1.0
        assert policy.get_delay(3) == 8.0
        assert policy.get_delay(10) == 10.0  # Capped


class TestOrderManager:
    """Tests for OrderManager."""

    @pytest.mark.asyncio
    async def test_submit_order(self):
        """Submit order to exchange."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)

        response = await manager.submit_order(
            symbol="AAPL",
            side="buy",
            quantity=10,
            order_type="market",
        )

        assert response.order_id is not None
        assert response.filled_qty >= 0

    @pytest.mark.asyncio
    async def test_order_created_callback(self):
        """ORDER_CREATED callback invoked."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        created_orders = []

        def on_created(order_id):
            created_orders.append(order_id)

        manager = OrderManager(
            exchange=exchange,
            on_order_created=on_created,
        )

        response = await manager.submit_order(
            symbol="AAPL",
            side="buy",
            quantity=10,
            order_type="market",
        )

        assert len(created_orders) == 1
        assert created_orders[0] == response.order_id

    @pytest.mark.asyncio
    async def test_order_tracking(self):
        """Orders tracked properly in manager."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)

        response = await manager.submit_order(
            symbol="AAPL",
            side="buy",
            quantity=10,
            order_type="market",
        )

        # Should be able to retrieve the order
        managed = manager.get_order(response.order_id)
        assert managed is not None

    @pytest.mark.asyncio
    async def test_submit_order_accepts_timeout_override(self):
        """Order-specific timeout is tracked on the managed order."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)

        response = await manager.submit_order(
            symbol="AAPL",
            side="buy",
            quantity=10,
            order_type="market",
            cancel_after_seconds=360,
        )

        managed = manager.get_order(response.order_id)
        assert managed.cancel_after_seconds == 360

    @pytest.mark.asyncio
    async def test_get_order_by_id(self):
        """Get managed order by ID."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)

        response = await manager.submit_order(
            symbol="AAPL",
            side="buy",
            quantity=10,
            order_type="market",
        )

        managed = manager.get_order(response.order_id)
        assert managed is not None
        assert managed.order_id == response.order_id

    @pytest.mark.asyncio
    async def test_get_orders_by_symbol(self):
        """Get orders by symbol."""
        exchange = MockExchange(initial_capital=50000)
        await exchange.set_price("AAPL", 150.00)
        await exchange.set_price("MSFT", 300.00)

        manager = OrderManager(exchange=exchange)

        await manager.submit_order(
            symbol="AAPL",
            side="buy",
            quantity=10,
            order_type="market",
        )
        await manager.submit_order(
            symbol="MSFT",
            side="buy",
            quantity=5,
            order_type="market",
        )

        aapl_orders = manager.get_orders_by_symbol("AAPL")
        assert len(aapl_orders) == 1
        assert aapl_orders[0].order.symbol == "AAPL"

    @pytest.mark.asyncio
    async def test_get_orders_by_status(self):
        """Get orders filtered by status."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)

        # Submit a market order (will be filled)
        response = await manager.submit_order(
            symbol="AAPL",
            side="buy",
            quantity=10,
            order_type="market",
        )

        # Get all orders
        all_orders = manager.get_all_orders()
        assert len(all_orders) >= 1

    @pytest.mark.asyncio
    async def test_shutdown(self):
        """Shutdown cancels tasks and orders."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)

        await manager.submit_order(
            symbol="AAPL",
            side="buy",
            quantity=10,
            order_type="market",
        )

        await manager.shutdown()

        # Should complete without errors

    @pytest.mark.asyncio
    @pytest.mark.parametrize("role", ["entry", "protective_stop"])
    async def test_local_stop_joins_inflight_monitor_without_venue_cancellation(self, role):
        entered, release = asyncio.Event(), asyncio.Event()
        order = Order(
            order_id="managed", symbol="QQQ", side="buy", quantity=1, price=100,
            status=OrderStatus.SUBMITTED, order_role=role,
            submitted_at=datetime.now(timezone.utc) - timedelta(seconds=120),
        )

        async def read_order(order_id):
            entered.set()
            await release.wait()
            return order

        exchange = SimpleNamespace(get_order=AsyncMock(side_effect=read_order), cancel_order=AsyncMock())
        manager = OrderManager(exchange)
        manager.track_orders([order], cancel_after_seconds=.01, persistent=role == "protective_stop")
        await entered.wait()
        stopping = asyncio.create_task(manager.stop_local_producers())
        await asyncio.sleep(0)
        assert not stopping.done()
        with pytest.raises(RuntimeError, match="terminally closed"):
            manager.track_orders([order])
        with pytest.raises(RuntimeError, match="terminally closed"):
            manager.restore_open_orders([order])
        with pytest.raises(RuntimeError, match="terminally closed"):
            await manager.cancel_order(order.order_id)
        release.set()
        await stopping
        exchange.cancel_order.assert_not_awaited()
        assert manager.get_order(order.order_id).terminal_status is None
        forbidden_callback = AsyncMock()
        with pytest.raises(RuntimeError, match="after local producer closure"):
            manager._emit_callback(forbidden_callback, order.order_id)
        forbidden_callback.assert_not_called()
        await manager.stop_local_producers()

    @pytest.mark.asyncio
    async def test_local_stop_retains_accepted_submission_and_its_callbacks(self):
        exchange = MockExchange(initial_capital=10000, partial_fill_probability=0)
        await exchange.set_price("QQQ", 100)
        entered, release = asyncio.Event(), asyncio.Event()
        original = exchange.submit_order
        written = []

        async def submit(**kwargs):
            entered.set()
            await release.wait()
            return await original(**kwargs)

        async def created(order_id):
            await asyncio.sleep(0)
            written.append(order_id)

        exchange.submit_order = AsyncMock(side_effect=submit)
        manager = OrderManager(exchange, on_order_created=created)
        submitting = asyncio.create_task(manager.submit_order("QQQ", "buy", 1))
        await entered.wait()
        stopping = asyncio.create_task(manager.stop_local_producers())
        await asyncio.sleep(0)
        assert not stopping.done()
        with pytest.raises(RuntimeError, match="terminally closed"):
            await manager.submit_order("QQQ", "buy", 1)
        release.set()
        response = await submitting
        await stopping
        assert written == [response.order_id]
        exchange.submit_order.assert_awaited_once()
        assert not manager._callback_tasks and not manager._operations

    @pytest.mark.asyncio
    async def test_cancelled_monitor_cannot_discard_ordered_fill_callback(self):
        entered, release = asyncio.Event(), asyncio.Event()
        order = Order(
            order_id="fill", symbol="QQQ", side="buy", quantity=1, price=100,
            status=OrderStatus.FILLED, filled_qty=1,
        )
        written = []

        async def filled(order_id):
            entered.set()
            await release.wait()
            written.append(order_id)

        async def cancelled(order_id):
            written.append("cancelled")

        exchange = SimpleNamespace(get_order=AsyncMock(return_value=order), cancel_order=AsyncMock())
        manager = OrderManager(exchange, on_order_filled=filled, on_order_cancelled=cancelled)
        manager.track_orders([order])
        await entered.wait()
        monitor = manager._monitoring_tasks[order.order_id]
        monitor.cancel()
        await asyncio.gather(monitor, return_exceptions=True)
        assert manager._callback_tasks
        cancelling = asyncio.create_task(manager._emit_callback_ordered(cancelled, order.order_id))
        await asyncio.sleep(0)
        assert written == []
        stopping = asyncio.create_task(manager.stop_local_producers())
        await asyncio.sleep(0)
        assert not stopping.done()
        release.set()
        await cancelling
        await stopping
        assert written == [order.order_id, "cancelled"]
        exchange.cancel_order.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_callback_failure_blocks_local_drain(self, caplog):
        exchange = MockExchange(initial_capital=10000, partial_fill_probability=0)
        await exchange.set_price("QQQ", 100)

        async def failed(order_id):
            raise OSError("synthetic outbox write failure")

        manager = OrderManager(exchange, on_order_created=failed)
        await manager.submit_order("QQQ", "buy", 1)
        with pytest.raises(RuntimeError, match="producer/callback failed"):
            await manager.stop_local_producers()
        assert "local drain is blocked" in caplog.text
        with pytest.raises(RuntimeError, match="producer/callback failed"):
            await manager.stop_local_producers()

    @pytest.mark.asyncio
    async def test_cancelled_lifecycle_callback_blocks_local_drain(self):
        entered = asyncio.Event()

        async def created(order_id):
            entered.set()
            await asyncio.Event().wait()

        manager = OrderManager(SimpleNamespace(), on_order_created=created)
        callback = manager._emit_callback(created, "cancelled-callback")
        await entered.wait()
        callback.cancel()
        with pytest.raises(RuntimeError, match="producer/callback failed"):
            await manager.stop_local_producers()

    @pytest.mark.asyncio
    async def test_cancelled_submission_cannot_be_credited_as_a_completed_producer(self):
        entered = asyncio.Event()

        async def submit(**kwargs):
            entered.set()
            await asyncio.Event().wait()

        manager = OrderManager(SimpleNamespace(submit_order=AsyncMock(side_effect=submit)))
        submitting = asyncio.create_task(manager.submit_order("QQQ", "buy", 1))
        await entered.wait()
        submitting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await submitting
        with pytest.raises(RuntimeError, match="producer/callback failed"):
            await manager.stop_local_producers()

    @pytest.mark.asyncio
    async def test_callback_cannot_join_itself_and_report_success(self):
        exchange = MockExchange(initial_capital=10000, partial_fill_probability=0)
        await exchange.set_price("QQQ", 100)
        entered = asyncio.Event()

        async def created(order_id):
            entered.set()
            await manager.stop_local_producers()

        manager = OrderManager(exchange, on_order_created=created)
        await manager.submit_order("QQQ", "buy", 1)
        await entered.wait()
        with pytest.raises(RuntimeError, match="producer/callback failed"):
            await manager.stop_local_producers()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cancel_caller", [True, False])
    async def test_interrupted_drain_retains_callbacks_for_later_join(self, cancel_caller):
        exchange = MockExchange(initial_capital=10000, partial_fill_probability=0)
        await exchange.set_price("QQQ", 100)
        entered, release = asyncio.Event(), asyncio.Event()

        async def created(order_id):
            entered.set()
            await release.wait()

        manager = OrderManager(exchange, on_order_created=created)
        manager.LOCAL_DRAIN_TIMEOUT_S = .05
        await manager.submit_order("QQQ", "buy", 1)
        await entered.wait()
        stopping = asyncio.create_task(manager.stop_local_producers())
        if cancel_caller:
            await asyncio.sleep(0)
            stopping.cancel()
            with pytest.raises(asyncio.CancelledError):
                await stopping
        else:
            with pytest.raises(RuntimeError, match="retained work"):
                await stopping
        assert manager._callback_tasks
        assert not manager._drain_task.done()
        release.set()
        await manager.stop_local_producers()
        assert not manager._callback_tasks


class TestSimpleRiskManager:
    """Tests for SimpleRiskManager."""

    def test_pre_trade_check_passes(self):
        """Risk check passes for valid trade."""
        sizer = PositionSizer(risk_per_trade=100)
        manager = SimpleRiskManager(
            position_sizer=sizer,
            max_positions=5,
        )

        result = manager.pre_trade_check(
            symbol="AAPL",
            side="buy",
            quantity=10,
            entry_price=150,
            current_account_value=10000,
            existing_positions={},
        )

        assert result.passed is True

    def test_pre_trade_check_max_positions(self):
        """Risk check fails when max positions exceeded."""
        from datetime import datetime
        from vibe.common.models import Position

        sizer = PositionSizer(risk_per_trade=100)
        manager = SimpleRiskManager(
            position_sizer=sizer,
            max_positions=2,
        )

        existing = {
            "AAPL": Position(
                symbol="AAPL",
                side="long",
                quantity=10,
                entry_price=150,
                current_price=150,
            ),
            "MSFT": Position(
                symbol="MSFT",
                side="long",
                quantity=5,
                entry_price=300,
                current_price=300,
            ),
        }

        result = manager.pre_trade_check(
            symbol="GOOGL",
            side="buy",
            quantity=10,
            entry_price=100,
            current_account_value=10000,
            existing_positions=existing,
        )

        assert result.passed is False
        assert "maximum positions" in result.reason.lower()

    def test_pre_trade_check_symbol_already_exists(self):
        """Risk check fails if symbol already has position."""
        from vibe.common.models import Position

        sizer = PositionSizer(risk_per_trade=100)
        manager = SimpleRiskManager(position_sizer=sizer)

        existing = {
            "AAPL": Position(
                symbol="AAPL",
                side="long",
                quantity=10,
                entry_price=150,
                current_price=150,
            ),
        }

        result = manager.pre_trade_check(
            symbol="AAPL",
            side="buy",
            quantity=10,
            entry_price=155,
            current_account_value=10000,
            existing_positions=existing,
        )

        assert result.passed is False
        assert "already exists" in result.reason.lower()


class TestTradeExecutor:
    """Tests for TradeExecutor."""

    @pytest.mark.asyncio
    async def test_signal_to_order(self):
        """Strategy signal converted to order."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)
        sizer = PositionSizer(risk_per_trade=100)
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=sizer,
        )

        result = await executor.execute_signal(
            symbol="AAPL",
            signal=1,  # Long
            entry_price=150.00,
            stop_price=145.00,
            strategy_name="ORB",
        )

        assert result.success is True
        assert result.order_id is not None
        assert result.position_size > 0

    @pytest.mark.asyncio
    async def test_stop_entry_stays_pending_and_expires_after_completed_bars(self):
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 100.00)
        manager = OrderManager(exchange=exchange)
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=PositionSizer(risk_per_trade=100),
        )
        signal_bar = datetime(2026, 7, 20, 9, 40, tzinfo=timezone.utc)

        result = await executor.execute_signal(
            symbol="AAPL",
            signal=1,
            entry_price=100.00,
            stop_price=95.00,
            strategy_name="ORB",
            entry_order=EntryOrderIntent(
                order_type="stop",
                trigger_price=101.00,
                cancel_after_seconds=3600,
                expiry_bars=3,
                signal_bar_timestamp=signal_bar,
                bar_interval_seconds=300,
            ),
        )

        assert result.pending is True
        assert result.success is False
        assert executor.has_pending_entry("AAPL")
        assert manager.get_order(result.order_id).order.quantity == 16
        for bars_elapsed in (1, 2):
            cancelled = await executor.advance_pending_entry_bar(
                "AAPL",
                signal_bar + timedelta(minutes=5 * bars_elapsed),
            )
            assert cancelled == []

        cancelled = await executor.advance_pending_entry_bar(
            "AAPL",
            signal_bar + timedelta(minutes=15),
        )

        assert cancelled == [result.order_id]
        assert not executor.has_pending_entry("AAPL")
        assert manager.get_order(result.order_id).terminal_status == OrderStatus.CANCELLED

    def test_restore_pending_entry_rebuilds_bar_expiry_progress(self):
        exchange = MockExchange(initial_capital=10000)
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=OrderManager(exchange=exchange),
            position_sizer=PositionSizer(risk_per_trade=100),
        )
        signal_bar = datetime.now(timezone.utc) - timedelta(minutes=10)
        order = Order(
            order_id="restored-stop",
            symbol="AAPL",
            side="buy",
            quantity=10,
            price=101,
            order_type="stop",
            status=OrderStatus.SUBMITTED,
            stop_price=101,
            strategy_name="ORB",
            strategy_stop_price=95,
            entry_expiry_bars=3,
            entry_signal_bar_timestamp=signal_bar,
            entry_bar_interval_seconds=300,
        )

        assert executor.restore_pending_entries([order]) == 1
        context = executor.get_pending_entry("restored-stop")
        assert context["bars_elapsed"] >= 2
        assert context["stop_price"] == 95

    @pytest.mark.asyncio
    async def test_risk_check_blocks_execution(self):
        """Risk check failure prevents order submission."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)
        sizer = PositionSizer(risk_per_trade=100)
        risk_mgr = SimpleRiskManager(
            position_sizer=sizer,
            max_positions=0,  # Force failure
        )
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=sizer,
            risk_manager=risk_mgr,
        )

        result = await executor.execute_signal(
            symbol="AAPL",
            signal=1,
            entry_price=150.00,
            stop_price=145.00,
        )

        assert result.success is False

    @pytest.mark.asyncio
    async def test_execution_callback(self):
        """Execution callback invoked."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)
        sizer = PositionSizer(risk_per_trade=100)

        executed = []

        def on_execution(result):
            executed.append(result)

        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=sizer,
            on_execution=on_execution,
        )

        await executor.execute_signal(
            symbol="AAPL",
            signal=1,
            entry_price=150.00,
            stop_price=145.00,
        )

        assert len(executed) >= 1

    @pytest.mark.asyncio
    async def test_close_position(self):
        """Close open position."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)
        sizer = PositionSizer(risk_per_trade=100)
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=sizer,
        )

        # Open position
        await executor.execute_signal(
            symbol="AAPL",
            signal=1,
            entry_price=150.00,
            stop_price=145.00,
        )

        # Close position
        result = await executor.execute_signal(
            symbol="AAPL",
            signal=0,  # Close
            entry_price=150.00,
            stop_price=145.00,
        )

        assert result.success is True

    @pytest.mark.asyncio
    async def test_close_position_uses_position_price_without_cached_price(self):
        """Close can use the broker position price when no exchange price is cached."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)
        sizer = PositionSizer(risk_per_trade=100)
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=sizer,
        )

        await executor.execute_signal(
            symbol="AAPL",
            signal=1,
            entry_price=150.00,
            stop_price=145.00,
        )
        exchange._prices.clear()

        result = await executor.execute_signal(
            symbol="AAPL",
            signal=0,
            entry_price=150.00,
            stop_price=145.00,
        )

        assert result.success is True

    @pytest.mark.asyncio
    async def test_close_position_requires_a_fill(self):
        """Close position reports failure when the close order is not filled."""
        class UnfilledOrderManager:
            async def submit_order(self, **kwargs):
                return OrderResponse(
                    order_id="close-1",
                    status=OrderStatus.SUBMITTED,
                    filled_qty=0.0,
                    avg_price=0.0,
                    remaining_qty=kwargs["quantity"],
                )

        class ExchangeWithShortPosition:
            async def get_position(self, symbol):
                return Position(
                    symbol=symbol,
                    side="short",
                    quantity=1,
                    entry_price=100.0,
                    current_price=101.0,
                )

        sizer = PositionSizer(risk_per_trade=100)
        executor = TradeExecutor(
            exchange=ExchangeWithShortPosition(),
            order_manager=UnfilledOrderManager(),
            position_sizer=sizer,
        )

        result = await executor.execute_signal(
            symbol="AAPL",
            signal=0,
            entry_price=101.00,
            stop_price=105.00,
        )

        assert result.success is False
        assert result.order_id == "close-1"
        assert "not filled" in result.reason

    @pytest.mark.asyncio
    async def test_short_signal(self):
        """Short signal creates sell order."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)
        sizer = PositionSizer(risk_per_trade=100)
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=sizer,
        )

        result = await executor.execute_signal(
            symbol="AAPL",
            signal=-1,  # Short
            entry_price=150.00,
            stop_price=155.00,
        )

        assert result.success is True

    @pytest.mark.asyncio
    async def test_close_nonexistent_position(self):
        """Close non-existent position fails gracefully."""
        exchange = MockExchange(initial_capital=10000)
        await exchange.set_price("AAPL", 150.00)

        manager = OrderManager(exchange=exchange)
        sizer = PositionSizer(risk_per_trade=100)
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=sizer,
        )

        result = await executor.execute_signal(
            symbol="AAPL",
            signal=0,  # Close
            entry_price=150.00,
            stop_price=145.00,
        )

        assert result.success is False

    @pytest.mark.asyncio
    async def test_get_open_trades(self):
        """Get all open trades."""
        exchange = MockExchange(initial_capital=50000)
        await exchange.set_price("AAPL", 150.00)
        await exchange.set_price("MSFT", 300.00)

        manager = OrderManager(exchange=exchange)
        sizer = PositionSizer(risk_per_trade=100)
        executor = TradeExecutor(
            exchange=exchange,
            order_manager=manager,
            position_sizer=sizer,
        )

        # Open two positions
        await executor.execute_signal(
            symbol="AAPL",
            signal=1,
            entry_price=150.00,
            stop_price=145.00,
        )
        await executor.execute_signal(
            symbol="MSFT",
            signal=1,
            entry_price=300.00,
            stop_price=295.00,
        )

        trades = executor.get_open_trades()
        assert len(trades) >= 2
