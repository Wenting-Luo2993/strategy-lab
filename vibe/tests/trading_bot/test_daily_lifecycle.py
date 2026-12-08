"""Offline calendar/admission contracts; no broker or cloud login."""

import asyncio
import hashlib
import json
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
import pytest_asyncio

from vibe.trading_bot.brokers.base import BrokerOrder, BrokerShutdownObservation
from vibe.trading_bot.core.daily_lifecycle import (
    DailyFence, EntryGuard, Identity, LifecycleBlocked, SessionManifest, digest,
)
from vibe.common.risk import PositionSizer
from vibe.common.ruleset.models import PortfolioConfig
from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager, SessionEquitySnapshot
from vibe.trading_bot.core.phases.warmup import WarmupOutcome


@pytest.fixture
def calendar():
    document = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic-v1",
        "first_day": "2026-12-04", "last_day": "2026-12-06",
        "sessions": {
            "2026-12-04": {
                "open": "2026-12-04T14:30:00+00:00",
                "close": "2026-12-04T21:00:00+00:00", "early_close": False,
            },
            "2026-12-05": None, "2026-12-06": None,
        },
    }
    return SessionManifest(document, digest(document))


@pytest_asyncio.fixture
async def fixture(calendar, tmp_path, monkeypatch):
    session = calendar.sessions["2026-12-04"]
    identity = Identity(
        session=session.day, vm_id="/subscriptions/synthetic/resourceGroups/paper/providers/Microsoft.Compute/virtualMachines/paper",
        boot_id="synthetic-boot", release_sha="a" * 40, config_sha="b" * 64,
        calendar_sha=calendar.hash, owner_generation=1, image_sha="c" * 64,
    )
    fence = DailyFence(tmp_path / "lifecycle.db")
    now = session.opens - timedelta(hours=1)
    fence.resume(identity, session, now)
    owner = {
        "schema": 1, "armed": False, "paused": False, "owner_vm": identity.vm_id,
        "generation": 1, "release_sha": identity.release_sha,
        "config_sha": identity.config_sha, "calendar_sha": identity.calendar_sha,
        "image_sha": identity.image_sha,
        "admission": {"session": session.day, "mode": "operator_session", "grant_id": "d" * 32},
        "observed_at": now.isoformat(),
    }
    import vibe.trading_bot.brokers.interactive_brokers as broker_module

    client = MagicMock()
    client.isConnected.return_value = True
    client.managedAccounts.return_value = ["DU-SYNTHETIC"]
    client.fills.return_value = []
    for request in ("reqPositionsAsync", "reqAllOpenOrdersAsync", "reqExecutionsAsync"):
        setattr(client, request, AsyncMock(return_value=[]))
    monkeypatch.setattr(broker_module, "IB", lambda: client)
    broker = broker_module.InteractiveBrokersAPI(
        account_id="DU-SYNTHETIC", execution_db_path=str(tmp_path / "executions.db"),
    )
    broker_clock = Mock(wraps=datetime)
    broker_clock.now.return_value = session.opens - timedelta(minutes=2)
    monkeypatch.setattr(broker_module, "datetime", broker_clock)
    observation = await broker.get_fresh_shutdown_observation()
    import vibe.trading_bot.execution.portfolio_risk as risk_module

    def semantic_write(path, raw):
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    monkeypatch.setattr(risk_module, "atomic_write_durable", semantic_write)
    risk = PortfolioRiskManager(
        PortfolioConfig(sizing_equity_basis="session_start"), PositionSizer(risk_pct=.01),
        state_path=tmp_path / "risk.json", require_durable_state=True,
        account_base_currency="USD", expected_account_id="DU-SYNTHETIC",
    )
    risk.record_snapshot(SessionEquitySnapshot(
        session.opens.date(), 10000, session.opens - timedelta(minutes=5),
        "DU-SYNTHETIC", equity_currency="USD",
    ))
    yield SimpleNamespace(
        calendar=calendar, session=session, identity=identity, fence=fence,
        owner=owner, observation=observation, now=now, risk=risk, broker=broker,
    )
    broker.execution_store.close()


def admit(fixture, **overrides):
    now = fixture.session.opens - timedelta(minutes=2)
    fixture.owner["observed_at"] = now.isoformat()
    args = {
        "warmup_outcome": ready_warmup(now), "risk_manager": fixture.risk, "broker": fixture.broker,
        "expected_account_id": "DU-SYNTHETIC", "clock": lambda: now,
    }
    args.update(overrides)
    fixture.fence.admit(
        fixture.identity, fixture.session, fixture.owner,
        fixture.observation, **args,
    )


def ready_warmup(now):
    return WarmupOutcome(
        prepared=True, healthy=True, equity_ready=True, observed_at=now,
        entry_ready=True, entry_blocked_reason=None, exit_management_ready=True,
    )


@pytest.mark.parametrize("winter,opens,closes", [
    (True, "2026-03-06T14:30:00+00:00", "2026-03-06T21:00:00+00:00"),
    (False, "2026-03-09T13:30:00+00:00", "2026-03-09T20:00:00+00:00"),
])
def test_dst_is_exchange_local_not_fixed_utc(winter, opens, closes):
    day = opens[:10]
    document = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic",
        "first_day": day, "last_day": day,
        "sessions": {day: {"open": opens, "close": closes, "early_close": False}},
    }
    manifest = SessionManifest(document, digest(document))
    manifest.sessions[day].check_resume_window(datetime.fromisoformat(opens) - timedelta(hours=1))


def test_closed_days_and_stale_calendar_are_distinct(calendar):
    assert calendar.session_at(datetime(2026, 12, 5, 18, tzinfo=timezone.utc)) is None
    with pytest.raises(LifecycleBlocked, match="stale"):
        calendar.session_at(datetime(2026, 12, 7, 18, tzinfo=timezone.utc))


def test_full_day_only_calendar_and_hash_fences():
    day = "2026-11-27"
    document = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic",
        "first_day": day, "last_day": day,
        "sessions": {day: {"open": day + "T14:30:00+00:00", "close": day + "T18:00:00+00:00", "early_close": True}},
    }
    manifest = SessionManifest(document, digest(document))
    with pytest.raises(LifecycleBlocked, match="full-day"):
        manifest.sessions[day].check_resume_window(datetime(2026, 11, 27, 13, 30, tzinfo=timezone.utc))
    with pytest.raises(LifecycleBlocked, match="calendar"):
        SessionManifest(document, "f" * 64)
    document["sessions"][day]["early_close"] = False
    with pytest.raises(LifecycleBlocked, match="boundaries"):
        SessionManifest(document, digest(document))


@pytest.mark.parametrize("offset", [-61, -15, 0, 60])
def test_missed_boot_never_late_starts(fixture, offset):
    with pytest.raises(LifecycleBlocked, match="boot window"):
        fixture.session.check_resume_window(fixture.session.opens + timedelta(minutes=offset))


def test_duplicate_resume_idempotent_but_reboot_cannot_reset_day(fixture):
    fixture.fence.resume(fixture.identity, fixture.session, fixture.now)
    with pytest.raises(LifecycleBlocked, match="reopened"):
        fixture.fence.resume(
            replace(fixture.identity, boot_id="different-boot"), fixture.session, fixture.now,
        )
    admit(fixture)
    with pytest.raises(LifecycleBlocked, match="reopened"):
        fixture.fence.resume(fixture.identity, fixture.session, fixture.now)


@pytest.mark.parametrize("field", ["warmup_outcome", "risk_manager", "broker"])
def test_failed_readiness_never_admits(fixture, field):
    with pytest.raises(LifecycleBlocked, match="admission evidence"):
        admit(fixture, **{field: False})


def test_wrong_account_never_admits(fixture):
    with pytest.raises(LifecycleBlocked, match="admission evidence"):
        admit(fixture, expected_account_id="DU-OTHER")


def test_inherited_broker_held_entry_prevents_new_session_admission(fixture):
    now = fixture.session.opens - timedelta(minutes=2)
    fixture.owner["observed_at"] = now.isoformat()
    with pytest.raises(LifecycleBlocked, match="admission evidence"):
        fixture.fence.admit(
            fixture.identity, fixture.session, fixture.owner,
            replace(fixture.observation, observed_at=now, working_orders=1),
            warmup_outcome=ready_warmup(now), risk_manager=fixture.risk, broker=fixture.broker,
            expected_account_id="DU-SYNTHETIC", clock=lambda: now,
        )


def test_entry_closure_survives_reopen_and_does_not_reset_risk(fixture):
    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()
    fixture.fence.assert_entry(fixture.identity, fixture.session, now, fixture.owner)
    fixture.fence.close_entries(fixture.identity, now, "shutdown")
    reopened = DailyFence(fixture.fence.path)
    with pytest.raises(LifecycleBlocked, match="durably fenced"):
        reopened.assert_entry(fixture.identity, fixture.session, now, fixture.owner)
    with pytest.raises(LifecycleBlocked, match="already used"):
        admit(fixture)


def test_verified_admission_evidence_is_retained_when_entries_are_fenced(fixture):
    admit(fixture)
    with fixture.fence.transaction() as connection:
        original = connection.execute(
            "SELECT evidence_json FROM daily_lifecycle WHERE session=?", (fixture.session.day,),
        ).fetchone()["evidence_json"]
    evidence = json.loads(original)
    assert evidence["journal_sha"] == fixture.broker.execution_store.durable_fingerprint()
    assert set(evidence) == {"schema", "snapshot_sha", "broker_sha", "journal_sha", "warmup_sha"}
    assert "DU-SYNTHETIC" not in original
    fixture.fence.close_entries(fixture.identity, fixture.session.closes, "shutdown")
    with DailyFence(fixture.fence.path).transaction() as connection:
        assert connection.execute(
            "SELECT evidence_json FROM daily_lifecycle WHERE session=?", (fixture.session.day,),
        ).fetchone()["evidence_json"] == original


def test_previous_session_admission_cannot_authorize_another_full_day(fixture):
    admit(fixture)
    next_session = replace(
        fixture.session, day="2026-12-07",
        opens=fixture.session.opens + timedelta(days=3),
        closes=fixture.session.closes + timedelta(days=3),
    )
    now = next_session.opens + timedelta(minutes=1)
    fixture.owner["observed_at"] = now.isoformat()
    with pytest.raises(LifecycleBlocked, match="session/cutoff"):
        fixture.fence.assert_entry(fixture.identity, next_session, now, fixture.owner)


@pytest.mark.parametrize("field,value", [
    ("schema", True), ("generation", True), ("image_sha", None), ("image_sha", "e" * 64),
])
def test_boolean_cannot_impersonate_schema_or_owner_generation(fixture, field, value):
    fixture.owner[field] = value
    with pytest.raises(LifecycleBlocked, match="identity"):
        admit(fixture)


@pytest.mark.parametrize("field", ["warmup_outcome", "risk_manager", "broker"])
def test_truthy_failure_status_is_not_successful_admission_evidence(fixture, field):
    with pytest.raises(LifecycleBlocked, match="admission evidence"):
        admit(fixture, **{field: "failed"})


@pytest.mark.parametrize("failure", [
    "prepared", "healthy", "equity_ready", "entry_ready", "exit_management_ready",
    "entry_blocked_reason", "stale", "future", "naive",
])
def test_structured_warmup_failure_or_stale_outcome_cannot_admit(fixture, failure):
    now = fixture.session.opens - timedelta(minutes=2)
    outcome = ready_warmup(now)
    if failure == "entry_blocked_reason":
        outcome = replace(outcome, entry_blocked_reason="synthetic_block")
    elif failure in {"stale", "future", "naive"}:
        observed_at = (
            now - timedelta(seconds=6) if failure == "stale"
            else now + timedelta(seconds=1) if failure == "future" else now.replace(tzinfo=None)
        )
        outcome = replace(outcome, observed_at=observed_at)
    else:
        outcome = replace(outcome, **{failure: False})
    with pytest.raises(LifecycleBlocked):
        admit(fixture, warmup_outcome=outcome)


@pytest.mark.parametrize("failure", [
    "copied", "connection_changed", "uncommitted", "weak_sync", "journal_readfail",
    "event_after_risk", "journal_after_risk",
])
def test_admission_requires_own_fresh_broker_and_actual_durable_journal(fixture, monkeypatch, failure):
    if failure == "copied":
        fixture.observation = replace(fixture.observation)
    elif failure == "connection_changed":
        fixture.broker._handle_ib_disconnect()
    elif failure == "uncommitted":
        fixture.broker.execution_store._connection().execute("BEGIN")
    elif failure == "weak_sync":
        fixture.broker.execution_store._connection().execute("PRAGMA synchronous=OFF")
    elif failure == "journal_readfail":
        def failed_readback():
            raise OSError("synthetic journal failure")
        monkeypatch.setattr(fixture.broker.execution_store, "durable_fingerprint", failed_readback)
    else:
        original = fixture.risk.require_persisted_snapshot

        def changed_after_risk(*args):
            snapshot = original(*args)
            if failure == "event_after_risk":
                fixture.broker._record_broker_event()
            else:
                connection = fixture.broker.execution_store._connection()
                connection.execute(
                    """INSERT INTO ib_executions
                       (execution_id, broker_order_id, symbol, side, quantity, price, filled_at,
                        created_at, updated_at) VALUES ('synthetic', '1', 'QQQ', 'buy', 1, 100,
                        '2026-12-04T14:28:00+00:00', 'synthetic', 'synthetic')"""
                )
                connection.commit()
            return snapshot
        monkeypatch.setattr(fixture.risk, "require_persisted_snapshot", changed_after_risk)
    with pytest.raises(LifecycleBlocked, match="broker/journal admission evidence"):
        admit(fixture)
    now = fixture.session.opens + timedelta(seconds=1)
    fixture.owner["observed_at"] = now.isoformat()
    with pytest.raises(LifecycleBlocked, match="durably fenced"):
        fixture.fence.assert_entry(fixture.identity, fixture.session, now, fixture.owner)


@pytest.mark.parametrize("failure", ["boolean", "readback", "missing", "non_durable", "cad_observed"])
def test_verified_storage_and_commissioned_risk_are_not_boolean_admission_proxies(fixture, failure):
    risk = fixture.risk
    if failure == "boolean":
        risk = True
    elif failure == "readback":
        data = json.loads(risk.state_path.read_text())
        risk.state_path.write_text(json.dumps({**data, "equity": 11000}))
    elif failure == "missing":
        risk.snapshot = None
    elif failure == "non_durable":
        risk.require_durable_state = False
    else:
        from vibe.common.risk.valuation import FxQuote, SoftwareUSDValuation
        taken_at = risk.snapshot.taken_at
        proof = SoftwareUSDValuation(
            "CAD", taken_at, FxQuote("USD", "CAD", 1.5, 1.5, taken_at, taken_at, 123),
        )
        risk.account_base_currency = "CAD"
        risk.record_snapshot(replace(
            risk.snapshot, native_equity=15000, native_equity_currency="CAD",
            risk_valuation=proof.to_dict(), account_available_at=taken_at,
        ))
    with pytest.raises(LifecycleBlocked, match="admission evidence"):
        admit(fixture, risk_manager=risk)
    now = fixture.session.opens + timedelta(seconds=1)
    fixture.owner["observed_at"] = now.isoformat()
    with pytest.raises(LifecycleBlocked, match="durably fenced"):
        fixture.fence.assert_entry(fixture.identity, fixture.session, now, fixture.owner)


@pytest.mark.parametrize("failure", ["broker_expired", "market_open", "risk_halt", "risk_read_delay"])
def test_admission_rechecks_time_and_durable_risk_after_lock_wait(fixture, monkeypatch, failure):
    from contextlib import contextmanager

    clock = [fixture.session.opens - timedelta(minutes=2)]
    original = fixture.fence.transaction

    @contextmanager
    def delayed_transaction():
        if failure == "risk_halt":
            fixture.risk.halt("synthetic_concurrent_halt")
        elif failure != "risk_read_delay":
            clock[0] += timedelta(seconds=6 if failure == "broker_expired" else 121)
        with original() as connection:
            yield connection

    with monkeypatch.context() as scoped:
        scoped.setattr(fixture.fence, "transaction", delayed_transaction)
        if failure == "risk_read_delay":
            original_verify = fixture.risk.verify_durable_state

            def delayed_readback():
                original_verify()
                clock[0] += timedelta(seconds=6)

            scoped.setattr(fixture.risk, "verify_durable_state", delayed_readback)
        with pytest.raises(LifecycleBlocked):
            admit(fixture, clock=lambda: clock[0])
    now = fixture.session.opens + timedelta(seconds=1)
    fixture.owner["observed_at"] = now.isoformat()
    with pytest.raises(LifecycleBlocked, match="durably fenced"):
        fixture.fence.assert_entry(fixture.identity, fixture.session, now, fixture.owner)

@pytest.mark.asyncio
async def test_lock_wait_crossing_cutoff_is_not_authorized_by_pre_wait_clock(fixture, monkeypatch):
    from contextlib import contextmanager

    admit(fixture)
    clock = [fixture.session.closes - timedelta(hours=1, seconds=1)]
    fixture.owner["observed_at"] = clock[0].isoformat()
    original = fixture.fence.transaction

    @contextmanager
    def delayed_transaction():
        clock[0] += timedelta(seconds=2)
        with original() as connection:
            yield connection

    async def read_owner():
        return fixture.owner

    guard = EntryGuard(fixture.fence, fixture.identity, fixture.calendar, read_owner, lambda: clock[0])
    order = BrokerOrder("QQQ", "buy", 1, order_role="entry")
    await guard(order)
    monkeypatch.setattr(fixture.fence, "transaction", delayed_transaction)
    with pytest.raises(LifecycleBlocked, match="session/cutoff"):
        with guard.submission_scope(order):
            pytest.fail("A pre-lock timestamp authorized a late transmission")


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["paused", "unarmed", "owner", "generation", "release", "expired", "outage"])
async def test_every_new_entry_requires_current_cloud_owner(fixture, failure):
    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()
    owner = dict(fixture.owner)
    if failure == "paused":
        owner["paused"] = True
    elif failure == "unarmed":
        owner.pop("admission")
    elif failure == "owner":
        owner["owner_vm"] = "other"
    elif failure == "generation":
        owner["generation"] = 2
    elif failure == "release":
        owner["release_sha"] = "d" * 40
    elif failure == "expired":
        owner["observed_at"] = (now - timedelta(seconds=61)).isoformat()

    async def read_owner():
        if failure == "outage":
            raise ConnectionError("Synthetic owner service outage")
        return owner

    guard = EntryGuard(fixture.fence, fixture.identity, fixture.calendar, read_owner, lambda: now)
    with pytest.raises((LifecycleBlocked, ConnectionError)):
        await guard(BrokerOrder("QQQ", "buy", 1, order_role="entry"))
    # Owner failure must not remove the existing approved exposure-management path.
    await guard(BrokerOrder("QQQ", "sell", 1, order_role="exit"))
    await guard(BrokerOrder("QQQ", "sell", 1, "stop", stop_price=99, order_role="protective_stop"))


@pytest.mark.parametrize("armed", [False, True])
def test_scheduled_admission_requires_separate_schedule_arming(fixture, armed):
    fixture.owner["admission"]["mode"] = "scheduled"
    fixture.owner["armed"] = armed
    if armed:
        admit(fixture)
    else:
        with pytest.raises(LifecycleBlocked, match="session-scoped"):
            admit(fixture)


@pytest.mark.parametrize("field,value", [
    ("session", "2026-12-07"), ("mode", "implicit"), ("grant_id", ""),
])
def test_missing_or_other_day_manual_grant_never_authorizes_entries(fixture, field, value):
    fixture.owner["admission"][field] = value
    with pytest.raises(LifecycleBlocked, match="session-scoped"):
        admit(fixture)


@pytest.mark.asyncio
async def test_exit_metadata_cannot_bypass_an_explicit_opening_order_fence(fixture):
    async def unavailable_owner():
        pytest.fail("Conflicting metadata must be rejected before cloud lookup")

    guard = EntryGuard(
        fixture.fence, fixture.identity, fixture.calendar, unavailable_owner,
        lambda: fixture.session.opens + timedelta(minutes=1),
    )
    with pytest.raises(LifecycleBlocked, match="conflicting exit"):
        await guard(BrokerOrder("QQQ", "buy", 1, order_role="entry", exit_reason="synthetic"))


@pytest.mark.asyncio
async def test_fencing_after_owner_read_before_api_call_is_rechecked(fixture):
    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()

    async def owner():
        return fixture.owner

    guard = EntryGuard(fixture.fence, fixture.identity, fixture.calendar, owner, lambda: now)
    order = BrokerOrder("QQQ", "buy", 1, order_role="entry")
    await guard(order)
    fixture.fence.close_entries(fixture.identity, now, "late-fence")
    with pytest.raises(LifecycleBlocked, match="durably fenced"):
        with guard.submission_scope(order):
            pytest.fail("A fenced order reached transmission scope")


@pytest.mark.asyncio
async def test_submission_scope_serializes_external_fencing(fixture):
    import threading

    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()

    async def owner():
        return fixture.owner

    guard = EntryGuard(fixture.fence, fixture.identity, fixture.calendar, owner, lambda: now)
    order = BrokerOrder("QQQ", "buy", 1, order_role="entry")
    await guard(order)
    started = threading.Event()
    finished = threading.Event()
    errors = []

    def fence():
        started.set()
        try:
            fixture.fence.close_entries(fixture.identity, now, "concurrent")
        except Exception as exc:
            errors.append(exc)
        finally:
            finished.set()

    with guard.submission_scope(order):
        thread = threading.Thread(target=fence)
        thread.start()
        assert started.wait(1)
        assert not finished.wait(0.05)
    thread.join(timeout=2)
    assert finished.is_set() and not errors
    with pytest.raises(LifecycleBlocked):
        guard.assert_current(order)


@pytest.mark.asyncio
@pytest.mark.parametrize("brackets", [False, True])
async def test_real_broker_adapter_rechecks_fence_after_async_qualification(
    fixture, monkeypatch, tmp_path, brackets,
):
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as ib_module

    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()

    async def owner():
        return fixture.owner

    guard = EntryGuard(fixture.fence, fixture.identity, fixture.calendar, owner, lambda: now)
    monkeypatch.setattr(ib_module, "IB", AccountBoundIB)
    broker = ib_module.InteractiveBrokersAPI(
        account_id="DU-SYNTHETIC", execution_db_path=str(tmp_path / "broker.db"),
        entry_guard=guard,
    )

    async def qualify(symbol):
        fixture.fence.close_entries(fixture.identity, now, "qualification-race")
        return object()

    monkeypatch.setattr(broker, "qualify_contract", qualify)
    entry = BrokerOrder("QQQ", "buy", 1, order_role="entry")
    with pytest.raises(LifecycleBlocked, match="durably fenced"):
        if brackets:
            await broker.submit_oca_brackets([
                (entry, BrokerOrder("QQQ", "sell", 1, "stop", stop_price=99, order_role="protective_stop")),
            ])
        else:
            await broker.submit_order(entry)
    assert broker.ib.placed == []
    assert broker.execution_store.list_submitted_orders() == []


@pytest.mark.asyncio
async def test_real_adapter_rechecks_cutoff_after_durable_pretransmission_write(
    fixture, monkeypatch, tmp_path,
):
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as ib_module

    admit(fixture)
    clock = [fixture.session.closes - timedelta(hours=1, seconds=1)]
    fixture.owner["observed_at"] = clock[0].isoformat()

    async def owner():
        return fixture.owner

    guard = EntryGuard(fixture.fence, fixture.identity, fixture.calendar, owner, lambda: clock[0])
    monkeypatch.setattr(ib_module, "IB", AccountBoundIB)
    broker = ib_module.InteractiveBrokersAPI(
        account_id="DU-SYNTHETIC", execution_db_path=str(tmp_path / "broker.db"),
        entry_guard=guard,
    )
    prepare = broker._prepare_order_identity

    def slow_durable_write(order, ib_order, submitted_at):
        result = prepare(order, ib_order, submitted_at)
        clock[0] += timedelta(seconds=2)
        return result

    monkeypatch.setattr(broker, "_prepare_order_identity", slow_durable_write)
    with pytest.raises(LifecycleBlocked, match="session/cutoff"):
        await broker.submit_order(BrokerOrder("QQQ", "buy", 1, order_role="entry"), qualified_contract=object())
    assert broker.ib.placed == []
    # Preserve the attempted submission journal; never silently reset attempts.
    assert len(broker.execution_store.list_submitted_orders()) == 1


@pytest.mark.asyncio
async def test_real_adapter_fence_wait_is_off_loop_and_delivered_event_can_block_send(
    fixture, monkeypatch, tmp_path,
):
    import threading
    from contextlib import contextmanager
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as ib_module

    admit(fixture)
    clock = [fixture.session.closes - timedelta(hours=1, seconds=1)]
    fixture.owner["observed_at"] = clock[0].isoformat()
    entered, release = threading.Event(), threading.Event()
    loop_thread = threading.get_ident()
    original = fixture.fence.entry_scope
    calls = []

    @contextmanager
    def delayed_scope(*args, **kwargs):
        calls.append(threading.get_ident())
        assert calls[-1] != loop_thread
        if len(calls) == 2:
            entered.set()
            assert release.wait(2)
        with original(*args, **kwargs):
            yield

    monkeypatch.setattr(fixture.fence, "entry_scope", delayed_scope)
    guard = EntryGuard(
        fixture.fence, fixture.identity, fixture.calendar, AsyncMock(return_value=fixture.owner),
        lambda: clock[0],
    )
    monkeypatch.setattr(ib_module, "IB", AccountBoundIB)
    broker = ib_module.InteractiveBrokersAPI(
        account_id="DU-SYNTHETIC", execution_db_path=str(tmp_path / "broker.db"), entry_guard=guard,
    )
    submitting = asyncio.create_task(broker.submit_order(
        BrokerOrder("QQQ", "buy", 1, order_role="entry"), qualified_contract=object(),
    ))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        delivered = asyncio.get_running_loop().create_future()

        def event():
            clock[0] += timedelta(seconds=2)
            delivered.set_result(None)

        asyncio.get_running_loop().call_soon(event)
        await asyncio.wait_for(delivered, 1)
        assert broker.ib.placed == []
    finally:
        release.set()
    with pytest.raises(LifecycleBlocked, match="session/cutoff"):
        await submitting
    assert broker.ib.placed == []
    assert broker.execution_store.list_submitted_orders() == []
    await guard.drain_fence_work()


@pytest.mark.asyncio
async def test_async_reservation_holds_cross_process_fence_until_scope_exit(fixture):
    import threading

    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()
    guard = EntryGuard(
        fixture.fence, fixture.identity, fixture.calendar,
        AsyncMock(return_value=fixture.owner), lambda: now,
    )
    order = BrokerOrder("QQQ", "buy", 1, order_role="entry")
    await guard(order)
    entered, finished = threading.Event(), threading.Event()

    def close():
        entered.set()
        fixture.fence.close_entries(fixture.identity, now, "concurrent")
        finished.set()

    async with guard.async_submission_scope([order]) as recheck:
        closing = asyncio.create_task(asyncio.to_thread(close))
        assert await asyncio.to_thread(entered.wait, 1)
        await asyncio.sleep(0.02)
        assert not finished.is_set()
        recheck()
    await asyncio.wait_for(closing, 2)
    assert finished.is_set()
    with pytest.raises(LifecycleBlocked, match="durably fenced"):
        await guard(order)


@pytest.mark.asyncio
async def test_cancelled_reservation_never_enters_late_or_leaves_a_held_lock(fixture, monkeypatch):
    import threading
    from contextlib import contextmanager

    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()
    guard = EntryGuard(
        fixture.fence, fixture.identity, fixture.calendar,
        AsyncMock(return_value=fixture.owner), lambda: now,
    )
    order = BrokerOrder("QQQ", "buy", 1, order_role="entry")
    await guard(order)
    entered, release = threading.Event(), threading.Event()
    original = fixture.fence.entry_scope
    sent = []

    @contextmanager
    def delayed(*args, **kwargs):
        entered.set()
        assert release.wait(2)
        with original(*args, **kwargs):
            yield

    monkeypatch.setattr(fixture.fence, "entry_scope", delayed)

    async def send():
        async with guard.async_submission_scope([order]):
            sent.append(True)

    caller = asyncio.create_task(send())
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        caller.cancel()
    finally:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await caller
    await guard.drain_fence_work()
    assert sent == [] and not guard._scope_mutex.locked()
    fixture.fence.close_entries(fixture.identity, now, "after-cancel")


@pytest.mark.asyncio
async def test_terminal_entry_close_durably_fences_without_removing_exit_path(fixture):
    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()
    read_owner = AsyncMock(return_value=fixture.owner)
    guard = EntryGuard(fixture.fence, fixture.identity, fixture.calendar, read_owner, lambda: now)
    entry = BrokerOrder("QQQ", "buy", 1, order_role="entry")
    await guard(entry)
    await guard.close_entries("shutdown")
    with pytest.raises(LifecycleBlocked, match="terminally closed"):
        await guard(entry)
    protective = BrokerOrder("QQQ", "sell", 1, "stop", stop_price=99, order_role="protective_stop")
    await guard(protective)
    async with guard.async_submission_scope([protective]) as recheck:
        assert recheck is None
    assert read_owner.await_count == 1
    with pytest.raises(LifecycleBlocked, match="durably fenced"):
        fixture.fence.assert_entry(fixture.identity, fixture.session, now, fixture.owner)
    await guard.drain_fence_work()


@pytest.mark.asyncio
async def test_real_oca_all_legs_remain_atomic_after_off_loop_reservation(fixture, monkeypatch, tmp_path):
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as ib_module

    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()
    guard = EntryGuard(
        fixture.fence, fixture.identity, fixture.calendar,
        AsyncMock(return_value=fixture.owner), lambda: now,
    )
    monkeypatch.setattr(ib_module, "IB", AccountBoundIB)
    broker = ib_module.InteractiveBrokersAPI(
        account_id="DU-SYNTHETIC", execution_db_path=str(tmp_path / "broker.db"), entry_guard=guard,
    )
    place = broker.ib.placeOrder
    delivered = []

    def checked_place(contract, order):
        assert delivered == []
        result = place(contract, order)
        asyncio.get_running_loop().call_soon(delivered.append, order.orderId)
        return result

    monkeypatch.setattr(broker.ib, "placeOrder", checked_place)
    pairs = [
        (BrokerOrder("QQQ", side, 1, "stop", stop_price=101, order_role="entry", oca_group="synthetic"),
         BrokerOrder("QQQ", "sell" if side == "buy" else "buy", 1, "stop",
                     stop_price=99, order_role="protective_stop"))
        for side in ("buy", "sell")
    ]
    ids = await broker.submit_oca_brackets(pairs, qualified_contract=object())
    assert len(ids) == 2 and len(delivered) == 4
    assert len(broker.execution_store.list_submitted_orders()) == 4
    assert [order.transmit for order in broker.ib.placed] == [False, True, False, True]
    await guard.drain_fence_work()


@pytest.mark.asyncio
async def test_inherited_reservation_context_cannot_authorize_after_worker_releases(fixture):
    admit(fixture)
    now = fixture.session.opens + timedelta(minutes=6)
    fixture.owner["observed_at"] = now.isoformat()
    guard = EntryGuard(
        fixture.fence, fixture.identity, fixture.calendar,
        AsyncMock(return_value=fixture.owner), lambda: now,
    )
    order = BrokerOrder("QQQ", "buy", 1, order_role="entry")
    await guard(order)
    release = asyncio.Event()

    async def inherited():
        await release.wait()
        guard.assert_current(order)

    async with guard.async_submission_scope([order]):
        child = asyncio.create_task(inherited())
    release.set()
    with pytest.raises(LifecycleBlocked, match="no longer held"):
        await child


def test_inherited_daily_fence_identity_cannot_rebind(tmp_path):
    path = tmp_path / "fence.db"
    original = DailyFence(path)
    identity = original._file_identity
    displaced = path.with_suffix(".old")
    path.rename(displaced)
    body = displaced.read_bytes()
    path.write_bytes(body)
    with pytest.raises(LifecycleBlocked, match="replaced after binding"):
        DailyFence(path, identity)
    assert path.read_bytes() == body


def test_deleted_bound_daily_fence_never_creates_a_replacement(tmp_path):
    path = tmp_path / "fence.db"
    fence = DailyFence(path)
    path.unlink()
    with pytest.raises(FileNotFoundError):
        with fence.transaction():
            pytest.fail("A deleted daily fence cannot authorize a transaction")
    assert not path.exists()


@pytest.mark.skipif(os.name != "posix", reason="Native connect-window replacement")
def test_daily_fence_connect_window_replacement_rejects_valid_clone(tmp_path, monkeypatch):
    import sqlite3
    from vibe.trading_bot.core import daily_lifecycle as module

    path = tmp_path / "fence.db"
    fence = DailyFence(path)
    bound = fence._file_identity
    clone = path.with_suffix(".clone")
    clone.write_bytes(path.read_bytes())
    connect = sqlite3.connect
    opened = []

    def replace_in_window(*args, **kwargs):
        path.rename(path.with_suffix(".old"))
        clone.replace(path)
        candidate = connect(*args, **kwargs)
        opened.append(candidate)
        return candidate

    monkeypatch.setattr(module.sqlite3, "connect", replace_in_window)
    with pytest.raises(LifecycleBlocked, match="connection opening"):
        with fence.transaction():
            pytest.fail("A cloned replacement cannot reset daily state")
    assert fence._file_identity == bound
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0].execute("SELECT 1")


def test_daily_fence_disposes_held_native_cursor_and_seals_lexical_writers(tmp_path):
    from contextlib import closing
    import sqlite3

    fence = DailyFence(tmp_path / "fence.db")
    with closing(sqlite3.connect(fence.path)) as connection:
        assert connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        connection.execute("CREATE TABLE probe(value INTEGER)")
        connection.executemany("INSERT INTO probe VALUES (?)", [(1,), (2,), (3,)])
        connection.commit()
    with fence.transaction() as original:
        held = original.execute("SELECT value FROM probe")
        assert held.fetchone()[0] == 1
    assert original._owner_closed
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        held.fetchone()
    fence.seal_and_close(1)
    fence.assert_connections_closed()
    with closing(sqlite3.connect(fence.path)) as observer:
        assert observer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
        assert observer.execute("SELECT value FROM probe ORDER BY value").fetchall() == [(1,), (2,), (3,)]
    assert fence.retained_inventory()["tables"]["probe"]["row_count"] == 3
    with pytest.raises(RuntimeError, match="terminally sealed"):
        with fence.transaction():
            pytest.fail("Closed source evidence cannot reopen a fence writer")


def test_daily_fence_refuses_foreign_thread_disposal_until_original_writer_joins(tmp_path):
    import threading

    fence = DailyFence(tmp_path / "fence.db")
    started, release = threading.Event(), threading.Event()
    failures = []

    def writer():
        try:
            with fence.transaction() as connection:
                connection.execute("CREATE TABLE probe(value INTEGER)")
                connection.execute("INSERT INTO probe VALUES (1)")
                started.set()
                assert release.wait(2)
        except BaseException as exc:
            failures.append(exc)

    worker = threading.Thread(target=writer)
    worker.start()
    try:
        assert started.wait(2)
        with pytest.raises(RuntimeError, match="thread-affine"):
            fence.seal_and_close(1)
        with pytest.raises(RuntimeError, match="unverified"):
            fence.assert_connections_closed()
    finally:
        release.set()
        worker.join(2)
    assert not worker.is_alive() and not failures
    fence.seal_and_close(1)
    assert fence.retained_inventory()["tables"]["probe"]["row_count"] == 1
