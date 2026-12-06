"""Unit tests for Interactive Brokers API error handling."""

import pytest
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import threading
from unittest.mock import Mock
from types import SimpleNamespace

from vibe.trading_bot.brokers.base import BrokerOrder

from vibe.trading_bot.brokers.interactive_brokers import (
    IBOperatorActionRequired,
    InteractiveBrokersAPI,
)


class FakeErrorEvent:
    def __init__(self):
        self.handler = None

    def __iadd__(self, handler):
        self.handler = handler
        return self


class FakeIB:
    def __init__(self):
        self.errorEvent = FakeErrorEvent()
        self.disconnected = False

    def isConnected(self):
        return False

    async def connectAsync(self, *args, **kwargs):
        self.errorEvent.handler(
            -1,
            10141,
            "Paper trading disclaimer must first be accepted for API connection.",
        )
        raise TimeoutError()

    def disconnect(self):
        self.disconnected = True


class FakeUnknownErrorIB:
    instances = []

    def __init__(self):
        self.errorEvent = FakeErrorEvent()
        self.attempts = 0
        self.disconnected = False
        FakeUnknownErrorIB.instances.append(self)

    def isConnected(self):
        return False

    async def connectAsync(self, *args, **kwargs):
        self.attempts += 1
        raise TimeoutError("transient connect failure")

    def disconnect(self):
        self.disconnected = True


@pytest.mark.asyncio
async def test_connect_raises_operator_action_required_for_paper_disclaimer(monkeypatch, tmp_path):
    import vibe.trading_bot.brokers.interactive_brokers as ib_module

    monkeypatch.setattr(ib_module, "IB", FakeIB)

    api = InteractiveBrokersAPI(execution_db_path=str(tmp_path / "executions.db"))

    with pytest.raises(IBOperatorActionRequired, match="paper trading disclaimer"):
        await api.connect()

    assert api.ib.disconnected is False


@pytest.mark.asyncio
async def test_connect_unknown_error_retries_three_times(monkeypatch, tmp_path):
    import vibe.trading_bot.brokers.interactive_brokers as ib_module

    FakeUnknownErrorIB.instances = []
    monkeypatch.setattr(ib_module, "IB", FakeUnknownErrorIB)

    api = InteractiveBrokersAPI(
        connect_retry_delay_seconds=0, execution_db_path=str(tmp_path / "executions.db"),
    )

    with pytest.raises(ib_module.IBConnectionFailed, match="after 3 attempts"):
        await api.connect()

    assert api.ib.attempts == 3


class ReconnectingIB:
    def __init__(self):
        self.errorEvent = FakeErrorEvent()
        self.connected = False
        self.attempts = 0
        self.reconciliation_error = None
        self.reconciliations = 0

    def isConnected(self):
        return self.connected

    async def connectAsync(self, *args, **kwargs):
        self.attempts += 1
        self.connected = True

    def disconnect(self):
        self.connected = False

    def openTrades(self):
        return []

    async def reqExecutionsAsync(self):
        self.reconciliations += 1
        if self.reconciliation_error:
            raise self.reconciliation_error
        return []


@pytest.mark.asyncio
async def test_same_client_reconnects_after_gateway_disconnect(monkeypatch, tmp_path):
    import vibe.trading_bot.brokers.interactive_brokers as ib_module

    monkeypatch.setattr(ib_module, "IB", ReconnectingIB)
    api = InteractiveBrokersAPI(execution_db_path=str(tmp_path / "executions.db"))
    client = api.ib

    assert await api.connect() is True
    assert await api.connect() is True
    assert client.attempts == 1
    client.disconnect()
    assert await api.connect() is True

    assert api.ib is client
    assert client.attempts == 2
    assert client.reconciliations == 3
    assert client.isConnected()


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError("History unavailable"), TimeoutError()])
async def test_reconnect_fails_closed_when_execution_sync_fails(
    monkeypatch, tmp_path, error
):
    import vibe.trading_bot.brokers.interactive_brokers as ib_module

    monkeypatch.setattr(ib_module, "IB", ReconnectingIB)
    api = InteractiveBrokersAPI(
        execution_db_path=str(tmp_path / "executions.db"),
        connect_retry_delay_seconds=0,
    )
    api.ib.reconciliation_error = error

    with pytest.raises(ib_module.IBConnectionFailed, match="after 3 attempts"):
        await api.connect()

    assert api.ib.attempts == 3
    assert api.ib.reconciliations == 3
    assert not api.ib.isConnected()


class AccountBoundIB(ReconnectingIB):
    def __init__(self):
        super().__init__()
        self.connected = True
        self.accounts = ["DU-SYNTHETIC"]
        self.positionEvent = FakeErrorEvent()
        self.openOrderEvent = FakeErrorEvent()
        self.placed = []
        self.next_id = 100
        self.client = SimpleNamespace(getReqId=self.get_request_id)

    def get_request_id(self):
        self.next_id += 1
        return self.next_id

    def managedAccounts(self):
        return self.accounts

    def placeOrder(self, contract, order):
        if not order.orderId:
            order.orderId = self.get_request_id()
        self.placed.append(order)
        return SimpleNamespace(order=order)


@pytest.fixture
def account_bound_api(monkeypatch, tmp_path):
    import vibe.trading_bot.brokers.interactive_brokers as ib_module

    monkeypatch.setattr(ib_module, "IB", AccountBoundIB)
    return InteractiveBrokersAPI(
        account_id="DU-SYNTHETIC", execution_db_path=str(tmp_path / "executions.db"),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["market", "limit", "stop"])
async def test_regular_orders_bind_actual_account(account_bound_api, kind):
    api = account_bound_api
    order = BrokerOrder(
        "QQQ", "buy", 1, order_type=kind, limit_price=100, stop_price=101,
    )
    order_id = await api.submit_order(order, qualified_contract=object())
    assert api.ib.placed[0].account == "DU-SYNTHETIC"
    assert api.get_submitted_order(order_id).account_id == "DU-SYNTHETIC"


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [1, 2])
async def test_every_bracket_and_oca_leg_binds_account(account_bound_api, count):
    api = account_bound_api
    brackets = [
        (
            BrokerOrder("QQQ", side, 1, "stop", stop_price=101, oca_group="synthetic"),
            BrokerOrder("QQQ", "sell" if side == "buy" else "buy", 1, "stop", stop_price=99),
        )
        for side in ["buy", "sell"][:count]
    ]
    ids = await api.submit_oca_brackets(brackets, qualified_contract=object())
    assert len(ids) == count
    assert all(order.account == "DU-SYNTHETIC" for order in api.ib.placed)
    assert all(order.ocaGroup == "" for order in api.ib.placed[1::2])
    assert all(order.parentId for order in api.ib.placed[1::2])


@pytest.mark.asyncio
@pytest.mark.parametrize("accounts", [[], ["DU-OTHER"], [""]])
@pytest.mark.parametrize("bracket", [False, True])
async def test_invisible_expected_account_prevents_any_transmission(
    account_bound_api, accounts, bracket,
):
    api = account_bound_api
    api.ib.accounts = accounts
    entry = BrokerOrder("QQQ", "buy", 1)
    with pytest.raises(RuntimeError, match="Expected IB account"):
        if bracket:
            await api.submit_oca_brackets(
                [(entry, BrokerOrder("QQQ", "sell", 1, "stop", stop_price=99))],
                qualified_contract=object(),
            )
        else:
            await api.submit_order(entry, qualified_contract=object())
    assert api.ib.placed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["position", "option", "pending_cancel", "other_client", "commission", "unknown_position", "unknown_order", "unknown_execution"])
async def test_fresh_shutdown_blocks_exposure_and_incomplete_identity(
    account_bound_api, failure, monkeypatch,
):
    api = account_bound_api
    positions = []
    trades = []
    executions = []
    if failure in {"position", "option", "unknown_position"}:
        positions = [SimpleNamespace(
            account=None if failure == "unknown_position" else "DU-SYNTHETIC",
            position=0.5, contract=SimpleNamespace(secType="OPT" if failure == "option" else "STK"),
        )]
    elif failure in {"pending_cancel", "other_client", "unknown_order"}:
        trades = [SimpleNamespace(
            order=SimpleNamespace(
                account=None if failure == "unknown_order" else "DU-SYNTHETIC",
                clientId=202 if failure == "other_client" else 201,
            ),
            orderStatus=SimpleNamespace(status="PendingCancel"),
        )]
    else:
        executions = [{
            "account_id": None if failure == "unknown_execution" else "DU-SYNTHETIC",
            "commission": None,
        }]

    async def request_positions():
        return positions

    async def request_orders():
        return trades

    api.ib.reqPositionsAsync = request_positions
    api.ib.reqAllOpenOrdersAsync = request_orders
    monkeypatch.setattr(api, "list_durable_executions", lambda: executions)
    if failure.startswith("unknown"):
        with pytest.raises(RuntimeError, match="visibility is incomplete"):
            await api.get_fresh_shutdown_observation()
    else:
        observation = await api.get_fresh_shutdown_observation()
        assert not observation.flat_and_settled
        with pytest.raises(RuntimeError, match="unsafe"):
            api.assert_shutdown_observation_current(observation)
    assert api.ib.placed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["timeout", "missing", "disconnect", "late_event", "missing_executions"])
async def test_shutdown_queries_fail_closed(account_bound_api, failure):
    api = account_bound_api
    api.account_data_timeout_seconds = 0.01

    async def positions():
        if failure == "timeout":
            await asyncio.Event().wait()
        return None if failure == "missing" else []

    async def orders():
        if failure == "disconnect":
            api.ib.connected = False
            api._handle_ib_disconnect()
        if failure == "late_event":
            api._record_broker_event()
        return []

    api.ib.reqPositionsAsync = positions
    api.ib.reqAllOpenOrdersAsync = orders
    if failure == "missing_executions":
        async def unavailable_executions():
            return None
        api.ib.reqExecutionsAsync = unavailable_executions
    with pytest.raises((RuntimeError, TimeoutError)):
        await api.get_fresh_shutdown_observation()


@pytest.mark.asyncio
async def test_safe_fresh_observation_ignores_local_cache_but_expires_on_any_event(account_bound_api, monkeypatch):
    api = account_bound_api
    api.ib.positions = lambda: [SimpleNamespace(account="DU-SYNTHETIC", position=9)]

    async def fresh_positions():
        return [SimpleNamespace(account="DU-OTHER", position=10)]

    async def fresh_orders():
        return []

    api.ib.reqPositionsAsync = fresh_positions
    api.ib.reqAllOpenOrdersAsync = fresh_orders
    monkeypatch.setattr(api, "list_durable_executions", lambda: [
        {"account_id": "DU-OTHER", "commission": None},
    ])
    observation = await api.get_fresh_shutdown_observation()
    assert observation.unresolved_commissions == 0
    api.assert_shutdown_observation_current(observation)
    with pytest.raises(RuntimeError, match="stale"):
        api.assert_shutdown_observation_current(
            replace(observation, observed_at=observation.observed_at - timedelta(seconds=6)),
        )
    api._record_broker_event()
    with pytest.raises(RuntimeError, match="invalidated"):
        api.assert_shutdown_observation_current(observation)
    assert api.execution_store.list_submitted_orders() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [
    "copied", "journal_change", "failed_fresh_request", "event_during_verify", "position_event",
])
async def test_broker_observation_requires_own_completed_request_and_current_journal(
    account_bound_api, monkeypatch, failure,
):
    api = account_bound_api

    async def empty_request():
        return []

    api.ib.reqPositionsAsync = empty_request
    api.ib.reqAllOpenOrdersAsync = empty_request
    observation = await api.get_fresh_shutdown_observation()
    api.assert_shutdown_observation_current(observation)
    if failure == "copied":
        observation = replace(observation)
    elif failure == "journal_change":
        connection = api.execution_store._connection()
        connection.execute(
            """INSERT INTO ib_executions
               (execution_id, broker_order_id, symbol, side, quantity, price, filled_at,
                created_at, updated_at) VALUES ('synthetic', '1', 'QQQ', 'buy', 1, 100,
                '2026-12-04T14:28:00+00:00', 'synthetic', 'synthetic')"""
        )
        connection.commit()
    elif failure == "failed_fresh_request":
        async def incomplete_positions():
            return None
        api.ib.reqPositionsAsync = incomplete_positions
        with pytest.raises(RuntimeError, match="visibility is unavailable"):
            await api.get_fresh_shutdown_observation()
    elif failure == "position_event":
        api.ib.positionEvent.handler(SimpleNamespace(account="DU-SYNTHETIC", position=1))
    else:
        original = api.execution_store.durable_fingerprint

        def interrupted_readback():
            result = original()
            api._record_broker_event()
            return result
        monkeypatch.setattr(api.execution_store, "durable_fingerprint", interrupted_readback)
    with pytest.raises(RuntimeError):
        api.assert_shutdown_observation_current(observation)
    assert api.ib.placed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["position", "order", "expired", "fresh"])
async def test_async_callbacks_and_response_age_are_not_hidden_by_slow_journal_verification(
    account_bound_api, monkeypatch, change,
):
    import vibe.trading_bot.brokers.interactive_brokers as module

    api = account_bound_api
    initial = datetime(2026, 12, 4, 21, 5, tzinfo=timezone.utc)
    clock = [initial]
    fake_datetime = Mock(wraps=datetime)
    fake_datetime.now.side_effect = lambda *args: clock[0]
    monkeypatch.setattr(module, "datetime", fake_datetime)

    async def empty():
        return []
    api.ib.reqPositionsAsync = empty
    api.ib.reqAllOpenOrdersAsync = empty
    started = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    original = api.execution_store.durable_fingerprint

    def slow_readback():
        loop.call_soon_threadsafe(started.set)
        if not release.wait(timeout=2):
            raise TimeoutError("Event loop did not process queued work during journal verification")
        return original()

    monkeypatch.setattr(api.execution_store, "durable_fingerprint", slow_readback)
    request = asyncio.create_task(api.get_fresh_shutdown_observation())
    try:
        await asyncio.wait_for(started.wait(), timeout=1)
        if change in {"position", "order"}:
            event = api.ib.positionEvent if change == "position" else api.ib.openOrderEvent
            loop.call_soon(event.handler, SimpleNamespace(account="DU-SYNTHETIC", position=1))
            await asyncio.sleep(0)
        else:
            clock[0] += timedelta(seconds=6 if change == "expired" else 2)
        release.set()
        if change == "fresh":
            observation = await request
            assert observation.observed_at == observation.positions_available_at == initial
            assert observation.orders_available_at == observation.executions_available_at == initial
            assert observation.journal_verified_at == initial + timedelta(seconds=2)
        else:
            with pytest.raises(RuntimeError, match="events changed|responses expired"):
                await request
            assert api._last_shutdown_observation is None
    finally:
        release.set()
        await asyncio.gather(request, return_exceptions=True)
    assert api.ib.placed == []


@pytest.mark.asyncio
async def test_cancelled_journal_request_cannot_publish_late_or_overlap_readbacks(account_bound_api, monkeypatch):
    api = account_bound_api

    async def empty():
        return []
    api.ib.reqPositionsAsync = empty
    api.ib.reqAllOpenOrdersAsync = empty
    started = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    original = api.execution_store.durable_fingerprint

    def slow_readback():
        loop.call_soon_threadsafe(started.set)
        if not release.wait(timeout=2):
            raise TimeoutError("Synthetic unreleased verification")
        return original()
    monkeypatch.setattr(api.execution_store, "durable_fingerprint", slow_readback)
    request = asyncio.create_task(api.get_fresh_shutdown_observation())
    try:
        await asyncio.wait_for(started.wait(), timeout=1)
        request.cancel()
        with pytest.raises(asyncio.CancelledError):
            await request
        with pytest.raises(RuntimeError, match="still running"):
            await api.get_fresh_shutdown_observation()
        assert api._last_shutdown_observation is None
    finally:
        release.set()
        if api._journal_readback_task is not None:
            await asyncio.shield(api._journal_readback_task)
    assert api._last_shutdown_observation is None


@pytest.mark.asyncio
async def test_missing_summary_account_is_not_success_shaped(account_bound_api):
    async def summary(account):
        return [SimpleNamespace(account="DU-OTHER")]

    api = account_bound_api
    api.ib.accountSummaryAsync = summary
    with pytest.raises(RuntimeError, match="account summary"):
        await api.get_account_info()


@pytest.mark.asyncio
async def test_conflicting_order_account_rejected_before_placing(account_bound_api):
    api = account_bound_api
    with pytest.raises(ValueError, match="Order account"):
        await api.submit_order(
            BrokerOrder("QQQ", "buy", 1, account_id="DU-OTHER"),
            qualified_contract=object(),
        )
    assert api.ib.placed == []