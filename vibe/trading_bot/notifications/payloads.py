"""Discord notification payload schemas."""

from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Optional, Dict, Any
import json


@dataclass
class OrderNotificationPayload:
    """Notification payload for order lifecycle events.

    Supports ORDER_SENT, ORDER_FILLED, ORDER_CANCELLED events with appropriate
    fields per event type.
    """

    # Required fields
    event_type: str  # ORDER_SENT, ORDER_FILLED, ORDER_CANCELLED
    timestamp: datetime
    order_id: str
    symbol: str
    side: str  # buy or sell
    order_type: str  # market, limit, etc.
    quantity: float
    strategy_name: str

    # Optional fields - present for most events
    signal_reason: Optional[str] = None

    # ORDER_FILLED specific fields
    fill_price: Optional[float] = None
    filled_quantity: Optional[float] = None
    remaining_quantity: Optional[float] = None

    # ORDER_CANCELLED specific field
    cancel_reason: Optional[str] = None

    # Price tracking for slippage calculation
    order_price: Optional[float] = None  # Price at order submission

    # Additional metadata
    exchange: str = field(default="ALPACA")
    account_id: Optional[str] = field(default=None)

    def __post_init__(self) -> None:
        """Validate payload per event type."""
        valid_event_types = {"ORDER_SENT", "ORDER_FILLED", "ORDER_CANCELLED"}
        if self.event_type not in valid_event_types:
            raise ValueError(
                f"Invalid event_type: {self.event_type}. "
                f"Must be one of {valid_event_types}"
            )

        valid_sides = {"buy", "sell"}
        if self.side not in valid_sides:
            raise ValueError(
                f"Invalid side: {self.side}. Must be 'buy' or 'sell'"
            )

        # Validate event-specific fields
        if self.event_type == "ORDER_FILLED":
            if self.fill_price is None:
                raise ValueError("ORDER_FILLED requires fill_price")
            if self.filled_quantity is None:
                raise ValueError("ORDER_FILLED requires filled_quantity")
        elif self.event_type == "ORDER_CANCELLED":
            if self.cancel_reason is None:
                raise ValueError("ORDER_CANCELLED requires cancel_reason")

    def to_dict(self) -> dict:
        """Convert payload to dictionary, handling datetime serialization."""
        data = asdict(self)
        # Convert datetime to ISO format string
        data["timestamp"] = self.timestamp.isoformat()
        return data

    def to_json(self) -> str:
        """Convert payload to JSON string."""
        return json.dumps(self.to_dict(), default=str)

    def get_slippage(self) -> Optional[float]:
        """Calculate slippage in dollars if applicable.

        Returns:
            Slippage amount or None if not calculable
        """
        if (self.event_type != "ORDER_FILLED" or
            self.order_price is None or
            self.fill_price is None):
            return None

        if self.side == "buy":
            # For buy orders, positive slippage means paid more
            slippage = (self.fill_price - self.order_price) * self.filled_quantity
        else:
            # For sell orders, positive slippage means received less
            slippage = (self.order_price - self.fill_price) * self.filled_quantity

        return slippage

    def get_slippage_pct(self) -> Optional[float]:
        """Calculate slippage as percentage if applicable.

        Returns:
            Slippage percentage or None if not calculable
        """
        if self.order_price is None:
            return None

        if self.order_price == 0:
            return None

        slippage = self.get_slippage()
        if slippage is None:
            return None

        return (slippage / (self.order_price * self.filled_quantity)) * 100


@dataclass
class TradeClosedPayload:
    """Notification payload for a fully closed trade (position-level event).

    Sent by the orchestrator when a position is closed, carrying P&L, entry/exit
    price, and exit reason. Distinct from ORDER_FILLED (which is order-level).
    """

    event_type: str  # Always "TRADE_CLOSED"
    timestamp: datetime
    symbol: str
    strategy_name: str
    side: str  # buy or sell (position side — not close side)
    entry_price: float
    exit_price: float
    quantity: float
    pnl_total: float
    pnl_pct: float
    exit_reason: str  # stop_loss, take_profit, eod, manual

    version: Optional[str] = None

    def __post_init__(self) -> None:
        if self.event_type != "TRADE_CLOSED":
            raise ValueError(
                f"Invalid event_type: {self.event_type}. Must be 'TRADE_CLOSED'"
            )
        if self.side not in ("buy", "sell"):
            raise ValueError(f"Invalid side: {self.side}. Must be 'buy' or 'sell'")

    def to_dict(self) -> dict:
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str)


@dataclass
class ORBLevelsPayload:
    """Notification payload for ORB levels establishment.

    Sent once per trading day when ORB levels are calculated (typically 5 minutes
    after market open at 9:35 AM EST).
    """

    # Required fields
    event_type: str  # Always "ORB_ESTABLISHED"
    timestamp: datetime
    symbols: Dict[str, Dict[str, float]]  # {symbol: {high, low, range, body_pct}}

    # Optional fields
    version: Optional[str] = None  # Build version

    def __post_init__(self) -> None:
        """Validate payload."""
        if self.event_type != "ORB_ESTABLISHED":
            raise ValueError(
                f"Invalid event_type: {self.event_type}. "
                f"Must be 'ORB_ESTABLISHED'"
            )

        # Validate symbols dict
        if not self.symbols:
            raise ValueError("ORB payload requires at least one symbol")

        for symbol, levels in self.symbols.items():
            required_keys = {"high", "low", "range"}
            if not required_keys.issubset(levels.keys()):
                raise ValueError(
                    f"Symbol {symbol} missing required keys. "
                    f"Expected {required_keys}, got {set(levels.keys())}"
                )

    def to_dict(self) -> dict:
        """Convert payload to dictionary, handling datetime serialization."""
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data

    def to_json(self) -> str:
        """Convert payload to JSON string."""
        return json.dumps(self.to_dict(), default=str)


@dataclass
class SystemStatusPayload:
    """Notification payload for system status events (market start/close).

    Supports MARKET_START, MARKET_CLOSE events with health check information.
    """

    # Required fields
    event_type: str  # MARKET_START, MARKET_CLOSE
    timestamp: datetime

    # Health status fields
    overall_status: str  # healthy, degraded, unhealthy
    warmup_completed: Optional[bool] = None
    primary_provider_status: Optional[str] = None  # connected, disconnected, error
    primary_provider_name: Optional[str] = None
    secondary_provider_status: Optional[str] = None
    secondary_provider_name: Optional[str] = None
    websocket_ping_received: Optional[bool] = None  # For MARKET_START - confirms ping/pong

    # Market status
    market_status: Optional[str] = None  # open, closed, pre_market, after_hours

    # Version information
    version: Optional[str] = None  # Build version (commit hash + timestamp)

    # Additional details
    details: Optional[Dict[str, Any]] = field(default_factory=dict)
    entry_ready: Optional[bool] = None
    entry_blocked_reason: Optional[str] = None
    equity_ready: Optional[bool] = None
    exit_management_ready: Optional[bool] = None

    def __post_init__(self) -> None:
        """Validate payload."""
        valid_event_types = {"MARKET_START", "MARKET_CLOSE"}
        if self.event_type not in valid_event_types:
            raise ValueError(
                f"Invalid event_type: {self.event_type}. "
                f"Must be one of {valid_event_types}"
            )

    def to_dict(self) -> dict:
        """Convert payload to dictionary, handling datetime serialization."""
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data

    def to_json(self) -> str:
        """Convert payload to JSON string."""
        return json.dumps(self.to_dict(), default=str)


@dataclass
class SystemAlertPayload:
    """Notification payload for warnings and errors that need operator attention."""

    event_type: str  # SYSTEM_WARNING, SYSTEM_ERROR
    timestamp: datetime
    severity: str  # warning, error, critical
    title: str
    message: str
    component: Optional[str] = None
    action_required: Optional[str] = None
    version: Optional[str] = None
    details: Optional[Dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        valid_event_types = {"SYSTEM_WARNING", "SYSTEM_ERROR"}
        if self.event_type not in valid_event_types:
            raise ValueError(
                f"Invalid event_type: {self.event_type}. Must be one of {valid_event_types}"
            )
        valid_severities = {"warning", "error", "critical"}
        if self.severity not in valid_severities:
            raise ValueError(
                f"Invalid severity: {self.severity}. Must be one of {valid_severities}"
            )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str)


@dataclass
class RiskAlertPayload:
    """Notification payload for account-level risk events.

    ``DAILY_LOSS_LIMIT``: the session's loss reached the configured limit; the
    bot cancelled pending entries, flattened, and blocks entries until the
    next session. ``EQUITY_SNAPSHOT_FAILED``: the warm-up equity snapshot
    could not be taken, so entries are blocked for the session.
    """

    event_type: str
    timestamp: datetime
    session_date: str
    message: str
    session_equity: Optional[float] = None
    current_equity: Optional[float] = None
    pnl: Optional[float] = None
    limit: Optional[float] = None
    cancelled_entries: int = 0
    flattened_symbols: list = field(default_factory=list)
    error: Optional[str] = None
    version: Optional[str] = None

    VALID_EVENT_TYPES = ("DAILY_LOSS_LIMIT", "EQUITY_SNAPSHOT_FAILED")
    currency: Optional[str] = None

    def __post_init__(self) -> None:
        if self.event_type not in self.VALID_EVENT_TYPES:
            raise ValueError(
                f"Invalid event_type: {self.event_type}. "
                f"Must be one of {set(self.VALID_EVENT_TYPES)}"
            )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str)


@dataclass
class ParityReportPayload:
    """Daily live-vs-backtest parity and entry-slippage summary (PARITY_REPORT)."""

    event_type: str
    timestamp: datetime
    session_date: str
    matched: int
    mismatched: int
    mismatch_counts: Dict[str, int]
    mismatch_lines: list
    """One human-readable line per mismatched symbol."""
    entry_fills: int
    mean_slippage_ticks: Optional[float]
    median_slippage_ticks: Optional[float]
    modelled_slippage_ticks: int
    gap_fills: int
    errors: Dict[str, str] = field(default_factory=dict)
    version: Optional[str] = None
    normal_fills: Optional[int] = None
    """Fills in the headline slippage (normal class only)."""
    late_placements: int = 0
    mean_gap_slippage_ticks: Optional[float] = None
    """Market-gap fills, measured against the backtest's base price."""

    def __post_init__(self) -> None:
        if self.event_type != "PARITY_REPORT":
            raise ValueError(
                f"Invalid event_type: {self.event_type}. Must be 'PARITY_REPORT'"
            )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str)


@dataclass
class DailySummaryPayload:
    """Notification payload for end-of-day trading summary.

    Sent once per trading day after market close with comprehensive daily statistics
    including P&L, ORB levels, signals, and trading activity.
    """

    # Required fields
    event_type: str  # Always "DAILY_SUMMARY"
    timestamp: datetime
    date: str  # Trading date (YYYY-MM-DD)

    # Account information
    account_equity: float
    initial_capital: float
    pnl_pct: float

    # ORB levels established during the day
    orb_levels: Dict[str, Dict[str, float]]  # {symbol: {high, low, range}}

    # Trading activity stats
    breakouts_detected: int
    signals_generated: int
    trades_executed: int

    # Detailed breakdowns
    signals_by_symbol: Dict[str, int]  # {symbol: count}
    breakouts_rejected: Dict[str, int]  # {reason: count}

    # Optional fields
    version: Optional[str] = None  # Build version

    def __post_init__(self) -> None:
        """Validate payload."""
        if self.event_type != "DAILY_SUMMARY":
            raise ValueError(
                f"Invalid event_type: {self.event_type}. "
                f"Must be 'DAILY_SUMMARY'"
            )

    def to_dict(self) -> dict:
        """Convert payload to dictionary, handling datetime serialization."""
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data

    def to_json(self) -> str:
        """Convert payload to JSON string."""
        return json.dumps(self.to_dict(), default=str)
