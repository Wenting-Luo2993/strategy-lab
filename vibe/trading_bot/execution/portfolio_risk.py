"""Account-level risk management for live trading with a ``portfolio:`` ruleset.

The manager owns the per-session risk state:

- the session-start equity snapshot E0 (IBKR NetLiquidation at warm-up), which
  is the basis for risk and per-position caps for the whole session;
- the halt flag set by the daily loss limit or a failed snapshot.

Both are persisted per session date so a mid-session restart reuses the same
E0 and stays halted instead of re-basing on intraday equity.
"""

from __future__ import annotations

import json
import hashlib
import logging
import math
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import partial, wraps
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Optional, TypeVar
from zoneinfo import ZoneInfo
from vibe.common.models.account_evidence import money
from vibe.common.risk.capital_policy import CapitalPolicy, CapitalAllocation

from vibe.common.models import Position
from vibe.common.risk import PositionSizer
from vibe.common.risk.valuation import (
    OBSERVED_USD_ADMISSION_UNCOMMISSIONED,
    SoftwareUSDValuation,
    SUPPORTED_RISK_CURRENCIES,
    finite_money,
    ObservedCADAcceptance,
    require_observed_cad_acceptance,
)
from vibe.common.risk.portfolio_sizing import (
    OpenExposure,
    PendingExposure,
    PortfolioSizingDecision,
    equity_headroom,
    gross_open_notional,
    net_liquidation,
    open_and_pending_symbols,
    reserved_pending_notional,
    size_portfolio_entry,
)
from vibe.common.ruleset.models import PortfolioConfig
from vibe.trading_bot.core.durable_files import (
    DurableFileError,
    DurableFileBinding,
    atomic_write_durable,
    read_regular_file,
)
from vibe.trading_bot.data.owned_work import OwnedSourceWork
from vibe.trading_bot.execution.trade_executor import (
    RiskCheckResult,
    SimpleRiskManager,
)

logger = logging.getLogger(__name__)

SNAPSHOT_MISSING = "session_equity_snapshot_missing"
SNAPSHOT_FAILED = "session_equity_snapshot_failed"
DAILY_LOSS_LIMIT = "daily_loss_limit"
RISK_EVALUATION_FAILED = "risk_evaluation_failed"
NET_LIQUIDATION_UNAVAILABLE = "net_liquidation_unavailable"
RISK_STATE_UNAVAILABLE = "session_risk_state_unavailable"

T = TypeVar("T")


def _owned_state_operation(method: Callable[..., T], *, readback: bool = False) -> Callable[..., T]:
    @wraps(method)
    def guarded(self, *args: Any, **kwargs: Any) -> T:
        self._require_state_source_owner(readback=readback)
        if not self._state_source_mode:
            return method(self, *args, **kwargs)
        work = self._state_source_owner
        depth = getattr(self._state_calls, "depth", 0)
        if not depth and not getattr(self._state_calls, "readback", False):
            work.require_live()
        self._state_calls.depth = depth + 1
        with self._state_count_lock:
            self._state_active_calls += 1
        try:
            result = method(self, *args, **kwargs)
            self._require_state_source_owner(readback=readback)
            return result
        finally:
            self._state_calls.depth = depth
            with self._state_count_lock:
                self._state_active_calls -= 1

    return guarded


@dataclass(frozen=True)
class SessionEquitySnapshot:
    """Account equity captured once per session at warm-up."""

    session_date: date
    equity: float
    taken_at: datetime
    account_id: Optional[str] = None
    late: bool = False
    """Taken after the open from a provably untouched (flat, no fills) account."""
    equity_currency: Optional[str] = None
    native_equity: Optional[float] = None
    native_equity_currency: Optional[str] = None
    risk_valuation: Optional[dict] = None
    account_available_at: Optional[datetime] = None
    capital_allocation: Optional[dict] = None


@dataclass(frozen=True)
class DailyLossStatus:
    """Outcome of one daily-loss evaluation."""

    triggered: bool
    pnl: float
    limit: float
    session_equity: float
    current_equity: float


class PortfolioRiskManager(SimpleRiskManager):
    """Risk checks across every symbol of the account.

    Unlike ``SimpleRiskManager`` the caller must pass *all* open positions and
    resting entries, so the open-position cap and the equity headroom are
    evaluated for the account rather than for one symbol.
    """

    account_level = True

    def __init__(
        self,
        config: PortfolioConfig,
        position_sizer: PositionSizer,
        state_path: Optional[Path] = None,
        market_timezone: str = "America/New_York",
        require_durable_state: bool = False,
        account_base_currency: Optional[str] = None,
        expected_account_id: Optional[str] = None,
        file_binding: DurableFileBinding | None = None,
        observed_cad_acceptance: Optional[ObservedCADAcceptance] = None,
        capital_policy: Optional[CapitalPolicy] = None,
    ) -> None:
        if type(require_durable_state) is not bool:
            raise ValueError("Durable-state selection must be an explicit boolean")
        if require_durable_state and state_path is None:
            raise ValueError("Durable session-risk state requires an explicit path")
        if file_binding is not None and (
            not require_durable_state or type(file_binding) is not DurableFileBinding
            or state_path is None or Path(state_path).absolute() != file_binding.path
            or file_binding.initial_signature is None
        ):
            raise ValueError("Native file binding requires its actual durable risk consumer")
        if account_base_currency is not None and account_base_currency not in SUPPORTED_RISK_CURRENCIES:
            raise ValueError("Unsupported broker account-base currency")
        super().__init__(
            position_sizer=position_sizer,
            max_positions=config.max_open_positions or 10**9,
        )
        self.config = config
        self.state_path = Path(state_path) if state_path is not None else None
        self.market_timezone = ZoneInfo(str(market_timezone))
        self.session_date: Optional[date] = None
        self.snapshot: Optional[SessionEquitySnapshot] = None
        self.snapshot_error: Optional[str] = None
        self.halted_reason: Optional[str] = None
        self.halt_detail: Optional[str] = None
        self.failure_alerted = False
        # Transient, never persisted: the last risk evaluation could not run
        # (broker or state error). Entries are blocked until one succeeds.
        self.evaluation_error: Optional[str] = None
        self.require_durable_state = require_durable_state
        self.persistence_error: Optional[str] = None
        self._durable_state_sha: Optional[str] = None
        self._state_load_failed = False
        self.account_base_currency = account_base_currency
        self.expected_account_id = expected_account_id
        self.observed_cad_acceptance = observed_cad_acceptance
        self.capital_policy = capital_policy or CapitalPolicy()
        if self.capital_policy.enabled and not require_durable_state:
            raise ValueError("Capital policies require the durable qualified session-risk owner")
        self._capital_entry_evidence = None
        self.last_equity_evidence: Optional[dict] = None
        self._state_source_mode = require_durable_state
        self._state_source_thread = threading.current_thread()
        self._source_work = OwnedSourceWork()
        self._state_source_owner = self._source_work
        self._state_active_calls = 0
        self._state_calls = threading.local()
        self._state_context_owner = self._state_calls
        self._state_count_lock = threading.Lock()
        self.file_binding = file_binding
        self._file_binding_owner = file_binding
        self._initial_file_read_pending = file_binding is not None

    def _require_state_source_owner(self, *, readback: bool = False) -> None:
        if (
            self.require_durable_state is not self._state_source_mode
            or self._source_work is not self._state_source_owner
            or type(self._source_work) is not OwnedSourceWork
            or self._state_calls is not self._state_context_owner
            or self.file_binding is not self._file_binding_owner
            or (self._state_source_mode and type(self) is not PortfolioRiskManager)
        ):
            self._state_source_owner.mark_failed()
            raise RuntimeError("Risk state source ownership changed; reconciliation is required")
        if self._state_source_mode and threading.current_thread() is not self._state_source_thread and not (
            readback and getattr(self._state_calls, "readback", False)
        ):
            raise RuntimeError("Durable risk state belongs to its original thread owner")

    async def run_state_readback(self, operation: Callable[[], T]) -> T:
        """Retain an admission worker; only its state readback may run off-thread."""
        self._require_state_source_owner()
        if not self._state_source_mode:
            raise RuntimeError("Legacy risk state has no verified durable source readback")
        work, context = self._state_source_owner, self._state_context_owner

        def execute() -> T:
            context.readback = True
            try:
                self._require_state_source_owner(readback=True)
                result = operation()
                self._require_state_source_owner(readback=True)
                return result
            finally:
                context.readback = False

        result = await work.run(lambda: work.run_thread(execute))
        self._require_state_source_owner()
        return result

    def begin_state_source_close(self) -> None:
        """Seal synchronous writers without pretending to join an active call."""
        self._require_state_source_owner()
        if not self._state_source_mode:
            raise RuntimeError("Legacy risk state has no verified durable source closure")
        self._state_source_owner.begin_close()
        if getattr(self._state_calls, "depth", 0):
            self._state_source_owner.mark_failed()
            raise RuntimeError("An active risk state operation cannot join itself")

    async def close_state_source(self, timeout_seconds: float) -> None:
        self._require_state_source_owner()
        if not self._state_source_mode:
            raise RuntimeError("Legacy risk state has no verified durable source closure")
        if (
            isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
        ):
            raise ValueError("Risk state close requires a finite positive timeout")
        if getattr(self._state_calls, "depth", 0):
            self.begin_state_source_close()
        work = self._state_source_owner
        await work.close(timeout_seconds)
        self.assert_state_source_closed()

    def assert_state_source_closed(self) -> None:
        self._require_state_source_owner()
        if not self._state_source_mode or self._state_active_calls:
            raise RuntimeError("Durable risk state source closure is unverified")
        self._state_source_owner.assert_closed()

    def retained_state_file_inventory(self) -> dict:
        self.assert_state_source_closed()
        if self._file_binding_owner is None:
            return {"provenance": "unverified", "inventory": "unverified"}
        raw = self._read_state_file()
        return {
            "provenance": "native_bound", "size_bytes": len(raw),
            "content_sha256": hashlib.sha256(raw).hexdigest(),
            "publication_role": "local_only", "projection": "unverified",
        }

    def _read_state_file(self, *, initial: bool = False) -> bytes:
        if self.state_path is None:
            raise DurableFileError("Durable risk file requires its original path")
        if self._file_binding_owner is None:
            return read_regular_file(self.state_path)
        return read_regular_file(
            self.state_path, file_binding=self._file_binding_owner, initial=initial,
            forbidden_write_bits=0o077,
        )

    # ------------------------------------------------------------------
    # Session lifecycle
    # ------------------------------------------------------------------

    @_owned_state_operation
    def begin_session(self, session_date: date) -> Optional[SessionEquitySnapshot]:
        """Start (or resume) ``session_date``; returns a persisted snapshot if any.

        A new date clears the previous session's halt, which is how the daily
        loss limit resets at the next session.
        """
        if self.session_date != session_date:
            self.session_date = session_date
            self.snapshot = None
            self.snapshot_error = None
            self.halted_reason = None
            self.halt_detail = None
            self.failure_alerted = False
            self.evaluation_error = None
            self.last_equity_evidence = None
            self._load_state(session_date)
        return self.snapshot

    @_owned_state_operation
    def record_snapshot(self, snapshot: SessionEquitySnapshot) -> None:
        if snapshot.equity <= 0:
            raise ValueError("session equity snapshot must be positive")
        self.begin_session(snapshot.session_date)
        if (
            (self.observed_cad_acceptance is not None or self.capital_policy.enabled) and self.snapshot is not None
            and snapshot != self.snapshot
        ):
            raise ValueError("Original observed CAD session E0 is immutable")
        self.snapshot = snapshot
        self.snapshot_error = None
        if self.halted_reason == SNAPSHOT_FAILED:
            self.halted_reason = None
            self.halt_detail = None
        self._save_state()

    @_owned_state_operation
    def record_snapshot_failure(self, session_date: date, error: str) -> None:
        """Block entries for the session; the first failure arms one alert."""
        self.begin_session(session_date)
        if self.snapshot is None and self.halted_reason != SNAPSHOT_FAILED:
            self.failure_alerted = False
        self.snapshot_error = error
        if self.snapshot is None or self.require_durable_state:
            self.halted_reason = SNAPSHOT_FAILED
            self.halt_detail = error
        self._save_state()

    @_owned_state_operation
    def take_unsent_failure_alert(self) -> bool:
        """True exactly once per session for a snapshot failure needing an alert."""
        if self.halted_reason != SNAPSHOT_FAILED or self.failure_alerted:
            return False
        self.failure_alerted = True
        self._save_state()
        return True

    @_owned_state_operation
    def halt(self, reason: str, detail: Optional[str] = None) -> None:
        """Block new entries until the next session."""
        self.halted_reason = reason
        self.halt_detail = detail
        self._save_state()

    @property
    def session_equity(self) -> Optional[float]:
        return self.snapshot.equity if self.snapshot is not None else None

    def entries_blocked_reason(self) -> Optional[str]:
        if self.snapshot is not None:
            allocation = self.snapshot.capital_allocation
            if self.capital_policy.enabled != (allocation is not None):
                return "Session capital policy differs; new-session requalification required"
            if allocation is not None:
                try:
                    if CapitalAllocation.model_validate(allocation).policy != self.capital_policy:
                        return "Session capital policy differs; new-session requalification required"
                except ValueError:
                    return "Invalid durable capital allocation; reconciliation required"
        if self._state_source_mode and (
            self._state_source_owner._closing or self._state_source_owner._failed
        ):
            return RISK_STATE_UNAVAILABLE
        if self.require_durable_state and (
            self.persistence_error is not None
            or (self.snapshot is not None and self._durable_state_sha is None)
        ):
            return RISK_STATE_UNAVAILABLE
        if self.snapshot is not None and self.account_base_currency is not None and (
            self.snapshot.equity_currency != "USD"
            or (self.account_base_currency == "CAD" and self.snapshot.risk_valuation is None)
        ):
            return RISK_STATE_UNAVAILABLE
        if self.require_durable_state and self.snapshot_error is not None:
            return SNAPSHOT_FAILED
        if self.halted_reason is not None:
            return self.halted_reason
        if (
            self.config.sizing_equity_basis == "session_start"
            or self.config.daily_loss_limit_pct is not None
        ) and self.snapshot is None:
            return SNAPSHOT_MISSING
        if self.evaluation_error is not None:
            return RISK_EVALUATION_FAILED
        if self.account_base_currency == "CAD" or (
            self.snapshot is not None and self.snapshot.native_equity_currency == "CAD"
        ):
            try:
                self.require_observed_cad_policy()
            except ValueError as exc:
                return str(exc)
        return None

    def require_observed_cad_policy(self, valuation: Optional[SoftwareUSDValuation] = None) -> None:
        evidence = valuation
        if evidence is None and self.snapshot is not None and self.snapshot.risk_valuation is not None:
            evidence = SoftwareUSDValuation.from_dict(self.snapshot.risk_valuation)
        require_observed_cad_acceptance(
            self.observed_cad_acceptance, self.expected_account_id, datetime.now(timezone.utc),
            evidence.observed_cad_acceptance if evidence else None,
        )

    def sizing_equity(self, current_equity: float) -> float:
        """Equity used for risk-per-trade and the per-position cap."""
        if self.capital_policy.enabled:
            allocation = self._allocation()
            if self.capital_policy.profile == "account_total" and self.capital_policy.fraction == 1:
                return current_equity if self.config.sizing_equity_basis == "current" else self.snapshot.equity
            if self.config.sizing_equity_basis == "current":
                if self._capital_entry_evidence is None:
                    raise ValueError("Reconciled owned capital sleeve required")
                return min(current_equity, self._capital_entry_evidence["sleeve_equity_usd"])
            return float(allocation.allocated_e0_usd)
        if self.config.sizing_equity_basis == "current":
            return current_equity
        if self.snapshot is None:
            raise RuntimeError("session-start equity snapshot is not available")
        return self.snapshot.equity

    def account_currency(self, account: object) -> Optional[str]:
        actual = getattr(account, "base_currency", None)
        currency = self.account_base_currency or actual
        if currency is None:
            if self.require_durable_state or getattr(account, "equity_currency", None) not in (None, "USD"):
                raise ValueError("Reviewed account-base currency required")
            return None  # Legacy unlabelled offline consumers retain their USD arithmetic.
        if currency not in SUPPORTED_RISK_CURRENCIES or actual != currency:
            raise ValueError("Conflicting or unsupported account-base currency")
        return currency

    async def prepare_valuation(self, account: object, exchange, decision_at=None) -> Optional[SoftwareUSDValuation]:
        currency = self.account_currency(account)
        if currency is None:
            return None
        fx = await exchange.get_fx_quote() if currency == "CAD" else None
        valuation = SoftwareUSDValuation(
            currency, decision_at() if decision_at else datetime.now(timezone.utc), fx,
            observed_cad_acceptance=self.observed_cad_acceptance if currency == "CAD" else None,
        )
        valuation.validate(valuation.decision_at)
        return valuation

    def _allocation(self) -> CapitalAllocation:
        if self.snapshot is None or self.snapshot.capital_allocation is None:
            raise ValueError("Original durable session capital allocation required")
        allocation = CapitalAllocation.model_validate(self.snapshot.capital_allocation)
        if allocation.policy != self.capital_policy or allocation.account_id != self.expected_account_id:
            raise ValueError("Session capital allocation conflicts with reviewed policy/account")
        return allocation

    async def initial_capital_allocation(self, account, exchange, whole_equity, valuation) -> Optional[dict]:
        if not self.capital_policy.enabled:
            return None
        evidence = account.account_evidence
        if evidence is None:
            raise ValueError(account.account_evidence_error or "Owned account evidence unavailable")
        # A USD-base account still needs CAD/USD coverage for currency profiles.
        fx = valuation.fx
        if self.capital_policy.profile != "account_total" and fx is None:
            fx = await exchange.get_fx_quote()
        now = datetime.now(timezone.utc)
        selected = self.capital_policy.select(
            whole_usd=money(whole_equity), evidence=evidence, account_id=account.account_id,
            generation=evidence.generation, now=now, fx=fx,
        )
        usd_cash, cad_cash = (evidence.optional_metric("CashBalance", currency) for currency in ("USD", "CAD"))
        return CapitalAllocation(
            policy=self.capital_policy, account_id=account.account_id, taken_at=now,
            whole_e0_usd=money(whole_equity), allocated_e0_usd=selected, source=evidence,
            fx=fx.to_dict() if fx else None,
            initial_cash_usd=usd_cash.value if usd_cash is not None else None,
            initial_cash_cad=cad_cash.value if cad_cash is not None else None,
        ).model_dump(mode="json")

    async def prepare_capital_entry(self, exchange) -> None:
        self._capital_entry_evidence = None
        if self.capital_policy.enabled:
            self.capital_policy.require_entry_contract()
            self._capital_entry_evidence = await exchange.capital_entry_evidence(self._allocation())

    def capital_sizing_evidence(self) -> dict:
        if not self.capital_policy.enabled:
            return {}
        if self._capital_entry_evidence is None:
            raise ValueError("Fresh owned-sleeve admission evidence required")
        return {
            "capital_policy_sha": self.capital_policy.sha,
            "capital_allocation": self._allocation().model_dump(mode="json"),
            **self._capital_entry_evidence,
        }

    def native_equity(self, account: object) -> float:
        currency = self.account_currency(account)
        value = net_liquidation(account)
        if value is None or not math.isfinite(value) or value <= 0:
            raise ValueError(NET_LIQUIDATION_UNAVAILABLE)
        if currency is not None and getattr(account, "equity_currency", None) != currency:
            raise ValueError("Authoritative account-total native-base NLV required")
        account_id = getattr(account, "account_id", None)
        if self.expected_account_id is not None and account_id != self.expected_account_id:
            raise ValueError("Expected account-total NLV scope required")
        if (self.account_base_currency is not None or self.require_durable_state) and not account_id:
            raise ValueError("Unambiguous account-total NLV scope required")
        if self.snapshot is not None and self.snapshot.account_id and account_id and self.snapshot.account_id != account_id:
            raise ValueError("Historical E0 account scope conflicts with current account")
        return value

    @_owned_state_operation
    def current_equity(self, account: object, valuation: Optional[SoftwareUSDValuation] = None) -> float:
        """Normalize observed broker totals; this does not certify synchronized marks."""
        native = self.native_equity(account)
        currency = self.account_currency(account)
        if currency is None:
            return native
        if self.snapshot is not None and self.snapshot.equity_currency != "USD":
            raise ValueError("Historical E0 currency is not proven USD risk equity")
        if valuation is None:
            if currency != "USD":
                raise ValueError("SOFTWARE_USD valuation required for native CAD NLV")
            return native
        if valuation.account_base_currency != currency:
            raise ValueError("Valuation conflicts with native account currency")
        usd = valuation.money(native, currency, datetime.now(timezone.utc))
        if usd <= 0:
            raise ValueError("Positive USD-equivalent whole-account NLV required")
        available_at = None
        if valuation.observed_cad_acceptance is not None:
            available_at = getattr(account, "timestamp", None)
            if (
                not isinstance(available_at, datetime) or available_at.tzinfo is None
                or available_at.utcoffset() is None or available_at > valuation.decision_at
            ):
                raise ValueError("Completed broker account response must be available before decision")
        self.last_equity_evidence = {
            "account_id": getattr(account, "account_id", None),
            "native_equity": native, "native_currency": currency,
            "equity": usd, "equity_currency": "USD", "risk_valuation": valuation.to_dict(),
            "account_market_as_of": None,
        }
        if available_at is not None:
            self.last_equity_evidence["account_available_at"] = available_at.isoformat()
        return usd

    def native_available_funds(self, account: object) -> Optional[float]:
        self.native_equity(account)
        currency = self.account_currency(account)
        value = getattr(account, "available_funds", None)
        if currency is None:
            return value
        if value is None or getattr(account, "available_funds_currency", None) != currency:
            raise ValueError("Authoritative account-total native-base AvailableFunds required")
        for name in ("cash_balances", "settled_cash_balances"):
            balances = getattr(account, name, None)
            if balances is not None and any(key not in SUPPORTED_RISK_CURRENCIES for key in balances):
                raise ValueError("Unsupported broker cash-ledger currency")
        return finite_money(value)

    def available_funds(self, account: object, valuation: Optional[SoftwareUSDValuation] = None) -> Optional[float]:
        self.capital_policy.require_entry_contract()
        native = self.native_available_funds(account)
        currency = self.account_currency(account)
        if currency is None:
            return native
        if valuation is None:
            if currency != "USD":
                raise ValueError("SOFTWARE_USD valuation required for native CAD funds")
            return native
        return valuation.money(native, currency, datetime.now(timezone.utc))

    def _valuation(self, valuation: Optional[SoftwareUSDValuation], now: datetime) -> None:
        if valuation is not None:
            valuation.validate(now)
            if self.account_base_currency is not None and valuation.account_base_currency != self.account_base_currency:
                raise ValueError("Valuation conflicts with reviewed account base")
            if self.snapshot is not None and self.snapshot.equity_currency != valuation.risk_currency:
                raise ValueError("E0 currency evidence required for SOFTWARE_USD valuation")
        elif self.account_base_currency is not None:
            raise ValueError("Explicit SOFTWARE_USD valuation required for sizing")

    @staticmethod
    def _price(price: float, valuation: Optional[SoftwareUSDValuation], now: datetime) -> float:
        return valuation.price(price, now) if valuation else price

    # ------------------------------------------------------------------
    # Checks
    # ------------------------------------------------------------------

    def pre_trade_check(
        self,
        symbol: str,
        side: str,
        quantity: float,
        entry_price: float,
        current_account_value: float,
        existing_positions: Dict[str, Position],
        pending_entries: Iterable[PendingExposure] = (),
        exclude_pending_group: Optional[str] = None,
        valuation: Optional[SoftwareUSDValuation] = None,
    ) -> RiskCheckResult:
        """Account-level checks before sizing a new entry.

        ``existing_positions`` must hold every open position of the account
        and ``pending_entries`` every resting entry order. The entry being
        placed may already be represented in ``pending_entries`` (the first
        side of an OCA pair); pass its group as ``exclude_pending_group``.
        """
        blocked = self.entries_blocked_reason()
        if blocked is not None:
            return RiskCheckResult(passed=False, reason=f"Entries blocked: {blocked}")
        now = datetime.now(timezone.utc)
        try:
            self._valuation(valuation, now)
            if valuation is not None and valuation.account_base_currency == "CAD":
                self.require_observed_cad_policy(valuation)
            if valuation is not None and any(
                position.instrument_currency != "USD" for position in existing_positions.values()
                if position.quantity
            ):
                raise ValueError("Explicit USD position currency required")
            valued_entry = self._price(entry_price, valuation, now)
        except ValueError as exc:
            return RiskCheckResult(passed=False, reason=f"Entries blocked: {exc}")
        if current_account_value is None or current_account_value <= 0:
            return RiskCheckResult(
                passed=False, reason=f"Entries blocked: {NET_LIQUIDATION_UNAVAILABLE}"
            )
        if quantity <= 0:
            return RiskCheckResult(passed=False, reason="Quantity must be positive")

        positions = [
            OpenExposure(
                symbol=held_symbol,
                quantity=float(position.quantity),
                entry_price=self._price(float(position.entry_price), valuation, now),
            )
            for held_symbol, position in existing_positions.items()
            if float(position.quantity or 0.0) != 0.0
        ]
        pending = [
            PendingExposure(item.symbol, item.quantity, self._price(item.price, valuation, now), item.group)
            for item in pending_entries if item.group != exclude_pending_group
        ]
        if any(position.symbol == symbol for position in positions):
            return RiskCheckResult(
                passed=False, reason=f"Position already exists in {symbol}"
            )
        if any(item.symbol == symbol for item in pending):
            return RiskCheckResult(
                passed=False, reason=f"Entry order already pending for {symbol}"
            )

        occupied = open_and_pending_symbols(positions, pending)
        limit = self.config.max_open_positions
        if limit is not None and len(occupied) >= limit:
            return RiskCheckResult(
                passed=False,
                reason=(
                    f"At maximum positions ({len(occupied)}/{limit}, "
                    "open positions plus pending entries)"
                ),
            )

        headroom = equity_headroom(
            current_equity=current_account_value,
            max_gross_leverage=self.config.max_gross_leverage,
            positions=positions,
            pending=pending,
        )
        if headroom < valued_entry:
            return RiskCheckResult(
                passed=False,
                reason=(
                    f"No equity headroom: {headroom:,.2f} available for a "
                    f"{valued_entry:,.2f} USD share"
                ),
            )
        return RiskCheckResult(passed=True, reason="Risk checks passed")

    def size_entry(
        self,
        *,
        entry_price: float,
        stop_price: float,
        current_equity: float,
        positions: Dict[str, Position],
        pending_entries: Iterable[PendingExposure] = (),
        broker_available_funds: Optional[float] = None,
        exclude_pending_group: Optional[str] = None,
        valuation: Optional[SoftwareUSDValuation] = None,
    ) -> PortfolioSizingDecision:
        """Size one entry with the shared rule the backtester also uses."""
        if current_equity is None or current_equity <= 0:
            raise ValueError(NET_LIQUIDATION_UNAVAILABLE)
        now = datetime.now(timezone.utc)
        self._valuation(valuation, now)
        if valuation is not None and any(
            p.instrument_currency != "USD" for p in positions.values() if p.quantity
        ):
            raise ValueError("Explicit USD position currency required")
        risk_pct = self.position_sizer.risk_pct
        if risk_pct is None:
            raise ValueError("portfolio sizing requires a percentage risk (max_loss_pct)")
        exposures = [
            OpenExposure(held, float(p.quantity), self._price(float(p.entry_price), valuation, now))
            for held, p in positions.items()
            if float(p.quantity or 0.0) != 0.0
        ]
        pending = [
            PendingExposure(p.symbol, p.quantity, self._price(p.price, valuation, now), p.group)
            for p in pending_entries if p.group != exclude_pending_group
        ]
        if self.capital_policy.enabled:
            if self._capital_entry_evidence is None:
                raise ValueError("Fresh owned sleeve reconciliation required")
            selected_current = self._capital_entry_evidence["sleeve_equity_usd"]
            if selected_current <= 0:
                raise ValueError("Owned capital sleeve exhausted")
            if self.capital_policy.profile != "account_total" or self.capital_policy.fraction != 1:
                current_equity = min(current_equity, selected_current)
            # Currency sleeves reserve every simultaneously executable leg,
            # rather than assuming an OCA cancellation can prevent a race.
            reserved = (
                reserved_pending_notional(pending)
                if self.capital_policy.profile == "account_total" and self.capital_policy.fraction == 1
                else sum(p.quantity * p.price for p in pending)
            )
        else:
            reserved = reserved_pending_notional(pending)
        return size_portfolio_entry(
            entry_price=self._price(entry_price, valuation, now),
            stop_price=self._price(stop_price, valuation, now),
            sizing_equity=self.sizing_equity(current_equity),
            risk_pct=risk_pct,
            max_symbol_exposure_pct=self.config.max_symbol_exposure_pct,
            max_gross_leverage=self.config.max_gross_leverage,
            current_equity=current_equity,
            gross_open_notional=gross_open_notional(exposures),
            reserved_pending_notional=reserved,
            broker_available_funds=broker_available_funds,
            max_shares=self.position_sizer.max_position_size,
        )

    def check_daily_loss(
        self, current_equity: float, current_currency: Optional[str] = None,
    ) -> DailyLossStatus:
        """Evaluate the daily loss limit against session-start equity.

        P&L is ``NLV_now - E0``: realized plus unrealized, net of commissions,
        for the session. Returns ``triggered=False`` when no limit or no
        snapshot is configured.
        """
        if self.account_base_currency is not None and (
            current_currency != "USD"
            or (self.snapshot is not None and self.snapshot.equity_currency != current_currency)
        ):
            raise ValueError("Matching USD-risk E0/current NLV currencies required")
        if self.snapshot is not None and self.snapshot.equity_currency is not None and (
            current_currency is not None and self.snapshot.equity_currency != current_currency
        ):
            raise ValueError("Matching E0/current NLV currencies required")
        e0 = self.session_equity
        limit_pct = self.config.daily_loss_limit_pct
        if e0 is None or limit_pct is None or current_equity is None or current_equity <= 0:
            # No basis, no limit, or no valid NLV: never read as a loss.
            return DailyLossStatus(False, 0.0, 0.0, e0 or 0.0, current_equity or 0.0)
        pnl = current_equity - e0
        limit = -limit_pct * e0
        return DailyLossStatus(pnl <= limit, pnl, limit, e0, current_equity)

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    @partial(_owned_state_operation, readback=True)
    def require_persisted_snapshot(
        self, session_date: date, expected_account_id: str,
        market_open: datetime, now: datetime,
    ) -> SessionEquitySnapshot:
        """Check actual durable E0, not an in-memory success or file timestamp."""
        self.verify_durable_state()
        snapshot = self.snapshot
        if snapshot is not None and expected_account_id and snapshot.account_id != expected_account_id:
            self._state_load_failed = True
            self.persistence_error = RISK_STATE_UNAVAILABLE
            raise DurableFileError("Conflicting equity account scope preserved for reconciliation")
        if self.account_base_currency not in SUPPORTED_RISK_CURRENCIES or (
            snapshot is not None and snapshot.equity_currency != "USD"
        ):
            raise DurableFileError("Known USD whole-account risk-equity evidence required")
        if snapshot is not None and self.account_base_currency == "CAD":
            if (
                snapshot.native_equity_currency != "CAD" or snapshot.risk_valuation is None
                or snapshot.native_equity is None or snapshot.account_available_at is None
            ):
                raise DurableFileError("Native CAD inputs and original FX evidence required for USD E0")
            valuation = SoftwareUSDValuation.from_dict(snapshot.risk_valuation)
            if valuation.account_base_currency != "CAD" or valuation.money(
                snapshot.native_equity, "CAD", valuation.decision_at
            ) != snapshot.equity:
                raise DurableFileError("USD E0 conversion conflicts with its native inputs")
        if (
            snapshot is None or snapshot.session_date != session_date
            or not expected_account_id or snapshot.account_id != expected_account_id
            or snapshot.late is not False or self.snapshot_error is not None
            or self.halted_reason is not None or self.evaluation_error is not None
            or type(snapshot.equity) not in (int, float)
            or not math.isfinite(snapshot.equity) or snapshot.equity <= 0
            or market_open is None
            or any(value.tzinfo is None or value.utcoffset() is None for value in (
                snapshot.taken_at, market_open, now,
            ))
            or now.astimezone(self.market_timezone).date() != session_date
            or market_open.astimezone(self.market_timezone).date() != session_date
            or not market_open - timedelta(minutes=5) <= snapshot.taken_at < market_open
            or snapshot.taken_at > now
        ):
            raise DurableFileError("Durable account-scoped pre-open equity evidence required")
        return snapshot

    @partial(_owned_state_operation, readback=True)
    def verify_durable_state(self) -> None:
        if (
            not self.require_durable_state or self.state_path is None
            or self.persistence_error is not None or self._durable_state_sha is None
        ):
            raise DurableFileError("Successful durable session-risk persistence required")
        succeeded = False
        try:
            raw = self._read_state_file()
            actual = self._decode_durable_state(raw)
            expected = self._decode_durable_state(
                json.dumps(self._state_payload(), allow_nan=False).encode("utf-8")
            )
            if (
                actual != expected
                or hashlib.sha256(raw).hexdigest() != self._durable_state_sha
            ):
                raise DurableFileError("Persisted session-risk state conflicts with memory")
            succeeded = True
        except (DurableFileError, ValueError, TypeError, UnicodeError):
            self._state_load_failed = True
            self.persistence_error = RISK_STATE_UNAVAILABLE
            logger.error("Durable session-risk readback failed; entries remain blocked")
            raise DurableFileError("Verified session-risk readback required") from None
        finally:
            if not succeeded:
                self._state_source_owner.mark_failed()

    def _decode_durable_state(self, raw: bytes) -> dict:
        def unique(pairs):
            values = {}
            for key, value in pairs:
                if key in values:
                    raise ValueError("Duplicate state key")
                values[key] = value
            return values

        def reject_constant(value):
            raise ValueError("Nonfinite state value")

        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant)
        expected_fields = {
            "session_date", "equity", "taken_at", "account_id", "late_snapshot",
            "snapshot_error", "halted_reason", "halt_detail", "failure_alerted",
        }
        provenance_fields = {"native_equity", "native_equity_currency", "risk_valuation", "account_available_at"}
        if not isinstance(data, dict) or not expected_fields <= set(data) or not set(data) <= (
            expected_fields | {"equity_currency", "last_equity_evidence", "capital_allocation"} | provenance_fields
        ) or (set(data) & provenance_fields and not provenance_fields <= set(data)):
            raise ValueError("Unsupported state schema")
        currency = data.get("equity_currency")
        if currency is not None and (
            not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency)
        ):
            raise ValueError("Unknown state equity currency")
        session_date = date.fromisoformat(data["session_date"])
        if data.get("capital_allocation") is not None:
            allocation = CapitalAllocation.model_validate(data["capital_allocation"])
            if (
                allocation.account_id != data["account_id"]
                or float(allocation.whole_e0_usd) != data["equity"]
                or allocation.taken_at.astimezone(self.market_timezone).date() != session_date
            ):
                raise ValueError("Capital allocation differs from original whole-account session E0")
        if type(data["failure_alerted"]) is not bool or any(
            value is not None and not isinstance(value, str)
            for value in (data["snapshot_error"], data["halted_reason"], data["halt_detail"], data["account_id"])
        ):
            raise ValueError("Invalid state fields")
        equity = data["equity"]
        if equity is None:
            if currency is not None or any(data[key] is not None for key in ("taken_at", "account_id", "late_snapshot")):
                raise ValueError("Incomplete state snapshot")
            if any(data.get(key) is not None for key in provenance_fields):
                raise ValueError("Native provenance without an E0 snapshot")
        else:
            taken_at = datetime.fromisoformat(data["taken_at"])
            if (
                type(equity) not in (int, float) or not math.isfinite(equity) or equity <= 0
                or type(data["late_snapshot"]) is not bool
                or taken_at.tzinfo is None or taken_at.utcoffset() is None
                or taken_at.astimezone(self.market_timezone).date() != session_date
            ):
                raise ValueError("Invalid state snapshot")
            if provenance_fields <= set(data):
                valuation = SoftwareUSDValuation.from_dict(data["risk_valuation"])
                available_at = datetime.fromisoformat(data["account_available_at"])
                if (
                    currency != "USD" or not math.isfinite(finite_money(data["native_equity"]))
                    or data["native_equity"] <= 0
                    or available_at.tzinfo is None or available_at.utcoffset() is None
                    or not available_at <= valuation.decision_at <= taken_at
                    or data["native_equity_currency"] != valuation.account_base_currency
                    or valuation.money(data["native_equity"], data["native_equity_currency"], valuation.decision_at) != equity
                ):
                    raise ValueError("Invalid USD E0 native/FX provenance")
                if valuation.observed_cad_acceptance is not None and (
                    valuation.observed_cad_acceptance.account_id != data["account_id"]
                    or valuation.observed_cad_acceptance.session_date != session_date
                ):
                    raise ValueError("Observed CAD E0 policy scope conflicts with snapshot")
        evidence = data.get("last_equity_evidence")
        if evidence is not None:
            fields = {
                "account_id", "native_equity", "native_currency", "equity",
                "equity_currency", "risk_valuation", "account_market_as_of",
            }
            if not isinstance(evidence, dict) or set(evidence) not in (
                fields, fields | {"account_available_at"},
            ):
                raise ValueError("Invalid risk evaluation evidence schema")
            valuation = SoftwareUSDValuation.from_dict(evidence["risk_valuation"])
            if valuation.observed_cad_acceptance is not None:
                available_at = datetime.fromisoformat(evidence.get("account_available_at"))
                if (
                    available_at.tzinfo is None or available_at.utcoffset() is None
                    or available_at > valuation.decision_at
                ):
                    raise ValueError("Invalid account response availability")
            if (
                evidence["equity_currency"] != "USD" or evidence["account_market_as_of"] is not None
                or (evidence["account_id"] is not None and not isinstance(evidence["account_id"], str))
                or (data["account_id"] is not None and evidence["account_id"] != data["account_id"])
                or (self.expected_account_id is not None and evidence["account_id"] != self.expected_account_id)
                or (self.account_base_currency is not None and not evidence["account_id"])
                or valuation.decision_at.astimezone(self.market_timezone).date() != session_date
                or valuation.money(
                    evidence["native_equity"], evidence["native_currency"], valuation.decision_at,
                ) != finite_money(evidence["equity"])
            ):
                raise ValueError("Invalid USD risk evaluation provenance")
        return data

    @_owned_state_operation
    def _load_state(self, session_date: date) -> None:
        """Restore persisted state; strict mode never recovers by file mtime.

        Legacy behavior: a file that cannot be parsed may have held today's E0 or a daily-loss
        halt. If it was written today (market date of its mtime), the session
        is treated as a failed snapshot: entries blocked, one alert, and no
        late re-basing on intraday equity.
        """
        if self.require_durable_state:
            if self._state_load_failed:
                return
            self._durable_state_sha = None
            if self.state_path is None:
                self.persistence_error = RISK_STATE_UNAVAILABLE
                return
            if self._file_binding_owner is None and not self.state_path.exists() and not self.state_path.is_symlink():
                return
            succeeded = False
            try:
                raw = self._read_state_file(initial=self._initial_file_read_pending)
                data = self._decode_durable_state(raw)
                if data["session_date"] != session_date.isoformat():
                    if date.fromisoformat(data["session_date"]) > session_date:
                        raise ValueError("Future session state")
                    succeeded = True
                    self._initial_file_read_pending = False
                    return
                if data["equity"] is not None and "equity_currency" not in data:
                    raise ValueError("Unproven historical equity units")
                # A read alone cannot establish a flush outcome for this process.
                verified_sha = atomic_write_durable(self.state_path, raw)
                if data["equity"] is not None:
                    self.snapshot = SessionEquitySnapshot(
                        session_date, data["equity"], datetime.fromisoformat(data["taken_at"]),
                        data["account_id"], data["late_snapshot"],
                        data.get("equity_currency"),
                        data.get("native_equity"), data.get("native_equity_currency"),
                        data.get("risk_valuation"),
                        datetime.fromisoformat(data["account_available_at"]) if data.get("account_available_at") else None,
                        data.get("capital_allocation"),
                    )
                self.snapshot_error = data["snapshot_error"]
                self.halted_reason = data["halted_reason"]
                self.halt_detail = data["halt_detail"]
                self.failure_alerted = data["failure_alerted"]
                self.last_equity_evidence = data.get("last_equity_evidence")
                self._durable_state_sha = verified_sha
                succeeded = True
                self._initial_file_read_pending = False
            except (DurableFileError, ValueError, TypeError, UnicodeError):
                self._state_load_failed = True
                self.persistence_error = RISK_STATE_UNAVAILABLE
                self.snapshot_error = RISK_STATE_UNAVAILABLE
                self.halted_reason = SNAPSHOT_FAILED
                self.halt_detail = RISK_STATE_UNAVAILABLE
                logger.error("Unreadable durable session-risk state preserved; entries blocked")
            finally:
                if not succeeded:
                    self._state_source_owner.mark_failed()
            return
        if self.state_path is None or not self.state_path.is_file():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(f"expected a JSON object, got {type(data).__name__}")
            if data.get("session_date") != session_date.isoformat():
                return
            snapshot = None
            if data.get("equity") is not None:
                equity = float(data["equity"])
                if equity <= 0:
                    raise ValueError(f"non-positive persisted equity {equity}")
                snapshot = SessionEquitySnapshot(
                    session_date=session_date,
                    equity=equity,
                    taken_at=datetime.fromisoformat(str(data["taken_at"])),
                    account_id=data.get("account_id"),
                    late=bool(data.get("late_snapshot", False)),
                    equity_currency=data.get("equity_currency"),
                    native_equity=data.get("native_equity"),
                    native_equity_currency=data.get("native_equity_currency"),
                    risk_valuation=data.get("risk_valuation"),
                    account_available_at=(
                        datetime.fromisoformat(data["account_available_at"]) if data.get("account_available_at") else None
                    ),
                )
            self.snapshot = snapshot
            self.snapshot_error = data.get("snapshot_error")
            self.halted_reason = data.get("halted_reason")
            self.halt_detail = data.get("halt_detail")
            self.failure_alerted = bool(data.get("failure_alerted", False))
            self.last_equity_evidence = data.get("last_equity_evidence")
        except Exception as exc:
            logger.error(
                "Unreadable session risk state %s: %s", self.state_path, exc, exc_info=True
            )
            self.snapshot = None
            self.halted_reason = None
            self.halt_detail = None
            if self._state_file_written_on(session_date):
                error = f"session risk state unreadable: {exc}"
                self.snapshot_error = error
                self.halted_reason = SNAPSHOT_FAILED
                self.halt_detail = error
                self.failure_alerted = False
                self._save_state()

    def _state_file_written_on(self, session_date: date) -> bool:
        try:
            mtime = datetime.fromtimestamp(self.state_path.stat().st_mtime, tz=self.market_timezone)
        except OSError:
            return True  # cannot tell: fail closed
        return mtime.date() == session_date

    def _state_payload(self) -> dict:
        data = {
            "session_date": self.session_date.isoformat(),
            "equity": self.snapshot.equity if self.snapshot else None,
            "taken_at": self.snapshot.taken_at.isoformat() if self.snapshot else None,
            "account_id": self.snapshot.account_id if self.snapshot else None,
            "late_snapshot": self.snapshot.late if self.snapshot else None,
            "snapshot_error": self.snapshot_error,
            "halted_reason": self.halted_reason,
            "halt_detail": self.halt_detail,
            "failure_alerted": self.failure_alerted,
        }
        if self.require_durable_state or (self.snapshot and self.snapshot.equity_currency is not None):
            data["equity_currency"] = self.snapshot.equity_currency if self.snapshot else None
        if self.snapshot is not None and self.snapshot.risk_valuation is not None:
            data.update({
                "native_equity": self.snapshot.native_equity,
                "native_equity_currency": self.snapshot.native_equity_currency,
                "risk_valuation": self.snapshot.risk_valuation,
                "account_available_at": (
                    self.snapshot.account_available_at.isoformat()
                    if self.snapshot.account_available_at is not None else None
                ),
            })
        if self.last_equity_evidence is not None:
            data["last_equity_evidence"] = self.last_equity_evidence
        if self.snapshot is not None and self.snapshot.capital_allocation is not None:
            data["capital_allocation"] = self.snapshot.capital_allocation
        return data

    @_owned_state_operation
    def _save_state(self) -> None:
        if self.require_durable_state:
            succeeded = False
            try:
                if (
                    self.state_path is None or self.session_date is None or self._state_load_failed
                    or self._initial_file_read_pending
                ):
                    raise DurableFileError("Existing coherent session-risk state required")
                raw = json.dumps(self._state_payload(), indent=2, allow_nan=False).encode("utf-8")
                self._decode_durable_state(raw)
                self._durable_state_sha = (
                    atomic_write_durable(self.state_path, raw) if self._file_binding_owner is None
                    else atomic_write_durable(self.state_path, raw, file_binding=self._file_binding_owner)
                )
                self.persistence_error = None
                succeeded = True
            except (DurableFileError, ValueError, TypeError):
                self.persistence_error = RISK_STATE_UNAVAILABLE
                self._durable_state_sha = None
                logger.error("Durable session-risk persistence failed; new entries blocked")
            finally:
                if not succeeded:
                    self._state_source_owner.mark_failed()
            return
        if self.state_path is None or self.session_date is None:
            return
        data = self._state_payload()
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.state_path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
            os.replace(tmp, self.state_path)
        except Exception as exc:
            logger.error("Failed to persist session risk state: %s", exc, exc_info=True)
