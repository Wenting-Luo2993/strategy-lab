"""
Bar aggregator for converting trades to OHLCV bars.
"""

import logging
import inspect
import math
import threading
from datetime import datetime, timedelta
from functools import wraps
from typing import Any, Callable, Dict, List, Optional, TypeVar

import pandas as pd
import pytz


logger = logging.getLogger(__name__)
T = TypeVar("T")


def _serialized_mutation(method: Callable[..., T]) -> Callable[..., T]:
    @wraps(method)
    def guarded(self: "BarAggregator", *args: Any, **kwargs: Any) -> T:
        with self._mutation_lock:
            if self._closing:
                raise RuntimeError("Bar aggregator is terminally sealed")
            return method(self, *args, **kwargs)

    return guarded


class Bar:
    """Represents an OHLCV bar during aggregation."""

    def __init__(self, timestamp: datetime):
        """
        Initialize bar.

        Args:
            timestamp: Bar open time
        """
        self.timestamp = timestamp
        self.open: Optional[float] = None
        self.high: float = 0
        self.low: float = float('inf')
        self.close: float = 0
        self.volume: float = 0
        self.trade_count: int = 0

    def add_trade(self, price: float, size: float) -> None:
        """
        Add a trade to the bar.

        Args:
            price: Trade price
            size: Trade size/volume
        """
        if self.open is None:
            self.open = price

        self.high = max(self.high, price)
        self.low = min(self.low, price)
        self.close = price
        self.volume += size
        self.trade_count += 1

    def to_dict(self) -> dict:
        """Convert bar to dictionary."""
        return {
            "timestamp": self.timestamp,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "trade_count": self.trade_count,
        }

    def to_series(self) -> pd.Series:
        """Convert bar to pandas Series."""
        return pd.Series({
            "timestamp": self.timestamp,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "trade_count": self.trade_count,
        })


class BarAggregator:
    """
    Aggregates trades into OHLCV bars with configurable intervals.

    Handles timezone-aware bar boundaries and late trades.
    """

    # Supported intervals with their duration in seconds
    INTERVAL_SECONDS = {
        "1m": 60,
        "5m": 300,
        "15m": 900,
        "30m": 1800,
        "1h": 3600,
        "4h": 14400,
        "1d": 86400,
    }

    def __init__(
        self,
        bar_interval: str = "5m",
        timezone: str = "US/Eastern",
        late_trade_handling: str = "previous",  # "previous" or "synthetic"
    ):
        """
        Initialize bar aggregator.

        Args:
            bar_interval: Bar interval ('1m', '5m', '15m', '1h', etc.)
            timezone: Timezone for bar boundaries (e.g., 'US/Eastern')
            late_trade_handling: How to handle trades after bar close
                               ('previous' = update previous bar, 'synthetic' = new bar)
        """
        if bar_interval not in self.INTERVAL_SECONDS:
            raise ValueError(
                f"Invalid interval '{bar_interval}'. "
                f"Valid: {list(self.INTERVAL_SECONDS.keys())}"
            )

        self.bar_interval = bar_interval
        self.interval_seconds = self.INTERVAL_SECONDS[bar_interval]
        self.timezone = pytz.timezone(timezone)
        self.late_trade_handling = late_trade_handling

        # Current bar being built
        self.current_bar: Optional[Bar] = None
        self.current_bar_start_time: Optional[datetime] = None

        # Bar completion callbacks
        self._on_bar_complete: Optional[Callable[[dict], None]] = None

        # Track late trades
        self.late_trades_count = 0
        self.previous_bar: Optional[Bar] = None
        self._mutation_lock = threading.RLock()
        self._closing = False
        self._closed = False
        self._failed = False
        self._callback_thread: Optional[int] = None

    @_serialized_mutation
    def on_bar_complete(self, callback: Callable[[dict], None]) -> None:
        """
        Register callback for bar completion.

        Args:
            callback: Function called with bar dict when bar completes
        """
        self._on_bar_complete = callback

    def _emit_completed(self, bar: dict) -> None:
        if self._on_bar_complete is None:
            return
        previous = self._callback_thread
        self._callback_thread = threading.get_ident()
        try:
            result = self._on_bar_complete(bar)
            if inspect.isawaitable(result):
                if inspect.iscoroutine(result):
                    result.close()
                raise RuntimeError("Bar completion requires a synchronous owned callback")
        except BaseException:
            self._failed = True
            raise
        finally:
            self._callback_thread = previous

    def _get_bar_start_time(self, timestamp: datetime) -> datetime:
        """
        Get the start time of the bar for a given timestamp.

        Aligns to interval boundaries (e.g., 5m bars start at :00, :05, :10, etc.)

        Args:
            timestamp: Trade timestamp

        Returns:
            Bar start time aligned to interval
        """
        # Ensure timestamp is in the configured timezone
        if timestamp.tzinfo is None:
            timestamp = self.timezone.localize(timestamp)
        else:
            timestamp = timestamp.astimezone(self.timezone)

        # Calculate seconds since the start of the day
        seconds_since_midnight = (
            timestamp.hour * 3600 + timestamp.minute * 60 + timestamp.second
        )

        # Calculate which bar this belongs to
        bar_index = seconds_since_midnight // self.interval_seconds

        # Calculate the start of this bar
        bar_start_seconds = bar_index * self.interval_seconds

        # Create the bar start datetime
        bar_start = timestamp.replace(
            hour=bar_start_seconds // 3600,
            minute=(bar_start_seconds % 3600) // 60,
            second=bar_start_seconds % 60,
            microsecond=0,
        )

        return bar_start

    @_serialized_mutation
    def add_trade(
        self,
        timestamp: datetime,
        price: float,
        size: float,
    ) -> Optional[dict]:
        """
        Add a trade to the aggregator.

        Returns completed bars when crossing boundaries.

        Args:
            timestamp: Trade timestamp
            price: Trade price
            size: Trade size/volume

        Returns:
            Completed bar dict if bar completed, None otherwise
        """
        if price <= 0 or size <= 0:
            logger.warning(f"Invalid trade data: price={price}, size={size}")
            return None

        # Get the bar this trade belongs to
        trade_bar_start = self._get_bar_start_time(timestamp)

        # Initialize current bar if needed
        if self.current_bar is None:
            self.current_bar = Bar(trade_bar_start)
            self.current_bar_start_time = trade_bar_start

        # Check if trade belongs to current bar
        if trade_bar_start == self.current_bar_start_time:
            # Add trade to current bar
            self.current_bar.add_trade(price, size)
            return None

        else:
            # Trade belongs to a different bar
            if trade_bar_start < self.current_bar_start_time:
                # Late trade for a previous bar
                self.late_trades_count += 1
                logger.debug(
                    f"Late trade detected: trade time {timestamp} "
                    f"< bar start {self.current_bar_start_time}"
                )

                if self.late_trade_handling == "previous":
                    # Update previous bar if we have it
                    if self.previous_bar:
                        self.previous_bar.add_trade(price, size)
                else:
                    # Create synthetic bar for this trade
                    synthetic_bar = Bar(trade_bar_start)
                    synthetic_bar.add_trade(price, size)
                    self.previous_bar = synthetic_bar

                return None

            else:
                # Trade belongs to a future bar - complete current bar
                completed_bar = (
                    self.current_bar.to_dict() if self.current_bar.trade_count else None
                )

                # Store completed bar for reference
                if completed_bar is not None:
                    self.previous_bar = self.current_bar
                else:
                    logger.warning(
                        "No trades for elapsed bar %s; not emitting an empty bar",
                        self.current_bar_start_time,
                    )

                # Start new bar
                self.current_bar = Bar(trade_bar_start)
                self.current_bar_start_time = trade_bar_start

                # Add trade to new bar
                self.current_bar.add_trade(price, size)

                # Call completion callback
                if completed_bar is not None and self._on_bar_complete:
                    logger.info(f"[TRADE-TRIGGERED] Completing bar {completed_bar['timestamp']}")
                    self._emit_completed(completed_bar)

                return completed_bar

    @_serialized_mutation
    def flush(self) -> Optional[dict]:
        """
        Flush the current bar.

        Useful at end of trading day or when stopping aggregation.

        Returns:
            Completed bar dict if there's a current bar, None otherwise
        """
        if self.current_bar is None or self.current_bar.trade_count == 0:
            return None

        completed_bar = self.current_bar.to_dict()
        self.previous_bar = self.current_bar
        self.current_bar = None
        self.current_bar_start_time = None

        if self._on_bar_complete:
            logger.info(f"[MANUAL-FLUSH] Completing bar {completed_bar['timestamp']}")
            self._emit_completed(completed_bar)

        return completed_bar

    @_serialized_mutation
    def flush_if_elapsed(self, current_time: datetime) -> Optional[dict]:
        """
        Flush current bar if we've crossed a time boundary.

        This handles quiet markets where no trades arrive to trigger completion.
        Should be called periodically (e.g., every 5-60 seconds) from orchestrator.

        This is a HYBRID approach:
        - Trade-triggered completion (existing): Fast, immediate when trade arrives
        - Time-triggered completion (this method): Safety net for quiet markets

        Args:
            current_time: Current time to check against (timezone-aware)

        Returns:
            Completed bar dict if boundary crossed, None otherwise

        Example:
            current_time = 9:33:15 AM
            current_bar_start_time = 9:32:00 AM (still building this bar)
            expected_bar_start = 9:33:00 AM (should be building this bar now)
            → 9:33:00 > 9:32:00 → Complete 9:32:00 bar (we've fallen behind)
        """
        return self._flush_if_elapsed(current_time)

    def _flush_if_elapsed(self, current_time: datetime) -> Optional[dict]:
        if self.current_bar is None or self.current_bar.trade_count == 0:
            return None

        # Calculate which bar we SHOULD be building right now
        expected_bar_start = self._get_bar_start_time(current_time)

        # Check if we've crossed into a new bar period
        if expected_bar_start > self.current_bar_start_time:
            # We've crossed into next minute/period but current bar is still old
            # Complete the old bar (quiet market - no trades triggered completion)
            completed_bar = self.current_bar.to_dict()

            # Store for late trades
            self.previous_bar = self.current_bar

            # Start new bar for the current period (same as add_trade does)
            # This prevents duplicate completions when trades arrive later in the same minute
            self.current_bar = Bar(expected_bar_start)
            self.current_bar_start_time = expected_bar_start

            # Call completion callback
            if self._on_bar_complete:
                logger.info(f"[TIME-TRIGGERED] Completing bar {completed_bar['timestamp']}")
                self._emit_completed(completed_bar)

            logger.debug(
                f"Time-triggered bar completion: {completed_bar['timestamp']} "
                f"(current_time={current_time}, no trades in new period)"
            )

            return completed_bar

        return None

    def get_stats(self) -> dict:
        """
        Get aggregator statistics.

        Returns:
            Dictionary with statistics
        """
        return {
            "interval": self.bar_interval,
            "current_bar_start": self.current_bar_start_time.isoformat()
            if self.current_bar_start_time
            else None,
            "current_bar_trades": self.current_bar.trade_count if self.current_bar else 0,
            "late_trades_count": self.late_trades_count,
            "timezone": str(self.timezone),
        }

    @_serialized_mutation
    def reset(self) -> None:
        """Reset aggregator state."""
        self.current_bar = None
        self.current_bar_start_time = None
        self.previous_bar = None
        self.late_trades_count = 0

    def begin_close(self) -> None:
        self._closing = True

    def join_callbacks(self, timeout_seconds: float) -> None:
        """Wait off-loop for existing callbacks without emitting from a worker."""
        if (
            isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
        ):
            raise ValueError("Bar aggregator joining requires a finite positive timeout")
        self.begin_close()
        if self._callback_thread == threading.get_ident():
            self._failed = True
            raise RuntimeError("A bar completion callback cannot join itself")
        if not self._mutation_lock.acquire(timeout=timeout_seconds):
            raise RuntimeError("Bar aggregator callbacks did not join")
        try:
            if self._failed:
                raise RuntimeError("Bar aggregator projection failed; reconciliation is required")
        finally:
            self._mutation_lock.release()

    def close(self, current_time: datetime, timeout_seconds: float) -> Optional[dict]:
        """Join callbacks and project elapsed bars only; retain incomplete state."""
        if (
            isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
        ):
            raise ValueError("Bar aggregator close requires a finite positive timeout")
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("Bar aggregator closure requires an aware current time")
        self.begin_close()
        if self._callback_thread == threading.get_ident():
            self._failed = True
            raise RuntimeError("A bar completion callback cannot join itself")
        if not self._mutation_lock.acquire(timeout=timeout_seconds):
            raise RuntimeError("Bar aggregator callbacks did not join")
        try:
            if self._failed:
                raise RuntimeError("Bar aggregator projection failed; reconciliation is required")
            if self._closed:
                return None
            completed = self._flush_if_elapsed(current_time)
            self._closed = True
            return completed
        finally:
            self._mutation_lock.release()

    def assert_closed(self) -> None:
        if not self._closing or not self._closed or self._failed:
            raise RuntimeError("Bar aggregator closure is unverified")
        with self._mutation_lock:
            if self._failed or self._callback_thread is not None:
                raise RuntimeError("Bar aggregator closure is unverified")

    @staticmethod
    def create_bars_dataframe(bars: List[dict]) -> pd.DataFrame:
        """
        Create a DataFrame from a list of bar dictionaries.

        Args:
            bars: List of bar dicts

        Returns:
            DataFrame with OHLCV data
        """
        if not bars:
            return pd.DataFrame()

        df = pd.DataFrame(bars)
        df = df.set_index("timestamp")
        return df
