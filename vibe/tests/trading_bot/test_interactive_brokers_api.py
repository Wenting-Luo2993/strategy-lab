"""Unit tests for Interactive Brokers API error handling."""

import pytest
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import threading
from unittest.mock import AsyncMock, Mock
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
@pytest.mark.parametrize("settled", [True, False])
async def test_new_execution_period_preserves_prior_broker_settlement_without_republishing_performance(
    account_bound_api, settled,
):
    from ib_insync import CommissionReport, Execution, Fill, Stock

    api = account_bound_api
    boundary = datetime.now(timezone.utc) - timedelta(minutes=5)
    api.execution_history_start = boundary
    published = []
    api.add_execution_listener(published.append)
    for execution_id, filled_at in (("prior-period", boundary - timedelta(seconds=1)), ("new-period", boundary)):
        fill = Fill(
            Stock("QQQ", "SMART", "USD"),
            Execution(execId=execution_id, acctNumber=api.account_id, orderId=101, permId=201,
                      side="BOT", shares=1, price=100, time=filled_at),
            CommissionReport(execId=execution_id, commission=1, currency="USD") if settled else CommissionReport(),
            filled_at,
        )
        api._ingest_fill(None, fill)
    assert [execution["execution_id"] for execution in published] == ["new-period"]
    assert [execution["execution_id"] for execution in api.list_durable_executions()] == ["new-period"]
    assert {execution["execution_id"] for execution in api.list_durable_executions(
        include_prior_history=True,
    )} == {"prior-period", "new-period"}
    api.ib.reqPositionsAsync = AsyncMock(return_value=[])
    api.ib.reqAllOpenOrdersAsync = AsyncMock(return_value=[])
    observation = await api.get_fresh_shutdown_observation()
    assert observation.unresolved_commissions == (0 if settled else 2)
    assert observation.flat_and_settled is settled
    assert api.ib.placed == []
    api.execution_store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("latest_settled,other_pending", [(True, False), (False, False), (True, True)])
async def test_shutdown_settlement_uses_only_matching_latest_revisions(
    account_bound_api, latest_settled, other_pending,
):
    from ib_insync import CommissionReport, Execution, Fill, Stock

    api = account_bound_api
    api.ib.reqPositionsAsync = AsyncMock(return_value=[])
    api.ib.reqAllOpenOrdersAsync = AsyncMock(return_value=[])
    api.execution_history_start = datetime.now(timezone.utc)
    filled_at = api.execution_history_start - timedelta(days=1)
    for execution_id, settled in (
        ("a.b.01.02", latest_settled), ("a.b.01.01", not latest_settled), ("a.b.02.01", not other_pending),
    ):
        api._ingest_fill(None, Fill(
            Stock("QQQ", "SMART", "USD"),
            Execution(execId=execution_id, acctNumber=api.account_id, orderId=101, permId=201,
                      side="BOT", shares=1, price=100, time=filled_at),
            CommissionReport(execId=execution_id, commission=0, currency="USD") if settled else CommissionReport(),
            filled_at,
        ))
    observation = await api.get_fresh_shutdown_observation()
    assert observation.unresolved_commissions == int(not latest_settled) + int(other_pending)
    assert observation.flat_and_settled is (latest_settled and not other_pending)
    assert len(api.list_durable_executions(include_prior_history=True)) == 3
    assert api.ib.placed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("original", ["a.b.01.01", "a.b.01.00"])
async def test_shutdown_refuses_unrelated_order_as_a_commission_correction(account_bound_api, monkeypatch, original):
    api = account_bound_api
    api.ib.reqPositionsAsync = AsyncMock(return_value=[])
    api.ib.reqAllOpenOrdersAsync = AsyncMock(return_value=[])
    common = {"account_id": api.account_id, "symbol": "QQQ", "side": "buy"}
    monkeypatch.setattr(api, "list_durable_executions", lambda: [
        {**common, "execution_id": original, "permanent_order_id": "201", "commission": None},
        {**common, "execution_id": "a.b.01.02", "permanent_order_id": "202", "commission": 0.17},
    ])
    with pytest.raises(RuntimeError, match="correction identity"):
        await api.get_fresh_shutdown_observation()


@pytest.mark.parametrize("missing", ["account", "time", "timezone"])
def test_new_execution_period_never_infers_missing_broker_provenance(account_bound_api, missing):
    api = account_bound_api
    api.execution_history_start = datetime.now(timezone.utc)
    execution = SimpleNamespace(
        execId="ambiguous", orderId=101, permId=201, acctNumber=api.account_id,
        time=datetime.now(timezone.utc), side="BOT", shares=1, price=100,
    )
    if missing == "account":
        execution.acctNumber = ""
    elif missing == "time":
        execution.time = None
    else:
        execution.time = execution.time.replace(tzinfo=None)
    fill = SimpleNamespace(execution=execution, contract=SimpleNamespace(symbol="QQQ", currency="USD"))
    with pytest.raises(RuntimeError, match="requires"):
        api._ingest_fill(None, fill)
    assert api.list_durable_executions(include_prior_history=True) == []
    assert api.ib.placed == []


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


class ControlledTransport(asyncio.Transport):
    """No socket: exercise the installed SDK's actual protocol-close callback."""

    def __init__(self, connection):
        self.connection = connection
        self.close_started = asyncio.Event()
        self.writes = 0

    def write(self, data):
        self.writes += 1

    def write_eof(self):
        pass

    def close(self):
        self.close_started.set()

    def finish(self, error=None):
        if self.connection.transport is not None:
            self.connection.connection_lost(error)


@pytest.fixture
def terminal_broker(tmp_path, monkeypatch):
    from ib_insync.client import Client

    api = InteractiveBrokersAPI(
        account_id="DU-SYNTHETIC", client_id=201,
        execution_db_path=str(tmp_path / "terminal.sqlite3"),
    )
    client = api.ib.client
    client.connState = Client.CONNECTED
    client._apiReady = True
    api.ib.wrapper.accounts = ["DU-SYNTHETIC"]
    transport = ControlledTransport(client.conn)
    client.conn.transport = transport
    monkeypatch.setattr(api.ib, "reqPositionsAsync", AsyncMock(return_value=[]))
    monkeypatch.setattr(api.ib, "reqAllOpenOrdersAsync", AsyncMock(return_value=[]))
    monkeypatch.setattr(api.ib, "reqExecutionsAsync", AsyncMock(return_value=[]))
    monkeypatch.setattr(api.ib, "cancelOrder", Mock(side_effect=AssertionError("Venue cancellation")))
    monkeypatch.setattr(api.ib, "placeOrder", Mock(side_effect=AssertionError("Venue placement")))
    started = asyncio.Queue()
    original_tick_request = api.ib.reqTickByTickData

    def tick_request(contract, *args):
        ticker = original_tick_request(contract, *args)
        started.put_nowait(contract.symbol)
        return ticker

    async def qualify(contract):
        contract.conId = 77 if contract.secType == "CASH" else 1
        return [contract]

    monkeypatch.setattr(api.ib, "reqTickByTickData", tick_request)
    monkeypatch.setattr(api.ib, "qualifyContractsAsync", qualify)
    yield api, transport, started
    api.ib.disconnect()
    transport.finish()
    api.execution_store.close()


@pytest.mark.asyncio
async def test_terminal_close_waits_for_actual_transport_and_seals_future_work(terminal_broker):
    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    closing = asyncio.create_task(api.close_owner(observation))
    await asyncio.wait_for(transport.close_started.wait(), 1)
    assert not api.ib.isConnected() and transport.connection.transport is transport
    assert not closing.done() and api._closure_evidence is None
    with pytest.raises(RuntimeError, match="terminally closed"):
        await api.connect()
    with pytest.raises(RuntimeError, match="terminally closed"):
        await api.submit_order(BrokerOrder("QQQ", "buy", 1), qualified_contract=object())
    with pytest.raises(RuntimeError, match="terminally closed"):
        await api.cancel_order("unknown")
    transport.finish()
    evidence = await closing
    assert evidence.observation is observation
    assert await api.close_owner(observation) is evidence
    api.assert_closure_current(evidence)
    api.ib.placeOrder.assert_not_called()
    api.ib.cancelOrder.assert_not_called()
    with pytest.raises(RuntimeError, match="another broker observation"):
        await api.close_owner(replace(observation))
    with pytest.raises(RuntimeError, match="after transport"):
        api._record_broker_event()
    with pytest.raises(RuntimeError, match="invalidated"):
        api.assert_closure_current(evidence)
    with pytest.raises(RuntimeError, match="invalidated"):
        await api.close_owner(observation)


@pytest.mark.asyncio
async def test_terminal_close_drains_owned_stock_and_fx_without_canceling_orders(terminal_broker):
    api, transport, started = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    stock = asyncio.create_task(api.get_market_data("QQQ"))
    fx = asyncio.create_task(api.get_fx_quote())
    assert {await asyncio.wait_for(started.get(), 1) for _ in range(2)} == {"QQQ", "USD"}
    closing = asyncio.create_task(api.close_owner(observation))
    for request in (stock, fx):
        with pytest.raises(RuntimeError, match="terminal"):
            await request
    await asyncio.wait_for(transport.close_started.wait(), 1)
    assert not api._operations and not api._quote_requests and api._fx_task is None
    assert not api.ib.wrapper.ticker2ReqId["mktData"]
    assert not api.ib.wrapper.ticker2ReqId["BidAsk"]
    transport.finish()
    api.assert_closure_current(await closing)
    api.ib.cancelOrder.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["regular", "bracket", "oca", "protective"])
async def test_terminal_close_blocks_pending_qualification_before_any_transmission(
    terminal_broker, monkeypatch, kind,
):
    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    entered, release = asyncio.Event(), asyncio.Event()

    async def qualify(contract):
        entered.set()
        await release.wait()
        return [contract]

    monkeypatch.setattr(api.ib, "qualifyContractsAsync", qualify)
    entry = BrokerOrder("QQQ", "buy", 1)
    protection = BrokerOrder("QQQ", "sell", 1, "stop", stop_price=99, order_role="protective_stop")
    if kind in {"bracket", "oca"}:
        operation = api.submit_oca_brackets([(entry, protection)] * (2 if kind == "oca" else 1))
    elif kind == "protective":
        operation = api.submit_standalone_stop(protection)
    else:
        operation = api.submit_order(entry)
    submission = asyncio.create_task(operation)
    await entered.wait()
    closing = asyncio.create_task(api.close_owner(observation))
    await asyncio.sleep(0)
    assert not closing.done() and not transport.close_started.is_set()
    release.set()
    with pytest.raises(RuntimeError, match="terminally closed"):
        await submission
    await asyncio.wait_for(transport.close_started.wait(), 1)
    transport.finish()
    await closing
    api.ib.placeOrder.assert_not_called()
    api.ib.cancelOrder.assert_not_called()
    assert api.execution_store.list_submitted_orders() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["cancel", "timeout"])
async def test_interrupted_terminal_caller_retains_actual_transport_join(
    terminal_broker, monkeypatch, interruption,
):
    import vibe.trading_bot.brokers.interactive_brokers as module

    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    monkeypatch.setattr(module, "_TERMINAL_CLOSE_TIMEOUT_SECONDS", .02 if interruption == "timeout" else 5)
    closing = asyncio.create_task(api.close_owner(observation))
    await asyncio.wait_for(transport.close_started.wait(), 1)
    if interruption == "cancel":
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing
    else:
        with pytest.raises(RuntimeError, match="retained closure"):
            await closing
    assert api._terminal_task is not None and not api._terminal_task.done()
    assert api._closure_evidence is None
    monkeypatch.setattr(module, "_TERMINAL_CLOSE_TIMEOUT_SECONDS", 5)
    transport.finish()
    evidence = await api.close_owner(observation)
    api.assert_closure_current(evidence)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["position", "error", "replacement", "expired"])
async def test_transport_close_faults_never_publish_terminal_evidence(
    terminal_broker, monkeypatch, failure,
):
    import vibe.trading_bot.brokers.interactive_brokers as module
    from ib_insync.connection import Connection

    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    closing = asyncio.create_task(api.close_owner(observation))
    await asyncio.wait_for(transport.close_started.wait(), 1)
    if failure == "position":
        api.ib.positionEvent.emit(SimpleNamespace(account="DU-SYNTHETIC", position=1))
    elif failure == "replacement":
        api.ib.client.conn = Connection()
    elif failure == "expired":
        fake_datetime = Mock(wraps=datetime)
        fake_datetime.now.return_value = observation.observed_at + timedelta(seconds=6)
        monkeypatch.setattr(module, "datetime", fake_datetime)
    transport.finish(RuntimeError("Synthetic transport failure") if failure == "error" else None)
    with pytest.raises(RuntimeError, match="transport|expired"):
        await closing
    assert api._closure_evidence is None
    api.ib.cancelOrder.assert_not_called()


@pytest.mark.asyncio
async def test_final_execution_callback_is_preserved_and_its_async_writer_joined(terminal_broker):
    from ib_insync import CommissionReport, Execution, Fill, Stock

    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    entered, release = asyncio.Event(), asyncio.Event()
    published = []

    async def listener(execution):
        entered.set()
        await release.wait()
        published.append(execution["execution_id"])

    api.add_execution_listener(listener)
    closing = asyncio.create_task(api.close_owner(observation))
    await transport.close_started.wait()
    fill = Fill(
        Stock("QQQ", "SMART", "USD"),
        Execution(execId="synthetic-final", acctNumber="DU-SYNTHETIC", orderId=101,
                  permId=201, side="BOT", shares=1, price=100, time=datetime.now(timezone.utc)),
        CommissionReport(execId="synthetic-final", commission=1, currency="USD"),
        datetime.now(timezone.utc),
    )
    api.ib.execDetailsEvent.emit(None, fill)
    await entered.wait()
    assert api.execution_store.get_execution("synthetic-final") is not None
    transport.finish()
    await asyncio.sleep(0)
    assert not closing.done()
    release.set()
    with pytest.raises(RuntimeError, match="broker events changed"):
        await closing
    assert published == ["synthetic-final"] and not api._listener_tasks
    assert api._closure_evidence is None


@pytest.mark.asyncio
async def test_terminal_close_joins_retained_journal_thread_after_reader_cancellation(
    terminal_broker, monkeypatch,
):
    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    entered, release = asyncio.Event(), threading.Event()
    original = api.execution_store.durable_fingerprint
    loop = asyncio.get_running_loop()

    def readback():
        loop.call_soon_threadsafe(entered.set)
        if not release.wait(2):
            raise TimeoutError("Synthetic journal worker not released")
        return original()

    monkeypatch.setattr(api.execution_store, "durable_fingerprint", readback)
    reader = asyncio.create_task(api._verify_journal_off_loop())
    await entered.wait()
    reader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await reader
    closing = asyncio.create_task(api.close_owner(observation))
    try:
        await asyncio.sleep(0)
        assert not closing.done() and not transport.close_started.is_set()
        release.set()
        await asyncio.wait_for(transport.close_started.wait(), 1)
        transport.finish()
        await closing
    finally:
        release.set()
        await asyncio.gather(closing, return_exceptions=True)


@pytest.mark.asyncio
async def test_quote_cleanup_failure_blocks_terminal_close_without_venue_cancel(
    terminal_broker, monkeypatch,
):
    api, transport, started = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    monkeypatch.setattr(api.ib, "cancelMktData", Mock(side_effect=RuntimeError("Synthetic cleanup failure")))
    quote = asyncio.create_task(api.get_market_data("QQQ"))
    await asyncio.wait_for(started.get(), 1)
    closing = asyncio.create_task(api.close_owner(observation))
    with pytest.raises(RuntimeError, match="cleanup failure"):
        await quote
    with pytest.raises(RuntimeError, match="producer/callback failed"):
        await closing
    assert not transport.close_started.is_set() and api._closure_evidence is None
    api.ib.cancelOrder.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["summary", "pnl", "fx"])
async def test_accepted_broker_reader_cannot_start_new_request_after_terminal_seal(
    terminal_broker, monkeypatch, kind,
):
    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    lock = {
        "summary": api._account_summary_lock, "pnl": api._pnl_request_lock, "fx": api._fx_lock,
    }[kind]
    await lock.acquire()
    request = Mock(side_effect=AssertionError("Late account request"))
    if kind == "summary":
        monkeypatch.setattr(api.ib.client, "reqAccountSummary", request)
        reading = asyncio.create_task(api._request_account_summary())
    elif kind == "pnl":
        monkeypatch.setattr(api.ib, "reqPnL", request)
        reading = asyncio.create_task(api._request_account_pnl("DU-SYNTHETIC"))
    else:
        monkeypatch.setattr(api.ib, "qualifyContractsAsync", request)
        reading = asyncio.create_task(api.get_fx_quote())
    await asyncio.sleep(0)
    closing = asyncio.create_task(api.close_owner(observation))
    await asyncio.sleep(0)
    assert not closing.done()
    lock.release()
    with pytest.raises(RuntimeError, match="terminally closed"):
        await reading
    await asyncio.wait_for(transport.close_started.wait(), 1)
    transport.finish()
    await closing
    request.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["failed", "cancelled"])
async def test_terminal_drain_checks_finished_callback_even_before_its_done_hook(
    terminal_broker, failure,
):
    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    callback = asyncio.get_running_loop().create_future()
    if failure == "cancelled":
        callback.cancel()
    else:
        callback.set_exception(RuntimeError("Synthetic callback failure"))
    api._listener_tasks.add(callback)
    with pytest.raises(RuntimeError, match="producer/callback failed"):
        await api.close_owner(observation)
    assert api._closure_evidence is None and not transport.close_started.is_set()


@pytest.mark.asyncio
async def test_late_callback_during_final_hash_cannot_write_or_publish_closure(
    terminal_broker, monkeypatch,
):
    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    entered, release = asyncio.Event(), threading.Event()
    loop = asyncio.get_running_loop()
    original = api.execution_store.durable_fingerprint

    def readback():
        loop.call_soon_threadsafe(entered.set)
        if not release.wait(2):
            raise TimeoutError("Synthetic final hash not released")
        return original()

    monkeypatch.setattr(api.execution_store, "durable_fingerprint", readback)
    closing = asyncio.create_task(api.close_owner(observation))
    try:
        await transport.close_started.wait()
        transport.finish()
        await entered.wait()
        loop.call_soon(api.ib.positionEvent.emit, SimpleNamespace(account="DU-SYNTHETIC", position=1))
        await asyncio.sleep(0)
        assert api._producer_failed
        release.set()
        with pytest.raises(RuntimeError, match="broker events changed"):
            await closing
        assert api._closure_evidence is None and api.list_durable_executions() == []
    finally:
        release.set()
        await asyncio.gather(closing, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["orders", "journal"])
async def test_reconciliation_never_publishes_monotonically_expired_responses(
    terminal_broker, monkeypatch, phase,
):
    import vibe.trading_bot.brokers.interactive_brokers as module

    api, transport, _ = terminal_broker
    initial = datetime(2026, 12, 4, 21, 5, tzinfo=timezone.utc)
    wall = [initial]
    elapsed = [100.0]
    fake_datetime = Mock(wraps=datetime)
    fake_datetime.now.side_effect = lambda *args: wall[0]
    monkeypatch.setattr(module, "datetime", fake_datetime)
    monkeypatch.setattr(module, "monotonic", lambda: elapsed[0])

    def expire():
        wall[0] = initial + timedelta(seconds=3)
        elapsed[0] = 106

    if phase == "orders":
        async def orders():
            expire()
            return []
        monkeypatch.setattr(api.ib, "reqAllOpenOrdersAsync", orders)
    else:
        original = api._verify_journal_off_loop

        async def verified():
            digest = await original()
            expire()
            return digest
        monkeypatch.setattr(api, "_verify_journal_off_loop", verified)
    with pytest.raises(RuntimeError, match="responses expired"):
        await api.get_fresh_shutdown_observation()
    assert api._last_shutdown_observation is None
    assert api._observation_available_monotonic is None and api._observation_last_check is None
    assert not transport.close_started.is_set() and api._closure_evidence is None


@pytest.mark.asyncio
@pytest.mark.parametrize("handoff", ["verification_retreat", "currentness_retreat", "monotonic_expired"])
async def test_terminal_handoff_preserves_original_response_clock_and_high_water(
    terminal_broker, monkeypatch, handoff,
):
    import vibe.trading_bot.brokers.interactive_brokers as module

    api, transport, _ = terminal_broker
    initial = datetime(2026, 12, 4, 21, 5, tzinfo=timezone.utc)
    wall = [initial]
    elapsed = [100.0]
    fake_datetime = Mock(wraps=datetime)
    fake_datetime.now.side_effect = lambda *args: wall[0]
    monkeypatch.setattr(module, "datetime", fake_datetime)
    monkeypatch.setattr(module, "monotonic", lambda: elapsed[0])
    original = api._verify_journal_off_loop

    async def verified():
        digest = await original()
        wall[0] = initial + timedelta(seconds=3)
        elapsed[0] += 3
        return digest

    monkeypatch.setattr(api, "_verify_journal_off_loop", verified)
    observation = await api.get_fresh_shutdown_observation()
    assert observation.journal_verified_at == initial + timedelta(seconds=3)
    if handoff == "monotonic_expired":
        wall[0] = initial + timedelta(seconds=4)
        elapsed[0] = 106
    elif handoff == "currentness_retreat":
        wall[0] = initial + timedelta(seconds=4)
        elapsed[0] = 104
        api.assert_management_observation_current(observation)
        wall[0] = initial + timedelta(seconds=3.5)
    else:
        wall[0] = initial + timedelta(seconds=2.5)
    with pytest.raises(RuntimeError, match="expired or clocks retreated"):
        api.assert_management_observation_current(observation)
    with pytest.raises(RuntimeError, match="expired or clocks retreated"):
        await api.close_owner(observation)
    assert api.ib.isConnected() and not api._producers_closing
    assert api._terminal_task is None and api._closure_evidence is None
    assert not transport.close_started.is_set()
    api.ib.cancelOrder.assert_not_called()
    api.ib.placeOrder.assert_not_called()


@pytest.mark.asyncio
async def test_closure_rejects_clock_retreat_after_transport_check_even_after_response_time(
    terminal_broker, monkeypatch,
):
    import vibe.trading_bot.brokers.interactive_brokers as module

    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    clock = [observation.journal_verified_at + timedelta(seconds=1)]
    fake_datetime = Mock(wraps=datetime)
    fake_datetime.now.side_effect = lambda *args: clock[0]
    monkeypatch.setattr(module, "datetime", fake_datetime)
    original = api.execution_store.durable_fingerprint

    def readback():
        clock[0] -= timedelta(seconds=1)
        return original()

    monkeypatch.setattr(api.execution_store, "durable_fingerprint", readback)
    closing = asyncio.create_task(api.close_owner(observation))
    await transport.close_started.wait()
    clock[0] += timedelta(seconds=2)
    transport.finish()
    with pytest.raises(RuntimeError, match="clocks retreated"):
        await closing
    assert clock[0] > observation.observed_at and api._closure_evidence is None


@pytest.mark.asyncio
async def test_nonflat_terminal_request_preserves_management_and_never_cancels_protection(terminal_broker):
    api, transport, _ = terminal_broker
    api.ib.reqAllOpenOrdersAsync.return_value = [SimpleNamespace(
        order=SimpleNamespace(account="DU-SYNTHETIC", clientId=202),
        orderStatus=SimpleNamespace(status="Submitted"),
    )]
    observation = await api.get_fresh_shutdown_observation()
    with pytest.raises(RuntimeError, match="unsafe"):
        await api.close_owner(observation)
    assert not api._producers_closing and api.ib.isConnected()
    assert not transport.close_started.is_set()
    api.ib.cancelOrder.assert_not_called()


@pytest.mark.asyncio
async def test_terminal_close_refuses_unsupported_transport_without_sealing(account_bound_api):
    api = account_bound_api
    api.ib.reqPositionsAsync = AsyncMock(return_value=[])
    api.ib.reqAllOpenOrdersAsync = AsyncMock(return_value=[])
    observation = await api.get_fresh_shutdown_observation()
    with pytest.raises(RuntimeError, match="actual IB transport"):
        await api.close_owner(observation)
    assert not api._producers_closing and api.ib.isConnected()


@pytest.mark.asyncio
async def test_producer_self_join_cannot_report_terminal_success(terminal_broker):
    api, transport, _ = terminal_broker
    observation = await api.get_fresh_shutdown_observation()
    async with api._producer_operation():
        with pytest.raises(RuntimeError, match="cannot join its own"):
            await api.close_owner(observation)
    with pytest.raises(RuntimeError, match="producer/callback failed"):
        await api.close_owner(observation)
    assert not transport.close_started.is_set() and api._closure_evidence is None


@pytest.mark.asyncio
async def test_failed_order_status_writer_is_not_forgotten_by_later_fresh_reconciliation(
    terminal_broker, monkeypatch,
):
    api, transport, _ = terminal_broker
    order = BrokerOrder(
        "QQQ", "buy", 1, broker_order_id="101", order_identity="sl:synthetic",
    )
    api._submitted_orders["101"] = order
    writer = Mock(side_effect=RuntimeError("Synthetic journal failure"))
    with monkeypatch.context() as patch:
        patch.setattr(api.execution_store, "upsert_submitted_order", writer)
        with pytest.raises(RuntimeError, match="journal failure"):
            api._handle_order_status(SimpleNamespace(
                order=SimpleNamespace(orderId=101, orderRef=order.order_identity, permId=201),
            ))
    observation = await api.get_fresh_shutdown_observation()
    assert observation.flat_and_settled
    with pytest.raises(RuntimeError, match="producer/callback failed"):
        await api.close_owner(observation)
    assert not transport.close_started.is_set() and api._closure_evidence is None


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