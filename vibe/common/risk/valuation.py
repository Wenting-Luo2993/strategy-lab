"""Explicit risk valuation evidence; native amounts are converted, never relabeled."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo


FX_MAX_AGE_SECONDS = 5.0
FX_MAX_SPREAD_RATIO = 0.001
SUPPORTED_RISK_CURRENCIES = frozenset({"CAD", "USD"})
OBSERVED_USD_ADMISSION_UNCOMMISSIONED = (
    "USD-normalized observed CAD broker totals are uncommissioned for admission"
)
OBSERVED_CAD_POLICY = "SUPERVISED_PAPER_OBSERVED_CAD_V1_UNBOUNDED_MARK_ERROR"


@dataclass(frozen=True)
class ObservedCADAcceptance:
    """Explicit acceptance of observed totals, not a current-mark guarantee or entry grant."""

    policy: str
    account_id: str
    session_date: date
    accepted_at: datetime
    expires_at: datetime

    def validate(self, account_id: str, now: datetime) -> None:
        if (
            self.policy != OBSERVED_CAD_POLICY
            or not isinstance(self.account_id, str) or not self.account_id.startswith("DU")
            or self.account_id != account_id
            or type(self.session_date) is not date
            or not all(_aware(value) for value in (self.accepted_at, self.expires_at, now))
            or not self.accepted_at <= now < self.expires_at
            or now.astimezone(ZoneInfo("America/New_York")).date() != self.session_date
        ):
            raise ValueError("Current account/session-scoped supervised-paper observed CAD acceptance required")

    def to_dict(self) -> dict:
        return {
            "policy": self.policy, "account_id": self.account_id,
            "session_date": self.session_date.isoformat(),
            "accepted_at": self.accepted_at.isoformat(), "expires_at": self.expires_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> ObservedCADAcceptance:
        if not isinstance(data, dict) or set(data) != {
            "policy", "account_id", "session_date", "accepted_at", "expires_at",
        }:
            raise ValueError("Complete observed CAD policy acceptance required")
        return cls(
            data["policy"], data["account_id"], date.fromisoformat(data["session_date"]),
            datetime.fromisoformat(data["accepted_at"]), datetime.fromisoformat(data["expires_at"]),
        )


def require_observed_cad_acceptance(
    configured: Optional[ObservedCADAcceptance], account_id: str, now: datetime,
    evidence: Optional[ObservedCADAcceptance],
) -> None:
    if configured is None or evidence != configured:
        raise ValueError(OBSERVED_USD_ADMISSION_UNCOMMISSIONED)
    configured.validate(account_id, now)


def _aware(value: datetime) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def finite_money(value: float) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Finite, explicitly labeled money required")
    return float(value)


@dataclass(frozen=True)
class FxQuote:
    """One unit of base buys bid/ask quote units, from an IB market timestamp."""

    base: str
    quote: str
    bid: float
    ask: float
    market_timestamp: datetime
    received_at: datetime
    contract_id: int
    market_data_type: int = 1
    source: str = "IB_TICK_BY_TICK_BIDASK"

    def validate(self, now: datetime) -> None:
        if (
            not isinstance(self.base, str) or not isinstance(self.quote, str)
            or {self.base, self.quote} != SUPPORTED_RISK_CURRENCIES
            or type(self.contract_id) is not int or self.contract_id <= 0
            or type(self.market_data_type) is not int or self.market_data_type != 1
            or self.source != "IB_TICK_BY_TICK_BIDASK"
            or not all(_aware(value) for value in (now, self.market_timestamp, self.received_at))
        ):
            raise ValueError("Supported, timestamped real-time broker FX evidence required")
        bid, ask = finite_money(self.bid), finite_money(self.ask)
        if bid <= 0 or ask < bid or (ask - bid) / (bid / 2 + ask / 2) > FX_MAX_SPREAD_RATIO:
            raise ValueError("Invalid or excessive-spread broker FX quote")
        if not 0 <= (now - self.market_timestamp).total_seconds() <= FX_MAX_AGE_SECONDS:
            raise ValueError("Broker FX market timestamp is stale or future")
        if not self.market_timestamp <= self.received_at <= now:
            raise ValueError("Invalid broker FX receipt time")

    def rate(self, source: str, target: str, now: datetime) -> float:
        self.validate(now)
        midpoint = self.bid / 2 + self.ask / 2
        if (source, target) == (self.base, self.quote):
            return midpoint
        if (source, target) == (self.quote, self.base):
            return 1 / midpoint
        raise ValueError("Wrong FX currency pair")

    def to_dict(self) -> dict:
        return {
            "base": self.base, "quote": self.quote, "bid": self.bid, "ask": self.ask,
            "market_timestamp": self.market_timestamp.isoformat(),
            "received_at": self.received_at.isoformat(), "contract_id": self.contract_id,
            "market_data_type": self.market_data_type, "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: dict) -> FxQuote:
        fields = {
            "base", "quote", "bid", "ask", "market_timestamp", "received_at",
            "contract_id", "market_data_type", "source",
        }
        if not isinstance(data, dict) or set(data) != fields:
            raise ValueError("Complete FX evidence schema required")
        return cls(**{
            **data,
            "market_timestamp": datetime.fromisoformat(data["market_timestamp"]),
            "received_at": datetime.fromisoformat(data["received_at"]),
        })


@dataclass(frozen=True)
class AccountBaseValuation:
    """Historical/offline ACCOUNT_BASE evidence; not approved for new transmissions."""

    risk_currency: str
    decision_at: datetime
    fx: Optional[FxQuote] = None
    instrument_currency: str = "USD"

    def validate(self, now: datetime) -> None:
        if (
            not isinstance(self.risk_currency, str)
            or self.risk_currency not in SUPPORTED_RISK_CURRENCIES
            or self.instrument_currency != "USD" or not _aware(self.decision_at)
            or not _aware(now) or self.decision_at > now
        ):
            raise ValueError("Approved ACCOUNT_BASE currency evidence required")
        if self.risk_currency == self.instrument_currency:
            if self.fx is not None:
                raise ValueError("Same-currency valuation must not introduce FX")
        elif self.fx is None:
            raise ValueError("Current broker FX required for CAD-base/USD instruments")
        else:
            self.fx.rate(self.instrument_currency, self.risk_currency, now)
            if self.fx.received_at > self.decision_at:
                raise ValueError("Decision FX was unavailable at decision time")

    def price(self, usd: float, now: datetime) -> float:
        self.validate(now)
        rate = 1 if self.fx is None else self.fx.rate("USD", self.risk_currency, now)
        result = finite_money(usd) * rate
        if not math.isfinite(result) or result <= 0:
            raise ValueError("Positive finite instrument price required")
        return result


    def to_dict(self) -> dict:
        return {
            "policy": "ACCOUNT_BASE", "risk_currency": self.risk_currency,
            "instrument_currency": self.instrument_currency,
            "decision_at": self.decision_at.isoformat(),
            "rate_basis": "BIDASK_MID" if self.fx else "SAME_CURRENCY",
            "fx": self.fx.to_dict() if self.fx else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> AccountBaseValuation:
        if (
            not isinstance(data, dict) or set(data) != {
                "policy", "risk_currency", "instrument_currency", "decision_at", "rate_basis", "fx",
            } or data["policy"] != "ACCOUNT_BASE"
        ):
            raise ValueError("Complete ACCOUNT_BASE decision evidence required")
        result = cls(
            risk_currency=data["risk_currency"],
            instrument_currency=data["instrument_currency"],
            decision_at=datetime.fromisoformat(data["decision_at"]),
            fx=FxQuote.from_dict(data["fx"]) if data["fx"] is not None else None,
        )
        if data["rate_basis"] != ("BIDASK_MID" if result.fx else "SAME_CURRENCY"):
            raise ValueError("Conflicting FX rate basis")
        result.validate(result.decision_at)
        return result


@dataclass(frozen=True)
class SoftwareUSDValuation:
    """USD-equivalent whole-account risk; native totals retain their currencies."""

    account_base_currency: str
    decision_at: datetime
    fx: Optional[FxQuote] = None
    risk_currency: str = "USD"
    instrument_currency: str = "USD"
    observed_cad_acceptance: Optional[ObservedCADAcceptance] = None

    def validate(self, now: datetime) -> None:
        if (
            not isinstance(self.account_base_currency, str)
            or self.account_base_currency not in SUPPORTED_RISK_CURRENCIES
            or self.risk_currency != "USD" or self.instrument_currency != "USD"
            or not _aware(now) or not _aware(self.decision_at) or self.decision_at > now
        ):
            raise ValueError("Approved SOFTWARE_USD valuation evidence required")
        if self.observed_cad_acceptance is not None:
            if self.account_base_currency != "CAD":
                raise ValueError("Observed CAD acceptance cannot authorize another valuation policy")
            self.observed_cad_acceptance.validate(
                self.observed_cad_acceptance.account_id, self.decision_at,
            )
        if self.account_base_currency == "USD":
            if self.fx is not None:
                raise ValueError("Same-currency USD valuation must not introduce FX")
        elif self.fx is None:
            raise ValueError("Current broker FX required for whole-account CAD totals")
        else:
            self.fx.rate("CAD", "USD", now)
            if self.fx.received_at > self.decision_at:
                raise ValueError("Decision FX was unavailable at decision time")

    def money(self, native: float, currency: str, now: datetime) -> float:
        self.validate(now)
        if currency != self.account_base_currency:
            raise ValueError("Authoritative native account-total currency required")
        result = finite_money(native)
        if currency != "USD":
            midpoint = self.fx.bid / 2 + self.fx.ask / 2
            result = result / midpoint if self.fx.base == "USD" else result * midpoint
        if not math.isfinite(result):
            raise ValueError("Finite USD-equivalent whole-account money required")
        return result

    def price(self, usd: float, now: datetime) -> float:
        self.validate(now)
        result = finite_money(usd)
        if result <= 0:
            raise ValueError("Positive USD instrument price required")
        return result

    def to_dict(self) -> dict:
        result = {
            "policy": "SOFTWARE_USD", "account_base_currency": self.account_base_currency,
            "risk_currency": "USD", "instrument_currency": "USD",
            "decision_at": self.decision_at.isoformat(),
            "rate_basis": "BIDASK_MID" if self.fx else "SAME_CURRENCY",
            "fx": self.fx.to_dict() if self.fx else None,
        }
        if self.observed_cad_acceptance is not None:
            result["observed_cad_acceptance"] = self.observed_cad_acceptance.to_dict()
        return result

    @classmethod
    def from_dict(cls, data: dict) -> SoftwareUSDValuation:
        fields = {
            "policy", "account_base_currency", "risk_currency", "instrument_currency",
            "decision_at", "rate_basis", "fx",
        }
        if not isinstance(data, dict) or set(data) not in (
            fields, fields | {"observed_cad_acceptance"},
        ) or data["policy"] != "SOFTWARE_USD":
            raise ValueError("Complete SOFTWARE_USD decision evidence required")
        result = cls(
            account_base_currency=data["account_base_currency"],
            decision_at=datetime.fromisoformat(data["decision_at"]),
            fx=FxQuote.from_dict(data["fx"]) if data["fx"] is not None else None,
            risk_currency=data["risk_currency"], instrument_currency=data["instrument_currency"],
            observed_cad_acceptance=(
                ObservedCADAcceptance.from_dict(data["observed_cad_acceptance"])
                if "observed_cad_acceptance" in data else None
            ),
        )
        if data["rate_basis"] != ("BIDASK_MID" if result.fx else "SAME_CURRENCY"):
            raise ValueError("Conflicting FX rate basis")
        result.validate(result.decision_at)
        return result
