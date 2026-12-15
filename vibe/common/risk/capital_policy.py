"""Capital origin is allocation, not cash funding or a trading authorization."""

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from vibe.common.models.account_evidence import AccountEvidence, money
from vibe.common.risk.valuation import FxQuote


class CapitalPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    enabled: bool = False
    profile: Literal["account_total", "usd_equity", "cad_equity"] = "account_total"
    fraction: Decimal = Decimal("1")
    funding: Literal["broker_available_funds", "settled_usd_cash"] = "broker_available_funds"

    @field_validator("fraction", mode="before")
    @classmethod
    def finite_fraction(cls, value):
        return money(value)

    @model_validator(mode="after")
    def valid_selection(self):
        if not 0 < self.fraction <= 1:
            raise ValueError("Capital fraction must be positive and at most one")
        if not self.enabled and (
            self.profile != "account_total" or self.fraction != 1 or self.funding != "broker_available_funds"
        ):
            raise ValueError("Nondefault capital/funding selection requires the rollout gate")
        return self

    @property
    def sha(self) -> str:
        return hashlib.sha256(json.dumps(
            {"schema": 1, **self.model_dump(mode="json")}, sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest()

    def select(
        self, *, whole_usd: Decimal, evidence: AccountEvidence, account_id: str,
        generation: int, now: datetime, fx: FxQuote | None,
    ) -> Decimal:
        evidence.require_current(account_id, generation, now)
        total = money(whole_usd)
        if total <= 0:
            raise ValueError("Positive whole-account capacity required")
        if self.profile == "account_total":
            selected = total
        else:
            currency = "USD" if self.profile == "usd_equity" else "CAD"
            components = {c: evidence.metric("NetLiquidationByCurrency", c).value for c in ("CAD", "USD")}
            if fx is None:
                raise ValueError("Current CAD/USD FX required for component coverage")
            rate = money(fx.rate("CAD", "USD", now))
            component_total = components["USD"] + components["CAD"] * rate
            # Different embedded marks are not atomic; this is a reconciliation
            # gate, not a guarantee of mark age or bounded valuation error.
            if abs(component_total - total) > max(Decimal("1"), total * Decimal("0.001")):
                raise ValueError("Currency components do not reconcile to observed whole-account NLV")
            selected = components[currency] * (rate if currency == "CAD" else 1)
            if selected <= 0 or selected > total:
                raise ValueError("Selected equity is nonpositive or exceeds whole-account capacity")
        return selected * self.fraction

    def require_entry_contract(self) -> None:
        if self.funding == "settled_usd_cash":
            raise ValueError(
                "settled_usd_cash refuses current market/stop-market entries: "
                "finite maximum debit and qualified settlement/reservation evidence required"
            )


class CapitalAllocation(BaseModel):
    """Persisted source allocation; never resample currency equity after fills."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1] = 1
    policy: CapitalPolicy
    account_id: str
    taken_at: datetime
    whole_e0_usd: Decimal
    allocated_e0_usd: Decimal
    source: AccountEvidence
    fx: dict | None
    initial_cash_usd: Decimal | None
    initial_cash_cad: Decimal | None

    @field_validator(
        "whole_e0_usd", "allocated_e0_usd", "initial_cash_usd", "initial_cash_cad", mode="before",
    )
    @classmethod
    def finite_money(cls, value):
        return None if value is None else money(value)

    @model_validator(mode="after")
    def exact_source_selection(self):
        if not self.policy.enabled:
            raise ValueError("Enabled allocation policy required")
        selected = self.policy.select(
            whole_usd=self.whole_e0_usd, evidence=self.source, account_id=self.account_id,
            generation=self.source.generation, now=self.taken_at,
            fx=FxQuote.from_dict(self.fx) if self.fx is not None else None,
        )
        if self.allocated_e0_usd != selected:
            raise ValueError("Allocation does not match retained source evidence")
        sleeve = self.policy.profile != "account_total" or self.policy.fraction != 1
        for currency, value in (("USD", self.initial_cash_usd), ("CAD", self.initial_cash_cad)):
            metric = self.source.optional_metric("CashBalance", currency)
            if (sleeve and value is None) or value != (metric.value if metric else None):
                raise ValueError("Allocation cash capability differs from retained source evidence")
        return self
