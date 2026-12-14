"""
Account state data model for tracking account information.
"""

from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, Field, field_validator, model_validator
from vibe.common.models.account_evidence import AccountEvidence


class AccountState(BaseModel):
    """
    Represents the state of a trading account.
    Validates all account values and enforces business rules.
    """

    account_id: Optional[str] = Field(default=None, description="Broker account identifier")
    cash: float = Field(..., description="Labeled aggregate cash value; actual currency holdings are cash_balances")
    equity: float = Field(..., description="Total account equity")
    buying_power: float = Field(..., description="Buying power (available for trades)")
    portfolio_value: float = Field(..., description="Total portfolio value")
    total_trades: int = Field(default=0, description="Total number of trades")
    winning_trades: int = Field(default=0, description="Number of winning trades")
    losing_trades: int = Field(default=0, description="Number of losing trades")
    win_rate: float = Field(default=0.0, description="Win rate percentage (0-100)")
    total_pnl: float = Field(default=0.0, description="Total realized P&L")
    base_currency: Optional[str] = Field(default=None, description="Account base currency")
    cash_currency: Optional[str] = None
    equity_currency: Optional[str] = None
    buying_power_currency: Optional[str] = None
    realized_pnl: Optional[float] = Field(default=None, description="Authoritative broker realized P&L")
    realized_pnl_currency: Optional[str] = None
    unrealized_pnl: Optional[float] = Field(default=None, description="Authoritative broker unrealized P&L")
    unrealized_pnl_currency: Optional[str] = None
    local_realized_pnl: Optional[float] = Field(
        default=None,
        description="Optional locally-derived realized P&L diagnostic",
    )
    local_realized_pnl_currency: Optional[str] = None
    broker_cash: Optional[float] = Field(default=None, description="Unmodified broker cash value")
    broker_equity: Optional[float] = Field(default=None, description="Unmodified broker net liquidation")
    broker_buying_power: Optional[float] = Field(default=None, description="Unmodified broker buying power")
    available_funds: Optional[float] = Field(
        default=None,
        description="Broker AvailableFunds (funds for new positions without leverage); None when unknown",
    )
    available_funds_currency: Optional[str] = None
    cash_balances: Optional[dict[str, float]] = Field(
        default=None, description="Actual currency-specific cash rows; excludes BASE aggregate",
    )
    settled_cash_balances: Optional[dict[str, float]] = Field(
        default=None, description="Actual currency-specific settled-cash rows; None when unavailable",
    )
    account_evidence: Optional[AccountEvidence] = None
    account_evidence_error: Optional[str] = None
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Account state timestamp",
    )

    @field_validator("cash")
    @classmethod
    def validate_cash(cls, v):
        """Validate that cash is non-negative."""
        if v < 0:
            raise ValueError("Cash balance must be non-negative")
        return v

    @field_validator("equity")
    @classmethod
    def validate_equity(cls, v):
        """Validate that equity is non-negative."""
        if v < 0:
            raise ValueError("Equity must be non-negative")
        return v

    @field_validator("buying_power")
    @classmethod
    def validate_buying_power(cls, v):
        """Validate that buying_power is non-negative."""
        if v < 0:
            raise ValueError("Buying power must be non-negative")
        return v

    @field_validator("portfolio_value")
    @classmethod
    def validate_portfolio_value(cls, v):
        """Validate that portfolio_value is non-negative."""
        if v < 0:
            raise ValueError("Portfolio value must be non-negative")
        return v

    @field_validator("total_trades")
    @classmethod
    def validate_total_trades(cls, v):
        """Validate that total_trades is non-negative."""
        if v < 0:
            raise ValueError("Total trades must be non-negative")
        return v

    @field_validator("winning_trades")
    @classmethod
    def validate_winning_trades(cls, v):
        """Validate that winning_trades is non-negative."""
        if v < 0:
            raise ValueError("Winning trades must be non-negative")
        return v

    @field_validator("losing_trades")
    @classmethod
    def validate_losing_trades(cls, v):
        """Validate that losing_trades is non-negative."""
        if v < 0:
            raise ValueError("Losing trades must be non-negative")
        return v

    @field_validator("win_rate")
    @classmethod
    def validate_win_rate(cls, v):
        """Validate that win_rate is between 0 and 100."""
        if v < 0 or v > 100:
            raise ValueError("Win rate must be between 0 and 100 percent")
        return v

    @model_validator(mode="after")
    def validate_trade_consistency(self):
        """Validate that winning_trades and losing_trades sum <= total_trades."""
        if self.winning_trades + self.losing_trades > self.total_trades:
            raise ValueError(
                "Sum of winning and losing trades cannot exceed total trades"
            )
        return self

    class Config:
        """Pydantic config."""

        json_schema_extra = {
            "example": {
                "cash": 5000.0,
                "equity": 15000.0,
                "buying_power": 30000.0,
                "portfolio_value": 15000.0,
                "total_trades": 42,
                "winning_trades": 28,
                "losing_trades": 14,
                "win_rate": 66.67,
                "total_pnl": 5000.0,
                "timestamp": "2024-01-15T16:00:00",
            }
        }
