"""Whole-account USD risk, retained native CAD totals, and decision-time FX."""

from dataclasses import replace
import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from contextlib import contextmanager
import logging
import os
from zoneinfo import ZoneInfo

import pytest

from vibe.common.models import AccountState, Position
from vibe.common.risk import PositionSizer
from vibe.common.risk.portfolio_sizing import PendingExposure
from vibe.common.risk.valuation import (
    OBSERVED_USD_ADMISSION_UNCOMMISSIONED, AccountBaseValuation, SoftwareUSDValuation, FxQuote,
    OBSERVED_CAD_POLICY, ObservedCADAcceptance,
)
from vibe.common.ruleset.models import PortfolioConfig
from vibe.trading_bot.brokers.base import BrokerOrder
from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI
from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine
from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager, SessionEquitySnapshot
from vibe.trading_bot.storage.ib_execution_store import IBExecutionStore


def quote(rate=1.5, **changes):
    now = datetime.now(timezone.utc)
    return replace(FxQuote("USD", "CAD", rate, rate, now, now, 123), **changes)


def valuation(rate=1.5):
    fx = quote(rate)
    return SoftwareUSDValuation("CAD", datetime.now(timezone.utc), fx)


def manager(currency="CAD", state_path=None, rate=1.5):
    result = PortfolioRiskManager(
        PortfolioConfig(
            sizing_equity_basis="session_start", max_symbol_exposure_pct=.20,
            max_gross_leverage=1, max_open_positions=5, daily_loss_limit_pct=.03,
        ),
        PositionSizer(risk_pct=.01), state_path=state_path, account_base_currency=currency,
    )
    now = datetime.now(timezone.utc)
    proof = valuation(rate) if currency == "CAD" else SoftwareUSDValuation("USD", now)
    now = datetime.now(timezone.utc)
    result.record_snapshot(SessionEquitySnapshot(
        now.date(), proof.money(10000, currency, now), now, "DU1", equity_currency="USD",
        native_equity=10000, native_equity_currency=currency,
        risk_valuation=proof.to_dict(), account_available_at=proof.decision_at,
    ))
    return result


def account(**changes):
    return AccountState(
        **{
            "cash": 9000, "equity": 10000, "buying_power": 9000, "portfolio_value": 10000,
            "account_id": "DU1", "broker_equity": 10000, "base_currency": "CAD",
            "equity_currency": "CAD", "available_funds": 9000, "available_funds_currency": "CAD",
            **changes,
        }
    )


@pytest.mark.parametrize("rate,quantity", [(1.25, 16), (1.5, 13), (2.0, 10)])
def test_cad_totals_convert_to_usd_without_changing_risk_percentages(rate, quantity):
    risk = manager(rate=rate)
    result = risk.size_entry(
        entry_price=100, stop_price=98, current_equity=10000 / rate, positions={},
        broker_available_funds=9000 / rate, valuation=valuation(rate),
    )
    assert result.quantity == quantity
    assert result.risk_amount == pytest.approx(100 / rate)
    assert result.risk_qty == int(100 / (2 * rate))
    assert result.cap_qty == quantity


def test_cad_open_pending_oca_and_funds_all_use_the_same_money_unit():
    risk = manager()
    positions = {"QQQ": Position(
        symbol="QQQ", side="long", quantity=100, entry_price=40,
        current_price=40, instrument_currency="USD",
    )}
    pending = [
        PendingExposure("MSFT", 30, 50, "oca"),
        PendingExposure("MSFT", 20, 50, "oca"),
    ]
    result = risk.size_entry(
        entry_price=100, stop_price=98, current_equity=6000, positions=positions,
        pending_entries=pending, broker_available_funds=300, valuation=valuation(),
    )
    assert result.headroom == 500  # 6000 USD - 4000 USD - 1500 USD.
    assert result.room_qty == 5
    assert result.broker_qty == result.quantity == 3  # 300 USD / 100 USD per share.


def test_rate_orientation_is_explicit_and_inverted_correctly():
    fx = quote()
    now = datetime.now(timezone.utc)
    assert fx.rate("USD", "CAD", now) == 1.5
    assert fx.rate("CAD", "USD", now) == pytest.approx(2 / 3)
    reversed_quote = quote(base="CAD", quote="USD", bid=2 / 3, ask=2 / 3)
    now = datetime.now(timezone.utc)
    assert AccountBaseValuation("CAD", now, reversed_quote).price(100, now) == pytest.approx(150)
    assert SoftwareUSDValuation("CAD", now, reversed_quote).money(150, "CAD", now) == pytest.approx(100)
    with pytest.raises(ValueError, match="pair"):
        fx.rate("EUR", "CAD", now)


@pytest.mark.parametrize("changes", [
    {"bid": 0}, {"ask": float("nan")}, {"bid": 2, "ask": 1},
    {"bid": 1, "ask": 2}, {"base": "EUR"}, {"market_data_type": 3},
    {"source": "ACCOUNT_SUMMARY_EXCHANGE_RATE"}, {"contract_id": True},
    {"market_timestamp": datetime.now(timezone.utc) - timedelta(seconds=6)},
    {"market_timestamp": datetime.now(timezone.utc) + timedelta(seconds=30)},
    {"market_timestamp": datetime.now()},
])
def test_invalid_stale_delayed_or_ledger_fx_never_sizes(changes):
    invalid = SoftwareUSDValuation("CAD", datetime.now(timezone.utc), quote(**changes))
    with pytest.raises(ValueError):
        manager().size_entry(
            entry_price=100, stop_price=98, current_equity=10000, positions={}, valuation=invalid,
        )


def test_cad_requires_fx_and_usd_keeps_its_original_quantities_without_fx():
    with pytest.raises(ValueError, match="valuation"):
        manager().size_entry(entry_price=100, stop_price=98, current_equity=10000, positions={})
    usd = manager("USD")
    result = usd.size_entry(
        entry_price=100, stop_price=98, current_equity=10000, positions={},
        valuation=SoftwareUSDValuation("USD", datetime.now(timezone.utc)),
    )
    assert result.quantity == 20
    assert result.risk_qty == 50
    with pytest.raises(ValueError, match="introduce FX"):
        SoftwareUSDValuation("USD", datetime.now(timezone.utc), quote()).validate(datetime.now(timezone.utc))


def test_usd_loss_normalizes_whole_account_and_never_adds_cash_again():
    risk = manager()
    for cash in (None, {"CAD": 1000}, {"CAD": 1000, "USD": 6000}):
        current = account(broker_equity=9700, cash_balances=cash)
        proof = valuation()
        assert risk.current_equity(current, proof) == pytest.approx(9700 / 1.5)
        assert risk.available_funds(current, proof) == 6000
        status = risk.check_daily_loss(risk.current_equity(current, proof), "USD")
        assert status.triggered
        assert status.pnl == pytest.approx(-200) and status.limit == pytest.approx(-200)
    with pytest.raises(ValueError, match="currencies"):
        risk.check_daily_loss(9700, "CAD")
    with pytest.raises(ValueError, match="NLV"):
        risk.current_equity(account(broker_equity=7000, equity_currency="USD"))

def test_cad_cash_fx_affects_usd_loss_but_usd_cash_is_not_double_counted():
    risk = manager()
    initial = valuation(1.5)
    now = datetime.now(timezone.utc)
    risk.record_snapshot(SessionEquitySnapshot(
        now.date(), initial.money(13000, "CAD", now), now, "DU1", equity_currency="USD",
        native_equity=13000, native_equity_currency="CAD",
        risk_valuation=initial.to_dict(), account_available_at=initial.decision_at,
    ))
    current = account(broker_equity=16000, cash_balances={"CAD": 4000, "USD": 6000})
    usd = risk.current_equity(current, valuation(2))
    assert usd == 8000
    status = risk.check_daily_loss(usd, "USD")
    assert status.triggered and status.pnl == pytest.approx(-666.6666666667)
    assert status.limit == pytest.approx(-260)
    assert risk.last_equity_evidence["native_equity"] == 16000
    assert risk.last_equity_evidence["risk_valuation"]["fx"]["bid"] == 2
    with pytest.raises(ValueError, match="scope"):
        risk.current_equity(account(account_id="DU2"), valuation())


def test_fresh_fx_cannot_admit_stale_embedded_fx_in_observed_cad_total(tmp_path):
    risk = manager()
    initial = valuation(1.5)
    now = datetime.now(timezone.utc)
    risk.record_snapshot(SessionEquitySnapshot(
        now.date(), initial.money(13000, "CAD", now), now, "DU1", equity_currency="USD",
        native_equity=13000, native_equity_currency="CAD",
        risk_valuation=initial.to_dict(), account_available_at=now,
    ))
    # CAD 4,000 cash + USD 6,000 assets; the CAD total still embeds rate 1.5.
    stale_total = account(broker_equity=13000, cash_balances={"CAD": 4000, "USD": 0})
    fresh_fx = valuation(1.6)
    fresh_fx.validate(datetime.now(timezone.utc))
    observed = risk.current_equity(stale_total, fresh_fx)
    synchronized_reference = 4000 / 1.6 + 6000
    assert observed == 8125 and synchronized_reference == 8500
    assert risk.check_daily_loss(observed, "USD").triggered
    assert not risk.check_daily_loss(synchronized_reference, "USD").triggered
    assert risk.last_equity_evidence["account_market_as_of"] is None
    assert risk.entries_blocked_reason() == OBSERVED_USD_ADMISSION_UNCOMMISSIONED
    check = risk.pre_trade_check(
        "AMZN", "buy", 1, 100, observed, {
            "QQQ": Position(symbol="QQQ", side="long", quantity=100, entry_price=60, current_price=60),
        }, valuation=fresh_fx,
    )
    assert not check.passed and OBSERVED_USD_ADMISSION_UNCOMMISSIONED in check.reason
    broker = InteractiveBrokersAPI(
        account_id="DU1", account_base_currency="CAD", execution_db_path=str(tmp_path / "ib.db"),
    )
    with pytest.raises(ValueError, match="uncommissioned"):
        broker.validate_risk_valuation(BrokerOrder(
            symbol="AMZN", side="buy", quantity=1, order_role="entry",
            risk_valuation=fresh_fx.to_dict(),
        ))


@pytest.mark.asyncio
async def test_uncommissioned_observed_loss_cannot_flatten_inherited_positions(monkeypatch):
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator
    import vibe.trading_bot.utils.datetime_utils as datetime_utils
    risk = manager()
    monkeypatch.setattr(datetime_utils, "get_market_now", lambda scheduler: datetime.now(timezone.utc))
    orchestrator = SimpleNamespace(
        market_scheduler=object(), exchange=SimpleNamespace(get_account=AsyncMock()),
        trade_executor=SimpleNamespace(account_positions=AsyncMock(), cancel_all_pending_entries=AsyncMock()),
        _flatten_all_positions=AsyncMock(), logger=logging.getLogger(__name__),
    )
    result = await TradingOrchestrator._evaluate_account_risk_limits(orchestrator, risk)
    assert result == OBSERVED_USD_ADMISSION_UNCOMMISSIONED
    orchestrator.exchange.get_account.assert_not_awaited()
    orchestrator._flatten_all_positions.assert_not_awaited()
    orchestrator.trade_executor.cancel_all_pending_entries.assert_not_awaited()


@pytest.mark.parametrize("changes", [
    {"available_funds_currency": None}, {"available_funds_currency": "USD"},
    {"available_funds": None}, {"available_funds": float("nan")},
    {"cash_balances": {"EUR": 100}},
])
def test_cash_or_usd_ledger_is_not_an_authoritative_cad_funds_cap(changes):
    with pytest.raises(ValueError):
        manager().available_funds(account(**changes), valuation())


def test_cad_e0_roundtrip_keeps_native_units_and_rejects_unknown_historical_units(tmp_path):
    path = tmp_path / "risk.json"
    original = manager(state_path=path)
    restored = PortfolioRiskManager(
        original.config, original.position_sizer, state_path=path, account_base_currency="CAD",
    )
    restored.begin_session(original.session_date)
    assert restored.snapshot == original.snapshot
    assert restored.check_daily_loss(
        restored.current_equity(account(broker_equity=9700), valuation()), "USD"
    ).triggered
    legacy = replace(original.snapshot, equity_currency=None)
    original.record_snapshot(legacy)
    restored.begin_session(original.session_date + timedelta(days=1))
    restored.begin_session(original.session_date)
    assert restored.entries_blocked_reason() is not None


def test_durable_usd_e0_retains_native_cad_and_original_fx_without_reusing_it(tmp_path, monkeypatch):
    import vibe.trading_bot.execution.portfolio_risk as module
    from zoneinfo import ZoneInfo
    now = datetime(2026, 7, 20, 9, 25, tzinfo=ZoneInfo("America/New_York"))
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now
    monkeypatch.setattr(module, "datetime", Clock)
    def semantic_write(path, raw):
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(module, "atomic_write_durable", semantic_write)
    risk = PortfolioRiskManager(
        manager().config, PositionSizer(risk_pct=.01), state_path=tmp_path / "risk.json",
        require_durable_state=True, account_base_currency="CAD",
    )
    proof = SoftwareUSDValuation("CAD", now, FxQuote("USD", "CAD", 1.5, 1.5, now, now, 123))
    risk.record_snapshot(SessionEquitySnapshot(
        now.date(), 10000, now, "DU1", equity_currency="USD",
        native_equity=15000, native_equity_currency="CAD",
        risk_valuation=proof.to_dict(), account_available_at=now,
    ))
    market_open = now.replace(hour=9, minute=30)
    assert risk.require_persisted_snapshot(now.date(), "DU1", market_open, now).native_equity == 15000
    assert risk.entries_blocked_reason() == OBSERVED_USD_ADMISSION_UNCOMMISSIONED
    risk.begin_session(now.date().replace(day=21))
    risk.begin_session(now.date())
    assert risk.snapshot.equity == 10000
    now = now.replace(minute=29)
    assert risk.require_persisted_snapshot(now.date(), "DU1", market_open, now).equity_currency == "USD"
    with pytest.raises(ValueError, match="stale"):
        risk.current_equity(account(broker_equity=15000), proof)
    current_proof = SoftwareUSDValuation("CAD", now, FxQuote("USD", "CAD", 1.6, 1.6, now, now, 123))
    risk.current_equity(account(broker_equity=15000), current_proof)
    expected_evidence = risk.last_equity_evidence
    risk.halt("diagnostic_gate", "Observed-total valuation is not admission")
    restored = PortfolioRiskManager(
        risk.config, risk.position_sizer, state_path=risk.state_path,
        require_durable_state=True, account_base_currency="CAD",
    )
    restored.begin_session(now.date())
    restored.verify_durable_state()
    assert restored.last_equity_evidence == expected_evidence
    assert restored.last_equity_evidence["native_equity"] == 15000
    assert restored.last_equity_evidence["equity"] == 9375
    assert restored.halted_reason == "diagnostic_gate"
    saved = json.loads(risk.state_path.read_text())
    for key, value in (("account_id", "DU2"), ("equity", 15000), ("account_market_as_of", now.isoformat())):
        tampered = {
            **saved, "last_equity_evidence": {**saved["last_equity_evidence"], key: value},
        }
        with pytest.raises(ValueError):
            restored._decode_durable_state(json.dumps(tampered).encode("utf-8"))


@pytest.mark.asyncio
@pytest.mark.parametrize("usd_cash", [None, "6000"])
@pytest.mark.parametrize("base_first", [True, False])
async def test_broker_mixed_cash_projects_real_labels_but_risk_uses_base_totals(tmp_path, usd_cash, base_first):
    broker = InteractiveBrokersAPI(
        account_id="DU1", account_base_currency="CAD", execution_db_path=str(tmp_path / "ib.db"),
    )
    def row(tag, currency, value, scope="DU1"):
        return SimpleNamespace(account=scope, tag=tag, currency=currency, value=value)
    rows = [
        row("NetLiquidation", "BASE", "10000"), row("NetLiquidation", "USD", "999999"),
        row("AvailableFunds", "BASE", "450"), row("AvailableFunds", "USD", "999999"),
        row("TotalCashValue", "BASE", "9000"), row("CashBalance", "CAD", "1000"),
        row("CashBalance", "EUR", "99", scope="All"),
    ]
    if usd_cash is not None:
        rows.append(row("CashBalance", "USD", usd_cash))
    rows.insert(0 if base_first else len(rows), row("CashBalance", "BASE", "9000"))
    broker._request_account_summary = AsyncMock(return_value=rows)
    broker._request_account_pnl = AsyncMock(return_value=(0, 0))
    state = await InteractiveBrokersExecutionEngine(broker).get_account()
    assert state.broker_equity == 10000 and state.equity_currency == "CAD"
    assert state.available_funds == 450 and state.available_funds_currency == "CAD"
    assert state.cash == 9000 and state.cash_currency == "CAD"
    assert state.cash_balances == ({"CAD": 1000} if usd_cash is None else {"CAD": 1000, "USD": 6000})
    assert state.settled_cash_balances is None
    risk = manager()
    proof = valuation()
    assert risk.current_equity(state, proof) == pytest.approx(10000 / 1.5)
    assert risk.size_entry(
        entry_price=100, stop_price=98, current_equity=risk.current_equity(state, proof),
        positions={}, broker_available_funds=risk.available_funds(state, proof), valuation=proof,
    ).quantity == 3
    rows[:] = [row("TotalCashValue", "CAD", "9000"), row("NetLiquidation", "CAD", "10000")]
    assert (await broker.get_account_info()).cash_balances is None


def test_decision_fx_is_immutable_and_validated_at_original_time_for_replay(tmp_path):
    evidence = valuation().to_dict()
    replay = SoftwareUSDValuation.from_dict(evidence)
    assert replay.price(100, replay.decision_at) == 100
    assert replay.money(150, "CAD", replay.decision_at) == 100
    with pytest.raises(ValueError, match="stale"):
        replay.validate(replay.decision_at + timedelta(seconds=6))
    store = IBExecutionStore(str(tmp_path / "ib.db"))
    payload = {
        "order_identity": "sl:decision", "broker_order_id": "1", "account_id": "DU1",
        "symbol": "QQQ", "side": "buy", "risk_valuation": evidence,
    }
    store.upsert_submitted_order(payload)
    assert store.get_submitted_order(order_identity="sl:decision")["risk_valuation"] == evidence
    with pytest.raises(ValueError, match="Immutable"):
        store.upsert_submitted_order({**payload, "risk_valuation": valuation(1.25).to_dict()})
    assert store.get_submitted_order(order_identity="sl:decision")["risk_valuation"] == evidence
    missing = {**payload, "order_identity": "legacy:unknown", "risk_valuation": None}
    store.upsert_submitted_order(missing)
    with pytest.raises(ValueError, match="Immutable"):
        store.upsert_submitted_order({**missing, "risk_valuation": evidence})


def test_stale_fx_blocks_new_entries_but_not_existing_protection(tmp_path):
    broker = InteractiveBrokersAPI(
        account_base_currency="CAD", execution_db_path=str(tmp_path / "ib.db"),
    )
    evidence = valuation().to_dict()
    evidence["fx"]["market_timestamp"] = (datetime.now(timezone.utc) - timedelta(seconds=20)).isoformat()
    order = BrokerOrder(symbol="QQQ", side="buy", quantity=1, order_role="entry", risk_valuation=evidence)
    with pytest.raises(ValueError, match="stale"):
        broker.validate_risk_valuation(order)
    broker.validate_risk_valuation(replace(order, order_role="protective_stop"))


def test_decision_cannot_borrow_a_quote_received_after_it():
    fx = quote()
    decision = fx.received_at - timedelta(seconds=1)
    with pytest.raises(ValueError, match="unavailable"):
        SoftwareUSDValuation("CAD", decision, fx).validate(fx.received_at)


@pytest.mark.asyncio
@pytest.mark.parametrize("currency", ["CAD", "USD"])
async def test_usd_entry_journals_units_but_uncommissioned_cad_cannot_transmit(tmp_path, currency):
    broker = InteractiveBrokersAPI(
        account_id="DU1", account_base_currency=currency, execution_db_path=str(tmp_path / "ib.db"),
    )
    proof = valuation() if currency == "CAD" else SoftwareUSDValuation("USD", datetime.now(timezone.utc))
    placed = []
    def place(contract, order):
        stored = broker.execution_store.get_submitted_order(order_identity=order.orderRef)
        assert stored["risk_valuation"] == proof.to_dict()
        assert stored["sizing_evidence"]["initial_risk_currency"] == "USD"
        assert order.account == "DU1"
        order.orderId = 101
        placed.append(order)
        return SimpleNamespace(order=order)
    broker.ib = SimpleNamespace(
        isConnected=lambda: True, managedAccounts=lambda: ["DU1"], placeOrder=place,
    )
    order = BrokerOrder(
        symbol="QQQ", side="buy", quantity=13, order_role="entry",
        risk_valuation=proof.to_dict(), sizing_evidence={
            "risk_currency": "USD", "initial_risk": 26, "initial_risk_currency": "USD",
        },
    )
    if currency == "CAD":
        with pytest.raises(ValueError, match="uncommissioned"):
            await broker.submit_order(order, qualified_contract=object())
        assert placed == []
    else:
        assert await broker.submit_order(order, qualified_contract=object()) == "101"
        assert len(placed) == 1


def acceptance(**changes):
    now = datetime.now(timezone.utc)
    return replace(ObservedCADAcceptance(
        OBSERVED_CAD_POLICY, "DU1", now.astimezone(ZoneInfo("America/New_York")).date(),
        now - timedelta(minutes=5), now + timedelta(hours=1),
    ), **changes)


def admitted_manager(tmp_path, accepted=None):
    from vibe.common.ruleset.loader import RuleSetLoader
    ruleset = RuleSetLoader.from_name("orb_resting_stop_paper_5sym")
    accepted = accepted or acceptance()
    risk = PortfolioRiskManager(
        ruleset.portfolio, PositionSizer(risk_pct=ruleset.position_size.value),
        state_path=tmp_path / "accepted.json", account_base_currency="CAD",
        expected_account_id="DU1", observed_cad_acceptance=accepted,
    )
    proof = replace(valuation(), observed_cad_acceptance=accepted)
    risk.record_snapshot(SessionEquitySnapshot(
        accepted.session_date, 8666.666666666666, proof.decision_at, "DU1",
        equity_currency="USD", native_equity=13000, native_equity_currency="CAD",
        risk_valuation=proof.to_dict(), account_available_at=proof.decision_at,
    ))
    return risk


class PaperGuard:
    """Cloud/lifecycle transport double; native broker/risk/journal remain actual."""
    async def __call__(self, order):
        pass

    def assert_current(self, order):
        pass

    @contextmanager
    def submission_scope(self, order):
        yield lambda: None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["normal", "bracket", "oca"])
async def test_accepted_real_ruleset_admission_journals_then_transmits_all_paths(tmp_path, kind):
    risk = admitted_manager(tmp_path)
    proof = replace(valuation(), observed_cad_acceptance=risk.observed_cad_acceptance)
    assert risk.entries_blocked_reason() is None
    assert risk.pre_trade_check("QQQ", "buy", 1, 100, 8666.666666666666, {}, valuation=proof).passed
    sized = risk.size_entry(
        entry_price=100, stop_price=98, current_equity=8666.666666666666, positions={},
        broker_available_funds=risk.available_funds(account(available_funds=450), proof),
        valuation=proof,
    )
    assert sized.quantity == 3  # Actual ruleset: symbol cap 17, risk cap 43, funds cap 3.
    assert sized.cap_qty == 17 and sized.risk_qty == 43
    broker = InteractiveBrokersAPI(
        account_id="DU1", account_base_currency="CAD", execution_db_path=str(tmp_path / "ib.db"),
        observed_cad_acceptance=risk.observed_cad_acceptance, entry_guard=PaperGuard(),
    )
    placed = []
    ids = iter(range(101, 120))
    def place(contract, order):
        stored = broker.execution_store.get_submitted_order(order_identity=order.orderRef)
        if stored["order_role"] == "entry":
            assert stored["risk_valuation"] == proof.to_dict()
        if not order.orderId:
            order.orderId = next(ids)
        placed.append(order)
        return SimpleNamespace(order=order)
    broker.ib = SimpleNamespace(
        isConnected=lambda: True, managedAccounts=lambda: ["DU1"], placeOrder=place,
        client=SimpleNamespace(getReqId=lambda: next(ids)),
    )
    entry = BrokerOrder(
        "QQQ", "buy", sized.quantity, order_role="entry", risk_valuation=proof.to_dict(),
        sizing_evidence={"quantity": sized.quantity, "risk_currency": "USD"},
    )
    stop = BrokerOrder("QQQ", "sell", sized.quantity, "stop", stop_price=98, order_role="protective_stop")
    if kind == "normal":
        await broker.submit_order(entry, qualified_contract=object())
        assert len(placed) == 1
    else:
        pairs = [(entry, stop)]
        if kind == "oca":
            pairs.append((replace(entry, side="sell"), replace(stop, side="buy")))
        await broker.submit_oca_brackets(pairs, qualified_contract=object())
        assert len(placed) == len(pairs) * 2
        assert all(not order.transmit for order in placed[::2])
        assert all(order.transmit and order.parentId for order in placed[1::2])
    assert all(order.account == "DU1" for order in placed)


@pytest.mark.parametrize("change", ["missing", "account", "session", "expired", "policy"])
def test_policy_is_scoped_and_recovery_cannot_invent_acceptance(tmp_path, change):
    risk = admitted_manager(tmp_path)
    original = risk.snapshot
    if change == "missing":
        risk.observed_cad_acceptance = None
    elif change == "account":
        risk.expected_account_id = "DU2"
    elif change == "session":
        risk.observed_cad_acceptance = replace(
            risk.observed_cad_acceptance, session_date=risk.session_date - timedelta(days=1),
        )
    elif change == "expired":
        risk.observed_cad_acceptance = replace(
            risk.observed_cad_acceptance, expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        )
    else:
        risk.observed_cad_acceptance = replace(risk.observed_cad_acceptance, policy="CURRENT_EQUITY")
    assert risk.entries_blocked_reason() is not None
    restored = PortfolioRiskManager(
        risk.config, risk.position_sizer, state_path=risk.state_path, account_base_currency="CAD",
        expected_account_id=risk.expected_account_id, observed_cad_acceptance=risk.observed_cad_acceptance,
    )
    restored.begin_session(original.session_date)
    assert restored.snapshot == original
    assert restored.entries_blocked_reason() is not None


@pytest.mark.parametrize("native,rate,observed,reference,trigger", [
    (13600, 1.6, 8500, 8500, False),
    (16000, 2, 8000, 8000, True),
    (13000, 1.6, 8125, 8500, True),  # stale-low total: false halt against current reference
    (13600, 1.5, 9066.666666666666, 8400, False),  # stale-high total: real loss masked
])
def test_accepted_observed_loss_truthful_but_not_synchronized(tmp_path, native, rate, observed, reference, trigger):
    risk = admitted_manager(tmp_path)
    proof = replace(valuation(rate), observed_cad_acceptance=risk.observed_cad_acceptance)
    actual = risk.current_equity(account(
        broker_equity=native, cash_balances={"CAD": 4000, "USD": 6000}, timestamp=proof.decision_at,
    ), proof)
    assert actual == pytest.approx(observed)
    status = risk.check_daily_loss(actual, "USD")
    assert status.triggered == trigger
    assert status.limit == -260
    assert risk.last_equity_evidence["account_market_as_of"] is None
    if native in (13000, 13600) and actual != reference:
        assert risk.check_daily_loss(reference, "USD").triggered != trigger
    with pytest.raises(ValueError, match="immutable"):
        risk.record_snapshot(replace(risk.snapshot, equity=reference))


@pytest.mark.asyncio
async def test_actual_loss_response_uses_accepted_policy_and_retains_halt(tmp_path, monkeypatch):
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator
    from vibe.trading_bot.execution.portfolio_risk import DAILY_LOSS_LIMIT
    import vibe.trading_bot.utils.datetime_utils as datetime_utils
    risk = admitted_manager(tmp_path)
    now = datetime.now(ZoneInfo("America/New_York"))
    monkeypatch.setattr(datetime_utils, "get_market_now", lambda scheduler: now)
    orchestrator = SimpleNamespace(
        market_scheduler=object(),
        exchange=SimpleNamespace(
            get_account=AsyncMock(return_value=account(broker_equity=13000)),
            get_fx_quote=AsyncMock(return_value=quote(1.6)),
        ),
        trade_executor=SimpleNamespace(cancel_all_pending_entries=AsyncMock(return_value=[])),
        _flatten_all_positions=AsyncMock(return_value=[]), _ib_upstream_error=None,
        _report_dependency_failure=AsyncMock(), logger=logging.getLogger(__name__),
        config=SimpleNamespace(notifications=SimpleNamespace(discord_webhook_url=None)),
    )
    assert await TradingOrchestrator._evaluate_account_risk_limits(orchestrator, risk) is None
    assert risk.halted_reason == DAILY_LOSS_LIMIT
    orchestrator.trade_executor.cancel_all_pending_entries.assert_awaited_once()
    orchestrator._flatten_all_positions.assert_awaited_once_with(DAILY_LOSS_LIMIT)
    assert risk.last_equity_evidence["equity"] == 8125
    restored = PortfolioRiskManager(
        risk.config, risk.position_sizer, state_path=risk.state_path, account_base_currency="CAD",
        expected_account_id="DU1", observed_cad_acceptance=risk.observed_cad_acceptance,
    )
    restored.begin_session(risk.session_date)
    assert restored.halted_reason == DAILY_LOSS_LIMIT
    assert restored.last_equity_evidence == risk.last_equity_evidence


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["expiry", "stale_fx", "quantity", "write"])
@pytest.mark.parametrize("kind", ["normal", "bracket", "oca"])
async def test_admission_change_or_evidence_failure_before_transmit_sends_nothing(tmp_path, failure, kind):
    accepted = acceptance()
    proof = replace(valuation(), observed_cad_acceptance=accepted)
    broker = InteractiveBrokersAPI(
        account_id="DU1", account_base_currency="CAD", execution_db_path=str(tmp_path / "ib.db"),
        observed_cad_acceptance=accepted, entry_guard=PaperGuard(),
    )
    broker.ib = SimpleNamespace(
        isConnected=lambda: True, managedAccounts=lambda: ["DU1"], placeOrder=AsyncMock(),
        client=SimpleNamespace(getReqId=iter(range(101, 110)).__next__),
    )
    async def qualify(symbol):
        if failure == "expiry":
            broker.observed_cad_acceptance = replace(accepted, expires_at=datetime.now(timezone.utc))
        elif failure == "stale_fx":
            proof_dict["fx"]["market_timestamp"] = (datetime.now(timezone.utc) - timedelta(seconds=6)).isoformat()
        elif failure == "quantity":
            sizing["quantity"] = 2
        return object()
    broker.qualify_contract = qualify
    proof_dict = proof.to_dict()
    sizing = {"quantity": 1, "risk_currency": "USD"}
    if failure == "write":
        def fail(payload):
            raise OSError("synthetic evidence write failure")
        broker.execution_store.upsert_submitted_order = fail
    with pytest.raises((ValueError, OSError)):
        entry = BrokerOrder(
            "QQQ", "buy", 1, order_role="entry", risk_valuation=proof_dict, sizing_evidence=sizing,
        )
        if kind == "normal":
            await broker.submit_order(entry)
        else:
            stop = BrokerOrder("QQQ", "sell", 1, "stop", stop_price=98, order_role="protective_stop")
            pairs = [(entry, stop)]
            if kind == "oca":
                pairs.append((replace(entry, side="sell"), replace(stop, side="buy")))
            await broker.submit_oca_brackets(pairs)
    broker.ib.placeOrder.assert_not_called()
    broker.validate_risk_valuation(BrokerOrder("QQQ", "sell", 1, order_role="protective_stop"))


@pytest.mark.asyncio
async def test_completed_request_never_reuses_cache_or_another_request_rows(tmp_path, monkeypatch):
    broker = InteractiveBrokersAPI(
        account_id="DU1", account_base_currency="CAD", execution_db_path=str(tmp_path / "ib.db"),
    )
    wrapper = broker.ib.wrapper
    wrapper.acctSummary[("DU1", "AvailableFunds", "BASE")] = SimpleNamespace(
        account="DU1", tag="AvailableFunds", currency="BASE", value="999999",
    )
    monkeypatch.setattr(broker.ib.client, "getReqId", lambda: 42)
    cancelled = []
    monkeypatch.setattr(broker.ib.client, "cancelAccountSummary", cancelled.append)
    def respond(req_id, group, tags):
        wrapper.accountSummary(41, "DU1", "AvailableFunds", "999999", "BASE")
        wrapper.accountSummary(req_id, "DU1", "NetLiquidation", "13000", "BASE")
        wrapper.accountSummary(req_id, "All", "AvailableFunds", "999999", "BASE")
        wrapper.accountSummaryEnd(req_id)
    monkeypatch.setattr(broker.ib.client, "reqAccountSummary", respond)
    broker._request_account_pnl = AsyncMock(return_value=(0, 0))
    state = await InteractiveBrokersExecutionEngine(broker).get_account()
    assert state.broker_equity == 13000
    assert state.available_funds is None
    assert cancelled == [42]
    with pytest.raises(ValueError, match="AvailableFunds"):
        manager().available_funds(state, valuation())
    assert wrapper.accountSummary.__self__ is wrapper


@pytest.mark.asyncio
@pytest.mark.parametrize("rows", [
    [("BASE", "13000"), ("CAD", "14000")],
    [("BASE", "13000"), ("BASE", "14000")],
])
async def test_conflicting_account_totals_never_select_first(tmp_path, rows):
    broker = InteractiveBrokersAPI(
        account_id="DU1", account_base_currency="CAD", execution_db_path=str(tmp_path / "ib.db"),
    )
    broker._request_account_summary = AsyncMock(return_value=[
        SimpleNamespace(account="DU1", tag="NetLiquidation", currency=currency, value=value)
        for currency, value in rows
    ])
    with pytest.raises(RuntimeError, match="Conflicting"):
        await broker.get_account_info()


@pytest.mark.parametrize("funds,quantity", [(450, 3), (449.999, 2), (-450, 0), (0, 0)])
def test_real_caps_use_authoritative_funds_including_liabilities(tmp_path, funds, quantity):
    risk = admitted_manager(tmp_path)
    proof = replace(valuation(), observed_cad_acceptance=risk.observed_cad_acceptance)
    current = account(
        broker_equity=13000, available_funds=funds, cash_balances={"CAD": -500, "USD": 9000},
        timestamp=proof.decision_at,
    )
    assert risk.current_equity(current, proof) == 8666.666666666666
    assert risk.size_entry(
        entry_price=100, stop_price=98, current_equity=8666.666666666666, positions={},
        broker_available_funds=risk.available_funds(current, proof), valuation=proof,
    ).quantity == quantity


def test_actual_caps_count_open_positions_and_oca_reservation_without_double_discount(tmp_path):
    risk = admitted_manager(tmp_path)
    proof = replace(valuation(), observed_cad_acceptance=risk.observed_cad_acceptance)
    held = {"QQQ": Position(
        symbol="QQQ", side="long", quantity=50, entry_price=100, current_price=100, instrument_currency="USD",
    )}
    pending = [PendingExposure("MSFT", 20, 100, "oca"), PendingExposure("MSFT", 15, 100, "oca")]
    result = risk.size_entry(
        entry_price=100, stop_price=98, current_equity=7100, positions=held,
        pending_entries=pending, valuation=proof,
    )
    assert result.headroom == 100 and result.quantity == 1
    assert risk.pre_trade_check("AMZN", "buy", 1, 100, 7100, held, pending, valuation=proof).passed
    assert not risk.pre_trade_check("AMZN", "buy", 1, 100, 7099.99, held, pending, valuation=proof).passed
    # Once exposure is present it is counted as actual, not discounted by a pending OCA maximum.
    held["MSFT"] = Position(
        symbol="MSFT", side="short", quantity=20, entry_price=100, current_price=100, instrument_currency="USD",
    )
    held["TSLA"] = Position(
        symbol="TSLA", side="long", quantity=15, entry_price=100, current_price=100, instrument_currency="USD",
    )
    result = risk.size_entry(
        entry_price=100, stop_price=98, current_equity=8500, positions=held, valuation=proof,
    )
    assert result.headroom == 0 and result.quantity == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("owned,broker_quantity", [(False, 3), (True, 4), (True, 3)])
async def test_close_checks_existing_native_journal_before_touching_exposure(tmp_path, owned, broker_quantity):
    from vibe.trading_bot.brokers.base import BrokerPosition, BrokerQuote
    from vibe.trading_bot.execution.trade_executor import TradeExecutor
    from vibe.trading_bot.execution.order_manager import OrderManager
    risk = admitted_manager(tmp_path)
    broker = InteractiveBrokersAPI(
        account_id="DU1", client_id=201, account_base_currency="CAD",
        execution_db_path=str(tmp_path / "ib.db"), observed_cad_acceptance=risk.observed_cad_acceptance,
    )
    now = datetime.now(timezone.utc)
    metadata = {
        "order_identity": "sl:owned" if owned else "legacy:unknown",
        "account_id": "DU1", "client_id": 201, "symbol": "QQQ", "side": "buy",
        "broker_order_id": "101",
        "order_role": "entry",
        "risk_valuation": replace(valuation(), observed_cad_acceptance=risk.observed_cad_acceptance).to_dict(),
    }
    if owned:
        broker.execution_store.upsert_submitted_order(metadata)
    broker.execution_store.upsert_execution({
        "execution_id": "synthetic-owned", "broker_order_id": "101",
        "permanent_order_id": "201", "account_id": "DU1", "symbol": "QQQ",
        "side": "buy", "quantity": 3, "price": 100, "filled_at": now,
        "trade_currency": "USD", "commission": 0, "commission_currency": "USD",
        "order_metadata": metadata,
    })
    exchange = InteractiveBrokersExecutionEngine(broker)
    position = Position(symbol="QQQ", side="long", quantity=broker_quantity, entry_price=100, current_price=100)
    broker.get_positions = AsyncMock(return_value=[
        BrokerPosition("QQQ", broker_quantity, 100, market_price=100, instrument_currency="USD"),
    ])
    executor = TradeExecutor(exchange, OrderManager(exchange), risk.position_sizer, risk)
    if owned and broker_quantity == 3:
        broker.assert_observed_cad_position_owned(position)
        broker.qualify_contract = AsyncMock(return_value=object())
        broker.get_market_data = AsyncMock(side_effect=lambda *args, **kwargs: BrokerQuote(
            "QQQ", 99.99, 100.01, 100, 100, datetime.now(timezone.utc),
        ))
        broker.wait_for_fill = AsyncMock(side_effect=TimeoutError)
        placed = []
        def place(contract, order):
            order.orderId = 102
            placed.append(order)
            return SimpleNamespace(order=order)
        broker.ib = SimpleNamespace(
            isConnected=lambda: True, managedAccounts=lambda: ["DU1"], placeOrder=place,
        )
        result = await executor._close_position("QQQ", exit_reason="daily_loss_limit")
        assert result.order_id and executor.has_pending_close("QQQ")
        assert len(placed) == 1 and placed[0].action == "SELL" and placed[0].totalQuantity == 3
    else:
        executor._active_protective["QQQ"] = "untouched-stop"
        result = await executor._close_position("QQQ", exit_reason="daily_loss_limit")
        assert not result.success and ("owned" in result.reason or "inherited" in result.reason)
        assert executor._active_protective == {"QQQ": "untouched-stop"}
        assert broker.execution_store.list_submitted_orders() == ([broker.execution_store.get_submitted_order(order_identity="sl:owned")] if owned else [])


def test_config_acceptance_is_not_live_or_another_account_authority():
    from vibe.trading_bot.config.settings import BrokerSettings
    accepted = acceptance()
    base = dict(observed_cad_acceptance=accepted, ib_account_id="DU1", ib_account_base_currency="CAD")
    assert BrokerSettings(**base).observed_cad_acceptance == accepted
    for changed in ({"mode": "live"}, {"ib_account_id": "U1"}, {"ib_account_base_currency": "USD"}):
        with pytest.raises(ValueError):
            BrokerSettings(**{**base, **changed})


@pytest.mark.asyncio
@pytest.mark.parametrize("reads,replacement,unprotected", [
    ([3, 4, 4, 4], None, False),
    ([3, 3, 4, 4], 3, True),
    ([3, 3, 4, 3], 3, False),
    ([3, 3, 2, 2], None, True),
    ([3, 3, -3, -3], None, True),
])
async def test_cad_close_ownership_races_preserve_or_safely_restore_protection(
    tmp_path, reads, replacement, unprotected,
):
    from vibe.common.models import Order, OrderStatus
    from vibe.trading_bot.brokers.base import BrokerPosition
    from vibe.trading_bot.execution.order_manager import OrderManager
    from vibe.trading_bot.execution.trade_executor import TradeExecutor
    risk = admitted_manager(tmp_path)
    broker = InteractiveBrokersAPI(
        account_id="DU1", client_id=201, account_base_currency="CAD",
        execution_db_path=str(tmp_path / "ib.db"), observed_cad_acceptance=risk.observed_cad_acceptance,
    )
    metadata = {
        "order_identity": "sl:owned", "account_id": "DU1", "client_id": 201,
        "symbol": "QQQ", "side": "buy", "broker_order_id": "101",
        "order_role": "entry", "oca_group": "owned-oca",
        "risk_valuation": replace(valuation(), observed_cad_acceptance=risk.observed_cad_acceptance).to_dict(),
    }
    broker.execution_store.upsert_submitted_order(metadata)
    broker.execution_store.upsert_execution({
        "execution_id": "owned-fill", "broker_order_id": "101", "permanent_order_id": "201",
        "account_id": "DU1", "symbol": "QQQ", "side": "buy", "quantity": 3,
        "price": 100, "filled_at": datetime.now(timezone.utc), "trade_currency": "USD",
        "commission": 0, "commission_currency": "USD", "order_metadata": metadata,
    })
    positions = iter(reads)
    broker.get_positions = AsyncMock(side_effect=lambda: [
        BrokerPosition("QQQ", next(positions), 100, market_price=100, instrument_currency="USD"),
    ])
    cancelled = []
    async def cancel(order_id):
        cancelled.append(order_id)
        return True
    broker.cancel_order = AsyncMock(side_effect=cancel)
    broker.get_order_status = AsyncMock(return_value={"status": "Cancelled", "filled": 0})
    broker.order_status_snapshot = lambda order_id: "Cancelled" if cancelled else "Submitted"
    broker.qualify_contract = AsyncMock(return_value=object())
    placed = []
    def place(contract, order):
        order.orderId = 202
        placed.append(order)
        return SimpleNamespace(order=order)
    broker.ib = SimpleNamespace(
        isConnected=lambda: True, managedAccounts=lambda: ["DU1"], placeOrder=place,
    )
    exchange = InteractiveBrokersExecutionEngine(broker)
    exchange._orders["sl:old-stop"] = Order(
        order_id="sl:old-stop", symbol="QQQ", side="sell", quantity=3, price=98,
        stop_price=98, order_type="stop", order_role="protective_stop", status=OrderStatus.SUBMITTED,
    )
    exchange._api_order_ids["sl:old-stop"] = "102"
    executor = TradeExecutor(exchange, OrderManager(exchange), risk.position_sizer, risk)
    executor._activate_protective("QQQ", "sl:old-stop")
    alerts = []
    async def alert(title, message):
        alerts.append((title, message))
    executor.on_alert = alert
    result = await executor._close_position("QQQ", exit_reason="daily_loss_limit")
    assert not result.success and not executor.has_pending_close("QQQ")
    if reads[1] == 4:
        assert cancelled == [] and placed == []
        assert executor.protective_stop_order_id("QQQ") == "sl:old-stop"
    else:
        assert cancelled == ["102"]
        if replacement is None:
            assert placed == [] and not executor.has_protective_stop("QQQ")
        else:
            assert len(placed) == 1
            assert placed[0].orderType == "STP" and placed[0].action == "SELL"
            assert placed[0].totalQuantity == replacement
            assert executor.has_protective_stop("QQQ")
    assert [title for title, _ in alerts] == (["Position unprotected"] if unprotected else [])
    if unprotected:
        assert "Reconcile" in alerts[0][1]
    await executor.order_manager.shutdown()


@pytest.mark.asyncio
async def test_actual_executor_oca_carries_account_fx_policy_and_sizing_to_native_journal(tmp_path):
    from vibe.trading_bot.brokers.base import BrokerQuote
    from vibe.trading_bot.execution.trade_executor import TradeExecutor
    from vibe.trading_bot.execution.order_manager import OrderManager
    risk = admitted_manager(tmp_path)
    broker = InteractiveBrokersAPI(
        account_id="DU1", account_base_currency="CAD", execution_db_path=str(tmp_path / "ib.db"),
        observed_cad_acceptance=risk.observed_cad_acceptance, entry_guard=PaperGuard(),
    )
    rows = [
        SimpleNamespace(account="DU1", tag=tag, currency=currency, value=value)
        for tag, currency, value in [
            ("NetLiquidation", "BASE", "13000"), ("AvailableFunds", "BASE", "450"),
            ("TotalCashValue", "BASE", "13000"), ("CashBalance", "CAD", "4000"),
            ("CashBalance", "USD", "6000"),
        ]
    ]
    broker._request_account_summary = AsyncMock(return_value=rows)
    broker._request_account_pnl = AsyncMock(return_value=(0, 0))
    broker.get_fx_quote = AsyncMock(side_effect=lambda: quote())
    broker.qualify_contract = AsyncMock(return_value=object())
    broker.get_market_data = AsyncMock(side_effect=lambda *args, **kwargs: BrokerQuote(
        "QQQ", 99.99, 100.01, 100, 100, datetime.now(timezone.utc),
    ))
    placed = []
    ids = iter(range(101, 120))
    def place(contract, order):
        stored = broker.execution_store.get_submitted_order(order_identity=order.orderRef)
        if stored["order_role"] == "entry":
            evidence = stored["sizing_evidence"]
            assert evidence["quantity"] == 3
            assert evidence["native_equity"] == {"value": 13000, "currency": "CAD"}
            assert evidence["available_funds"] == {"value": 300, "currency": "USD"}
            assert evidence["cash_balances"] == {"CAD": 4000, "USD": 6000}
            assert evidence["account_market_as_of"] is None
            assert evidence["account_available_at"] <= stored["risk_valuation"]["decision_at"]
            assert stored["risk_valuation"]["observed_cad_acceptance"] == risk.observed_cad_acceptance.to_dict()
        placed.append(order)
        return SimpleNamespace(order=order)
    broker.ib = SimpleNamespace(
        isConnected=lambda: True, managedAccounts=lambda: ["DU1"], placeOrder=place,
        client=SimpleNamespace(getReqId=lambda: next(ids)), portfolio=lambda: [], positions=lambda: [],
    )
    exchange = InteractiveBrokersExecutionEngine(broker)
    executor = TradeExecutor(exchange, OrderManager(exchange), risk.position_sizer, risk)
    result = await executor.place_resting_stop_entries(
        "QQQ", long_level=100, short_level=99, long_stop=99, short_stop=100,
        strategy_name="ORB", cancel_after_seconds=3600,
    )
    assert result.pending and len(placed) == 4
    assert [order.totalQuantity for order in placed] == [3, 3, 3, 3]
    assert len({order.ocaGroup for order in placed[::2]}) == 1


@pytest.mark.skipif(os.name != "posix", reason="Native Linux durable writer/readback required")
def test_accepted_preopen_e0_native_durability_and_expired_recovery(tmp_path, monkeypatch):
    import vibe.trading_bot.execution.portfolio_risk as module
    from vibe.common.ruleset.loader import RuleSetLoader
    now = datetime(2026, 12, 14, 9, 25, tzinfo=ZoneInfo("America/New_York"))
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now
    monkeypatch.setattr(module, "datetime", Clock)
    accepted = ObservedCADAcceptance(
        OBSERVED_CAD_POLICY, "DU1", now.date(), now - timedelta(minutes=5),
        now.replace(hour=16, minute=5),
    )
    ruleset = RuleSetLoader.from_name("orb_resting_stop_paper_5sym")
    def create():
        return PortfolioRiskManager(
            ruleset.portfolio, PositionSizer(risk_pct=ruleset.position_size.value),
            state_path=tmp_path / "native-risk.json", require_durable_state=True,
            account_base_currency="CAD", expected_account_id="DU1", observed_cad_acceptance=accepted,
        )
    proof = SoftwareUSDValuation(
        "CAD", now, FxQuote("USD", "CAD", 1.5, 1.5, now, now, 123),
        observed_cad_acceptance=accepted,
    )
    risk = create()
    risk.record_snapshot(SessionEquitySnapshot(
        now.date(), 8666.666666666666, now, "DU1", equity_currency="USD",
        native_equity=13000, native_equity_currency="CAD",
        risk_valuation=proof.to_dict(), account_available_at=now,
    ))
    original = risk.require_persisted_snapshot(now.date(), "DU1", now.replace(minute=30), now)
    assert risk.entries_blocked_reason() is None
    now = now.replace(hour=16, minute=6)
    restored = create()
    restored.begin_session(now.date())
    restored.verify_durable_state()
    assert restored.snapshot == original
    assert restored.entries_blocked_reason() is not None
    with pytest.raises(ValueError, match="immutable"):
        restored.record_snapshot(replace(original, equity=9999))
