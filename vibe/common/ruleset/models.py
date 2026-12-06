"""Pydantic models for strategy ruleset configuration."""

from typing import Optional, List, Literal, Union, Annotated
from pydantic import BaseModel, Field, model_validator, model_serializer, ConfigDict


# ============================================================================
# Helper Functions
# ============================================================================

def _validate_atr_params(multiplier: float, period: int, cls_name: str) -> None:
    """Validate ATR parameters (multiplier and period).

    Args:
        multiplier: ATR multiplier value
        period: ATR period value
        cls_name: Class name for error messages

    Raises:
        ValueError: If multiplier or period is not positive
    """
    if multiplier <= 0:
        raise ValueError(f"{cls_name}: multiplier must be positive, got {multiplier}")
    if period <= 0:
        raise ValueError(f"{cls_name}: period must be positive, got {period}")


# ============================================================================
# Take Profit Configurations
# ============================================================================

class OrbRangeMultipleTakeProfit(BaseModel):
    """Take profit based on ORB range multiple."""

    method: Literal["orb_range_multiple"] = "orb_range_multiple"
    multiplier: float = Field(
        default=2.0,
        description="TP = breakout level +/- ORB_Range * multiplier (0.0 = disabled)",
    )

    @model_validator(mode="after")
    def multiplier_positive(self) -> "OrbRangeMultipleTakeProfit":
        # Allow 0.0 as a special case for "disabled" TP
        if self.multiplier < 0:
            raise ValueError("multiplier must be non-negative (0.0 = disabled)")
        return self


class ATRMultipleTakeProfit(BaseModel):
    """Take profit at a multiple of daily ATR beyond the breakout level.

    ATR is the simple mean of the last ``period`` daily true ranges, known at
    the session open (regular hours only).
    """

    method: Literal["atr_multiple"] = "atr_multiple"
    multiplier: float = Field(default=2.0, description="TP = breakout level +/- daily ATR * multiplier")
    period: int = Field(default=14, description="Daily ATR period, in sessions")

    @model_validator(mode="after")
    def validate_multiplier_and_period(self) -> "ATRMultipleTakeProfit":
        _validate_atr_params(self.multiplier, self.period, "ATRMultipleTakeProfit")
        return self


class RMultipleTakeProfit(BaseModel):
    """Take profit at a multiple of the trade's own initial risk.

    Anchored at the entry *fill*: TP = fill +/- multiplier * |fill - stop|, so a
    hit target books exactly ``multiplier`` R before exit costs. The target is
    only known once the entry has filled (backtest only).
    """

    method: Literal["r_multiple"] = "r_multiple"
    multiplier: float = Field(default=10.0, description="TP = fill +/- multiplier * initial risk")

    @model_validator(mode="after")
    def multiplier_positive(self) -> "RMultipleTakeProfit":
        if self.multiplier <= 0:
            raise ValueError("multiplier must be positive")
        return self


class FixedPctTakeProfit(BaseModel):
    """Take profit based on fixed percentage from entry (not supported by the ORB strategy)."""

    method: Literal["fixed_pct"] = "fixed_pct"
    value: float = Field(description="Percentage, e.g., 0.02 = 2%")

    @model_validator(mode="after")
    def value_positive(self) -> "FixedPctTakeProfit":
        if self.value <= 0:
            raise ValueError("value must be positive")
        return self


TakeProfitConfig = Annotated[
    Union[
        OrbRangeMultipleTakeProfit,
        ATRMultipleTakeProfit,
        RMultipleTakeProfit,
        FixedPctTakeProfit,
    ],
    Field(discriminator="method"),
]


# ============================================================================
# Stop Loss Configurations
# ============================================================================

class OrbLevelStopLoss(BaseModel):
    """Stop loss at ORB level (high for short, low for long)."""

    method: Literal["orb_level"] = "orb_level"


class ATRMultipleStopLoss(BaseModel):
    """Stop loss based on ATR multiple from entry."""

    method: Literal["atr_multiple"] = "atr_multiple"
    multiplier: float = Field(default=1.5, description="SL = Entry - (ATR * multiplier)")
    period: int = Field(default=14, description="ATR period")

    @model_validator(mode="after")
    def validate_multiplier_and_period(self) -> "ATRMultipleStopLoss":
        _validate_atr_params(self.multiplier, self.period, "ATRMultipleStopLoss")
        return self


class FixedPctStopLoss(BaseModel):
    """Stop loss based on fixed percentage from entry."""

    method: Literal["fixed_pct"] = "fixed_pct"
    value: float = Field(description="Percentage, e.g., 0.02 = 2%")

    @model_validator(mode="after")
    def value_positive(self) -> "FixedPctStopLoss":
        if self.value <= 0:
            raise ValueError("value must be positive")
        return self


StopLossConfig = Annotated[
    Union[OrbLevelStopLoss, ATRMultipleStopLoss, FixedPctStopLoss],
    Field(discriminator="method"),
]


# ============================================================================
# Trailing Stop Configurations
# ============================================================================

class RStep(BaseModel):
    """One step in a stepped R-multiple trailing stop."""

    at: float = Field(description="Trigger: unrealized P&L reaches this R multiple")
    move_stop_to: float = Field(description="Action: move stop to lock in this R multiple")

    @model_validator(mode="after")
    def stop_must_be_below_trigger(self) -> "RStep":
        if self.move_stop_to >= self.at:
            raise ValueError(
                f"move_stop_to ({self.move_stop_to}R) must be less than at ({self.at}R)"
            )
        return self


class ATRTrailingStop(BaseModel):
    """Trailing stop based on ATR multiple."""

    method: Literal["atr"] = "atr"
    multiplier: float = Field(default=2.0, description="Trail by N × ATR")
    period: int = Field(default=14, description="ATR period")

    @model_validator(mode="after")
    def validate_multiplier_and_period(self) -> "ATRTrailingStop":
        _validate_atr_params(self.multiplier, self.period, "ATRTrailingStop")
        return self


class InitialRiskPctTrailingStop(BaseModel):
    """Trailing stop as percentage of initial risk distance."""

    method: Literal["initial_risk_pct"] = "initial_risk_pct"
    value: float = Field(
        description="Trail = initial_stop_distance * value (e.g., 0.5 = 50%)"
    )

    @model_validator(mode="after")
    def validate_value_range(self) -> "InitialRiskPctTrailingStop":
        if not (0 < self.value < 1):
            raise ValueError("value must be between 0 and 1")
        return self


class FixedDollarTrailingStop(BaseModel):
    """Trailing stop as fixed dollar amount."""

    method: Literal["fixed_dollar"] = "fixed_dollar"
    value: float = Field(description="Trail by fixed dollar amount")

    @model_validator(mode="after")
    def value_positive(self) -> "FixedDollarTrailingStop":
        if self.value <= 0:
            raise ValueError("value must be positive")
        return self


class BreakEvenPlusTicksTrailingStop(BaseModel):
    """Move stop to break-even plus/minus ticks after reaching a trigger R."""

    method: Literal["breakeven_plus_ticks"] = "breakeven_plus_ticks"
    trigger_r: float = Field(
        default=1.0,
        description="Activate when unrealized move reaches this R multiple",
    )
    plus_ticks: int = Field(
        default=0,
        description="Ticks above BE for longs / below BE for shorts (1 tick = $0.01)",
    )

    @model_validator(mode="after")
    def validate_trigger_and_ticks(self) -> "BreakEvenPlusTicksTrailingStop":
        if self.trigger_r <= 0:
            raise ValueError("trigger_r must be positive")
        if self.plus_ticks < 0:
            raise ValueError("plus_ticks must be non-negative")
        return self


class SteppedRMultipleTrailingStop(BaseModel):
    """Trailing stop with stepped R-multiple rules."""

    method: Literal["stepped_r_multiple"] = "stepped_r_multiple"
    steps: List[RStep] = Field(description="Ordered list of profit-locking steps")

    @model_validator(mode="after")
    def steps_must_be_ascending(self) -> "SteppedRMultipleTrailingStop":
        if not self.steps:
            raise ValueError("steps list cannot be empty")
        ats = [s.at for s in self.steps]
        if ats != sorted(ats):
            raise ValueError("steps must be listed in ascending order of 'at'")
        return self


TrailingStopConfig = Annotated[
    Union[
        ATRTrailingStop,
        InitialRiskPctTrailingStop,
        FixedDollarTrailingStop,
        BreakEvenPlusTicksTrailingStop,
        SteppedRMultipleTrailingStop,
    ],
    Field(discriminator="method"),
]


# ============================================================================
# Strategy Configurations
# ============================================================================

class EntryOrderPolicy(BaseModel):
    """How a valid strategy signal is converted into an entry order.

    ``resting_stop`` is the live counterpart of the backtester's
    ``EntryFillPolicy.RESTING_STOP``: once the opening range is complete a
    buy stop rests at the range high and a sell stop at the range low in one
    OCA group, each with a broker-side protective stop at the opposite edge,
    until ``entry_cutoff_time``. No completed-bar signal is consulted.
    """

    type: Literal["market", "stop", "resting_stop"] = "market"
    buy_reference: Literal["open", "close", "high", "low"] = "high"
    sell_reference: Literal["open", "close", "high", "low"] = "low"
    offset_ticks: int = Field(default=0, ge=0)
    tick_size: float = Field(default=0.01, gt=0)
    expiry_bars: Optional[int] = Field(default=None, gt=0)
    expiry_minutes: Optional[float] = Field(default=None, gt=0)
    max_attempts_per_day: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def validate_expiry(self) -> "EntryOrderPolicy":
        if self.expiry_bars is not None and self.expiry_minutes is not None:
            raise ValueError("entry order supports only one expiry mode")
        if self.type == "stop" and self.expiry_bars is None and self.expiry_minutes is None:
            raise ValueError("stop entry orders require expiry_bars or expiry_minutes")
        if self.type == "resting_stop":
            if self.expiry_bars is not None or self.expiry_minutes is not None:
                raise ValueError(
                    "resting_stop entries rest until entry_cutoff_time; expiry is not supported"
                )
            if self.offset_ticks:
                raise ValueError(
                    "resting_stop entries rest exactly at the opening-range edges; "
                    "offset_ticks is not supported"
                )
            if self.max_attempts_per_day != 1:
                raise ValueError("resting_stop places one OCA pair per day")
        return self


class RangeATRFilter(BaseModel):
    """Opening-range eligibility relative to completed prior-session ATR."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    period: int = Field(default=20, ge=1)
    smoothing: Literal["simple", "wilder"] = "wilder"
    min_ratio: float = Field(default=0.25, ge=0, allow_inf_nan=False)
    max_ratio: float = Field(default=0.60, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def ordered_bounds(self) -> "RangeATRFilter":
        if self.min_ratio > self.max_ratio:
            raise ValueError("min_ratio must not exceed max_ratio")
        return self


class ORBStrategyParams(BaseModel):
    """ORB (Opening Range Breakout) strategy parameters."""

    type: Literal["orb"] = "orb"
    orb_start_time: str = Field(default="09:30", description="ORB window start time (HH:MM)")
    orb_duration_minutes: int = Field(default=5, description="ORB window duration in minutes")
    orb_body_pct_filter: float = Field(
        default=0.0,
        description="Minimum body percentage for valid breakout candle (0.0 = no filter)",
    )
    direction_mode: Literal["symmetric", "long_only", "short_only"] = Field(
        default="symmetric",
        description="Which breakout directions are eligible to open a position",
    )
    breakout_evaluation: Literal["wick", "body", "close"] = Field(
        default="wick",
        description="Use candle wicks, body extremes, or completed close to evaluate breakout levels",
    )
    entry_cutoff_time: str = Field(default="15:00", description="No entries after this time")
    entry_mode: str = Field(
        default="no_validation_simple",
        description=(
            "Entry mode. 'no_validation_simple' = ORB breakout. "
            "'first_candle_direction' (backtest only) = trade in the direction of "
            "the opening-range candle (close vs open) at its close; doji = no trade"
        ),
    )
    one_trade_per_day: bool = Field(default=True, description="Max one trade per day")
    cancel_other_side: bool = Field(
        default=True,
        description="Cancel opposite order if one side triggers",
    )
    allow_reentry: bool = Field(default=False, description="Allow re-entry after exit")
    entry_order: EntryOrderPolicy = Field(default_factory=EntryOrderPolicy)
    range_atr_filter: Optional[RangeATRFilter] = None

    @model_validator(mode="after")
    def validate_times(self) -> "ORBStrategyParams":
        # Basic time format validation (HH:MM with zero-padding)
        for time_str in [self.orb_start_time, self.entry_cutoff_time]:
            try:
                parts = time_str.split(":")
                if len(parts) != 2:
                    raise ValueError()
                # Check that hour and minute parts have correct length (2 chars each)
                if len(parts[0]) != 2 or len(parts[1]) != 2:
                    raise ValueError()
                hour, minute = int(parts[0]), int(parts[1])
                if not (0 <= hour < 24 and 0 <= minute < 60):
                    raise ValueError()
            except (ValueError, IndexError):
                raise ValueError(f"Invalid time format: {time_str} (expected HH:MM)")
        return self


StrategyParams = Annotated[
    Union[ORBStrategyParams],
    Field(discriminator="type"),
]


# ============================================================================
# Position Sizing
# ============================================================================

class PositionSizeConfig(BaseModel):
    """Position sizing configuration."""

    method: Literal["max_loss_pct", "fixed_dollar", "fixed_shares"] = Field(
        default="max_loss_pct",
        description="Position sizing method",
    )
    value: float = Field(description="Value (pct for max_loss_pct, amount/shares for others)")
    max_shares: Optional[int] = Field(
        default=None,
        description="Maximum shares cap (optional)",
    )
    max_position_pct: Optional[float] = Field(
        default=None,
        description="Maximum notional position size as percentage of account value (optional)",
    )

    @model_validator(mode="after")
    def validate_value(self) -> "PositionSizeConfig":
        if self.value <= 0:
            raise ValueError("value must be positive")
        if self.max_position_pct is not None and not (0 < self.max_position_pct <= 1):
            raise ValueError("max_position_pct must be between 0 and 1")
        return self


# ============================================================================
# Exit Configuration
# ============================================================================

class ExitConfig(BaseModel):
    """Exit conditions for trades."""

    eod: bool = Field(default=True, description="Enable end-of-day exit")
    eod_time: str = Field(default="15:55", description="EOD exit time (HH:MM)")
    take_profit: Optional[TakeProfitConfig] = Field(
        default=None,
        description="Take profit configuration",
    )
    stop_loss: StopLossConfig = Field(
        default_factory=OrbLevelStopLoss,
        description="Stop loss configuration",
    )
    trailing_stop: Optional[TrailingStopConfig] = Field(
        default=None,
        description="Trailing stop configuration",
    )

    @model_validator(mode="after")
    def at_least_one_exit_required(self) -> "ExitConfig":
        """Require at least one exit condition (always satisfied since stop_loss is required)."""
        # stop_loss is now required with a default value (OrbLevelStopLoss),
        # so there will always be at least one exit condition.
        # Keep this validator for documentation and future-proofing.
        has_exit = (
            self.eod
            or self.stop_loss is not None
            or self.take_profit is not None
            or self.trailing_stop is not None
        )
        if not has_exit:
            raise ValueError(
                "ExitConfig must define at least one exit condition "
                "(eod, stop_loss, take_profit, or trailing_stop)"
            )
        return self

    @model_validator(mode="after")
    def validate_eod_time(self) -> "ExitConfig":
        """Validate EOD time format (HH:MM with zero-padding)."""
        if self.eod_time is not None:
            try:
                parts = self.eod_time.split(":")
                if len(parts) != 2:
                    raise ValueError()
                # Check that hour and minute parts have correct length (2 chars each)
                if len(parts[0]) != 2 or len(parts[1]) != 2:
                    raise ValueError()
                hour, minute = int(parts[0]), int(parts[1])
                if not (0 <= hour < 24 and 0 <= minute < 60):
                    raise ValueError()
            except (ValueError, IndexError):
                raise ValueError(f"Invalid eod_time format: {self.eod_time} (expected HH:MM)")
        return self


# ============================================================================
# Trade Filters
# ============================================================================

class RelativeVolumeConfirmation(BaseModel):
    """Breakout-bar volume versus the same clock slot in previous sessions."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    lookback_sessions: int = Field(default=20, ge=1)
    min_ratio: float = Field(default=1.5, gt=0, allow_inf_nan=False)


class VWAPConfirmation(BaseModel):
    """Require close on the trade's side of regular-session VWAP."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    price_source: Literal["hlc3", "close"] = "hlc3"


class EMAConfirmation(BaseModel):
    """Require a directional EMA spread, optionally widening."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    fast_period: int = Field(default=9, ge=1)
    slow_period: int = Field(default=20, ge=2)
    require_expanding: bool = True

    @model_validator(mode="after")
    def fast_before_slow(self) -> "EMAConfirmation":
        if self.fast_period >= self.slow_period:
            raise ValueError("fast_period must be less than slow_period")
        return self


class EntryConfirmation(BaseModel):
    """Independent opt-in completed-bar filters; thresholds are strategy policy."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    relative_volume: Optional[RelativeVolumeConfirmation] = None
    vwap: Optional[VWAPConfirmation] = None
    ema: Optional[EMAConfirmation] = None

    @model_validator(mode="after")
    def at_least_one_filter(self) -> "EntryConfirmation":
        if self.relative_volume is None and self.vwap is None and self.ema is None:
            raise ValueError("entry_confirmation needs at least one filter")
        return self


class TradeFilterConfig(BaseModel):
    """Trade entry filters."""

    vix_max: Optional[float] = Field(
        default=None,
        description="Maximum VIX level for trading (optional)",
    )
    volume_confirmation: bool = Field(
        default=False,
        description="Require above-average volume confirmation",
    )
    volume_threshold: float = Field(
        default=1.5,
        description="Volume must be > average * threshold",
    )
    entry_confirmation: Optional[EntryConfirmation] = None


# ============================================================================
# Multi-Timeframe Validation
# ============================================================================

class MTFValidationConfig(BaseModel):
    """Multi-timeframe validation configuration."""

    enabled: bool = Field(default=False, description="Enable MTF validation")
    timeframe: str = Field(default="30m", description="Higher timeframe for validation")
    condition: str = Field(
        default="trend_aligned",
        description="Validation condition (trend_aligned, etc.)",
    )


# ============================================================================
# Instrument Configuration
# ============================================================================

class InstrumentConfig(BaseModel):
    """Instrument/symbol configuration."""

    symbols: List[str] = Field(
        default=["QQQ", "SPY"],
        description="Trading symbols",
    )
    timeframe: str = Field(default="5m", description="Bar timeframe (e.g., 5m, 1m, 15m)")

    @model_validator(mode="after")
    def symbols_not_empty(self) -> "InstrumentConfig":
        if not self.symbols:
            raise ValueError("symbols list cannot be empty")
        return self


# ============================================================================
# Portfolio (account-level) Configuration
# ============================================================================

class PortfolioConfig(BaseModel):
    """Account-level sizing and risk limits shared by live trading and backtests.

    Field names mirror ``PortfolioSimulationConfig`` where they exist. A
    ruleset without this block keeps the historical per-symbol behaviour.
    """

    model_config = ConfigDict(frozen=True)

    sizing_equity_basis: Literal["session_start", "current"] = Field(
        default="session_start",
        description=(
            "Equity used for risk and per-position caps: the snapshot taken at "
            "session start, or current net liquidation"
        ),
    )
    max_symbol_exposure_pct: float = Field(
        default=0.20,
        description="Per-position notional cap as a fraction of sizing equity",
    )
    max_gross_leverage: float = Field(
        default=1.0,
        description="Gross open + reserved + new notional may not exceed this x current equity",
    )
    max_open_positions: Optional[int] = Field(
        default=None,
        description="Maximum open positions plus pending entries across all symbols",
    )
    daily_loss_limit_pct: Optional[float] = Field(
        default=None,
        description=(
            "Flatten and stop for the session when realized + unrealized P&L "
            "reaches -this fraction of session-start equity"
        ),
    )
    symbol_priority: List[str] = Field(
        default_factory=list,
        description="Order in which simultaneous entries are evaluated",
    )

    @model_validator(mode="after")
    def validate_limits(self) -> "PortfolioConfig":
        if not 0 < self.max_symbol_exposure_pct <= 1:
            raise ValueError("max_symbol_exposure_pct must be in (0, 1]")
        if self.max_gross_leverage <= 0:
            raise ValueError("max_gross_leverage must be positive")
        if self.max_open_positions is not None and self.max_open_positions <= 0:
            raise ValueError("max_open_positions must be positive when provided")
        if self.daily_loss_limit_pct is not None and not 0 < self.daily_loss_limit_pct < 1:
            raise ValueError("daily_loss_limit_pct must be in (0, 1)")
        if len(set(self.symbol_priority)) != len(self.symbol_priority):
            raise ValueError("symbol_priority cannot contain duplicates")
        return self


# ============================================================================
# Main Strategy Ruleset
# ============================================================================

class StrategyRuleSet(BaseModel):
    """Complete strategy ruleset with all trading configuration."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(description="Ruleset name")
    version: str = Field(default="1.0", description="Ruleset version")
    description: Optional[str] = Field(default=None, description="Ruleset description")

    instruments: InstrumentConfig = Field(
        default_factory=InstrumentConfig,
        description="Instrument configuration",
    )
    strategy: StrategyParams = Field(description="Strategy parameters")
    position_size: PositionSizeConfig = Field(
        description="Position sizing configuration (required)"
    )
    exit: ExitConfig = Field(
        default_factory=ExitConfig,
        description="Exit configuration",
    )
    trade_filter: TradeFilterConfig = Field(
        default_factory=TradeFilterConfig,
        description="Trade filter configuration",
    )
    mtf_validation: MTFValidationConfig = Field(
        default_factory=MTFValidationConfig,
        description="Multi-timeframe validation configuration",
    )
    portfolio: Optional[PortfolioConfig] = Field(
        default=None,
        description="Account-level sizing and risk limits (optional)",
    )

    @model_validator(mode="after")
    def validate_all(self) -> "StrategyRuleSet":
        """Cross-field validation."""
        if self.portfolio is not None:
            unknown = set(self.portfolio.symbol_priority) - set(self.instruments.symbols)
            if unknown:
                raise ValueError(
                    f"portfolio.symbol_priority lists symbols not traded: {sorted(unknown)}"
                )
        entry_order = getattr(self.strategy, "entry_order", None)
        if entry_order is not None and entry_order.type == "resting_stop":
            timeframe = self.instruments.timeframe
            bar_minutes = (
                int(timeframe[:-1])
                if timeframe.endswith("m") and timeframe[:-1].isdigit()
                else None
            )
            if not bar_minutes or self.strategy.orb_duration_minutes % bar_minutes:
                raise ValueError(
                    f"resting_stop needs orb_duration_minutes "
                    f"({self.strategy.orb_duration_minutes}) to be a whole number of "
                    f"{timeframe} bars, or live cannot tell when the opening range is complete"
                )
        return self

    @model_serializer(mode="wrap")
    def _omit_absent_optional_blocks(self, handler):
        # Run identities hash the serialized ruleset. New opt-in blocks must
        # not change those identities when their configuration is absent.
        data = handler(self)
        if isinstance(data, dict):
            if self.portfolio is None:
                data.pop("portfolio", None)
            strategy = data.get("strategy")
            if self.strategy.range_atr_filter is None and isinstance(strategy, dict):
                strategy.pop("range_atr_filter", None)
            trade_filter = data.get("trade_filter")
            if self.trade_filter.entry_confirmation is None and isinstance(trade_filter, dict):
                trade_filter.pop("entry_confirmation", None)
        return data
