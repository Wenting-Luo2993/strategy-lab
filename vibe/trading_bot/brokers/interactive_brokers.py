"""Interactive Brokers paper/live adapter built on ib_insync."""

from __future__ import annotations

import asyncio
import inspect
import logging
import math
import uuid
from dataclasses import dataclass, replace
from contextlib import ExitStack, asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from functools import wraps
from threading import Lock
from time import monotonic
from types import SimpleNamespace
from typing import Any, Awaitable, Callable, Dict, List, Optional

from vibe.common.execution.base import PartialPlacementError
from vibe.common.models import Position
from vibe.common.models.account_evidence import money
from vibe.common.risk.capital_policy import CapitalAllocation, CapitalPolicy
from vibe.common.risk.capital_sleeve import SYMBOLS, sleeve_equity
from vibe.common.risk.valuation import (
    SoftwareUSDValuation, FxQuote, ObservedCADAcceptance, require_observed_cad_acceptance,
    finite_money,
)
from vibe.trading_bot.brokers.base import (
    BrokerAccount,
    BrokerEntryGuard,
    BrokerOrder,
    BrokerPosition,
    BrokerQuote,
    BrokerShutdownObservation,
    FillEvent,
)
from vibe.trading_bot.brokers.account_updates import OwnedAccountUpdates
from vibe.trading_bot.storage.ib_execution_store import (
    IBExecutionStore, permanent_order_identity, dedupe_corrections, execution_revision,
)
from vibe.trading_bot.storage.sqlite_store import SQLiteFileBinding

try:
    from ib_insync import IB, Forex, LimitOrder, MarketOrder, Stock, StopOrder, Trade
    from ib_insync.connection import Connection as IBConnection
except ImportError:  # pragma: no cover - exercised by environments without ib_insync
    IB = None
    Forex = None
    LimitOrder = None
    MarketOrder = None
    Stock = None
    StopOrder = None
    Trade = Any
    IBConnection = None

logger = logging.getLogger(__name__)

_ACCOUNT_SUMMARY_TAGS = (
    "AccountType,NetLiquidation,TotalCashValue,SettledCash,"
    "AccruedCash,BuyingPower,EquityWithLoanValue,"
    "PreviousDayEquityWithLoanValue,GrossPositionValue,RegTEquity,"
    "RegTMargin,SMA,InitMarginReq,MaintMarginReq,AvailableFunds,"
    "ExcessLiquidity,Cushion,FullInitMarginReq,FullMaintMarginReq,"
    "FullAvailableFunds,FullExcessLiquidity,LookAheadNextChange,"
    "LookAheadInitMarginReq,LookAheadMaintMarginReq,"
    "LookAheadAvailableFunds,LookAheadExcessLiquidity,"
    "HighestSeverity,DayTradesRemaining,DayTradesRemainingT+1,"
    "DayTradesRemainingT+2,DayTradesRemainingT+3,"
    "DayTradesRemainingT+4,Leverage,$LEDGER:ALL"
)
_IB_UNSET_DOUBLE = 1.7976931348623157e308
_ZERO_PNL_STABILIZATION_SECONDS = 0.25
_TICK_BY_TICK_REQUEST_INTERVAL_SECONDS = 15.0
_TERMINAL_CLOSE_TIMEOUT_SECONDS = 5.0


class IBProducersClosed(RuntimeError):
    """This owning adapter cannot accept another request or transmission."""


@dataclass(frozen=True)
class BrokerClosureEvidence:
    observation: BrokerShutdownObservation
    connection_generation: int
    event_sequence: int
    journal_sha: str
    closed_at: datetime


def _retained_operation(method: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    @wraps(method)
    async def retained(self, *args, **kwargs):
        async with self._producer_operation():
            return await method(self, *args, **kwargs)
    return retained


def _broker_callback(method: Callable[..., None]) -> Callable[..., None]:
    @wraps(method)
    def callback(self, *args, **kwargs):
        self._require_event_writer()
        try:
            method(self, *args, **kwargs)
        except BaseException:
            self._producer_failed = True
            raise
    return callback


@dataclass
class _QuoteDiagnostics:
    stage: str = "pacing"
    pacing_delay_seconds: float = 0.0
    market_request_id: Optional[int] = None
    tick_request_id: Optional[int] = None
    update_events: int = 0
    timestamped_ticks: int = 0
    error_code: Optional[int] = None
    error_request_id: Optional[int] = None


@dataclass
class _SharedQuoteRequest:
    task: asyncio.Task[BrokerQuote]
    diagnostics: _QuoteDiagnostics
    users: int = 0


@dataclass
class _QuoteWaitContext:
    stage: str = "qualification"
    request: Optional[_SharedQuoteRequest] = None


class IBOperatorActionRequired(RuntimeError):
    """Raised when IB Gateway requires manual operator action before API use."""


class IBConnectionFailed(RuntimeError):
    """Raised when IB Gateway connection fails after bounded retries."""

class _FxConnectionChanged(ConnectionError):
    """Owned streaming subscription invalidated by an observed disconnect."""


class InteractiveBrokersAPI:
    """Interactive Brokers adapter for TWS or IB Gateway."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 7497,
        client_id: int = 1,
        account_id: Optional[str] = None,
        exchange: str = "SMART",
        currency: str = "USD",
        account_base_currency: Optional[str] = None,
        market_data_type: int = 1,
        connect_timeout: float = 20.0,
        connect_max_retries: int = 3,
        connect_retry_delay_seconds: float = 2.0,
        commission_report_timeout_seconds: float = 2.0,
        account_data_timeout_seconds: float = 5.0,
        model_code: str = "",
        execution_db_path: str = "./data/local/ib_executions.db",
        readonly: bool = False,
        entry_guard: Optional[BrokerEntryGuard] = None,
        execution_file_binding: SQLiteFileBinding | None = None,
        execution_history_start: datetime | None = None,
        observed_cad_acceptance: Optional[ObservedCADAcceptance] = None,
        broker_mode: str = "paper",
        capital_policy: CapitalPolicy | None = None,
    ):
        if IB is None:
            raise ImportError("ib_insync is required for InteractiveBrokersAPI")

        self.host = host
        self.port = port
        self.client_id = client_id
        self.account_id = account_id
        self.exchange = exchange
        self.currency = currency
        self.account_base_currency = account_base_currency
        self.observed_cad_acceptance = observed_cad_acceptance
        self.broker_mode = broker_mode
        self.capital_policy = capital_policy or CapitalPolicy()
        self._account_updates: OwnedAccountUpdates | None = None
        self._account_callbacks_installed = False
        self._capital_allocation: CapitalAllocation | None = None
        self.market_data_type = market_data_type
        self.connect_timeout = connect_timeout
        self.connect_max_retries = max(connect_max_retries, 1)
        self.connect_retry_delay_seconds = max(connect_retry_delay_seconds, 0.0)
        self.commission_report_timeout_seconds = max(commission_report_timeout_seconds, 0.0)
        self.account_data_timeout_seconds = max(account_data_timeout_seconds, 0.1)
        self.model_code = model_code
        self.readonly = readonly
        self.entry_guard = entry_guard
        if execution_history_start is not None and (
            execution_history_start.tzinfo is None or execution_history_start.utcoffset() is None
        ):
            raise ValueError("An execution-period boundary must be timezone-aware")
        self.execution_history_start = execution_history_start
        self.execution_store = IBExecutionStore(execution_db_path, file_binding=execution_file_binding)
        self.ib = IB()
        self._fx_lock = asyncio.Lock()
        self._fx_update = asyncio.Event()
        self._fx_task: Optional[asyncio.Task] = None
        self._fx_quote: Optional[FxQuote] = None
        self._fx_error: Optional[ValueError] = None
        self._fx_generation: Optional[int] = None
        self._tick_slots = asyncio.Semaphore(5)
        self._broker_event_sequence = 0
        self._last_shutdown_observation: Optional[BrokerShutdownObservation] = None
        self._observation_available_monotonic: float | None = None
        self._observation_last_check: datetime | None = None
        self._observation_clock_lock = Lock()
        self._shutdown_observation_lock = asyncio.Lock()
        self._journal_readback_task: Optional[asyncio.Task] = None
        self._last_error_code: Optional[int] = None
        self._last_error_message: Optional[str] = None
        self._last_upstream_code: Optional[int] = None
        self.ib.errorEvent += self._handle_ib_error
        self._connection_generation = 0
        if hasattr(self.ib, "disconnectedEvent"):
            self.ib.disconnectedEvent += self._handle_ib_disconnect
        if hasattr(self.ib, "execDetailsEvent"):
            self.ib.execDetailsEvent += self._handle_execution_details
        if hasattr(self.ib, "commissionReportEvent"):
            self.ib.commissionReportEvent += self._handle_commission_report
        if hasattr(self.ib, "orderStatusEvent"):
            self.ib.orderStatusEvent += self._handle_order_status
        if hasattr(self.ib, "openOrderEvent"):
            self.ib.openOrderEvent += self._record_broker_event
        if hasattr(self.ib, "positionEvent"):
            self.ib.positionEvent += self._record_broker_event
        self._trades: Dict[str, Any] = {}
        self._submitted_orders: Dict[str, BrokerOrder] = {}
        self._execution_listeners: List[Callable[[Dict[str, Any]], None | Awaitable[None]]] = []
        self._pnl_request_lock = asyncio.Lock()
        self._account_summary_lock = asyncio.Lock()
        self._connection_lock = asyncio.Lock()
        self._quote_locks: Dict[tuple, asyncio.Lock] = {}
        self._quote_requests: Dict[tuple, _SharedQuoteRequest] = {}
        self._quote_request_after: Dict[tuple, float] = {}
        self._producers_closing = False
        self._events_closed = False
        self._producer_failed = False
        self._operations: dict[asyncio.Future, asyncio.Task | None] = {}
        self._transmitting_tasks: set[asyncio.Task | None] = set()
        self._quote_cleanups: set[asyncio.Task] = set()
        self._listener_tasks: set[asyncio.Future] = set()
        self._terminal_task: asyncio.Task | None = None
        self._terminal_observation: BrokerShutdownObservation | None = None
        self._terminal_ib: Any = None
        self._terminal_connection: Any = None
        self._closure_evidence: BrokerClosureEvidence | None = None

    def _require_live_producer(self) -> None:
        if self._producers_closing:
            raise IBProducersClosed("IB request/transmission producers are terminally closed")

    @asynccontextmanager
    async def _producer_operation(self):
        current = asyncio.current_task()
        if current not in self._operations.values():
            self._require_live_producer()
        completed = asyncio.get_running_loop().create_future()
        self._operations[completed] = current
        try:
            yield
        except IBProducersClosed:
            raise
        except BaseException:
            if self._producers_closing or current in self._transmitting_tasks:
                self._producer_failed = True
            raise
        finally:
            self._operations.pop(completed)
            completed.set_result(None)
            if current not in self._operations.values():
                self._transmitting_tasks.discard(current)

    def _owned_worker_done(self, task: asyncio.Future, retained: set) -> None:
        if task not in retained:
            return
        retained.discard(task)
        if task.cancelled() or task.exception() is not None:
            self._producer_failed = True
            logger.error("Owned IB callback/cleanup failed; terminal closure requires reconciliation")

    def _require_event_writer(self) -> None:
        if self._events_closed:
            self._producer_failed = True
            raise IBProducersClosed("IB callback arrived after transport/writer closure")

    @_broker_callback
    def _handle_ib_error(self, req_id: int, error_code: int, error_string: str, *args: Any) -> None:
        """Capture IB API errors emitted during async connection and requests."""
        self._last_error_code = error_code
        self._last_error_message = error_string
        if error_code in {1100, 1101, 1102, 2110}:
            self._last_upstream_code = error_code
        if error_code in {1100, 1101, 1102, 2110, 10197, 326, 322}:
            self._broker_event_sequence += 1
            self._invalidate_entry_admission(f"IB connectivity requires recovery (code {error_code})")
            logger.warning(
                "[IB CONNECTIVITY] client_id=%s generation=%s req_id=%s code=%s "
                "socket_connected=%s",
                self.client_id, self._connection_generation, req_id, error_code,
                self.ib.isConnected(),
            )
        if error_code == 10141:
            logger.error("IB Gateway requires paper trading disclaimer acceptance before API use")

    @_broker_callback
    def _handle_ib_disconnect(self) -> None:
        self._connection_generation += 1
        self._broker_event_sequence += 1
        self._invalidate_entry_admission("IB execution connection lost")

    def _invalidate_entry_admission(self, reason: str) -> None:
        invalidate = getattr(self.entry_guard, "invalidate_admission", None)
        if invalidate is not None:
            invalidate(reason)

    @_broker_callback
    def _record_broker_event(self, *args: Any) -> None:
        self._broker_event_sequence += 1

    @_retained_operation
    async def connect(self) -> bool:
        """Serialize connection recovery on the shared execution/data client."""
        async with self._connection_lock:
            return await self._connect()

    async def _connect(self) -> bool:
        last_exception: Optional[BaseException] = None
        for attempt in range(1, self.connect_max_retries + 1):
            self._require_live_producer()
            self._last_error_code = None
            self._last_error_message = None
            try:
                if not self.ib.isConnected():
                    if self.capital_policy.enabled:
                        self._begin_account_evidence()
                    await self.ib.connectAsync(
                        self.host,
                        self.port,
                        clientId=self.client_id,
                        account=self.account_id or "",
                        timeout=self.connect_timeout,
                    )
                if self._requires_operator_action(None):
                    raise IBOperatorActionRequired(
                        "IB Gateway rejected API access because the paper trading disclaimer "
                        "has not been accepted."
                    )
                self.validate_expected_account()
                self._reconcile_open_orders()
                await self.reconcile_executions(strict=True)
                logger.info(
                    "Connected to IB at %s:%s client_id=%s",
                    self.host,
                    self.port,
                    self.client_id,
                )
                return self.ib.isConnected()
            except asyncio.CancelledError:
                self._disconnect()
                raise
            except Exception as exc:
                last_exception = exc
                if isinstance(exc, IBOperatorActionRequired) or self._requires_operator_action(exc):
                    self._disconnect()
                    raise IBOperatorActionRequired(
                        "IB Gateway rejected API access because the paper trading disclaimer "
                        "has not been accepted. Accept the disclaimer in Gateway, then restart "
                        "the trading bot service."
                    ) from exc

                self._disconnect()
                if attempt >= self.connect_max_retries:
                    raise IBConnectionFailed(
                        f"Failed to connect to IB Gateway at {self.host}:{self.port} "
                        f"after {self.connect_max_retries} attempts"
                    ) from exc

                logger.warning(
                    "IB connection attempt %s/%s failed: %s; retrying in %.1fs",
                    attempt,
                    self.connect_max_retries,
                    exc,
                    self.connect_retry_delay_seconds,
                )
                if self.connect_retry_delay_seconds > 0:
                    await asyncio.sleep(self.connect_retry_delay_seconds)

        raise IBConnectionFailed(
            f"Failed to connect to IB Gateway at {self.host}:{self.port} "
            f"after {self.connect_max_retries} attempts"
        ) from last_exception

    def _requires_operator_action(self, exc: Optional[BaseException]) -> bool:
        """Return True when the last IB error indicates a manual Gateway action is needed."""
        message = self._last_error_message or ""
        if exc is not None:
            message = f"{message} {exc}"
        return self._last_error_code == 10141 or "Paper trading disclaimer" in message

    @_retained_operation
    async def disconnect(self) -> bool:
        """Disconnect from IB."""
        async with self._connection_lock:
            self._require_live_producer()
            result = self._disconnect()
            await self._stop_fx_stream()
            return result

    async def _stop_fx_stream(self) -> None:
        if self._fx_task is None:
            return
        self._fx_task.cancel()
        try:
            await self._fx_task
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
        except _FxConnectionChanged:
            logger.info("Disconnected FX subscription drained; cached quote discarded")
        finally:
            self._fx_task = None
            self._fx_quote = None

    def _disconnect(self) -> bool:
        if self.ib.isConnected():
            self.ib.disconnect()
        logger.info("Disconnected from IB")
        return True

    @_retained_operation
    async def qualify_contract(self, symbol: str):
        """Qualify a stock contract before any execution benchmark is captured."""
        return await self._stock_contract(symbol)

    @_retained_operation
    async def get_fx_quote(self, timeout_seconds: float = 5.0) -> FxQuote:
        """One owned USDCAD stream, using the existing timestamped BidAsk reader."""
        if self.market_data_type != 1 or not self.ib.isConnected():
            raise RuntimeError("Connected real-time broker FX required")
        deadline = asyncio.get_running_loop().time() + timeout_seconds
        async with self._fx_lock:
            self._require_live_producer()
            if self._fx_task is not None and self._fx_generation != self._connection_generation:
                await self._stop_fx_stream()
            if self._fx_task is None:
                contracts = await asyncio.wait_for(
                    self.ib.qualifyContractsAsync(Forex("USDCAD")),
                    timeout=max(0.0, deadline - asyncio.get_running_loop().time()),
                )
                self._require_live_producer()
                if len(contracts) != 1:
                    raise RuntimeError("Qualified USDCAD FX contract required")
                contract = contracts[0]
                if (
                    contract.secType != "CASH" or contract.symbol != "USD"
                    or contract.currency != "CAD"
                    or type(contract.conId) is not int or contract.conId <= 0
                ):
                    raise RuntimeError("Broker qualified the wrong FX contract")
                self._fx_quote = None
                self._fx_error = None
                self._fx_update.clear()
                self._fx_generation = self._connection_generation

                def capture(quote: Optional[BrokerQuote]) -> None:
                    self._fx_error = None
                    self._fx_quote = None
                    if quote is None:
                        self._fx_error = ValueError("Invalid live broker FX tick")
                    else:
                        self._fx_quote = FxQuote(
                            "USD", "CAD", quote.bid, quote.ask, quote.timestamp,
                            datetime.now(timezone.utc), contract.conId,
                        )
                    self._fx_update.set()

                self._fx_task = asyncio.create_task(self._request_market_data(
                    "USDCAD", contract, ("conId", contract.conId),
                    self._connection_generation, _QuoteDiagnostics(), on_quote=capture,
                ))
            stream = self._fx_task
            generation = self._fx_generation
        while True:
            self._require_live_producer()
            self._fx_update.clear()
            if (
                stream is not self._fx_task or generation != self._connection_generation
                or not self.ib.isConnected()
            ):
                raise ConnectionError("Broker FX stream ownership changed")
            if stream.done():
                # A failed/disconnected subscription is not replaced by cached data.
                await stream
                raise RuntimeError("Broker FX subscription ended")
            if self._fx_error is not None:
                raise self._fx_error
            if self._fx_quote is not None:
                try:
                    self._fx_quote.validate(datetime.now(timezone.utc))
                except ValueError:
                    pass  # Wait for a new market tick; never return the stale one.
                else:
                    return self._fx_quote
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError("Current timestamped broker FX unavailable")
            waiter = asyncio.create_task(self._fx_update.wait())
            try:
                await asyncio.wait(
                    {waiter, stream}, timeout=remaining,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                waiter.cancel()
                await asyncio.gather(waiter, return_exceptions=True)

    @_retained_operation
    async def get_market_data(
        self,
        symbol: str,
        timeout_seconds: float = 15.0,
        qualified_contract: Any = None,
    ) -> BrokerQuote:
        """Request a live quote carrying IB's exchange timestamp.

        ``Ticker.time`` is only the local packet-receipt time in ib_insync, so
        it must not be used for execution freshness checks. Tick-by-tick
        BidAsk updates include IB's market timestamp and executable prices.
        """
        if self.market_data_type != 1:
            raise RuntimeError(
                "Delayed/frozen IB market data cannot be used for execution benchmarking"
            )
        loop = asyncio.get_running_loop()
        started = loop.time()
        context = _QuoteWaitContext()
        try:
            # Include qualification and queueing in the caller's latency budget.
            return await asyncio.wait_for(
                self._get_market_data(symbol, qualified_contract, context),
                timeout=timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            elapsed = loop.time() - started
            diagnostics = context.request.diagnostics if context.request else None
            logger.warning(
                "[IB QUOTE TIMEOUT] symbol=%s client_id=%s generation=%s "
                "elapsed_s=%.3f budget_s=%.3f overrun_s=%.3f "
                "socket_connected=%s last_upstream_code=%s stage=%s request=%s",
                symbol, self.client_id, self._connection_generation, elapsed,
                timeout_seconds, max(0.0, elapsed - timeout_seconds),
                self.ib.isConnected(), self._last_upstream_code,
                diagnostics.stage if diagnostics else context.stage, diagnostics,
            )
            raise TimeoutError(
                f"Timed out waiting for timestamped live market data for {symbol}"
            ) from exc

    @_retained_operation
    async def _get_market_data(
        self, symbol: str, qualified_contract: Any, context: _QuoteWaitContext
    ) -> BrokerQuote:
        contract = qualified_contract or await self.qualify_contract(symbol)
        self._require_live_producer()
        con_id = getattr(contract, "conId", 0)
        key = ("conId", con_id) if con_id else (
            "stock", contract.symbol, self.exchange, self.currency
        )
        lock = self._quote_locks.setdefault(key, asyncio.Lock())
        context.stage = "subscription_lock"
        async with lock:
            self._require_live_producer()
            request = self._quote_requests.get(key)
            if request is None:
                diagnostics = _QuoteDiagnostics()
                request = _SharedQuoteRequest(
                    asyncio.create_task(self._request_market_data(
                        symbol, contract, key, self._connection_generation,
                        diagnostics,
                    )),
                    diagnostics,
                )
                self._quote_requests[key] = request
            context.request = request
            request.users += 1
        try:
            return replace(await asyncio.shield(request.task), symbol=symbol)
        except asyncio.CancelledError:
            if self._producers_closing and not asyncio.current_task().cancelling():
                raise IBProducersClosed("Owned IB quote ended during terminal closure") from None
            raise
        finally:
            cleanup = asyncio.create_task(self._release_quote(key, request))
            self._quote_cleanups.add(cleanup)
            cleanup.add_done_callback(lambda task: self._owned_worker_done(task, self._quote_cleanups))
            await asyncio.shield(cleanup)

    async def _release_quote(self, key: tuple, request: _SharedQuoteRequest) -> None:
        async with self._quote_locks[key]:
            request.users -= 1
            if request.users == 0:
                # Drain cleanup before a new request can own this contract.
                # Results/errors are delivered by the shielded await above.
                cancelling = not request.task.done()
                if cancelling:
                    request.task.cancel()
                try:
                    result = (await asyncio.gather(request.task, return_exceptions=True))[0]
                    if cancelling and isinstance(result, Exception):
                        self._producer_failed = True
                        logger.error(
                            "Failed to clean up IB quote request %s: %s", key, result,
                            exc_info=(type(result), result, result.__traceback__),
                        )
                finally:
                    del self._quote_requests[key]

    async def _request_market_data(
        self, symbol: str, contract: Any, key: tuple, generation: int,
        diagnostics: _QuoteDiagnostics,
        on_quote: Optional[Callable[[Optional[BrokerQuote]], None]] = None,
    ) -> BrokerQuote:
        async with self._tick_slots:
            return await self._read_timestamped_market_data(
                symbol, contract, key, generation, diagnostics, on_quote,
            )

    async def _read_timestamped_market_data(
        self, symbol: str, contract: Any, key: tuple, generation: int,
        diagnostics: _QuoteDiagnostics,
        on_quote: Optional[Callable[[Optional[BrokerQuote]], None]] = None,
    ) -> BrokerQuote:
        loop = asyncio.get_running_loop()
        delay = self._quote_request_after.get(key, 0.0) - loop.time()
        diagnostics.pacing_delay_seconds = max(0.0, delay)
        if delay > 0:
            await asyncio.sleep(delay)
        self._require_live_producer()
        if generation != self._connection_generation:
            raise ConnectionError("IB connection changed while requesting market data")
        self.ib.reqMarketDataType(self.market_data_type)
        ticker = None
        timestamped_ticker = None
        quote_future: asyncio.Future[BrokerQuote] = loop.create_future()
        close_future = None
        disconnect_event = getattr(self.ib, "disconnectedEvent", None)

        def request_id(ticker: Any, tick_type: str) -> Optional[int]:
            wrapper = getattr(self.ib, "wrapper", None)
            mapping = getattr(wrapper, "ticker2ReqId", {})
            request_ids = mapping.get(tick_type)
            return request_ids.get(ticker) if request_ids else None

        def on_error(req_id: int, code: int, _message: str, *args: Any) -> None:
            # Only correlate this subscription's requests, never another symbol's
            # error or free-form broker text (which can include account details).
            if req_id in {
                diagnostics.market_request_id, diagnostics.tick_request_id,
            }:
                diagnostics.error_code = code
                diagnostics.error_request_id = req_id

        def on_disconnect() -> None:
            if not quote_future.done():
                quote_future.set_exception(
                    ConnectionError("IB connection changed while requesting market data")
                )
            if close_future is not None and not close_future.done():
                close_future.set_exception(_FxConnectionChanged("Broker FX connection changed"))

        def on_update(updated_ticker: Any) -> None:
            self._require_event_writer()
            if quote_future.done() and on_quote is None:
                return
            if generation != self._connection_generation:
                on_disconnect()
                return
            diagnostics.update_events += 1
            diagnostics.timestamped_ticks += len(updated_ticker.tickByTicks)
            if on_quote is not None and ticker.marketDataType != 1:
                on_quote(None)
                return
            # ib_insync clears tickByTicks on the next network packet, so
            # capture the tick inside its update callback, never by polling.
            for tick in reversed(updated_ticker.tickByTicks):
                timestamp = getattr(tick, "time", None)
                bid = self._clean_number(getattr(tick, "bidPrice", None))
                ask = self._clean_number(getattr(tick, "askPrice", None))
                if timestamp is not None and bid is not None and ask is not None:
                    result = BrokerQuote(
                        symbol=symbol,
                        bid=bid,
                        ask=ask,
                        last=self._clean_number(ticker.last),
                        market_price=(bid + ask) / 2.0,
                        timestamp=timestamp,
                    )
                    if on_quote is not None:
                        on_quote(result)
                    if not quote_future.done():
                        quote_future.set_result(result)
                    return
                if on_quote is not None:
                    on_quote(None)

        try:
            if disconnect_event is not None:
                disconnect_event += on_disconnect
            self.ib.errorEvent += on_error
            diagnostics.stage = "subscribing"
            ticker = self.ib.reqMktData(contract, "", False, False)
            diagnostics.market_request_id = request_id(ticker, "mktData")
            # IB allows one tick-by-tick request per instrument per 15 seconds.
            self._quote_request_after[key] = (
                loop.time() + _TICK_BY_TICK_REQUEST_INTERVAL_SECONDS
            )
            timestamped_ticker = self.ib.reqTickByTickData(
                contract, "BidAsk", 0, False
            )
            diagnostics.tick_request_id = request_id(timestamped_ticker, "BidAsk")
            timestamped_ticker.updateEvent += on_update
            diagnostics.stage = "waiting_for_tick"
            quote = await quote_future
            if generation != self._connection_generation:
                raise ConnectionError("IB connection changed while requesting market data")
            if on_quote is not None:
                close_future = loop.create_future()
                await close_future
            return quote
        finally:
            self.ib.errorEvent -= on_error
            if timestamped_ticker is not None:
                timestamped_ticker.updateEvent -= on_update
            if disconnect_event is not None:
                disconnect_event -= on_disconnect
            quote_future.cancel()
            if close_future is not None:
                close_future.cancel()
            try:
                if ticker is not None:
                    self.ib.cancelMktData(contract)
            finally:
                if timestamped_ticker is not None:
                    self.ib.cancelTickByTickData(contract, "BidAsk")

    @_retained_operation
    async def submit_order(
        self,
        order: BrokerOrder,
        qualified_contract: Any = None,
    ) -> str:
        """Submit an order and return the IB order id."""
        if self.readonly:
            raise RuntimeError("IB adapter is in readonly mode; order submission is disabled")

        if self.entry_guard is not None:
            await self.entry_guard(order)
        contract = qualified_contract or await self.qualify_contract(order.symbol)
        self.validate_expected_account()
        self.validate_risk_valuation(order)
        async with self._submission_scope([order]) as recheck:
            ib_order = self._to_ib_order(order)
            submitted_at = datetime.now(timezone.utc)
            order = self._prepare_order_identity(order, ib_order, submitted_at)
            if recheck is not None:
                recheck()
            self.validate_risk_valuation(order)
            self._require_live_producer()
            self._transmitting_tasks.add(asyncio.current_task())
            trade = self.ib.placeOrder(contract, ib_order)
            broker_order_id = str(trade.order.orderId)
            submitted_order = replace(
                order,
                broker_order_id=broker_order_id,
                status="submitted",
                submitted_at=submitted_at,
                permanent_order_id=self._permanent_id(trade.order),
            )
            self._trades[broker_order_id] = trade
            self._submitted_orders[broker_order_id] = submitted_order
            self.execution_store.upsert_submitted_order(
                self._submitted_order_payload(
                    submitted_order,
                    permanent_order_id=getattr(trade.order, "permId", None),
                )
            )
        logger.info("Submitted IB order %s %s %s %s", broker_order_id, order.side, order.quantity, order.symbol)
        return broker_order_id

    @asynccontextmanager
    async def _submission_scope(self, orders: List[BrokerOrder]):
        if self.entry_guard is None:
            yield None
            return
        asynchronous = getattr(self.entry_guard, "async_submission_scope", None)
        if asynchronous is not None:
            if not callable(asynchronous):
                raise RuntimeError("Unsupported asynchronous entry guard")
            async with asynchronous(orders) as recheck:
                yield recheck
            return
        with ExitStack() as stack:
            rechecks = [
                stack.enter_context(self.entry_guard.submission_scope(order))
                for order in orders
            ]

            def recheck():
                for check in rechecks:
                    if check is not None:
                        check()

            yield recheck

    @staticmethod
    def _permanent_id(ib_order: Any) -> Optional[str]:
        value = getattr(ib_order, "permId", None)
        return str(int(value)) if value and int(value) > 0 else None

    def _prepare_order_identity(
        self, order: BrokerOrder, ib_order: Any, submitted_at: datetime,
    ) -> BrokerOrder:
        self._require_live_producer()
        self.validate_risk_valuation(order)
        identity = "sl:" + uuid.uuid4().hex
        ib_order.orderRef = identity
        prepared = replace(
            order, order_identity=identity, account_id=self.account_id,
            client_id=self.client_id, submitted_at=submitted_at,
            broker_order_id=str(getattr(ib_order, "orderId", "") or ""),
        )
        # Persist before transmission, including for partially placed brackets.
        self.execution_store.upsert_submitted_order(self._submitted_order_payload(prepared))
        self.validate_risk_valuation(prepared)
        return prepared

    def validate_risk_valuation(self, order: BrokerOrder) -> None:
        if order.order_role in {"exit", "protective_stop", "eod", "flatten"}:
            return
        if self.capital_policy.enabled:
            self.capital_policy.require_entry_contract()
            sized = order.sizing_evidence
            if (
                not isinstance(sized, dict) or sized.get("capital_policy_sha") != self.capital_policy.sha
                or sized.get("account_generation") != self._connection_generation
                or sized.get("account_event_sequence") != self._broker_event_sequence
                or not isinstance(sized.get("capital_allocation"), dict)
            ):
                raise ValueError("Current policy-bound capital admission evidence required")
            allocation = CapitalAllocation.model_validate(sized["capital_allocation"])
            if allocation != self._capital_allocation:
                raise ValueError("Entry differs from the original durable session allocation")
            if (
                order.symbol not in SYMBOLS or self.currency != "USD"
                or sized.get("quantity") != order.quantity or type(sized.get("quantity")) is not int
                or order.quantity <= 0
            ):
                raise ValueError("Capital entry must retain the selected whole-share USD-stock sizing")
            if self._account_updates is None:
                raise ValueError("Owned account download required before entry")
            self._account_updates.snapshot().require_current(
                self.account_id, self._connection_generation, datetime.now(timezone.utc),
            )
            if self.capital_policy.profile != "account_total" or self.capital_policy.fraction != 1:
                current = self.capital_sleeve_equity(allocation)
                if current <= 0 or float(current) != sized.get("sleeve_equity_usd"):
                    raise ValueError("Owned sleeve changed since sizing; reconciliation required")
                self._require_sleeve_reservations(order, allocation, current)
        if order.risk_valuation is None:
            if self.account_base_currency == "CAD":
                raise ValueError("CAD-base entry requires durable SOFTWARE_USD decision evidence")
            return
        valuation = SoftwareUSDValuation.from_dict(order.risk_valuation)
        if valuation.account_base_currency != self.account_base_currency or self.currency != "USD":
            raise ValueError("Entry valuation conflicts with broker currency configuration")
        valuation.validate(datetime.now(timezone.utc))
        if valuation.account_base_currency == "CAD":
            require_observed_cad_acceptance(
                self.observed_cad_acceptance, self.account_id, datetime.now(timezone.utc),
                valuation.observed_cad_acceptance,
            )
            if self.broker_mode != "paper" or self.entry_guard is None:
                raise ValueError("Observed CAD entries require the existing guarded paper lifecycle")
            sized = order.sizing_evidence
            quantity = finite_money(order.quantity)
            if (
                not isinstance(sized, dict) or type(sized.get("quantity")) is not int
                or sized.get("risk_currency") != "USD"
                or quantity <= 0 or not quantity.is_integer() or quantity != sized["quantity"]
            ):
                raise ValueError("CAD transmission must retain its original whole-share USD sizing decision")

    def assert_observed_cad_position_owned(self, position: Position) -> None:
        """Do not adopt exposure: match current-session native journal fills exactly."""
        acceptance = self.observed_cad_acceptance
        if self.account_base_currency != "CAD" or acceptance is None:
            return
        net = 0.0
        owned_entry = False
        for fill in dedupe_corrections(self.list_durable_executions()):
            if fill["account_id"] != self.account_id or fill["symbol"] != position.symbol:
                continue
            filled_at = fill["filled_at"]
            if isinstance(filled_at, str):
                filled_at = datetime.fromisoformat(filled_at)
            if filled_at.tzinfo is None or filled_at.utcoffset() is None:
                raise ValueError("Owned CAD exposure requires timestamped native executions")
            if filled_at.astimezone(ZoneInfo("America/New_York")).date() != acceptance.session_date:
                continue
            metadata = fill.get("order_metadata") or {}
            identity = metadata.get("order_identity", "")
            stored = self.execution_store.get_submitted_order(order_identity=identity) if identity.startswith("sl:") else None
            if (
                stored is None or stored.get("account_id") != self.account_id
                or stored.get("client_id") != self.client_id
                or stored.get("symbol") != position.symbol or stored.get("side") != fill["side"]
                or fill["side"] not in {"buy", "sell"}
            ):
                raise ValueError("Ambiguous/inherited CAD exposure requires operator reconciliation")
            if stored.get("order_role") == "entry":
                proof = SoftwareUSDValuation.from_dict(stored.get("risk_valuation"))
                if proof.observed_cad_acceptance != acceptance:
                    raise ValueError("CAD position entry predates its accepted paper policy")
                owned_entry = True
            elif stored.get("order_role") not in {"exit", "protective_stop", "eod", "flatten"}:
                raise ValueError("CAD exposure has no explicit owned order role")
            quantity = finite_money(fill["quantity"])
            if quantity <= 0:
                raise ValueError("Owned CAD exposure requires positive native fill quantities")
            net += quantity * (1 if fill["side"] == "buy" else -1)
        expected = float(position.quantity) * (1 if position.side == "long" else -1)
        if not owned_entry or not math.isfinite(net) or net == 0 or net != expected:
            raise ValueError("CAD close requires exact owned session fills matching broker exposure")

    @_broker_callback
    def _handle_order_status(self, trade: Any) -> None:
        self._broker_event_sequence += 1
        order_id = str(trade.order.orderId)
        order = self._submitted_orders.get(order_id)
        if order is None or getattr(trade.order, "orderRef", "") != order.order_identity:
            return
        permanent = self._permanent_id(trade.order)
        if self.capital_policy.enabled:
            order = replace(order, status=trade.orderStatus.status)
            self.execution_store.upsert_submitted_order(self._submitted_order_payload(order))
            self._submitted_orders[order_id] = order
        if permanent and permanent != order.permanent_order_id:
            updated = replace(order, permanent_order_id=permanent)
            self.execution_store.upsert_submitted_order(self._submitted_order_payload(updated))
            self._submitted_orders[order_id] = updated

    def _verified_order_metadata(self, ib_order: Any, contract: Any) -> Dict[str, Any]:
        account = getattr(ib_order, "account", None) or self.account_id
        if self.account_id and account != self.account_id:
            raise RuntimeError("Open IB order belongs to another account; reconciliation required")
        permanent = self._permanent_id(ib_order)
        reference = str(getattr(ib_order, "orderRef", "") or "")
        stored = self.execution_store.get_submitted_order(
            order_identity=reference if reference.startswith("sl:") else None,
            account_id=account, permanent_order_id=permanent,
        )
        if stored is None:
            return {}
        side = "buy" if getattr(ib_order, "action", "") == "BUY" else "sell"
        if (
            stored.get("account_id") not in (None, "", account)
            or stored.get("permanent_order_id") not in (None, "", permanent)
            or stored.get("symbol") != contract.symbol
            or stored.get("side") != side
            or stored.get("client_id") not in (None, getattr(ib_order, "clientId", self.client_id))
        ):
            raise RuntimeError("Broker order conflicts with its durable identity; reconciliation required")
        return stored

    def get_submitted_order(self, broker_order_id: str) -> Optional[BrokerOrder]:
        """Return the broker-captured submission metadata for an order."""
        return self._submitted_orders.get(str(broker_order_id))

    @_retained_operation
    async def wait_for_fill(self, broker_order_id: str, timeout_seconds: float = 60.0) -> FillEvent:
        """Wait for a submitted order to fill and return a normalized fill event."""
        trade = self._require_trade(broker_order_id)
        submitted_order = self._submitted_orders[broker_order_id]
        deadline = asyncio.get_running_loop().time() + timeout_seconds

        while asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(0.25)
            status = self.order_status_snapshot(broker_order_id)
            filled = float(getattr(trade.orderStatus, "filled", 0.0) or 0.0)

            if getattr(trade, "fills", None) and (
                status == "Filled" or filled >= submitted_order.quantity
            ):
                if self.commission_report_timeout_seconds > 0:
                    commission_deadline = min(
                        deadline,
                        asyncio.get_running_loop().time() + self.commission_report_timeout_seconds,
                    )
                    while (
                        asyncio.get_running_loop().time() < commission_deadline
                        and not self._all_commission_reports_received(trade)
                    ):
                        await asyncio.sleep(0.05)
                return self._fill_event_from_trade(
                    broker_order_id,
                    trade,
                    submitted_order,
                    status or "Filled",
                )

            if status in {"Cancelled", "ApiCancelled", "Inactive"}:
                raise RuntimeError(f"IB order {broker_order_id} reached terminal status {status}")

        if getattr(trade, "fills", None):
            return self._fill_event_from_trade(
                broker_order_id,
                trade,
                submitted_order,
                self.order_status_snapshot(broker_order_id) or "Partial",
            )
        raise TimeoutError(f"Timed out waiting for fill on IB order {broker_order_id}")

    def add_execution_listener(
        self, listener: Callable[[Dict[str, Any]], None | Awaitable[None]],
    ) -> None:
        """Register a listener invoked only after an execution is durable locally."""
        self._require_live_producer()
        self._execution_listeners.append(listener)

    def list_durable_executions(self, *, include_prior_history: bool = False) -> List[Dict[str, Any]]:
        """Return executions belonging to the configured broker account."""
        executions = self.execution_store.list_executions()
        return [
            execution
            for execution in executions
            if (
                not self.account_id or not execution.get("account_id")
                or str(execution["account_id"]) == str(self.account_id)
            ) and (include_prior_history or self._in_execution_period(execution))
        ]

    def _in_execution_period(self, execution: Dict[str, Any]) -> bool:
        if self.execution_history_start is None:
            return True
        filled_at = execution["filled_at"]
        if isinstance(filled_at, str):
            filled_at = datetime.fromisoformat(filled_at)
        if filled_at.tzinfo is None or filled_at.utcoffset() is None:
            raise RuntimeError("Execution has no unambiguous period timestamp")
        return filled_at >= self.execution_history_start

    def list_open_orders(self) -> List[Dict[str, Any]]:
        """Return synchronized non-terminal orders restored from TWS/Gateway."""
        return [
            {
                "order": order,
                "filled_qty": float(
                    getattr(self._trades[order_id].orderStatus, "filled", 0.0)
                    or 0.0
                ),
                "avg_price": float(
                    getattr(self._trades[order_id].orderStatus, "avgFillPrice", 0.0)
                    or 0.0
                ),
            }
            for order_id, order in self._submitted_orders.items()
            if order_id in self._trades
            and self.order_status_snapshot(order_id)
            not in {"Filled", "Cancelled", "ApiCancelled", "Inactive"}
        ]

    def _reconcile_open_orders(self) -> None:
        self._require_live_producer()
        """Restore API/metadata mappings for open orders synchronized at connect."""
        open_trades = list(getattr(self.ib, "openTrades", lambda: [])())
        for trade in open_trades:
            status = str(getattr(trade.orderStatus, "status", "") or "")
            if status in {"Filled", "Cancelled", "ApiCancelled", "Inactive"}:
                continue
            ib_order = trade.order
            contract = trade.contract
            client_id = getattr(ib_order, "clientId", self.client_id)
            if client_id != self.client_id:
                raise RuntimeError("Open order belongs to another IB client; operator reconciliation required")
            broker_order_id = str(getattr(ib_order, "orderId", ""))
            if not broker_order_id:
                continue
            stored = self._verified_order_metadata(ib_order, contract)
            account = getattr(ib_order, "account", None) or self.account_id
            permanent = self._permanent_id(ib_order)
            identity = stored.get("order_identity") or permanent_order_identity(account, permanent)
            if not identity:
                raise RuntimeError("Open IB order has no verified durable identity; reconciliation required")
            if not stored:
                logger.warning(
                    "Restoring live IB order %s from broker fields without verified submission metadata",
                    broker_order_id,
                )
            action = str(getattr(ib_order, "action", "")).upper()
            ib_order_type = str(getattr(ib_order, "orderType", "MKT")).upper()
            order_type = {"LMT": "limit", "STP": "stop"}.get(
                ib_order_type,
                "market",
            )
            limit_price = self._clean_number(getattr(ib_order, "lmtPrice", None))
            stop_price = self._clean_number(getattr(ib_order, "auxPrice", None))
            restored = BrokerOrder(
                symbol=contract.symbol,
                side="buy" if action == "BUY" else "sell",
                quantity=float(getattr(ib_order, "totalQuantity", 0.0)),
                order_type=order_type,
                expected_price=stored.get("benchmark_price"),
                limit_price=limit_price,
                stop_price=stop_price,
                broker_order_id=broker_order_id,
                status=status.lower() or "submitted",
                decision_at=self._as_optional_datetime(stored.get("decision_at")),
                submitted_at=self._as_optional_datetime(stored.get("submitted_at")),
                benchmark_type=stored.get("benchmark_type"),
                benchmark_price=stored.get("benchmark_price"),
                quote_bid=stored.get("quote_bid"),
                quote_ask=stored.get("quote_ask"),
                quote_midpoint=stored.get("quote_midpoint"),
                benchmark_version=int(stored.get("benchmark_version") or 1),
                strategy_name=stored.get("strategy_name"),
                strategy_stop_price=stored.get("strategy_stop_price"),
                take_profit=stored.get("take_profit"),
                exit_reason=stored.get("exit_reason"),
                entry_cancel_after_seconds=stored.get("entry_cancel_after_seconds"),
                entry_expiry_bars=stored.get("entry_expiry_bars"),
                entry_signal_bar_timestamp=self._as_optional_datetime(
                    stored.get("entry_signal_bar_timestamp")
                ),
                entry_bar_interval_seconds=stored.get("entry_bar_interval_seconds"),
                order_role=stored.get("order_role"),
                oca_group=stored.get("oca_group") or (getattr(ib_order, "ocaGroup", "") or None),
                parent_order_id=(
                    stored.get("parent_order_id")
                    or (
                        str(getattr(ib_order, "parentId", 0))
                        if getattr(ib_order, "parentId", 0)
                        else None
                    )
                ),
                gap_fill=(
                    None if stored.get("gap_fill") is None else bool(stored.get("gap_fill"))
                ),
                placement_latency_s=stored.get("placement_latency_s"),
                capped_by=stored.get("capped_by"),
                or_source=stored.get("or_source"),
                or_high=stored.get("or_high"),
                or_low=stored.get("or_low"),
                order_identity=identity,
                permanent_order_id=permanent,
                account_id=account,
                client_id=client_id,
                parent_order_identity=stored.get("parent_order_identity"),
                risk_valuation=stored.get("risk_valuation"),
                sizing_evidence=stored.get("sizing_evidence"),
            )
            self.execution_store.upsert_submitted_order(self._submitted_order_payload(restored))
            self._trades[broker_order_id] = trade
            self._submitted_orders[broker_order_id] = restored

    @_retained_operation
    async def reconcile_executions(
        self,
        *,
        raise_on_timeout: bool = False,
        strict: bool = False,
    ) -> int:
        """Request historical executions without placing or modifying any orders.

        ``strict`` raises on any failure (including a disconnected client)
        instead of returning 0, for callers that must not mistake "could not
        read" for "no executions".
        """
        self._require_live_producer()
        request = getattr(self.ib, "reqExecutionsAsync", None)
        if request is None or not self.ib.isConnected():
            if strict:
                raise RuntimeError("IB execution history unavailable: not connected")
            return 0
        try:
            fills = await asyncio.wait_for(
                request(),
                timeout=self.connect_timeout,
            )
        except asyncio.TimeoutError as exc:
            if self._producers_closing:
                self._producer_failed = True
            logger.warning(
                "IB execution reconciliation timed out after %.1fs",
                self.connect_timeout,
            )
            if raise_on_timeout or strict:
                raise TimeoutError(
                    "Timed out reconciling IB executions during connection"
                ) from exc
            return 0
        except Exception as exc:
            if self._producers_closing:
                self._producer_failed = True
            logger.warning("IB execution reconciliation failed: %s", exc)
            if strict:
                raise
            return 0
        if fills is None and strict:
            raise RuntimeError("Complete IB execution history is unavailable")
        ingested = 0
        for fill in fills or []:
            if self._ingest_fill(None, fill):
                ingested += 1
        # ib_insync keeps late/historical CommissionReport objects on its fill
        # cache. Re-read that cache explicitly because reqExecutionsAsync may
        # complete before the matching commission callback arrives.
        cached_fills = getattr(self.ib, "fills", None)
        if callable(cached_fills):
            for fill in cached_fills() or []:
                if self._ingest_fill(None, fill):
                    ingested += 1
        if ingested:
            logger.info("Reconciled %s IB executions from broker history", ingested)
        return ingested

    @_broker_callback
    def _handle_execution_details(self, trade: Any, fill: Any) -> None:
        self._broker_event_sequence += 1
        self._ingest_fill(trade, fill)

    @_broker_callback
    def _handle_commission_report(self, trade: Any, fill: Any, report: Any) -> None:
        self._broker_event_sequence += 1
        execution_id = str(
            getattr(getattr(fill, "execution", None), "execId", "") or ""
        )
        report_execution_id = str(getattr(report, "execId", "") or "")
        if (
            not execution_id
            or report_execution_id != execution_id
            or self._parse_float(getattr(report, "commission", None)) is None
        ):
            logger.warning(
                "Ignoring unmatched IB commission report execution_id=%s report_execution_id=%s",
                execution_id or "<missing>",
                report_execution_id or "<missing>",
            )
            return
        self._ingest_fill(trade, fill, commission_report=report)

    def _ingest_fill(
        self,
        trade: Any,
        fill: Any,
        *,
        commission_report: Any = None,
    ) -> bool:
        self._require_event_writer()
        execution = getattr(fill, "execution", None)
        broker_order_id = str(getattr(execution, "orderId", "") or "")
        submitted_order = self._submitted_orders.get(broker_order_id)
        stored_order = self.execution_store.get_submitted_order(
            account_id=getattr(execution, "acctNumber", None) or self.account_id,
            permanent_order_id=getattr(execution, "permId", None),
        )
        payload = self._execution_payload(
            trade,
            fill,
            submitted_order=submitted_order,
            stored_order=stored_order,
            fallback_filled_at=datetime.now(timezone.utc),
            commission_report=commission_report,
        )
        changed = self.execution_store.upsert_execution(payload)
        if changed and self._in_execution_period(payload):
            durable = self.execution_store.get_execution(payload["execution_id"]) or payload
            for listener in list(self._execution_listeners):
                try:
                    result = listener(durable)
                    if inspect.isawaitable(result):
                        task = asyncio.ensure_future(result)
                        self._listener_tasks.add(task)
                        task.add_done_callback(
                            lambda worker: self._owned_worker_done(worker, self._listener_tasks),
                        )
                except Exception:
                    self._producer_failed = True
                    logger.exception("IB execution listener failed for %s", payload["execution_id"])
        return changed

    def _fill_event_from_trade(
        self,
        broker_order_id: str,
        trade: Any,
        submitted_order: BrokerOrder,
        raw_status: str,
    ) -> FillEvent:
        filled_at = datetime.now(timezone.utc)
        executions = self._resolve_executions(trade, submitted_order, filled_at)
        execution_quantity = sum(float(execution["quantity"]) for execution in executions)
        avg_price = (
            sum(float(item["price"]) * float(item["quantity"]) for item in executions)
            / execution_quantity
        )
        commissions = [
            float(item["commission"])
            for item in executions
            if item.get("commission") is not None
        ]
        commission_currencies = {
            item["commission_currency"]
            for item in executions
            if item.get("commission_currency")
        }
        return FillEvent(
            broker_order_id=broker_order_id,
            symbol=submitted_order.symbol,
            side=submitted_order.side,
            quantity=execution_quantity,
            avg_fill_price=avg_price,
            expected_price=submitted_order.expected_price,
            submitted_at=submitted_order.submitted_at or filled_at,
            filled_at=max(
                (
                    item["filled_at"]
                    if isinstance(item["filled_at"], datetime)
                    else datetime.fromisoformat(item["filled_at"])
                )
                for item in executions
            ),
            commission=sum(commissions) if commissions else None,
            execution_id=executions[0]["execution_id"] if len(executions) == 1 else None,
            permanent_order_id=executions[0].get("permanent_order_id"),
            account_id=executions[0].get("account_id") or self.account_id,
            instrument_currency=executions[0].get("trade_currency") or self.currency,
            commission_currency=next(iter(commission_currencies)) if len(commission_currencies) == 1 else None,
            decision_at=submitted_order.decision_at,
            benchmark_type=submitted_order.benchmark_type,
            benchmark_price=submitted_order.benchmark_price,
            quote_bid=submitted_order.quote_bid,
            quote_ask=submitted_order.quote_ask,
            quote_midpoint=submitted_order.quote_midpoint,
            stop_price=submitted_order.stop_price,
            limit_price=submitted_order.limit_price,
            benchmark_version=submitted_order.benchmark_version,
            benchmark_valid=(
                submitted_order.benchmark_version == 2
                and submitted_order.benchmark_price not in (None, 0)
            ),
            executions=executions,
            raw_status=raw_status,
        )

    @_retained_operation
    async def cancel_order(
        self,
        broker_order_id: str,
        timeout_seconds: float = 10.0,
    ) -> bool:
        """Cancel an order and wait until IB reports a terminal state.

        A cancellation request is not an acknowledgement. Executions arriving
        while cancellation is in flight are durably ingested before returning.
        """
        trade = self._require_trade(broker_order_id)
        terminal_statuses = {"Filled", "Cancelled", "ApiCancelled", "Inactive"}
        status = self.order_status_snapshot(broker_order_id)
        if status not in terminal_statuses and status != "PendingCancel":
            self._require_live_producer()
            self._transmitting_tasks.add(asyncio.current_task())
            self.ib.cancelOrder(trade.order)
        deadline = asyncio.get_running_loop().time() + max(timeout_seconds, 0.1)
        while asyncio.get_running_loop().time() < deadline:
            status = self.order_status_snapshot(broker_order_id)
            if status in terminal_statuses:
                for fill in list(getattr(trade, "fills", None) or []):
                    self._ingest_fill(trade, fill)
                return True
            await asyncio.sleep(0.05)
        raise TimeoutError(
            f"Timed out waiting for terminal cancellation status on IB order "
            f"{broker_order_id}"
        )

    @_retained_operation
    async def get_account_info(self) -> BrokerAccount:
        """Return account values, with P&L sourced from IB's reqPnL feed.

        IB account summary is retained for balances only. Account-wide P&L from
        reqPnL is denominated in the account base currency.
        """
        generation = self._connection_generation
        values = await self._request_account_summary()
        if self.account_id and not any(
            getattr(value, "account", None) == self.account_id for value in values
        ):
            raise RuntimeError("Expected IB account is not visible in account summary")
        account_id = self.account_id or self._single_summary_account(values)
        net_liquidation, net_liquidation_currency = self._find_account_summary_value(
            values, "NetLiquidation", account_id
        )
        cash, cash_currency = self._find_account_summary_value(values, "TotalCashValue", account_id)
        buying_power, buying_power_currency = self._find_account_summary_value(values, "BuyingPower", account_id)
        available_funds, available_funds_currency = self._find_account_summary_value(
            values, "AvailableFunds", account_id,
        )
        # NetLiquidation may be reported in a ledger currency that is not the
        # account base. reqPnL has no currency field, so only an independently
        # configured/discovered base currency may label it.
        account_currency = self.account_base_currency
        realized_pnl = None
        unrealized_pnl = None
        if account_id:
            realized_pnl, unrealized_pnl = await self._request_account_pnl(account_id)
        if generation != self._connection_generation:
            raise ConnectionError("IB connection changed during account-total request")

        evidence = None
        evidence_error = None
        if self.capital_policy.enabled:
            try:
                if self._account_updates is None:
                    raise ValueError("Owned account update download unavailable")
                evidence = self._account_updates.snapshot()
                evidence.require_current(account_id, generation, datetime.now(timezone.utc))
            except ValueError as exc:
                evidence_error = str(exc)
        return BrokerAccount(
            account_id=account_id,
            net_liquidation=self._parse_float(net_liquidation),
            cash=self._parse_float(cash),
            buying_power=self._parse_float(buying_power),
            currency=account_currency,
            net_liquidation_currency=net_liquidation_currency,
            cash_currency=cash_currency,
            buying_power_currency=buying_power_currency,
            realized_pnl=realized_pnl,
            realized_pnl_currency=account_currency if realized_pnl is not None else None,
            unrealized_pnl=unrealized_pnl,
            unrealized_pnl_currency=account_currency if unrealized_pnl is not None else None,
            available_funds=self._parse_float(available_funds),
            available_funds_currency=available_funds_currency,
            cash_balances=self._cash_ledger(values, "CashBalance", account_id),
            account_evidence=evidence,
            account_evidence_error=evidence_error,
        )

    def _begin_account_evidence(self) -> None:
        if not self.account_id or self.model_code or self.account_base_currency not in {"CAD", "USD"}:
            raise ValueError("Single whole-account CAD/USD subscription required")
        self._account_updates = OwnedAccountUpdates(
            self.account_id, self.account_base_currency, self._connection_generation,
        )
        if self._account_callbacks_installed:
            return
        wrapper = self.ib.wrapper
        original_value, original_end = wrapper.updateAccountValue, wrapper.accountDownloadEnd

        def capture_value(key, value, currency, account):
            self._require_event_writer()
            original_value(key, value, currency, account)
            if self._account_updates is not None:
                self._account_updates.value(key, value, currency, account)
                self._broker_event_sequence += 1

        def capture_end(account):
            self._require_event_writer()
            original_end(account)
            if self._account_updates is not None:
                self._account_updates.end(account)

        wrapper.updateAccountValue = capture_value
        wrapper.accountDownloadEnd = capture_end
        self._account_callbacks_installed = True

    def bind_capital_allocation(self, allocation: CapitalAllocation | dict, *, initial: bool) -> None:
        allocation = CapitalAllocation.model_validate(allocation)
        if (
            allocation.policy != self.capital_policy or allocation.account_id != self.account_id
            or allocation.source.base_currency != self.account_base_currency
            or allocation.taken_at.astimezone(ZoneInfo("America/New_York")).date()
            != datetime.now(timezone.utc).astimezone(ZoneInfo("America/New_York")).date()
        ):
            raise ValueError("Original account/session-scoped allocation required")
        if self._capital_allocation is not None and self._capital_allocation != allocation:
            raise ValueError("Capital allocation cannot change in this broker session")
        if initial:
            allocation.source.require_current(
                self.account_id, self._connection_generation, datetime.now(timezone.utc),
            )
            if any(
                item.position for item in self.ib.positions()
                if getattr(item, "account", None) == self.account_id
            ) or self.ib.openTrades():
                raise ValueError("Initial allocation requires a flat, order-free account")
            for fill in self.list_durable_executions(include_prior_history=True):
                filled_at = datetime.fromisoformat(fill["filled_at"]) if isinstance(fill["filled_at"], str) else fill["filled_at"]
                if filled_at.astimezone(ZoneInfo("America/New_York")).date() == allocation.taken_at.astimezone(ZoneInfo("America/New_York")).date():
                    raise ValueError("Initial allocation cannot adopt traded session history")
        self._capital_allocation = allocation

    def capital_sleeve_equity(self, allocation: CapitalAllocation) -> Decimal:
        if self._account_updates is None:
            raise ValueError("Owned account download required for sleeve reconciliation")
        evidence = self._account_updates.snapshot()
        evidence.require_current(self.account_id, self._connection_generation, datetime.now(timezone.utc))
        fills = []
        for fill in dedupe_corrections(self.list_durable_executions(include_prior_history=True)):
            filled_at = datetime.fromisoformat(fill["filled_at"]) if isinstance(fill["filled_at"], str) else fill["filled_at"]
            if filled_at.tzinfo is None or filled_at.utcoffset() is None:
                raise ValueError("Unambiguous sleeve execution timestamp required")
            if filled_at < allocation.taken_at:
                continue
            metadata = fill.get("order_metadata") or {}
            identity = metadata.get("order_identity", "")
            owned = self.execution_store.get_submitted_order(order_identity=identity) if identity.startswith("sl:") else None
            if (
                owned is None or owned.get("account_id") != self.account_id
                or fill.get("account_id") != self.account_id or owned.get("client_id") != self.client_id
                or owned.get("symbol") != fill.get("symbol") or owned.get("side") != fill.get("side")
                or owned.get("order_role") not in {"entry", "exit", "protective_stop", "eod", "flatten"}
            ):
                raise ValueError("Unowned/manual execution blocks sleeve admission")
            if owned["order_role"] == "entry" and (
                owned.get("sizing_evidence") or {}
            ).get("capital_allocation") != allocation.model_dump(mode="json"):
                raise ValueError("Execution belongs to another capital allocation")
            fills.append({**fill, "instrument_currency": fill.get("trade_currency")})
        holdings = {}
        portfolio = self.ib.portfolio(self.account_id)
        for item in portfolio:
            if getattr(item, "account", None) != self.account_id or not item.position:
                continue
            contract = item.contract
            if (
                contract.secType != "STK" or contract.currency != "USD"
                or contract.symbol not in SYMBOLS or contract.symbol in holdings
            ):
                raise ValueError("Unsupported or ambiguous broker sleeve exposure")
            holdings[contract.symbol] = (money(item.position), money(item.marketPrice))
        native_positions = {
            item.contract.symbol: money(item.position) for item in self.ib.positions(self.account_id) if item.position
        }
        if native_positions != {symbol: values[0] for symbol, values in holdings.items()}:
            raise ValueError("Incomplete broker portfolio marks/positions")
        return sleeve_equity(
            allocation, fills, holdings, evidence.metric("CashBalance", "USD").value,
            evidence.metric("CashBalance", "CAD").value,
        )

    def _require_sleeve_reservations(
        self, order: BrokerOrder, allocation: CapitalAllocation, current: Decimal,
    ) -> None:
        filled = {}
        for fill in dedupe_corrections(self.list_durable_executions(include_prior_history=True)):
            identity = (fill.get("order_metadata") or {}).get("order_identity")
            filled[identity] = filled.get(identity, money("0")) + money(fill["quantity"])
        reserved, seen = money("0"), False
        for pending in self.execution_store.list_submitted_orders(
            order_role="entry", submitted_after=allocation.taken_at,
        ):
            if pending.get("account_id") != self.account_id:
                raise ValueError("Conflicting durable reservation account")
            if pending.get("order_identity") == order.order_identity:
                seen = True
            if pending.get("status") in {"Filled", "Cancelled", "ApiCancelled"}:
                continue
            remaining = money(pending["quantity"]) - filled.get(pending["order_identity"], money("0"))
            if remaining < 0:
                raise ValueError("Corrected fills exceed durable reservation quantity")
            price = pending.get("stop_price") if pending.get("order_type") == "stop" else pending.get("benchmark_price")
            if price is None or money(price) <= 0:
                raise ValueError("Explicit admission price required for retained reservation")
            reserved += remaining * money(price)
        if not seen:
            price = order.stop_price if order.order_type == "stop" else order.expected_price
            if price is None or money(price) <= 0:
                raise ValueError("Explicit admission price required for sleeve entry")
            reserved += money(order.quantity) * money(price)
        gross = sum(
            (abs(money(item.position) * money(item.marketPrice)) for item in self.ib.portfolio(self.account_id)),
            money("0"),
        )
        if gross + reserved > current:
            raise ValueError("Owned sleeve headroom exhausted by all simultaneous durable reservations")

    async def capital_entry_evidence(self, allocation: CapitalAllocation) -> dict[str, Any]:
        if self._capital_allocation != allocation:
            raise ValueError("Durable session allocation has not been bound")
        self.capital_policy.require_entry_contract()
        if self._account_updates is None:
            raise ValueError("Owned account download required before entry")
        self._account_updates.snapshot().require_current(
            self.account_id, self._connection_generation, datetime.now(timezone.utc),
        )
        if self.capital_policy.profile == "account_total" and self.capital_policy.fraction == 1:
            current = allocation.whole_e0_usd
        else:
            current = self.capital_sleeve_equity(allocation)
        return {
            "sleeve_equity_usd": float(money(current)),
            "account_generation": self._connection_generation,
            "account_event_sequence": self._broker_event_sequence,
        }

    def _cash_ledger(self, values: List[Any], tag: str, account_id: Optional[str]) -> Optional[Dict[str, float]]:
        balances: Dict[str, float] = {}
        for value in values:
            if value.account != account_id or value.tag != tag or value.currency == "BASE":
                continue
            currency = value.currency
            number = self._clean_number(self._parse_float(value.value))
            if not isinstance(currency, str) or len(currency) != 3 or number is None:
                raise RuntimeError("Invalid currency-specific broker cash row")
            if currency in balances and balances[currency] != number:
                raise RuntimeError("Conflicting currency-specific broker cash rows")
            balances[currency] = number
        return balances or None

    @_retained_operation
    async def _request_account_summary(self) -> List[Any]:
        """Read a bounded account summary and cancel the owned IB request.

        ib_insync's convenience ``accountSummaryAsync`` leaves its subscription
        active and does not expose the request id. Use the underlying supported
        IB request when available so a timeout cannot leak subscriptions.
        Lightweight broker doubles may implement only the convenience method.
        """
        # IB permits only two active summary subscriptions, including the
        # convenience subscription created during initial synchronization.
        async with self._account_summary_lock:
            return await self._read_account_summary()

    async def _read_account_summary(self) -> List[Any]:
        self._require_live_producer()
        client = getattr(self.ib, "client", None)
        wrapper = getattr(self.ib, "wrapper", None)
        if (
            client is None
            or wrapper is None
            or not hasattr(client, "getReqId")
            or not hasattr(client, "reqAccountSummary")
            or not hasattr(client, "cancelAccountSummary")
            or not hasattr(wrapper, "startReq")
        ):
            if self.observed_cad_acceptance is not None:
                raise RuntimeError("Observed CAD requires the owning completed account-summary request")
            return await asyncio.wait_for(
                self.ib.accountSummaryAsync(self.account_id or ""),
                timeout=self.account_data_timeout_seconds,
            )

        req_id = client.getReqId()
        future = wrapper.startReq(req_id)
        # The wrapper cache spans requests. Capture only this completed request;
        # neither cache contents nor completion date the totals' embedded marks.
        original = wrapper.accountSummary
        values = []

        def capture(request_id, account, tag, value, currency):
            original(request_id, account, tag, value, currency)
            if request_id == req_id:
                values.append(SimpleNamespace(account=account, tag=tag, value=value, currency=currency))

        wrapper.accountSummary = capture
        try:
            client.reqAccountSummary(req_id, "All", _ACCOUNT_SUMMARY_TAGS)
            await asyncio.wait_for(
                future,
                timeout=self.account_data_timeout_seconds,
            )
            if self.account_id:
                values = [
                    value
                    for value in values
                    if getattr(value, "account", None) == self.account_id
                ]
            return values
        finally:
            wrapper.accountSummary = original
            client.cancelAccountSummary(req_id)

    @_retained_operation
    async def _request_account_pnl(
        self,
        account_id: str,
    ) -> tuple[Optional[float], Optional[float]]:
        """Read one bounded account/model P&L update and always cancel it.

        IB can publish an initial all-zero placeholder before updating the same
        PnL object with the current account values. Briefly stabilize that
        placeholder while still returning a legitimate persistent zero.
        """
        async with self._pnl_request_lock:
            self._require_live_producer()
            pnl = self.ib.reqPnL(account_id, self.model_code)
            deadline = asyncio.get_running_loop().time() + self.account_data_timeout_seconds
            zero_observed_at: Optional[float] = None
            try:
                while asyncio.get_running_loop().time() < deadline:
                    returned_account = getattr(pnl, "account", account_id)
                    returned_model = getattr(pnl, "modelCode", self.model_code)
                    if returned_account == account_id and returned_model == self.model_code:
                        realized = self._clean_pnl_number(getattr(pnl, "realizedPnL", None))
                        unrealized = self._clean_pnl_number(getattr(pnl, "unrealizedPnL", None))
                        if realized is not None and unrealized is not None:
                            if realized != 0.0 or unrealized != 0.0:
                                return realized, unrealized
                            now = asyncio.get_running_loop().time()
                            if zero_observed_at is None:
                                zero_observed_at = now
                            if now - zero_observed_at >= _ZERO_PNL_STABILIZATION_SECONDS:
                                return realized, unrealized
                    await asyncio.sleep(0.05)
                logger.warning(
                    "Timed out waiting for IB account P&L account=%s model=%s",
                    account_id,
                    self.model_code or "<all>",
                )
                if self._producers_closing:
                    self._producer_failed = True
                return None, None
            finally:
                self.ib.cancelPnL(account_id, self.model_code)

    @_retained_operation
    async def get_positions(self) -> List[BrokerPosition]:
        """Return current stock positions."""
        positions: List[BrokerPosition] = []
        portfolio_items = list(getattr(self.ib, "portfolio", lambda: [])())
        source_positions = portfolio_items or self.ib.positions()
        for position in source_positions:
            contract = position.contract
            if (
                self.account_id
                and getattr(position, "account", None)
                and position.account != self.account_id
            ):
                continue
            if getattr(contract, "secType", None) != "STK":
                continue
            positions.append(
                BrokerPosition(
                    symbol=contract.symbol,
                    quantity=float(position.position),
                    avg_cost=float(
                        getattr(position, "averageCost", None)
                        or getattr(position, "avgCost", 0.0)
                    ),
                    market_price=self._clean_number(
                        getattr(position, "marketPrice", None)
                    ),
                    unrealized_pnl=self._clean_pnl_number(
                        getattr(position, "unrealizedPNL", None)
                    ),
                    instrument_currency=getattr(contract, "currency", None) or None,
                    unrealized_pnl_currency=(
                        getattr(contract, "currency", None) or None
                        if self._clean_pnl_number(
                            getattr(position, "unrealizedPNL", None)
                        ) is not None
                        else None
                    ),
                )
            )
        return positions

    @_retained_operation
    async def get_fresh_shutdown_observation(self) -> BrokerShutdownObservation:
        """Query complete positions/open orders, including other clients, without trading."""
        async with self._shutdown_observation_lock:
            return await self._get_fresh_shutdown_observation()

    async def _get_fresh_shutdown_observation(self) -> BrokerShutdownObservation:
        self._require_live_producer()
        with self._observation_clock_lock:
            self._last_shutdown_observation = None
            self._observation_available_monotonic = None
            self._observation_last_check = None
        if self._journal_readback_task is not None and not self._journal_readback_task.done():
            raise RuntimeError("Previous journal verification is still running")
        if not self.account_id:
            raise RuntimeError("Shutdown reconciliation requires an explicit expected IB account")
        self.validate_expected_account()
        generation = self._connection_generation
        positions = await asyncio.wait_for(
            self.ib.reqPositionsAsync(), timeout=self.account_data_timeout_seconds,
        )
        positions_available_monotonic = monotonic()
        positions_available_at = datetime.now(timezone.utc)
        sequence = self._broker_event_sequence
        self._require_live_producer()
        trades = await asyncio.wait_for(
            self.ib.reqAllOpenOrdersAsync(), timeout=self.account_data_timeout_seconds,
        )
        orders_available_at = datetime.now(timezone.utc)
        if positions is None or trades is None:
            raise RuntimeError("Complete broker shutdown visibility is unavailable")
        await self.reconcile_executions(strict=True)
        executions_available_at = datetime.now(timezone.utc)
        self.validate_expected_account()
        if generation != self._connection_generation:
            raise RuntimeError("IB connection changed during shutdown reconciliation")
        if sequence != self._broker_event_sequence:
            raise RuntimeError("Broker events changed during shutdown reconciliation")
        quantities = []
        for position in positions:
            account = getattr(position, "account", None)
            if not account:
                raise RuntimeError("Broker position account visibility is incomplete")
            if account == self.account_id:
                quantity = float(position.position)
                if not math.isfinite(quantity):
                    raise RuntimeError("Broker position quantity is unknown")
                quantities.append(quantity)
        working = 0
        for trade in trades:
            account = getattr(trade.order, "account", None)
            if not account:
                raise RuntimeError("Broker open-order account visibility is incomplete")
            if account == self.account_id:
                # reqAllOpenOrders is a completed open-order request. Do not
                # discard PendingCancel/other-client rows based on local caches.
                working += 1
        # Prior-period broker observations remain settlement evidence, not new performance.
        executions = (
            self.list_durable_executions(include_prior_history=True)
            if self.execution_history_start is not None else self.list_durable_executions()
        )
        if any(not execution.get("account_id") for execution in executions):
            raise RuntimeError("Execution journal account visibility is incomplete")
        # A fee on a different order must never settle an outstanding revision.
        owned = [row for row in executions if row["account_id"] == self.account_id]
        identities = {}
        for row in owned:
            key, _ = execution_revision(row.get("execution_id"))
            if not key:
                continue
            permanent = permanent_order_identity(self.account_id, row.get("permanent_order_id"))
            identity = (permanent, row.get("symbol"), row.get("side"))
            if key in identities and (not permanent or identities[key] != identity):
                raise RuntimeError("Conflicting IB correction identity during shutdown reconciliation")
            identities[key] = identity
        unresolved = sum(row.get("commission") is None for row in dedupe_corrections(owned))
        if not (
            positions_available_at <= orders_available_at <= executions_available_at
            and 0 <= (executions_available_at - positions_available_at).total_seconds() <= 5
            and 0 <= monotonic() - positions_available_monotonic <= 5
        ):
            raise RuntimeError("Broker shutdown responses expired before journal verification")
        journal_sha = await self._verify_journal_off_loop()
        journal_verified_at = datetime.now(timezone.utc)
        self.validate_expected_account()
        if generation != self._connection_generation or sequence != self._broker_event_sequence:
            raise RuntimeError("Broker events changed during journal readback")
        if not (
            positions_available_at <= orders_available_at <= executions_available_at <= journal_verified_at
            and 0 <= (journal_verified_at - positions_available_at).total_seconds() <= 5
            and 0 <= monotonic() - positions_available_monotonic <= 5
        ):
            raise RuntimeError("Broker shutdown responses expired during journal verification")
        observation = BrokerShutdownObservation(
            account_id=self.account_id, observed_at=positions_available_at,
            connection_generation=generation, event_sequence=sequence,
            positions=tuple(quantities), working_orders=working,
            unresolved_commissions=unresolved,
            journal_sha=journal_sha,
            positions_available_at=positions_available_at, orders_available_at=orders_available_at,
            executions_available_at=executions_available_at, journal_verified_at=journal_verified_at,
        )
        with self._observation_clock_lock:
            self._last_shutdown_observation = observation
            self._observation_available_monotonic = positions_available_monotonic
            self._observation_last_check = journal_verified_at
        return observation

    async def _verify_journal_off_loop(self) -> str:
        self._require_live_producer()
        return await self._readback_journal()

    async def _readback_journal(self) -> str:
        self.execution_store.require_durable_write_state()
        if self._journal_readback_task is not None and not self._journal_readback_task.done():
            raise RuntimeError("Previous journal verification is still running")

        def readback():
            try:
                return self.execution_store.durable_fingerprint()
            finally:
                self.execution_store.close()

        def completed(task):
            if not task.cancelled() and task.exception() is not None:
                logger.error("Execution journal verification failed (%s)", type(task.exception()).__name__)

        task = asyncio.create_task(asyncio.to_thread(readback))
        self._journal_readback_task = task
        task.add_done_callback(completed)
        # Cancellation/timeout cannot stop a running thread. Retain its task,
        # refuse overlap, and never let a late result publish an observation.
        return await asyncio.wait_for(asyncio.shield(task), timeout=5)

    async def _join_owned_work(self) -> None:
        while True:
            journal = () if self._journal_readback_task is None else (self._journal_readback_task,)
            pending = tuple(
                task for task in (
                    *self._operations, *self._quote_cleanups, *self._listener_tasks, *journal,
                    *(request.task for request in self._quote_requests.values()),
                )
                if not task.done()
            )
            if not pending:
                break
            await asyncio.gather(*(asyncio.shield(task) for task in pending), return_exceptions=True)
        for retained in (self._quote_cleanups, self._listener_tasks):
            for worker in tuple(retained):
                self._owned_worker_done(worker, retained)
        journal = self._journal_readback_task
        if journal is not None and (journal.cancelled() or journal.exception() is not None):
            self._producer_failed = True
        if self._producer_failed:
            raise RuntimeError("Owned IB producer/callback failed; terminal reconciliation is required")

    def _check_observation_age(
        self, observation: BrokerShutdownObservation, max_age_seconds: float = 5.0,
    ) -> datetime:
        with self._observation_clock_lock:
            now = datetime.now(timezone.utc)
            age = (now - observation.observed_at).total_seconds()
            if (
                observation is not self._last_shutdown_observation
                or self._observation_last_check is None or self._observation_available_monotonic is None
                or now < self._observation_last_check or not 0 <= age <= max_age_seconds
                or not 0 <= monotonic() - self._observation_available_monotonic <= max_age_seconds
            ):
                raise RuntimeError("Broker reconciliation expired or clocks retreated")
            self._observation_last_check = now
            return now

    def _check_closure_age(self, observation: BrokerShutdownObservation) -> datetime:
        return self._check_observation_age(observation)

    def _verify_closed_boundary(self, observation: BrokerShutdownObservation, connection: Any) -> datetime:
        checked_at = self._check_closure_age(observation)
        if (
            self.ib is not self._terminal_ib
            or getattr(getattr(self.ib, "client", None), "conn", None) is not connection
            or self.ib.isConnected() or connection.transport is not None
            or self._connection_generation != observation.connection_generation + 1
            or self._broker_event_sequence != observation.event_sequence + 1
            or self._producer_failed
            or self._operations or self._quote_requests or self._quote_cleanups or self._listener_tasks
        ):
            raise RuntimeError("IB transport/broker events changed or reconciliation expired during closure")
        return checked_at

    async def _terminal_close(
        self, observation: BrokerShutdownObservation, connection: Any,
    ) -> BrokerClosureEvidence:
        self._fx_update.set()
        for request in tuple(self._quote_requests.values()):
            if not request.task.done():
                request.task.cancel()
        await self._stop_fx_stream()
        await self._join_owned_work()
        self._check_closure_age(observation)
        self.assert_observation_generation_current(observation)
        if (
            self.ib is not self._terminal_ib
            or getattr(self.ib.client, "conn", None) is not connection
        ):
            raise RuntimeError("Owning IB transport changed before terminal closure")

        closed = asyncio.get_running_loop().create_future()

        def transport_closed(message):
            if closed.done():
                return
            if message:
                closed.set_exception(RuntimeError("Owned IB transport closed with an error"))
            else:
                closed.set_result(None)

        connection.disconnected += transport_closed
        try:
            self._disconnect()
            await closed
        finally:
            connection.disconnected -= transport_closed
        self._events_closed = True
        await self._join_owned_work()
        self._verify_closed_boundary(observation, connection)
        journal_sha = await self._readback_journal()
        closed_at = self._verify_closed_boundary(observation, connection)
        if journal_sha != observation.journal_sha:
            raise RuntimeError("Execution journal changed across terminal broker closure")
        evidence = BrokerClosureEvidence(
            observation, self._connection_generation, self._broker_event_sequence,
            journal_sha, closed_at,
        )
        self._closure_evidence = evidence
        return evidence

    def _terminal_done(self, task: asyncio.Task) -> None:
        if task.cancelled() or task.exception() is not None:
            self._producer_failed = True
            logger.error("Owned IB terminal close failed; no shutdown evidence")

    async def close_owner(self, observation: BrokerShutdownObservation) -> BrokerClosureEvidence:
        """Seal/join this adapter and observe the actual SDK transport-close boundary.

        Venue orders are never canceled here. Caller must first reconcile a
        flat/settled account and separately fence/join application producers.
        This evidence is not a complete backup, host-stop, or shutdown receipt.
        """
        if self._terminal_task is None:
            self.assert_observation_generation_current(observation)
            connection = getattr(getattr(self.ib, "client", None), "conn", None)
            if IBConnection is None or not isinstance(connection, IBConnection) or connection.transport is None:
                raise RuntimeError("Supported actual IB transport is required for terminal closure")
            current = asyncio.current_task()
            if current in self._operations.values() or current in self._listener_tasks:
                self._producer_failed = True
                raise RuntimeError("An IB producer cannot join its own terminal closure")
            self._check_observation_age(observation)
            self._producers_closing = True
            self._terminal_observation = observation
            self._terminal_ib = self.ib
            self._terminal_connection = connection
            self._invalidate_entry_admission("Owning IB adapter is terminally closing")
            self._terminal_task = asyncio.create_task(self._terminal_close(observation, connection))
            self._terminal_task.add_done_callback(self._terminal_done)
        elif observation is not self._terminal_observation:
            raise RuntimeError("Terminal closure cannot be rebound to another broker observation")
        try:
            evidence = await asyncio.wait_for(
                asyncio.shield(self._terminal_task), timeout=_TERMINAL_CLOSE_TIMEOUT_SECONDS,
            )
            self.assert_closure_current(evidence)
            return evidence
        except asyncio.TimeoutError as exc:
            if self._terminal_task.done():
                raise RuntimeError("Owned IB terminal close failed; no shutdown evidence") from exc
            raise RuntimeError("Owned IB terminal work did not drain; retained closure still requires joining") from None

    def assert_closure_current(self, evidence: BrokerClosureEvidence) -> None:
        connection = getattr(getattr(self.ib, "client", None), "conn", None)
        if (
            evidence is not self._closure_evidence or not self._events_closed
            or self._producer_failed or self.ib is not self._terminal_ib
            or connection is not self._terminal_connection
            or connection is None or self.ib.isConnected() or connection.transport is not None
            or evidence.connection_generation != self._connection_generation
            or evidence.event_sequence != self._broker_event_sequence
            or self._operations or self._quote_requests or self._quote_cleanups or self._listener_tasks
        ):
            raise RuntimeError("Owned IB closure evidence is absent or invalidated")

    def assert_shutdown_observation_current(
        self, observation: BrokerShutdownObservation, max_age_seconds: float = 5.0,
    ) -> None:
        self.assert_observation_generation_current(observation, max_age_seconds)
        if observation.journal_sha != self.execution_store.durable_fingerprint():
            raise RuntimeError("Execution journal changed after broker reconciliation")
        self.assert_observation_generation_current(observation, max_age_seconds)

    def assert_observation_generation_current(
        self, observation: BrokerShutdownObservation, max_age_seconds: float = 5.0,
    ) -> None:
        """Check delivered broker generation/events/response age without journal I/O."""
        self.assert_management_observation_current(observation, max_age_seconds)
        if not observation.flat_and_settled:
            raise RuntimeError("Shutdown observation is unsafe, stale or invalidated by a broker event")

    def assert_management_observation_current(
        self, observation: BrokerShutdownObservation, max_age_seconds: float = 5.0,
    ) -> None:
        """Verify response visibility/freshness, not flatness or entry/stop authority."""
        self.validate_expected_account()
        if (
            observation is not self._last_shutdown_observation
            or observation.account_id != self.account_id
            or observation.connection_generation != self._connection_generation
            or observation.event_sequence != self._broker_event_sequence
            or self._last_upstream_code in {1100, 2110}
        ):
            raise RuntimeError("Shutdown observation is unsafe, stale or invalidated by a broker event")
        self._check_observation_age(observation, max_age_seconds)

    async def get_order_status(self, broker_order_id: str) -> Dict[str, Any]:
        """Return raw IB order status details for diagnostics."""
        trade = self._require_trade(broker_order_id)
        status = trade.orderStatus
        return {
            "broker_order_id": broker_order_id,
            "status": self.order_status_snapshot(broker_order_id),
            "filled": getattr(status, "filled", None),
            "remaining": getattr(status, "remaining", None),
            "avg_fill_price": getattr(status, "avgFillPrice", None),
        }

    async def _stock_contract(self, symbol: str):
        self._require_live_producer()
        contract = Stock(symbol, self.exchange, self.currency)
        qualified = await self.ib.qualifyContractsAsync(contract)
        self._require_live_producer()
        return qualified[0] if qualified else contract

    def validate_expected_account(self) -> None:
        """Check the configured identity against the connected Gateway account list."""
        if not self.account_id:
            return
        if (
            not self.ib.isConnected()
            or self.account_id not in self.ib.managedAccounts()
        ):
            raise RuntimeError("Expected IB account is not visible on the connected Gateway")

    def _to_ib_order(self, order: BrokerOrder):
        if self.entry_guard is not None:
            self.entry_guard.assert_current(order)
        if order.account_id and order.account_id != self.account_id:
            raise ValueError("Order account does not match the configured IB account")
        action = "BUY" if order.side == "buy" else "SELL"
        if order.order_type == "market":
            ib_order = MarketOrder(action, order.quantity, tif="DAY")
        elif order.order_type == "limit":
            ib_order = LimitOrder(action, order.quantity, order.limit_price, tif="DAY")
        elif order.order_type == "stop":
            ib_order = StopOrder(action, order.quantity, order.stop_price, tif="DAY")
        else:
            raise ValueError(f"Unsupported IB order_type: {order.order_type}")
        ib_order.account = self.account_id or ""
        if order.oca_group:
            # ocaType=1: cancel all remaining orders in the group (with block)
            # once one fills, so only one resting entry side can open.
            ib_order.ocaGroup = order.oca_group
            ib_order.ocaType = 1
        return ib_order

    @_retained_operation
    async def get_session_minute_bars(self, symbol: str, session_date: Any) -> List[Dict[str, Any]]:
        """Regular-hours 1-minute TRADES bars for one session (reqHistoricalData)."""
        contract = await self.qualify_contract(symbol)
        self._require_live_producer()
        end = f"{session_date.strftime('%Y%m%d')} 16:00:00 US/Eastern"
        bars = await asyncio.wait_for(
            self.ib.reqHistoricalDataAsync(
                contract,
                endDateTime=end,
                durationStr="1 D",
                barSizeSetting="1 min",
                whatToShow="TRADES",
                useRTH=True,
                formatDate=2,
            ),
            timeout=max(self.connect_timeout, 30.0),
        )
        return [
            {
                "timestamp": bar.date,
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "volume": float(bar.volume),
            }
            for bar in bars or []
        ]

    @_retained_operation
    async def get_minute_bars_between(
        self, symbol: str, start: datetime, end: datetime, timeout_s: float = 10.0
    ) -> List[Dict[str, Any]]:
        """Regular-hours 1-minute TRADES bars covering ``[start, end)`` (reqHistoricalData)."""
        contract = await self.qualify_contract(symbol)
        self._require_live_producer()
        seconds = max(int((end - start).total_seconds()), 60)
        bars = await asyncio.wait_for(
            self.ib.reqHistoricalDataAsync(
                contract,
                # yyyymmdd-hh:mm:ss is read as UTC by the TWS API.
                endDateTime=end.astimezone(timezone.utc).strftime("%Y%m%d-%H:%M:%S"),
                durationStr=f"{seconds} S",
                barSizeSetting="1 min",
                whatToShow="TRADES",
                useRTH=True,
                formatDate=2,
            ),
            timeout=timeout_s,
        )
        return [
            {
                "timestamp": bar.date,
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "volume": float(bar.volume),
            }
            for bar in bars or []
        ]

    def order_status_snapshot(self, broker_order_id: str) -> Optional[str]:
        """Last IB status string seen for an order, without a network call."""
        trade = self._trades.get(str(broker_order_id))
        if trade is None:
            return None
        status = str(getattr(trade.orderStatus, "status", "") or "") or None
        entries = getattr(trade, "log", None) or []
        # ib_insync turns order errors into a local Cancelled status, even
        # when IB says a cancellation was rejected or is still pending.
        if status == "Cancelled" and entries:
            if getattr(entries[-1], "errorCode", 0) in {10147, 10148}:
                return "PendingCancel"
        return status

    @_retained_operation
    async def submit_oca_brackets(
        self,
        brackets: List[tuple[BrokerOrder, BrokerOrder]],
        qualified_contract: Any = None,
    ) -> List[tuple[str, str]]:
        """Place (entry, protective stop) brackets whose entries share an OCA group.

        Each entry is a bracket parent (``transmit=False``) and its protective
        stop the attached child (``parentId``, ``transmit=True``), so the
        broker holds the stop from the moment the entry fills. All orders are
        placed in one synchronous block: no fill can be processed between the
        legs, so the OCA group exists completely before any member can fill.
        Returns ``[(entry_order_id, protective_order_id), ...]``.
        """
        if self.readonly:
            raise RuntimeError("IB adapter is in readonly mode; order submission is disabled")
        if not brackets:
            return []
        if self.entry_guard is not None:
            for entry, _ in brackets:
                await self.entry_guard(entry)
        symbols = {entry.symbol for entry, _ in brackets} | {
            stop.symbol for _, stop in brackets
        }
        if len(symbols) != 1:
            raise ValueError("an OCA bracket group must trade one symbol")
        contract = qualified_contract or await self.qualify_contract(next(iter(symbols)))
        self.validate_expected_account()
        async with self._submission_scope([order for pair in brackets for order in pair]) as recheck:
            return self._place_oca_brackets(brackets, contract, recheck)

    def _place_oca_brackets(
        self, brackets: List[tuple[BrokerOrder, BrokerOrder]],
        contract: Any, recheck: Optional[Callable[[], None]],
    ) -> List[tuple[str, str]]:
        """Keep every OCA leg and its journal registration in one synchronous block."""
        placed: List[tuple[Any, BrokerOrder, Any, BrokerOrder]] = []
        submitted_at = datetime.now(timezone.utc)
        for entry, stop in brackets:
            parent = self._to_ib_order(entry)
            parent.orderId = self.ib.client.getReqId()
            parent.transmit = False
            child = self._to_ib_order(replace(stop, oca_group=None))
            child.orderId = self.ib.client.getReqId()
            child.parentId = parent.orderId
            child.transmit = True
            entry = self._prepare_order_identity(entry, parent, submitted_at)
            stop = self._prepare_order_identity(
                replace(stop, parent_order_id=str(parent.orderId),
                        parent_order_identity=entry.order_identity), child, submitted_at,
            )
            placed.append((parent, entry, child, stop))

        # Each leg is registered the moment placeOrder returns, before the
        # next leg is sent, so a failure part-way through can never leave a
        # live broker order this process does not know about.
        ids: List[tuple[str, str]] = []
        registered: List[tuple[Any, BrokerOrder]] = []
        parent_id: Optional[str] = None
        failure: Optional[BaseException] = None
        try:
            for parent, entry, child, stop in placed:
                for ib_order, order, is_parent in ((parent, entry, True), (child, stop, False)):
                    if recheck is not None:
                        recheck()
                    self.validate_risk_valuation(order)
                    self._require_live_producer()
                    self._transmitting_tasks.add(asyncio.current_task())
                    trade = self.ib.placeOrder(contract, ib_order)
                    broker_order_id = str(trade.order.orderId)
                    submitted = replace(
                        order,
                        broker_order_id=broker_order_id,
                        status="submitted",
                        submitted_at=submitted_at,
                        parent_order_id=None if is_parent else parent_id,
                        permanent_order_id=self._permanent_id(trade.order),
                    )
                    self._trades[broker_order_id] = trade
                    self._submitted_orders[broker_order_id] = submitted
                    registered.append((trade, submitted))
                    if is_parent:
                        parent_id = broker_order_id
                    else:
                        ids.append((parent_id, broker_order_id))
        except Exception as exc:
            self._producer_failed = True
            failure = exc
            # A parent is only transmitted with its child; one left without a
            # child is cancelled so it can never go live unprotected.
            complete = {order_id for pair in ids for order_id in pair}
            for trade, submitted in registered:
                if submitted.broker_order_id not in complete:
                    try:
                        self.ib.cancelOrder(trade.order)
                    except Exception as cancel_exc:
                        logger.error(
                            "Failed to cancel orphan IB order %s: %s",
                            submitted.broker_order_id, cancel_exc, exc_info=True,
                        )

        for trade, submitted in registered:
            try:
                self.execution_store.upsert_submitted_order(
                    self._submitted_order_payload(
                        submitted,
                        permanent_order_id=getattr(trade.order, "permId", None),
                    )
                )
            except Exception as exc:
                self._producer_failed = True
                # The orders are live at the broker; a journal failure must not
                # hide them from the caller (which records the attempt).
                logger.error(
                    "Failed to journal IB order %s: %s",
                    submitted.broker_order_id,
                    exc,
                    exc_info=True,
                )
            logger.info(
                "Submitted IB %s order %s %s %s %s @ %s (oca=%s parent=%s)",
                submitted.order_role,
                submitted.broker_order_id,
                submitted.side,
                submitted.quantity,
                submitted.symbol,
                submitted.stop_price,
                submitted.oca_group,
                submitted.parent_order_id,
            )
        if failure is not None:
            raise PartialPlacementError(
                f"OCA placement failed after {len(ids)} complete bracket(s): {failure}",
                ids,
            ) from failure
        return ids

    @_retained_operation
    async def submit_standalone_stop(
        self,
        order: BrokerOrder,
        qualified_contract: Any = None,
    ) -> str:
        """Place one stop with no parent (a replacement protective stop)."""
        if order.order_type != "stop":
            raise ValueError("standalone protective orders must be stops")
        return await self.submit_order(order, qualified_contract=qualified_contract)

    def _require_trade(self, broker_order_id: str):
        trade = self._trades.get(broker_order_id)
        if trade is None:
            raise KeyError(f"Unknown IB order id: {broker_order_id}")
        return trade

    @staticmethod
    def _clean_number(value: Any) -> Optional[float]:
        parsed = InteractiveBrokersAPI._parse_float(value)
        if parsed is None or math.isnan(parsed) or parsed <= 0:
            return None
        return parsed

    @staticmethod
    def _parse_float(value: Any) -> Optional[float]:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _as_optional_datetime(value: Any) -> Optional[datetime]:
        if value in (None, "") or isinstance(value, datetime):
            return value
        return datetime.fromisoformat(str(value))

    @staticmethod
    def _clean_pnl_number(value: Any) -> Optional[float]:
        parsed = InteractiveBrokersAPI._parse_float(value)
        if (
            parsed is None
            or not math.isfinite(parsed)
            or abs(parsed) >= _IB_UNSET_DOUBLE
        ):
            return None
        return parsed

    def _find_account_summary_value(self, values: Any, tag: str, account_id: Optional[str]) -> tuple[Optional[str], Optional[str]]:
        candidates = [
            item
            for item in values
            if item.tag == tag
            and (not account_id or item.account == account_id)
        ]
        if account_id:
            exact_account_candidates = [
                item for item in candidates if item.account == account_id
            ]
            if exact_account_candidates:
                candidates = exact_account_candidates
        # BASE is the account-total row even when its ISO currency has not yet
        # been configured/discovered. Never substitute a single explicit
        # currency ledger component for that total.
        preferred_currencies = ["BASE"]
        if self.account_base_currency:
            preferred_currencies.append(self.account_base_currency)
        authoritative = [
            item for item in candidates if item.currency in preferred_currencies
        ]
        if len({self._parse_float(item.value) for item in authoritative}) > 1:
            raise RuntimeError("Conflicting authoritative broker account-total rows")
        for currency in preferred_currencies:
            for item in candidates:
                if item.currency == currency:
                    resolved_currency = self.account_base_currency if item.currency == "BASE" else (item.currency or None)
                    return item.value, resolved_currency
        explicit_candidates = [
            item for item in candidates if item.currency not in (None, "", "BASE")
        ]
        explicit_currencies = {item.currency for item in explicit_candidates}
        if len(explicit_currencies) == 1 and explicit_candidates:
            item = explicit_candidates[0]
            return item.value, item.currency
        if len(candidates) == 1:
            item = candidates[0]
            return (
                item.value,
                None if item.currency == "BASE" else item.currency or None,
            )
        return None, None

    @staticmethod
    def _single_summary_account(values: Any) -> Optional[str]:
        accounts = {
            item.account
            for item in values
            if getattr(item, "account", None) not in (None, "", "All")
        }
        if len(accounts) > 1:
            raise RuntimeError(
                "IB account ID is required when account summary contains multiple accounts"
            )
        return next(iter(accounts), None)

    @staticmethod
    def _resolve_avg_fill_price(trade: Any) -> float:
        avg_price = InteractiveBrokersAPI._parse_float(getattr(trade.orderStatus, "avgFillPrice", None))
        if avg_price and avg_price > 0:
            return avg_price

        fills = [
            (
                float(fill.execution.price),
                float(getattr(fill.execution, "shares", 0.0) or 0.0),
            )
            for fill in getattr(trade, "fills", [])
            if getattr(fill.execution, "price", None)
        ]
        total_quantity = sum(quantity for _, quantity in fills)
        if fills and total_quantity > 0:
            return sum(price * quantity for price, quantity in fills) / total_quantity
        if fills:
            return sum(price for price, _ in fills) / len(fills)
        raise RuntimeError("IB fill event did not include an average fill price")

    @staticmethod
    def _resolve_commission(trade: Any) -> Optional[float]:
        commissions = []
        for fill in getattr(trade, "fills", []):
            report = InteractiveBrokersAPI._commission_report_for_fill(fill)
            commission = getattr(report, "commission", None) if report else None
            parsed = InteractiveBrokersAPI._parse_float(commission)
            if parsed is not None:
                commissions.append(parsed)
        return sum(commissions) if commissions else None

    @staticmethod
    def _all_commission_reports_received(trade: Any) -> bool:
        fills = list(getattr(trade, "fills", []))
        return bool(fills) and all(
            InteractiveBrokersAPI._commission_report_for_fill(fill) is not None
            for fill in fills
        )

    @staticmethod
    def _commission_report_for_fill(fill: Any) -> Optional[Any]:
        """Return only a populated report for this exact broker execution."""
        execution_id = str(
            getattr(getattr(fill, "execution", None), "execId", "") or ""
        )
        report = getattr(fill, "commissionReport", None)
        report_execution_id = str(getattr(report, "execId", "") or "")
        commission = InteractiveBrokersAPI._parse_float(
            getattr(report, "commission", None)
        )
        if (
            not execution_id
            or not report_execution_id
            or report_execution_id != execution_id
            or commission is None
        ):
            return None
        return report

    def _resolve_executions(
        self,
        trade: Any,
        submitted_order: BrokerOrder,
        fallback_filled_at: datetime,
    ) -> tuple[Dict[str, Any], ...]:
        executions: List[Dict[str, Any]] = []
        for fill in getattr(trade, "fills", []):
            payload = self._execution_payload(
                trade,
                fill,
                submitted_order=submitted_order,
                stored_order=None,
                fallback_filled_at=fallback_filled_at,
            )
            if (
                submitted_order.order_identity
                and payload["order_metadata"]["order_identity"] != submitted_order.order_identity
            ):
                raise RuntimeError("IB trade contains a fill for another order lifetime")
            self.execution_store.upsert_execution(payload)
            executions.append(payload)
        if not executions:
            raise RuntimeError("IB filled order did not include execution details")
        return tuple(dedupe_corrections(executions))

    def _execution_payload(
        self,
        trade: Any,
        fill: Any,
        *,
        submitted_order: Optional[BrokerOrder],
        stored_order: Optional[Dict[str, Any]],
        fallback_filled_at: datetime,
        commission_report: Any = None,
    ) -> Dict[str, Any]:
        execution = getattr(fill, "execution", None)
        execution_id = getattr(execution, "execId", None)
        if not execution_id:
            raise RuntimeError("IB fill did not include an execution ID")
        broker_order_id = str(
            getattr(execution, "orderId", None)
            or (submitted_order.broker_order_id if submitted_order else None)
            or (stored_order or {}).get("broker_order_id")
            or ""
        )
        contract = getattr(fill, "contract", None) or getattr(trade, "contract", None)
        report = (
            commission_report
            if commission_report is not None
            else self._commission_report_for_fill(fill)
        )
        execution_time = getattr(execution, "time", None)
        if self.execution_history_start is not None and (
            execution_time is None or not getattr(execution, "acctNumber", None)
        ):
            raise RuntimeError("New-period execution requires explicit broker account/time evidence")
        execution_time = execution_time or fallback_filled_at
        if isinstance(execution_time, str):
            execution_time = datetime.fromisoformat(execution_time)
        if execution_time.tzinfo is None:
            if self.execution_history_start is not None:
                raise RuntimeError("New-period execution requires an unambiguous broker timestamp")
            execution_time = execution_time.replace(tzinfo=timezone.utc)

        raw_side = str(getattr(execution, "side", "") or "").upper()
        if raw_side not in {"BOT", "BUY", "SLD", "SELL"}:
            raise RuntimeError("IB execution did not include a recognized side")
        side = "buy" if raw_side in {"BOT", "BUY"} else "sell"
        symbol = getattr(contract, "symbol", None)
        if not symbol:
            raise RuntimeError(f"IB execution {execution_id} did not include a symbol")
        account = getattr(execution, "acctNumber", None) or self.account_id
        permanent = getattr(execution, "permId", None)
        permanent_identity = permanent_order_identity(account, permanent)
        trade_order = getattr(trade, "order", None)
        order_metadata = dict(stored_order or {})
        reference = getattr(execution, "orderRef", None) or (
            getattr(trade_order, "orderRef", None)
            if getattr(trade_order, "permId", None) == permanent else None
        )
        if reference:
            referenced = self.execution_store.get_submitted_order(order_identity=reference)
            if referenced is not None:
                if (
                    referenced.get("account_id") not in (None, "", account)
                    or referenced.get("permanent_order_id") not in (None, "", str(permanent))
                    or referenced.get("symbol") != symbol or referenced.get("side") != side
                ):
                    raise RuntimeError("Execution reference conflicts with durable submission")
                order_metadata = referenced
        if (
            submitted_order is not None
            and submitted_order.order_identity
            and getattr(trade_order, "orderRef", None) == submitted_order.order_identity
            and getattr(trade_order, "permId", None) == permanent
            and submitted_order.account_id in (None, account)
        ):
            order_metadata = self._submitted_order_payload(submitted_order)
        elif not order_metadata:
            existing = self.execution_store.get_execution(str(execution_id))
            if existing and permanent_identity and permanent_identity == permanent_order_identity(
                existing.get("account_id"), existing.get("permanent_order_id")
            ):
                order_metadata = dict(existing.get("order_metadata") or {})
        if (
            order_metadata.get("symbol", symbol) != symbol
            or order_metadata.get("side", side) != side
        ):
            logger.error("Discarding conflicting legacy metadata for IB execution %s", execution_id)
            order_metadata = {}
        identity = order_metadata.get("order_identity") or permanent_identity
        if not identity:
            raise RuntimeError("IB execution has no durable order identity; reconciliation required")
        order_metadata["order_identity"] = identity
        order_metadata["symbol"] = symbol
        order_metadata["side"] = side
        if order_metadata.get("submitted_at") and identity.startswith("sl:"):
            self.execution_store.upsert_submitted_order({
                **order_metadata, "account_id": account,
                "permanent_order_id": str(permanent) if permanent_identity else None,
                "broker_order_id": broker_order_id,
            })
        return {
            "execution_id": str(execution_id),
            "broker_order_id": broker_order_id,
            "permanent_order_id": str(int(permanent)) if permanent_identity else None,
            "account_id": account,
            "symbol": symbol,
            "side": side,
            "quantity": float(getattr(execution, "shares", 0.0) or 0.0),
            "price": float(getattr(execution, "price", 0.0) or 0.0),
            "filled_at": execution_time,
            "trade_currency": getattr(contract, "currency", None) or self.currency,
            "commission": self._parse_float(getattr(report, "commission", None)),
            "commission_currency": getattr(report, "currency", None) or None,
            "order_metadata": {
                key: value
                for key, value in order_metadata.items()
                if key not in {"created_at", "updated_at"}
            },
        }

    def _submitted_order_payload(
        self,
        order: BrokerOrder,
        *,
        permanent_order_id: Any = None,
    ) -> Dict[str, Any]:
        return {
            "broker_order_id": str(order.broker_order_id or ""),
            "order_identity": order.order_identity,
            "client_id": order.client_id,
            "permanent_order_id": (
                str(permanent_order_id) if permanent_order_id not in (None, "", 0, "0")
                else order.permanent_order_id
            ),
            "account_id": order.account_id or self.account_id,
            "symbol": order.symbol,
            "side": order.side,
            "quantity": order.quantity,
            "order_type": order.order_type,
            "submitted_at": order.submitted_at,
            "decision_at": order.decision_at,
            "benchmark_type": order.benchmark_type,
            "benchmark_price": order.benchmark_price,
            "quote_bid": order.quote_bid,
            "quote_ask": order.quote_ask,
            "quote_midpoint": order.quote_midpoint,
            "stop_price": order.stop_price,
            "limit_price": order.limit_price,
            "benchmark_version": order.benchmark_version,
            "strategy_name": order.strategy_name,
            "strategy_stop_price": order.strategy_stop_price,
            "take_profit": order.take_profit,
            "exit_reason": order.exit_reason,
            "entry_cancel_after_seconds": order.entry_cancel_after_seconds,
            "entry_expiry_bars": order.entry_expiry_bars,
            "entry_signal_bar_timestamp": order.entry_signal_bar_timestamp,
            "entry_bar_interval_seconds": order.entry_bar_interval_seconds,
            "order_role": order.order_role,
            "oca_group": order.oca_group,
            "parent_order_id": order.parent_order_id,
            "parent_order_identity": order.parent_order_identity,
            "gap_fill": order.gap_fill,
            "placement_latency_s": order.placement_latency_s,
            "capped_by": order.capped_by,
            "or_source": order.or_source,
            "or_high": order.or_high,
            "or_low": order.or_low,
            "risk_valuation": order.risk_valuation,
            "sizing_evidence": order.sizing_evidence,
        }
