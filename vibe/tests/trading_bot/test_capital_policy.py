"""Synthetic money, scope and replay expectations, never broker account exports."""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
import pytest_asyncio
from pydantic import ValidationError

from vibe.common.models.account_evidence import AccountEvidence, AccountMetric, money
from vibe.common.risk.capital_policy import CapitalPolicy, CapitalAllocation
from vibe.common.risk.capital_sleeve import sleeve_equity
from vibe.common.risk.valuation import FxQuote
from vibe.trading_bot.brokers.account_updates import OwnedAccountUpdates
from vibe.trading_bot.config.settings import BrokerSettings


NOW = datetime(2026, 12, 14, 14, 25, tzinfo=timezone.utc)


def fx():
    return FxQuote("CAD", "USD", .75, .75, NOW, NOW, 123)


def evidence(**changes):
    rows = [
        ("NetLiquidationByCurrency", "USD", "60000"),
        ("NetLiquidationByCurrency", "CAD", "20000"),
        ("CashBalance", "USD", "60000"), ("CashBalance", "CAD", "20000"),
    ]
    return AccountEvidence(**{
        "account_id": "DU-SYNTHETIC", "base_currency": "CAD", "generation": 2,
        "download_started_at": NOW - timedelta(seconds=2), "download_completed_at": NOW,
        "account_ready": True, "metrics": tuple(AccountMetric(
            tag=tag, currency=currency, value=value, received_at=NOW,
        ) for tag, currency, value in rows), **changes,
    })


def allocation(profile="cad_equity"):
    policy = CapitalPolicy(enabled=True, profile=profile)
    selected = {"account_total": "75000", "usd_equity": "60000", "cad_equity": "15000"}[profile]
    return CapitalAllocation(
        policy=policy, account_id="DU-SYNTHETIC", taken_at=NOW,
        whole_e0_usd="75000", allocated_e0_usd=selected, source=evidence(),
        fx=fx().to_dict(), initial_cash_usd="60000", initial_cash_cad="20000",
    )


@pytest.mark.parametrize("profile,expected", [
    ("account_total", "75000"), ("usd_equity", "60000"), ("cad_equity", "15000"),
])
@pytest.mark.parametrize("funding", ["broker_available_funds", "settled_usd_cash"])
def test_policy_matrix_separates_equity_origin_from_funding(profile, expected, funding):
    policy = CapitalPolicy(enabled=True, profile=profile, funding=funding)
    assert policy.select(
        whole_usd=money("75000"), evidence=evidence(), account_id="DU-SYNTHETIC",
        generation=2, now=NOW, fx=fx(),
    ) == Decimal(expected)
    if funding == "settled_usd_cash":
        with pytest.raises(ValueError, match="finite maximum debit"):
            policy.require_entry_contract()
    else:
        policy.require_entry_contract()


def test_missing_currency_cash_only_disables_dependent_sleeves_not_whole_total_accounting():
    raw = allocation("account_total").model_dump(mode="json")
    raw["source"]["metrics"] = []
    raw["initial_cash_usd"] = raw["initial_cash_cad"] = None
    original = CapitalAllocation.model_validate(raw)
    assert original.allocated_e0_usd == 75000 and original.initial_cash_usd is None
    with pytest.raises(ValueError, match="Known original"):
        sleeve_equity(original, [], {}, money("0"), money("0"))
    raw["policy"]["fraction"] = ".5"
    raw["allocated_e0_usd"] = "37500"
    with pytest.raises(ValueError, match="cash capability"):
        CapitalAllocation.model_validate(raw)


@pytest.mark.parametrize("changes", [
    {"profile": "cad_equity"}, {"profile": "usd_equity"}, {"fraction": ".5"},
    {"funding": "settled_usd_cash"}, {"enabled": True, "fraction": "NaN"},
    {"enabled": True, "fraction": 0}, {"enabled": True, "fraction": "1.1"},
    {"enabled": True, "profile": "USD"}, {"enabled": True, "funding": "auto_convert"},
])
def test_invalid_or_disabled_but_selected_policy_is_never_ignored(changes):
    with pytest.raises(ValidationError):
        CapitalPolicy(**changes)


@pytest.mark.parametrize("value", ["nan", "Infinity", "-Infinity", "1.7976931348623157E308", True, None, "invalid"])
def test_invalid_unset_and_nonfinite_money_is_not_zero(value):
    with pytest.raises((ValueError, ArithmeticError)):
        money(value)


def test_zero_and_signed_currency_liabilities_preserved():
    assert money("0") == 0 and money("-123.45") == Decimal("-123.45")
    metric = AccountMetric(tag="CashBalance", currency="USD", value="-10", received_at=NOW)
    assert metric.value == -10
    with pytest.raises(ValueError, match="nonpositive"):
        CapitalPolicy(enabled=True, profile="cad_equity").select(
            whole_usd=money("60000"), evidence=evidence(metrics=(
                AccountMetric(tag="NetLiquidationByCurrency", currency="CAD", value=0, received_at=NOW),
                AccountMetric(tag="NetLiquidationByCurrency", currency="USD", value=60000, received_at=NOW),
            )), account_id="DU-SYNTHETIC", generation=2, now=NOW, fx=fx(),
        )


@pytest.mark.parametrize("fault", ["scope", "generation", "ready", "future", "missing", "coverage", "stale-fx"])
def test_unqualified_evidence_cannot_select_a_currency_component(fault):
    actual, gen, account, now, quote, total = evidence(), 2, "DU-SYNTHETIC", NOW, fx(), money("75000")
    if fault == "scope":
        account = "DU-OTHER"
    elif fault == "generation":
        gen = 3
    elif fault == "ready":
        actual = evidence(account_ready=False)
    elif fault == "future":
        now -= timedelta(seconds=1)
    elif fault == "missing":
        actual = evidence(metrics=tuple(m for m in evidence().metrics if m.currency != "CAD"))
    elif fault == "coverage":
        total = money("90000")
    elif fault == "stale-fx":
        now += timedelta(seconds=6)
    with pytest.raises(ValueError):
        CapitalPolicy(enabled=True, profile="cad_equity").select(
            whole_usd=total, evidence=actual, account_id=account, generation=gen, now=now, fx=quote,
        )


def test_allocation_roundtrip_binds_source_values_units_and_policy():
    original = allocation()
    assert CapitalAllocation.model_validate_json(original.model_dump_json()) == original
    corrupt = original.model_dump(mode="json")
    corrupt["allocated_e0_usd"] = "75000"
    with pytest.raises(ValueError, match="retained source"):
        CapitalAllocation.model_validate(corrupt)


def fill(**changes):
    return {
        "symbol": "QQQ", "side": "buy", "quantity": "10", "price": "100",
        "instrument_currency": "USD", "commission": "1", "commission_currency": "USD", **changes,
    }


def test_cad_origin_survives_usd_stock_purchase_and_does_not_double_count_cash():
    assert sleeve_equity(
        allocation(), [fill()], {"QQQ": (money("10"), money("101"))},
        money("58999"), money("20000"),
    ) == Decimal("15009")
    # Partial fill, exit, corrected execution price and late fee are replayed
    # from the complete corrected journal, not incrementally credited twice.
    assert sleeve_equity(
        allocation(), [fill(price="99", commission="2"), fill(side="sell", quantity="4", price="110")],
        {"QQQ": (money("6"), money("105"))}, money("59447"), money("20000"),
    ) == Decimal("15077")


@pytest.mark.parametrize("fault", ["fee", "fee-currency", "manual-flow", "foreign-flow", "position", "mark", "asset"])
def test_sleeve_fails_closed_on_unknown_fees_flows_and_exposure(fault):
    fills, holdings, usd, cad = [fill()], {"QQQ": (money("10"), money("101"))}, money("58999"), money("20000")
    if fault == "fee":
        fills[0]["commission"] = None
    elif fault == "fee-currency":
        fills[0]["commission_currency"] = "CAD"
    elif fault == "manual-flow":
        usd += 500
    elif fault == "foreign-flow":
        cad += 100
    elif fault == "position":
        holdings["QQQ"] = (money("11"), money("101"))
    elif fault == "mark":
        holdings["QQQ"] = (money("10"), money("0"))
    elif fault == "asset":
        fills[0]["symbol"] = "UNKNOWN"
    with pytest.raises(ValueError):
        sleeve_equity(allocation(), fills, holdings, usd, cad)


def test_owned_download_does_not_use_base_duplicates_or_sum_cumulative_settlement():
    owner = OwnedAccountUpdates("DU-SYNTHETIC", "CAD", 2)
    owner.value("CashBalance", "999999", "BASE", "DU-SYNTHETIC")
    owner.value("CashBalance", "999999", "USD", "DU-OTHER")
    owner.value("CashBalance", "-50", "USD", "DU-SYNTHETIC")
    owner.value("SettledCashByDate", "20261214:8000;20261215:10000", "USD", "DU-SYNTHETIC")
    owner.value("accountReady", "true", "", "DU-SYNTHETIC")
    owner.end("DU-SYNTHETIC")
    actual = owner.snapshot()
    assert actual.metric("CashBalance", "USD").value == -50
    assert actual.settled_on("USD", NOW.date()) == 8000
    assert all(m.broker_mark_at is None for m in actual.metrics)
    with pytest.raises(ValueError):
        actual.settled_on("USD", NOW.date() - timedelta(days=1))


@pytest.mark.parametrize("fault", ["incomplete", "ready-missing", "conflict", "nonfinite", "currency", "schedule"])
def test_download_capability_failures_do_not_fabricate_values(fault):
    owner = OwnedAccountUpdates("DU-SYNTHETIC", "CAD", 2)
    if fault != "ready-missing":
        owner.value("AccountReady", "true", "", "DU-SYNTHETIC")
    owner.value("CashBalance", "100", "USD", "DU-SYNTHETIC")
    if fault == "conflict":
        owner.value("CashBalance", "200", "USD", "DU-SYNTHETIC")
    elif fault == "nonfinite":
        owner.value("CashBalance", "nan", "USD", "DU-SYNTHETIC")
    elif fault == "currency":
        owner.value("CashBalance", "100", "EUR", "DU-SYNTHETIC")
    elif fault == "schedule":
        owner.value("SettledCashByDate", "bad", "USD", "DU-SYNTHETIC")
    if fault != "incomplete":
        owner.end("DU-SYNTHETIC")
    with pytest.raises(ValueError):
        owner.snapshot()


def test_settings_bind_policy_and_reject_live_and_model_scopes():
    kwargs = dict(
        _env_file=None, broker_type="interactive_brokers", ib_account_id="DU-SYNTHETIC",
        ib_account_base_currency="CAD", capital_policy_v2_enabled=True, capital_profile="cad_equity",
    )
    assert BrokerSettings(**kwargs).capital_policy.profile == "cad_equity"
    for changed in ({"mode": "live"}, {"ib_model_code": "model"}, {"ib_currency": "CAD"}):
        with pytest.raises(ValueError):
            BrokerSettings(**{**kwargs, **changed})


@pytest.fixture
def live_allocation():
    raw = allocation().model_dump(mode="json")
    now = datetime.now(timezone.utc)
    raw["taken_at"] = now.isoformat()
    raw["source"].update(
        base_currency="USD", generation=0, download_started_at=(now - timedelta(seconds=1)).isoformat(),
        download_completed_at=now.isoformat(),
    )
    for metric in raw["source"]["metrics"]:
        metric["received_at"] = now.isoformat()
    raw["fx"].update(market_timestamp=now.isoformat(), received_at=now.isoformat())
    return CapitalAllocation.model_validate(raw)


@pytest_asyncio.fixture
async def capital_broker(tmp_path, live_allocation):
    from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI

    api = InteractiveBrokersAPI(
        account_id="DU-SYNTHETIC", account_base_currency="USD",
        execution_db_path=str(tmp_path / "executions.db"), capital_policy=live_allocation.policy,
    )
    api.ib = SimpleNamespace(
        positions=lambda *args: [], portfolio=lambda *args: [], openTrades=lambda: [],
    )
    api._account_updates = OwnedAccountUpdates("DU-SYNTHETIC", "USD", 0)
    for metric in live_allocation.source.metrics:
        api._account_updates.value(metric.tag, str(metric.value), metric.currency, "DU-SYNTHETIC")
    api._account_updates.value("AccountReady", "true", "", "DU-SYNTHETIC")
    api._account_updates.end("DU-SYNTHETIC")
    api.bind_capital_allocation(live_allocation, initial=False)
    yield api
    api.execution_store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [None, "generation", "policy", "flow", "ready", "quantity", "exhausted"])
async def test_final_native_boundary_rechecks_current_policy_scope_cash_and_all_reservations(
    capital_broker, live_allocation, fault,
):
    from dataclasses import replace
    from vibe.trading_bot.brokers.base import BrokerOrder
    from vibe.common.risk.valuation import SoftwareUSDValuation

    api, allocation = capital_broker, live_allocation
    evidence = await api.capital_entry_evidence(allocation)
    sizing = {
        **evidence, "quantity": 10, "capital_policy_sha": allocation.policy.sha,
        "capital_allocation": allocation.model_dump(mode="json"),
    }
    order = BrokerOrder(
        "QQQ", "buy", 10, "stop", stop_price=100, expected_price=100,
        order_role="entry", sizing_evidence=sizing,
        risk_valuation=SoftwareUSDValuation("USD", datetime.now(timezone.utc)).to_dict(),
    )
    if fault == "generation":
        api._connection_generation += 1
    elif fault == "policy":
        sizing["capital_policy_sha"] = "0" * 64
    elif fault == "flow":
        api._account_updates.value("CashBalance", "61000", "USD", "DU-SYNTHETIC")
    elif fault == "ready":
        api._account_updates.value("AccountReady", "false", "", "DU-SYNTHETIC")
    elif fault == "quantity":
        order = replace(order, quantity=11)
    elif fault == "exhausted":
        # All OCA legs reserve independently; prepared/uncertain sends retain
        # reservations across restart, until an actual durable terminal ACK.
        for index in range(2):
            api.execution_store.upsert_submitted_order({
                "broker_order_id": str(index + 1), "order_identity": "sl:" + str(index),
                "account_id": api.account_id, "client_id": api.client_id,
                "symbol": "MSFT", "side": "buy", "quantity": 75, "stop_price": 100,
                "order_type": "stop", "order_role": "entry", "status": "submitted",
                "submitted_at": allocation.taken_at.isoformat(),
            })
    if fault is None:
        api.validate_risk_valuation(order)
    else:
        with pytest.raises(ValueError):
            api.validate_risk_valuation(order)
    # Data/policy loss must never disable owned protective orders.
    api.validate_risk_valuation(replace(order, order_role="protective_stop"))


@pytest.mark.asyncio
async def test_owning_callbacks_fence_generation_readiness_and_terminal_writer_closure(capital_broker):
    from unittest.mock import Mock
    from vibe.trading_bot.brokers.interactive_brokers import IBProducersClosed

    api = capital_broker
    api.ib.wrapper = SimpleNamespace(updateAccountValue=Mock(), accountDownloadEnd=Mock())
    api._begin_account_evidence()
    value, end = api.ib.wrapper.updateAccountValue, api.ib.wrapper.accountDownloadEnd
    value("CashBalance", "100", "USD", "DU-OTHER")
    value("AccountReady", "true", "", api.account_id)
    with pytest.raises(ValueError):
        api._account_updates.snapshot()
    end(api.account_id)
    assert api._account_updates.snapshot().metrics == ()
    value("AccountReady", "false", "", api.account_id)
    with pytest.raises(ValueError):
        api._account_updates.snapshot().require_current(api.account_id, 0, datetime.now(timezone.utc))
    api._connection_generation += 1
    api._begin_account_evidence()
    assert api.ib.wrapper.updateAccountValue is value
    with pytest.raises(ValueError):
        api._account_updates.snapshot()
    api._events_closed = True
    with pytest.raises(IBProducersClosed):
        value("CashBalance", "100", "USD", api.account_id)


@pytest.mark.asyncio
async def test_last_transmission_boundary_rejects_changed_account_after_durable_reservation(
    capital_broker, live_allocation, monkeypatch,
):
    from unittest.mock import Mock
    from vibe.common.risk.valuation import SoftwareUSDValuation
    from vibe.trading_bot.brokers.base import BrokerOrder

    api, allocation = capital_broker, live_allocation
    api.ib.isConnected = lambda: True
    api.ib.managedAccounts = lambda: [api.account_id]
    api.ib.placeOrder = Mock(side_effect=AssertionError("No native send allowed"))
    sizing = {
        **await api.capital_entry_evidence(allocation), "quantity": 10,
        "capital_policy_sha": allocation.policy.sha,
        "capital_allocation": allocation.model_dump(mode="json"),
    }
    order = BrokerOrder(
        "QQQ", "buy", 10, "stop", stop_price=100, expected_price=100,
        order_role="entry", sizing_evidence=sizing,
        risk_valuation=SoftwareUSDValuation("USD", datetime.now(timezone.utc)).to_dict(),
    )
    prepare = api._prepare_order_identity

    def account_changed(*args):
        prepared = prepare(*args)
        api._broker_event_sequence += 1
        return prepared

    monkeypatch.setattr(api, "_prepare_order_identity", account_changed)
    with pytest.raises(ValueError, match="Current policy-bound"):
        await api.submit_order(order, qualified_contract=SimpleNamespace())
    api.ib.placeOrder.assert_not_called()
    retained = api.execution_store.list_submitted_orders(order_role="entry")
    assert len(retained) == 1 and retained[0]["order_identity"].startswith("sl:")


@pytest.mark.asyncio
async def test_durable_journal_partial_fill_correction_late_fee_and_restart_do_not_rebase(
    capital_broker, live_allocation,
):
    api, allocation = capital_broker, live_allocation
    identity = "sl:synthetic-entry"
    api.execution_store.upsert_submitted_order({
        "broker_order_id": "1", "order_identity": identity, "account_id": api.account_id,
        "client_id": api.client_id, "symbol": "QQQ", "side": "buy", "quantity": 10,
        "order_role": "entry", "status": "submitted", "submitted_at": allocation.taken_at.isoformat(),
        "sizing_evidence": {"capital_allocation": allocation.model_dump(mode="json")},
    })
    original = {
        "execution_id": "aaaa.bbbb.01.01", "broker_order_id": "1", "account_id": api.account_id,
        "symbol": "QQQ", "side": "buy", "quantity": 2, "price": 100,
        "filled_at": allocation.taken_at.isoformat(), "trade_currency": "USD",
        "commission": None, "commission_currency": None,
        "order_metadata": {"order_identity": identity},
    }
    api.execution_store.upsert_execution(original)
    contract = SimpleNamespace(symbol="QQQ", secType="STK", currency="USD")
    api.ib.positions = lambda *args: [SimpleNamespace(contract=contract, position=2)]
    api.ib.portfolio = lambda *args: [SimpleNamespace(
        account=api.account_id, contract=contract, position=2, marketPrice=102,
    )]
    with pytest.raises(ValueError, match="commissions"):
        api.capital_sleeve_equity(allocation)
    api.execution_store.upsert_execution({**original, "commission": 1, "commission_currency": "USD"})
    api._account_updates.value("CashBalance", "59799", "USD", api.account_id)
    assert api.capital_sleeve_equity(allocation) == Decimal("15003")
    api.execution_store.upsert_execution({
        **original, "execution_id": "aaaa.bbbb.01.02", "price": 99,
        "commission": 2, "commission_currency": "USD",
    })
    api._account_updates.value("CashBalance", "59800", "USD", api.account_id)
    assert api.capital_sleeve_equity(allocation) == Decimal("15004")
    # Reload exactly the retained allocation; changing CAD current equity
    # does not change the original source allocation or credit USD cash.
    api.bind_capital_allocation(CapitalAllocation.model_validate_json(allocation.model_dump_json()), initial=False)
    api._account_updates.value("NetLiquidationByCurrency", "0", "CAD", api.account_id)
    assert api.capital_sleeve_equity(allocation) == Decimal("15004")


@pytest.mark.skipif(os.name != "posix", reason="Native retained risk file flush and restart")
@pytest.mark.asyncio
async def test_native_allocation_restart_policy_mismatch_and_whole_account_loss_are_independent(tmp_path):
    from vibe.common.risk import PositionSizer
    from vibe.common.ruleset.models import PortfolioConfig
    from vibe.common.risk.valuation import SoftwareUSDValuation
    from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager, SessionEquitySnapshot

    raw = allocation().model_dump(mode="json")
    raw["source"]["base_currency"] = "USD"
    original = CapitalAllocation.model_validate(raw)
    path = tmp_path / "session-risk.json"
    config = PortfolioConfig(
        sizing_equity_basis="session_start", max_symbol_exposure_pct=.2, max_gross_leverage=1,
        max_open_positions=5, daily_loss_limit_pct=.03,
    )

    def manager(policy):
        return PortfolioRiskManager(
            config, PositionSizer(risk_pct=.01), state_path=path, require_durable_state=True,
            account_base_currency="USD", expected_account_id=original.account_id, capital_policy=policy,
        )

    first = manager(original.policy)
    first.record_snapshot(SessionEquitySnapshot(
        session_date=NOW.date(), equity=75000, taken_at=NOW, account_id=original.account_id,
        equity_currency="USD", native_equity=75000, native_equity_currency="USD",
        risk_valuation=SoftwareUSDValuation("USD", NOW).to_dict(), account_available_at=NOW,
        capital_allocation=original.model_dump(mode="json"),
    ))
    await first.close_state_source(1)
    before = path.read_bytes()
    restarted = manager(original.policy)
    restarted.begin_session(NOW.date())
    assert restarted._allocation() == original
    assert restarted.session_equity == 75000 and restarted.sizing_equity(74000) == 15000
    assert restarted.check_daily_loss(74000, "USD").triggered is False
    assert restarted.check_daily_loss(72750, "USD").triggered is True
    assert restarted.entries_blocked_reason() is None
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator

    status = TradingOrchestrator.get_status(SimpleNamespace(
        _running=False, portfolio_risk_manager=restarted,
        market_scheduler=SimpleNamespace(is_market_open=lambda: False),
        health_monitor=SimpleNamespace(get_status_summary=lambda: {}),
    ))["portfolio_risk"]
    assert status["session_equity"] == 75000
    assert money(status["capital_policy"]["allocated_session_equity_usd"]) == 15000
    assert status["capital_policy"]["funding_headroom"] is None
    assert status["capital_policy"]["no_borrowing_guarantee"] is False
    await restarted.close_state_source(1)
    changed = manager(CapitalPolicy(enabled=True, profile="usd_equity"))
    changed.begin_session(NOW.date())
    assert "new-session requalification" in changed.entries_blocked_reason()
    assert changed.session_equity == 75000
    assert path.read_bytes() == before
    await changed.close_state_source(1)
