"""Whole-account USD risk, retained native CAD totals, and decision-time FX."""

from dataclasses import replace
import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from vibe.common.models import AccountState, Position
from vibe.common.risk import PositionSizer
from vibe.common.risk.portfolio_sizing import PendingExposure
from vibe.common.risk.valuation import (
    OBSERVED_USD_ADMISSION_UNCOMMISSIONED, AccountBaseValuation, SoftwareUSDValuation, FxQuote,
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
        _flatten_all_positions=AsyncMock(), logger=SimpleNamespace(error=lambda *args: None),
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
