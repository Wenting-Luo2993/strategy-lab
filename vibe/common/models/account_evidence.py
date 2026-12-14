"""Scoped account-update evidence. Receipt/completion never date broker marks."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


def money(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("Explicit finite monetary value required")
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Explicit finite monetary value required") from None
    if not result.is_finite() or abs(result) >= Decimal("1e100"):
        raise ValueError("Invalid or unset broker monetary value")
    return result


class AccountMetric(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tag: Literal["NetLiquidationByCurrency", "CashBalance", "ExchangeRate", "SettledCashByDate"]
    currency: str
    value: Decimal
    received_at: datetime
    settlement_date: date | None = None
    source: Literal["updateAccountValue"] = "updateAccountValue"
    broker_mark_at: None = None

    @field_validator("value", mode="before")
    @classmethod
    def finite_value(cls, value):
        return money(value)

    @model_validator(mode="after")
    def valid_units(self):
        if (
            self.currency not in {"CAD", "USD"}
            or self.received_at.tzinfo is None or self.received_at.utcoffset() is None
            or (self.tag == "SettledCashByDate") != (self.settlement_date is not None)
            or (self.tag == "ExchangeRate" and self.value <= 0)
        ):
            raise ValueError("Scoped CAD/USD metric with aware receipt time required")
        return self


class AccountEvidence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    account_id: str
    base_currency: Literal["CAD", "USD"]
    generation: int
    download_started_at: datetime
    download_completed_at: datetime
    account_ready: bool
    metrics: tuple[AccountMetric, ...]
    model_code: Literal[""] = ""
    segment: Literal["account"] = "account"

    @model_validator(mode="after")
    def complete_download(self):
        if (
            not self.account_id or self.generation < 0
            or any(t.tzinfo is None or t.utcoffset() is None for t in (
                self.download_started_at, self.download_completed_at,
            ))
            or self.download_started_at > self.download_completed_at
            or len({(m.tag, m.currency, m.settlement_date) for m in self.metrics}) != len(self.metrics)
            or any(m.received_at < self.download_started_at for m in self.metrics)
        ):
            raise ValueError("Complete single-generation account download required")
        return self

    def require_current(self, account_id: str, generation: int, now: datetime) -> None:
        if (
            self.account_id != account_id or self.generation != generation or not self.account_ready
            or now.tzinfo is None or now.utcoffset() is None
            or self.download_completed_at > now
            or any(m.received_at > now for m in self.metrics)
        ):
            raise ValueError("Ready, completed current-generation account evidence required")

    def metric(self, tag: str, currency: str) -> AccountMetric:
        metric = self.optional_metric(tag, currency)
        if metric is None:
            raise ValueError("Required currency-specific account metric unavailable")
        return metric

    def optional_metric(self, tag: str, currency: str) -> AccountMetric | None:
        matches = [m for m in self.metrics if m.tag == tag and m.currency == currency]
        if len(matches) > 1:
            raise ValueError("Currency-specific account metric is ambiguous")
        return matches[0] if matches else None

    def settled_on(self, currency: str, broker_date: date) -> Decimal:
        """Cumulative schedule: never sum dates or use future credits."""
        matches = [
            m for m in self.metrics if m.tag == "SettledCashByDate"
            and m.currency == currency and m.settlement_date == broker_date
        ]
        if len(matches) != 1:
            raise ValueError("Applicable current-day settlement evidence unavailable")
        return matches[0].value
