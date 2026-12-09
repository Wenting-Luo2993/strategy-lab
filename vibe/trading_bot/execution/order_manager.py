"""
Order lifecycle management with retry policy and partial fill handling.
Orchestrates order submission, monitoring, and notification.
"""

import asyncio
import inspect
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Awaitable, Callable, Dict, List, Optional

from vibe.common.execution.base import ExecutionEngine, OrderResponse
from vibe.common.models import Order, OrderStatus


logger = logging.getLogger(__name__)


@dataclass
class OrderRetryPolicy:
    """Policy for retrying unfilled or partially filled orders."""

    max_retries: int = 3
    """Maximum number of retries."""

    base_delay_seconds: float = 1.0
    """Initial delay in seconds."""

    backoff_multiplier: float = 2.0
    """Multiplier for exponential backoff."""

    max_delay_seconds: float = 30.0
    """Maximum delay between retries."""

    cancel_after_seconds: float = 60.0
    """Cancel order if not filled after this duration."""

    def should_retry(
        self,
        retry_count: int,
        elapsed_seconds: float,
    ) -> bool:
        """
        Determine if an order should be retried.

        Args:
            retry_count: Number of retries so far
            elapsed_seconds: Elapsed time since submission

        Returns:
            True if should retry, False otherwise
        """
        # Check max retries
        if retry_count >= self.max_retries:
            return False

        # Check timeout
        if elapsed_seconds >= self.cancel_after_seconds:
            return False

        return True

    def get_delay(self, retry_count: int) -> float:
        """
        Get delay before next retry using exponential backoff.

        Args:
            retry_count: Current retry count (0-indexed)

        Returns:
            Delay in seconds
        """
        delay = (
            self.base_delay_seconds
            * (self.backoff_multiplier ** retry_count)
        )
        return min(delay, self.max_delay_seconds)


@dataclass
class ManagedOrder:
    """Internal tracking of an order through its lifecycle."""

    order_id: str
    """Unique order ID."""

    order: Order
    """The order details."""

    submitted_at: datetime = field(default_factory=datetime.now)
    """When order was submitted."""

    retry_count: int = 0
    """Number of retries."""

    filled_qty: float = 0.0
    """Quantity filled so far."""

    completed_at: Optional[datetime] = None
    """When order reached terminal state."""

    terminal_status: Optional[OrderStatus] = None
    """Final status (FILLED, CANCELLED, REJECTED)."""

    cancel_after_seconds: Optional[float] = None
    """Optional order-specific timeout override."""

    restored: bool = False
    """Whether monitoring resumed from broker state after process recovery."""

    persistent: bool = False
    """Never auto-cancel on timeout (a broker-side protective stop)."""

    linked: bool = False
    """Part of an OCA group or bracket: never cancel-and-resubmit a partial fill,
    because a replacement order would not inherit the broker-side links."""

    cancel_attempts: int = 0
    """Unconfirmed deadline-cancel attempts so far."""

    next_cancel_attempt_at: Optional[datetime] = None
    """Earliest time of the next deadline-cancel retry."""


class OrderManager:
    """
    Manages order lifecycle with retry policy and notifications.

    Responsibilities:
    - Submit orders to exchange
    - Monitor partial fills and retry
    - Handle timeouts and cancellations
    - Emit notifications for key events
    - Track order history
    """

    CANCEL_ALERT_AFTER = 5
    CANCEL_RETRY_BASE_S = 2.0
    LOCAL_DRAIN_TIMEOUT_S = 5.0
    """Unconfirmed deadline-cancel attempts before an operator alert."""

    def __init__(
        self,
        exchange: ExecutionEngine,
        retry_policy: Optional[OrderRetryPolicy] = None,
        on_order_created: Optional[Callable[[str], Awaitable[None] | None]] = None,
        on_order_filled: Optional[Callable[[str], Awaitable[None] | None]] = None,
        on_order_cancelled: Optional[Callable[[str], Awaitable[None] | None]] = None,
        on_alert: Optional[Callable[[str, str], Awaitable[None]]] = None,
    ):
        """
        Initialize order manager.

        Args:
            exchange: ExecutionEngine to submit orders to
            retry_policy: OrderRetryPolicy (uses defaults if None)
            on_order_created: Callback for ORDER_SENT event
            on_order_filled: Callback for ORDER_FILLED event
            on_order_cancelled: Callback for ORDER_CANCELLED event
        """
        self.exchange = exchange
        self.retry_policy = retry_policy or OrderRetryPolicy()

        # Callbacks
        self._on_order_created = on_order_created
        self._on_order_filled = on_order_filled
        self._on_order_cancelled = on_order_cancelled
        self._on_alert = on_alert

        # Order tracking
        self._orders: Dict[str, ManagedOrder] = {}
        self._monitoring_tasks: Dict[str, asyncio.Task] = {}
        self._monitoring_workers: set[asyncio.Future] = set()
        self._callback_tasks: set[asyncio.Future] = set()
        self._callback_tails: dict[str, asyncio.Future] = {}
        self._operations: dict[asyncio.Future, asyncio.Task | None] = {}
        self._stopping = False
        self._monitor_stop = asyncio.Event()
        self._producer_failed = False
        self._drain_task: asyncio.Task | None = None

    def _require_live(self) -> None:
        if self._stopping:
            raise RuntimeError("OrderManager local producers are terminally closed")

    @asynccontextmanager
    async def _operation(self):
        self._require_live()
        completed = asyncio.get_running_loop().create_future()
        self._operations[completed] = asyncio.current_task()
        try:
            yield
        except BaseException:
            self._producer_failed = True
            raise
        finally:
            self._operations.pop(completed)
            completed.set_result(None)

    def _worker_done(self, worker: asyncio.Future, retained: set[asyncio.Future]) -> None:
        if worker not in retained:
            return
        retained.discard(worker)
        if worker.cancelled():
            if retained is self._callback_tasks:
                self._producer_failed = True
                logger.error("Order lifecycle callback cancelled; local drain is blocked")
        elif worker.exception() is not None:
            self._producer_failed = True
            logger.error("Order lifecycle task failed (%s); local drain is blocked", type(worker.exception()).__name__)

    def _start_monitor(self, order_id: str) -> None:
        task = asyncio.create_task(self._monitor_order(order_id))
        self._monitoring_tasks[order_id] = task
        self._monitoring_workers.add(task)
        task.add_done_callback(lambda worker: self._worker_done(worker, self._monitoring_workers))

    async def _monitor_pause(self, seconds: float) -> bool:
        try:
            await asyncio.wait_for(self._monitor_stop.wait(), timeout=seconds)
            return True
        except asyncio.TimeoutError:
            return False

    def restore_open_orders(self, orders: List[Order]) -> int:
        """Hydrate recovered broker orders without replaying creation/fill events.

        The current filled quantity is the callback baseline. Only fills that
        arrive after recovery are emitted into the normal lifecycle callbacks.
        """
        self._require_live()
        restored = 0
        for order in orders:
            if order.order_id in self._orders:
                continue
            if order.status not in {
                OrderStatus.CREATED,
                OrderStatus.PENDING,
                OrderStatus.SUBMITTED,
                OrderStatus.PARTIAL,
            }:
                continue
            self._orders[order.order_id] = ManagedOrder(
                order_id=order.order_id,
                order=order,
                submitted_at=order.submitted_at or datetime.now(),
                filled_qty=float(order.filled_qty or 0.0),
                cancel_after_seconds=order.entry_cancel_after_seconds,
                restored=True,
                persistent=getattr(order, "order_role", None) == "protective_stop",
                linked=getattr(order, "order_role", None) in {"entry", "protective_stop"},
            )
            self._start_monitor(order.order_id)
            restored += 1
        return restored

    def track_orders(
        self,
        orders: List[Order],
        *,
        cancel_after_seconds: Optional[float] = None,
        persistent: bool = False,
    ) -> None:
        """Monitor orders the exchange placed directly (OCA entries, brackets).

        Emits ORDER_SENT for each and then the normal fill/cancel callbacks.
        ``persistent`` orders are never cancelled on a timeout.
        """
        self._require_live()
        for order in orders:
            managed = ManagedOrder(
                order_id=order.order_id,
                order=order,
                submitted_at=order.submitted_at or datetime.now(),
                # Baseline zero: a fill that landed during placement (a level
                # already traded through) must still emit ORDER_FILLED.
                filled_qty=0.0,
                cancel_after_seconds=cancel_after_seconds,
                persistent=persistent,
                linked=True,
            )
            self._orders[order.order_id] = managed
            self._emit_callback(self._on_order_created, order.order_id)
            self._start_monitor(order.order_id)

    def _emit_callback(
        self, callback: Optional[Callable[[str], Awaitable[None] | None]], order_id: str,
    ) -> asyncio.Future | None:
        if self._stopping:
            current = asyncio.current_task()
            if (
                current not in self._operations.values()
                and current not in self._monitoring_workers
            ):
                raise RuntimeError("New order callbacks are forbidden after local producer closure")
        if callback is None:
            return
        previous = self._callback_tails.get(order_id)
        if previous is not None and (
            not previous.done() or previous.cancelled() or previous.exception() is not None
        ):
            async def after_previous():
                await asyncio.shield(previous)
                result = callback(order_id)
                if inspect.isawaitable(result):
                    await result

            task = asyncio.create_task(after_previous())
        else:
            try:
                result = callback(order_id)
            except BaseException:
                self._producer_failed = True
                raise
            if not inspect.isawaitable(result):
                return None
            task = asyncio.ensure_future(result)
        self._callback_tails[order_id] = task
        self._callback_tasks.add(task)
        task.add_done_callback(lambda worker: self._worker_done(worker, self._callback_tasks))
        return task

    async def _emit_callback_ordered(
        self,
        callback: Optional[Callable[[str], Awaitable[None] | None]],
        order_id: str,
    ) -> None:
        """Run lifecycle callbacks in order when terminal events race fills."""
        if self._callback_tails.get(order_id) is asyncio.current_task():
            self._producer_failed = True
            raise RuntimeError("An order callback cannot wait for its own callback tail")
        task = self._emit_callback(callback, order_id)
        if task is not None:
            # A canceled monitor must not discard an in-flight journal/outbox callback.
            await asyncio.shield(task)

    async def submit_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "market",
        price: Optional[float] = None,
        limit_price: Optional[float] = None,
        stop_price: Optional[float] = None,
        cancel_after_seconds: Optional[float] = None,
        lifecycle_metadata: Optional[dict] = None,
    ) -> OrderResponse:
        """
        Submit an order and manage its lifecycle.

        Args:
            symbol: Trading symbol
            side: Order side ('buy' or 'sell')
            quantity: Order quantity
            order_type: Order type
            price: Price (for limit/stop)
            limit_price: Limit price (for stop-limit)
            stop_price: Stop price (for stop/stop-limit)
            cancel_after_seconds: Optional timeout override for this order

        Returns:
            OrderResponse from initial submission
        """
        async with self._operation():
            submission = dict(
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type=order_type,
                price=price,
                limit_price=limit_price,
                stop_price=stop_price,
            )
            if lifecycle_metadata is not None:
                submission["lifecycle_metadata"] = lifecycle_metadata
            response = await self.exchange.submit_order(**submission)

            managed = ManagedOrder(
                order_id=response.order_id,
                order=await self.exchange.get_order(response.order_id),
                filled_qty=float(response.filled_qty or 0.0),
                cancel_after_seconds=cancel_after_seconds,
                persistent=(lifecycle_metadata or {}).get("exit_reason") == "carryover_recovery",
            )
            self._orders[response.order_id] = managed
            self._emit_callback(self._on_order_created, response.order_id)
            logger.info(
                f"Order submitted: {response.order_id} "
                f"{side} {quantity} {symbol}"
            )

            if response.status == OrderStatus.FILLED:
                managed.completed_at = datetime.now()
                managed.terminal_status = OrderStatus.FILLED
                self._emit_callback(self._on_order_filled, response.order_id)
            else:
                if response.filled_qty > 0:
                    self._emit_callback(self._on_order_filled, response.order_id)
                self._start_monitor(response.order_id)

            return response

    async def _monitor_order(self, order_id: str) -> None:
        """
        Monitor an order for fills and retries.

        Args:
            order_id: Order ID to monitor
        """
        managed = self._orders[order_id]

        while not self._stopping:
            # Check elapsed time
            now = (
                datetime.now(managed.submitted_at.tzinfo)
                if managed.submitted_at.tzinfo is not None
                else datetime.now()
            )
            elapsed = (now - managed.submitted_at).total_seconds()

            # Get current order status from exchange
            order = await self.exchange.get_order(order_id)
            if order is None:
                logger.warning(f"Order not found: {order_id}")
                break

            previous_filled = managed.filled_qty
            current_filled = order.filled_qty
            managed.filled_qty = current_filled
            if current_filled > previous_filled:
                await self._emit_callback_ordered(
                    self._on_order_filled,
                    order_id,
                )
            if self._stopping:
                return

            # Check if fully filled
            if current_filled >= order.quantity:
                managed.completed_at = datetime.now()
                managed.terminal_status = OrderStatus.FILLED

                logger.info(f"Order filled: {order_id}")
                break

            # The broker ended a linked order itself (OCA sibling filled,
            # bracket parent cancelled, rejected). Other orders keep the
            # historical cancel-and-resubmit path below.
            if managed.linked and order.status == OrderStatus.CANCELLED:
                managed.completed_at = datetime.now()
                managed.terminal_status = OrderStatus.CANCELLED
                await self._emit_callback_ordered(self._on_order_cancelled, order_id)
                logger.info(f"Order cancelled by broker: {order_id}")
                break

            if managed.persistent or managed.linked:
                # Linked orders are never cancel-and-resubmitted, and a
                # protective stop never times out; only an explicit
                # cancel_order (or the entry deadline) ends them.
                cancel_after_seconds = managed.cancel_after_seconds
                due = (
                    not managed.persistent
                    and cancel_after_seconds is not None
                    and elapsed >= cancel_after_seconds
                    and (
                        managed.next_cancel_attempt_at is None
                        or datetime.now() >= managed.next_cancel_attempt_at
                    )
                )
                if due and await self._cancel_on_deadline(managed, order):
                    break
                if await self._monitor_pause(1.0):
                    return
                continue

            # Check if should retry
            cancel_after_seconds = (
                managed.cancel_after_seconds
                if managed.cancel_after_seconds is not None
                else self.retry_policy.cancel_after_seconds
            )
            should_retry = (
                managed.retry_count < self.retry_policy.max_retries
                and elapsed < cancel_after_seconds
            )
            if not should_retry:
                # A fill may win the race with cancellation. The exchange
                # reconstructs its order from the durable execution journal
                # before returning the terminal cancellation response.
                cancellation = await self.exchange.cancel_order(order_id)
                refreshed = await self.exchange.get_order(order_id)
                terminal_order = refreshed or order
                confirmed_filled = max(
                    float(getattr(cancellation, "filled_qty", 0.0) or 0.0),
                    float(terminal_order.filled_qty or 0.0),
                )
                if confirmed_filled > managed.filled_qty:
                    managed.filled_qty = confirmed_filled
                    await self._emit_callback_ordered(
                        self._on_order_filled,
                        order_id,
                    )
                managed.completed_at = datetime.now()
                if (
                    getattr(cancellation, "status", None) == OrderStatus.FILLED
                    or confirmed_filled >= float(terminal_order.quantity)
                    or getattr(terminal_order, "status", None)
                    == OrderStatus.FILLED
                ):
                    managed.terminal_status = OrderStatus.FILLED
                    logger.info(
                        "Order filled while cancellation was in flight: %s",
                        order_id,
                    )
                    break

                managed.terminal_status = OrderStatus.CANCELLED
                await self._emit_callback_ordered(
                    self._on_order_cancelled,
                    order_id,
                )

                logger.info(
                    f"Order cancelled after timeout: {order_id}"
                )
                break

            # Retry if partial fill
            if current_filled > 0 and (
                not managed.restored or current_filled > previous_filled
            ):
                delay = self.retry_policy.get_delay(
                    managed.retry_count
                )
                managed.retry_count += 1

                logger.info(
                    f"Partial fill detected: {order_id} "
                    f"{current_filled}/{order.quantity}, "
                    f"retrying in {delay}s"
                )

                if await self._monitor_pause(delay):
                    return

                try:
                    # Do not calculate a replacement from the pre-cancel
                    # snapshot. A fill can arrive while cancellation is in
                    # flight, so cancellation must be terminal and executions
                    # must be re-read by the exchange first.
                    cancellation = await self.exchange.cancel_order(order_id)
                    if cancellation.status not in {
                        OrderStatus.CANCELLED,
                        OrderStatus.FILLED,
                    }:
                        raise RuntimeError(
                            f"Cancellation not terminal for order {order_id}"
                        )
                    refreshed = await self.exchange.get_order(order_id)
                    if refreshed is None:
                        raise RuntimeError(
                            f"Cannot confirm post-cancel state for order {order_id}"
                        )
                    confirmed_filled = max(
                        float(cancellation.filled_qty or 0.0),
                        float(refreshed.filled_qty or 0.0),
                    )
                    if confirmed_filled > current_filled:
                        await self._emit_callback_ordered(
                            self._on_order_filled,
                            order_id,
                        )
                    managed.filled_qty = confirmed_filled
                    if self._stopping:
                        return
                    remaining = max(float(order.quantity) - confirmed_filled, 0.0)
                    if remaining <= 0:
                        managed.completed_at = datetime.now()
                        managed.terminal_status = OrderStatus.FILLED
                        break

                    # Submit via OrderManager (proper tracking + new monitoring task)
                    remaining_timeout = None
                    if managed.cancel_after_seconds is not None:
                        remaining_timeout = max(
                            managed.cancel_after_seconds - elapsed,
                            0.001,
                        )
                    await self.submit_order(
                        symbol=order.symbol,
                        side=order.side,
                        quantity=remaining,
                        order_type=order.order_type,
                        price=order.price,
                        stop_price=getattr(order, "stop_price", None),
                        limit_price=getattr(order, "limit_price", None),
                        cancel_after_seconds=remaining_timeout,
                        lifecycle_metadata={
                            "strategy_name": getattr(order, "strategy_name", None),
                            "stop_price": getattr(
                                order,
                                "strategy_stop_price",
                                None,
                            ),
                            "take_profit": getattr(order, "take_profit", None),
                            "entry_cancel_after_seconds": remaining_timeout,
                            "entry_expiry_bars": getattr(
                                order,
                                "entry_expiry_bars",
                                None,
                            ),
                            "entry_signal_bar_timestamp": (
                                getattr(
                                    order,
                                    "entry_signal_bar_timestamp",
                                    None,
                                )
                            ),
                            "entry_bar_interval_seconds": (
                                getattr(
                                    order,
                                    "entry_bar_interval_seconds",
                                    None,
                                )
                            ),
                        },
                    )
                    # Break — new order has its own monitoring task
                    break
                except Exception as e:
                    logger.error(f"Error retrying order: {e}")
                    break
            else:
                # No fills yet, wait before checking again
                delay = self.retry_policy.get_delay(
                    managed.retry_count
                )
                if await self._monitor_pause(min(delay, 5.0)):
                    return

    async def _cancel_on_deadline(self, managed: ManagedOrder, order: Order) -> bool:
        """Cancel a linked order at its deadline, honouring a racing fill.

        Returns True once the order is terminal. An unconfirmed cancel (for
        example an IB timeout) is retried with backoff while monitoring
        continues, so a fill that lands meanwhile is still seen; after
        ``CANCEL_ALERT_AFTER`` failures an alert is raised.
        """
        self._require_live()
        order_id = managed.order_id
        try:
            cancellation = await self.exchange.cancel_order(order_id)
        except Exception as exc:
            managed.cancel_attempts += 1
            delay = min(self.CANCEL_RETRY_BASE_S * 2 ** (managed.cancel_attempts - 1), 30)
            managed.next_cancel_attempt_at = datetime.now() + timedelta(seconds=delay)
            logger.error(
                "Deadline cancel of %s not confirmed (attempt %s, retry in %ss): %s",
                order_id, managed.cancel_attempts, delay, exc, exc_info=True,
            )
            if managed.cancel_attempts == self.CANCEL_ALERT_AFTER and self._on_alert is not None:
                await self._emit_alert(
                    "Order cancel unconfirmed",
                    f"Cancelling {order.symbol} order {order_id} at its deadline failed "
                    f"{managed.cancel_attempts} times: {exc}. Still retrying.",
                )
            return False
        refreshed = await self.exchange.get_order(order_id)
        terminal_order = refreshed or order
        confirmed_filled = max(
            float(getattr(cancellation, "filled_qty", 0.0) or 0.0),
            float(terminal_order.filled_qty or 0.0),
        )
        if confirmed_filled > managed.filled_qty:
            managed.filled_qty = confirmed_filled
            await self._emit_callback_ordered(self._on_order_filled, order_id)
        managed.completed_at = datetime.now()
        if (
            getattr(cancellation, "status", None) == OrderStatus.FILLED
            or confirmed_filled >= float(terminal_order.quantity)
        ):
            managed.terminal_status = OrderStatus.FILLED
            return True
        managed.terminal_status = OrderStatus.CANCELLED
        await self._emit_callback_ordered(self._on_order_cancelled, order_id)
        logger.info("Order cancelled at its deadline: %s", order_id)
        return True

    async def _emit_alert(self, title: str, message: str) -> None:
        try:
            await self._on_alert(title, message)
        except Exception as exc:
            logger.error("Alert callback failed: %s", exc, exc_info=True)

    def get_order(self, order_id: str) -> Optional[ManagedOrder]:
        """
        Get managed order by ID.

        Args:
            order_id: Order ID

        Returns:
            ManagedOrder or None
        """
        return self._orders.get(order_id)

    def get_orders_by_status(
        self,
        status: OrderStatus,
    ) -> List[ManagedOrder]:
        """
        Get all orders with a specific status.

        Args:
            status: Order status to filter by

        Returns:
            List of matching ManagedOrders
        """
        return [
            managed
            for managed in self._orders.values()
            if managed.order.status == status
        ]

    def get_orders_by_symbol(self, symbol: str) -> List[ManagedOrder]:
        """
        Get all orders for a symbol.

        Args:
            symbol: Trading symbol

        Returns:
            List of matching ManagedOrders
        """
        return [
            managed
            for managed in self._orders.values()
            if managed.order.symbol == symbol
        ]

    def get_all_orders(self) -> List[ManagedOrder]:
        """
        Get all tracked orders.

        Returns:
            List of all ManagedOrders
        """
        return list(self._orders.values())

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel one managed order and emit the terminal lifecycle callback."""
        async with self._operation():
            return await self._cancel_order(order_id)

    async def _cancel_order(self, order_id: str) -> bool:
        self._require_live()
        managed = self._orders.get(order_id)
        if managed is None or managed.terminal_status is not None:
            return False

        monitoring_task = self._monitoring_tasks.pop(order_id, None)
        current_task = asyncio.current_task()
        if (
            monitoring_task is not None
            and monitoring_task is not current_task
            and not monitoring_task.done()
        ):
            monitoring_task.cancel()
            await asyncio.gather(monitoring_task, return_exceptions=True)

        order = await self.exchange.get_order(order_id)
        if order is None:
            raise RuntimeError(f"Cannot cancel unknown order {order_id}")
        cancellation = await self.exchange.cancel_order(order_id)
        refreshed = await self.exchange.get_order(order_id)
        terminal_order = refreshed or order
        confirmed_filled = max(
            float(getattr(cancellation, "filled_qty", 0.0) or 0.0),
            float(terminal_order.filled_qty or 0.0),
        )
        if confirmed_filled > managed.filled_qty:
            managed.filled_qty = confirmed_filled
            await self._emit_callback_ordered(self._on_order_filled, order_id)

        managed.completed_at = datetime.now()
        if (
            getattr(cancellation, "status", None) == OrderStatus.FILLED
            or confirmed_filled >= float(terminal_order.quantity)
            or getattr(terminal_order, "status", None) == OrderStatus.FILLED
        ):
            managed.terminal_status = OrderStatus.FILLED
            return False

        managed.terminal_status = OrderStatus.CANCELLED
        await self._emit_callback_ordered(self._on_order_cancelled, order_id)
        return True

    async def cancel_all_orders(self) -> int:
        """
        Cancel all pending/partial orders.

        Returns:
            Number of orders cancelled
        """
        self._require_live()
        cancelled_count = 0
        for managed in list(self._orders.values()):
            if managed.order.status in (
                OrderStatus.CREATED,
                OrderStatus.PENDING,
                OrderStatus.SUBMITTED,
                OrderStatus.PARTIAL,
            ):
                try:
                    if await self.cancel_order(managed.order_id):
                        cancelled_count += 1
                except Exception as e:
                    logger.error(
                        f"Error cancelling order: {e}"
                    )

        return cancelled_count

    async def _drain_local_producers(self) -> None:
        while pending := tuple(
            task for task in (*self._operations, *self._monitoring_workers, *self._callback_tasks)
            if not task.done()
        ):
            await asyncio.gather(*pending, return_exceptions=True)
        # A task can finish before its scheduled done callback has run.
        for retained in (self._monitoring_workers, self._callback_tasks):
            for worker in tuple(retained):
                self._worker_done(worker, retained)
        if self._producer_failed:
            raise RuntimeError("An order producer/callback failed; reconciliation is required before shutdown proof")

    @staticmethod
    def _drain_done(task: asyncio.Task) -> None:
        if task.cancelled():
            logger.error("Local order-producer drain was unexpectedly cancelled")
        elif task.exception() is not None:
            logger.error("Local order-producer drain failed (%s)", type(task.exception()).__name__)

    async def stop_local_producers(self) -> None:
        """Seal and join this manager's tasks, without canceling any venue order.

        This is not broker flatness, publication acknowledgement, or all-writer
        proof. External SDK/orchestrator producers must be fenced separately.
        """
        self._stopping = True
        self._monitor_stop.set()
        current = asyncio.current_task()
        if (
            current in self._operations.values()
            or current in self._monitoring_workers or current in self._callback_tasks
        ):
            self._producer_failed = True
            raise RuntimeError("An order producer cannot drain itself")
        if self._drain_task is None:
            self._drain_task = asyncio.create_task(self._drain_local_producers())
            self._drain_task.add_done_callback(self._drain_done)
        try:
            await asyncio.wait_for(asyncio.shield(self._drain_task), timeout=self.LOCAL_DRAIN_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise RuntimeError("Local order producers did not drain; retained work still requires joining") from None

    async def shutdown(self) -> None:
        """Cancel all monitoring tasks and orders."""
        # Cancel all monitoring tasks
        for task in self._monitoring_tasks.values():
            if not task.done():
                task.cancel()

        # Wait for tasks to finish
        await asyncio.gather(
            *self._monitoring_tasks.values(),
            return_exceptions=True,
        )

        # Cancel all pending orders
        await self.cancel_all_orders()
