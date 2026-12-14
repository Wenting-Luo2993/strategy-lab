"""Account-level risk management (``portfolio:`` rulesets), stage 1.

Covers the cross-symbol position cap (regression for SimpleRiskManager only
seeing the current symbol), the equity-headroom rule with long + short +
pending exposure, the daily loss limit and its reset at the next session, and
blocking entries when the warm-up equity snapshot fails.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date, datetime
import hashlib
import json
import os
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from unittest.mock import AsyncMock, Mock

import pytest

from vibe.common.models import Position
from vibe.common.risk import PositionSizer
from vibe.common.risk.portfolio_sizing import (
    OpenExposure,
    PendingExposure,
    equity_headroom,
    reserved_pending_notional,
)
from vibe.common.ruleset.models import PortfolioConfig
from vibe.trading_bot.config.settings import AppSettings
from vibe.trading_bot.core.market_schedulers import MockMarketScheduler
from vibe.trading_bot.core.orchestrator import TradingOrchestrator
from vibe.trading_bot.core.phases.warmup import WarmupPhaseManager
from vibe.trading_bot.exchange.mock_exchange import MockExchange
from vibe.trading_bot.execution.order_manager import OrderManager
from vibe.trading_bot.execution.portfolio_risk import (
    DAILY_LOSS_LIMIT,
    NET_LIQUIDATION_UNAVAILABLE,
    RISK_EVALUATION_FAILED,
    RISK_STATE_UNAVAILABLE,
    SNAPSHOT_FAILED,
    SNAPSHOT_MISSING,
    PortfolioRiskManager,
    SessionEquitySnapshot,
)
from vibe.trading_bot.core.durable_files import DurableFileError
from vibe.trading_bot.execution.trade_executor import (
    EntryOrderIntent,
    ExecutionResult,
    SimpleRiskManager,
    TradeExecutor,
)
from vibe.trading_bot.notifications.formatter import DiscordNotificationFormatter
from vibe.trading_bot.notifications.payloads import RiskAlertPayload

ET = ZoneInfo("America/New_York")
SESSION = date(2026, 7, 20)


def _config(**overrides) -> PortfolioConfig:
    values = dict(
        sizing_equity_basis="session_start",
        max_symbol_exposure_pct=0.20,
        max_gross_leverage=1.0,
        max_open_positions=5,
        daily_loss_limit_pct=0.03,
        symbol_priority=[],
    )
    values.update(overrides)
    return PortfolioConfig(**values)


def _manager(state_path=None, **overrides) -> PortfolioRiskManager:
    return PortfolioRiskManager(
        _config(**overrides),
        PositionSizer(risk_pct=0.01),
        state_path=state_path,
    )


def _snapshot(equity: float = 10_000.0, session: date = SESSION) -> SessionEquitySnapshot:
    return SessionEquitySnapshot(
        session_date=session,
        equity=equity,
        taken_at=datetime(session.year, session.month, session.day, 9, 25, tzinfo=ET),
        account_id="DU1",
        equity_currency="USD",
    )


def _position(symbol: str, side: str, qty: float, price: float) -> Position:
    return Position(
        symbol=symbol, side=side, quantity=qty, entry_price=price, current_price=price
    )


async def _executor(manager, capital: float = 10_000.0) -> tuple[TradeExecutor, MockExchange]:
    exchange = MockExchange(
        initial_capital=capital, commission_pct=0.0, partial_fill_probability=0.0
    )
    executor = TradeExecutor(
        exchange=exchange,
        order_manager=OrderManager(exchange=exchange),
        position_sizer=PositionSizer(risk_pct=0.01),
        risk_manager=manager,
    )
    return executor, exchange


# ---------------------------------------------------------------------------
# Exposure arithmetic
# ---------------------------------------------------------------------------

def test_oca_pair_reserves_the_larger_side_once():
    pending = [
        PendingExposure("AAA", 30, 100.0, group="oca-1"),
        PendingExposure("AAA", 40, 90.0, group="oca-1"),
        PendingExposure("BBB", 10, 50.0, group="ord-9"),
    ]
    assert reserved_pending_notional(pending) == pytest.approx(3_600 + 500)


def test_headroom_counts_long_short_and_pending_gross():
    positions = [
        OpenExposure("LONG", 100, 100.0),
        OpenExposure("SHORT", -50, 200.0),
    ]
    pending = [
        PendingExposure("PEND", 30, 100.0, group="oca-1"),
        PendingExposure("PEND", 40, 90.0, group="oca-1"),
    ]
    headroom = equity_headroom(
        current_equity=25_000.0,
        max_gross_leverage=1.0,
        positions=positions,
        pending=pending,
    )
    # A short is gross exposure too: it must not net against the long.
    assert headroom == pytest.approx(25_000 - 10_000 - 10_000 - 3_600)


def test_pre_trade_check_rejects_when_headroom_cannot_fund_one_share():
    manager = _manager()
    manager.record_snapshot(_snapshot(25_000.0))
    positions = {
        "LONG": _position("LONG", "long", 100, 100.0),
        "SHORT": _position("SHORT", "short", 50, 200.0),
    }
    pending = [
        PendingExposure("PEND", 30, 100.0, group="oca-1"),
        PendingExposure("PEND", 40, 90.0, group="oca-1"),
    ]

    blocked = manager.pre_trade_check(
        "NEW", "buy", 1, 1_500.0, 25_000.0, positions, pending_entries=pending
    )
    allowed = manager.pre_trade_check(
        "NEW", "buy", 1, 1_000.0, 25_000.0, positions, pending_entries=pending
    )

    assert not blocked.passed and "headroom" in blocked.reason
    assert allowed.passed


def test_pre_trade_check_ignores_the_entrys_own_oca_group():
    manager = _manager()
    manager.record_snapshot(_snapshot())
    own = [PendingExposure("AAA", 20, 100.0, group="oca-AAA")]

    result = manager.pre_trade_check(
        "AAA", "sell", 1, 99.0, 10_000.0, {}, pending_entries=own,
        exclude_pending_group="oca-AAA",
    )

    assert result.passed


# ---------------------------------------------------------------------------
# Cross-symbol position cap (regression)
# ---------------------------------------------------------------------------

def test_simple_risk_manager_cannot_see_other_symbols():
    """Documents the defect the portfolio manager fixes."""
    simple = SimpleRiskManager(PositionSizer(risk_pct=0.01), max_positions=1)
    # TradeExecutor only ever passes the current symbol's position.
    assert simple.pre_trade_check("BBB", "buy", 1, 100.0, 10_000.0, {}).passed


@pytest.mark.asyncio
async def test_open_position_cap_counts_every_symbol():
    manager = _manager(max_open_positions=1)
    manager.record_snapshot(_snapshot())
    executor, exchange = await _executor(manager)
    await exchange.set_price("AAA", 100.0)
    await exchange.set_price("BBB", 50.0)

    first = await executor.execute_signal("AAA", 1, 100.0, 98.0)
    second = await executor.execute_signal("BBB", 1, 50.0, 49.0)

    assert first.success
    assert not second.success
    assert "maximum positions" in second.reason


@pytest.mark.asyncio
async def test_open_position_cap_counts_pending_entries():
    manager = _manager(max_open_positions=2)
    manager.record_snapshot(_snapshot())
    executor, exchange = await _executor(manager)
    for symbol in ("AAA", "BBB", "CCC"):
        await exchange.set_price(symbol, 100.0)

    await executor.execute_signal("AAA", 1, 100.0, 98.0)
    pending = await executor.execute_signal(
        "BBB",
        1,
        101.0,
        99.0,
        entry_order=EntryOrderIntent(order_type="stop", trigger_price=101.0),
    )
    third = await executor.execute_signal("CCC", 1, 100.0, 99.0)

    assert pending.pending
    assert not third.success
    assert "maximum positions" in third.reason


# ---------------------------------------------------------------------------
# Session snapshot, persistence and blocking
# ---------------------------------------------------------------------------

def test_entries_blocked_until_snapshot_and_snapshot_reused_after_restart(tmp_path):
    path = tmp_path / "session_risk_state.json"
    manager = _manager(state_path=path)
    manager.begin_session(SESSION)
    assert manager.entries_blocked_reason() == SNAPSHOT_MISSING

    manager.record_snapshot(_snapshot(12_345.0))
    assert manager.entries_blocked_reason() is None

    restarted = _manager(state_path=path)
    restored = restarted.begin_session(SESSION)
    assert restored is not None and restored.equity == 12_345.0
    assert restarted.sizing_equity(99_999.0) == 12_345.0


def test_current_basis_does_not_need_a_snapshot():
    manager = _manager(sizing_equity_basis="current", daily_loss_limit_pct=None)
    manager.begin_session(SESSION)
    assert manager.entries_blocked_reason() is None
    assert manager.sizing_equity(8_000.0) == 8_000.0


@pytest.fixture
def durable_manager(tmp_path, monkeypatch):
    import vibe.trading_bot.execution.portfolio_risk as risk_module

    # Windows exercises semantic evidence with an injected writer. The deployment
    # tests run the actual file/directory flushes on Linux instead.
    if os.name != "posix":
        def write(path, raw):
            path.write_bytes(raw)
            return hashlib.sha256(raw).hexdigest()
        monkeypatch.setattr(risk_module, "atomic_write_durable", write)
    return PortfolioRiskManager(
        _config(), PositionSizer(risk_pct=0.01),
        state_path=tmp_path / "session_risk_state.json", require_durable_state=True,
        account_base_currency="USD",
    )


def _require_e0(manager, account="DU1", session=SESSION):
    return manager.require_persisted_snapshot(
        session, account,
        datetime(2026, 7, 20, 9, 30, tzinfo=ET),
        datetime(2026, 7, 20, 9, 26, tzinfo=ET),
    )


@pytest.fixture
def native_bound_risk(tmp_path):
    from contextlib import ExitStack
    from vibe.trading_bot.core import durable_files

    root = tmp_path / "data"
    parent = root / "local"
    parent.mkdir(parents=True)
    path = parent / "session_risk_state.json"
    seed = PortfolioRiskManager(
        _config(), PositionSizer(risk_pct=.01), state_path=path,
        require_durable_state=True, account_base_currency="USD",
    )
    seed.record_snapshot(_snapshot())
    seed.begin_state_source_close()
    with ExitStack() as handles:
        root_descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        handles.callback(os.close, root_descriptor)
        parent_descriptor = os.open("local", os.O_RDONLY | os.O_DIRECTORY, dir_fd=root_descriptor)
        handles.callback(os.close, parent_descriptor)
        root_row, parent_row = os.fstat(root_descriptor), os.fstat(parent_descriptor)
        binding = durable_files.DurableFileBinding(
            path, root, root_descriptor, (root_row.st_dev, root_row.st_ino),
            parent_descriptor, (parent_row.st_dev, parent_row.st_ino),
            durable_files._signature(path.stat()), os.getuid(),
        )
        manager = PortfolioRiskManager(
            _config(), PositionSizer(risk_pct=.01), state_path=path,
            require_durable_state=True, account_base_currency="USD", file_binding=binding,
        )
        manager.begin_session(SESSION)
        yield SimpleNamespace(manager=manager, binding=binding)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native original root/parent risk authority")
@pytest.mark.parametrize("operation", ["readback", "halt", "reload"])
async def test_native_bound_risk_refuses_cross_call_root_substitution_and_retains_history(
    native_bound_risk, tmp_path, operation,
):
    import shutil
    from vibe.trading_bot.core.durable_files import DurableFileError

    manager, binding = native_bound_risk.manager, native_bound_risk.binding
    raw = manager.state_path.read_bytes()
    clone, displaced = tmp_path / "foreign-data", tmp_path / "displaced-data"
    shutil.copytree(binding.root, clone)
    binding.root.rename(displaced)
    clone.rename(binding.root)
    try:
        if operation == "readback":
            with pytest.raises(DurableFileError):
                manager.verify_durable_state()
        elif operation == "halt":
            manager.halt(DAILY_LOSS_LIMIT)
        else:
            manager.begin_session(date(2026, 7, 21))
        assert manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    finally:
        binding.root.rename(clone)
        displaced.rename(binding.root)
    assert manager.state_path.read_bytes() == (clone / "local" / manager.state_path.name).read_bytes() == raw
    with pytest.raises(RuntimeError, match="failed"):
        await manager.close_state_source(1)
    assert os.fstat(binding.root_descriptor).st_ino == binding.root_identity[1]
    assert os.fstat(binding.parent_descriptor).st_ino == binding.parent_identity[1]


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native actual risk recovery signature")
async def test_risk_binding_refuses_constructor_only_directory_authority(native_bound_risk):
    from dataclasses import replace

    manager, binding = native_bound_risk.manager, native_bound_risk.binding
    raw = manager.state_path.read_bytes()
    with pytest.raises(ValueError, match="actual durable risk consumer"):
        PortfolioRiskManager(
            _config(), PositionSizer(risk_pct=.01), state_path=manager.state_path,
            require_durable_state=True, account_base_currency="USD",
            file_binding=replace(binding, initial_signature=None),
        )
    assert manager.state_path.read_bytes() == raw
    await manager.close_state_source(1)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native actual retained risk-file binding")
async def test_native_risk_cannot_replace_and_restore_an_identical_file_binding(native_bound_risk):
    from dataclasses import replace

    manager, binding = native_bound_risk.manager, native_bound_risk.binding
    raw = manager.state_path.read_bytes()
    manager.file_binding = replace(binding)
    with pytest.raises(RuntimeError, match="ownership"):
        manager.halt(DAILY_LOSS_LIMIT)
    manager.file_binding = binding
    with pytest.raises(RuntimeError, match="failed"):
        await manager.close_state_source(1)
    assert manager.state_path.read_bytes() == raw
    assert manager.halted_reason is None


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native rooted risk state and retained closed inventory")
async def test_native_bound_risk_updates_and_inventories_original_file_after_known_writer_join(native_bound_risk):
    manager, binding = native_bound_risk.manager, native_bound_risk.binding
    manager.halt(DAILY_LOSS_LIMIT)
    manager.verify_durable_state()
    raw = manager.state_path.read_bytes()
    await manager.close_state_source(1)
    inventory = manager.retained_state_file_inventory()
    assert inventory == {
        "provenance": "native_bound", "size_bytes": len(raw),
        "content_sha256": hashlib.sha256(raw).hexdigest(),
        "publication_role": "local_only", "projection": "unverified",
    }
    assert manager.state_path.read_bytes() == raw
    assert os.fstat(binding.root_descriptor).st_ino == binding.root_identity[1]
    assert os.fstat(binding.parent_descriptor).st_ino == binding.parent_identity[1]


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native actual initial recovery signature")
async def test_native_risk_initial_load_refuses_valid_state_changed_after_recovery_binding(native_bound_risk):
    manager, binding = native_bound_risk.manager, native_bound_risk.binding
    manager.record_snapshot(_snapshot(12345))
    raw = manager.state_path.read_bytes()
    stale_adoption = PortfolioRiskManager(
        _config(), PositionSizer(risk_pct=.01), state_path=manager.state_path,
        require_durable_state=True, account_base_currency="USD", file_binding=binding,
    )
    assert stale_adoption.begin_session(SESSION) is None
    assert stale_adoption.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    assert manager.state_path.read_bytes() == raw
    with pytest.raises(RuntimeError, match="failed"):
        await stale_adoption.close_state_source(1)
    await manager.close_state_source(1)


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", [
    "session", "snapshot", "failure", "alert", "halt",
    "equity", "require", "verify", "load", "save",
])
async def test_closed_durable_risk_source_refuses_actual_state_mutation(durable_manager, operation):
    from datetime import timezone
    from vibe.common.risk.valuation import SoftwareUSDValuation

    durable_manager.record_snapshot(_snapshot())
    if operation == "alert":
        durable_manager.record_snapshot_failure(SESSION, "synthetic")
    before, raw = durable_manager._state_payload(), durable_manager.state_path.read_bytes()
    calls = {
        "session": lambda: durable_manager.begin_session(date(2026, 7, 21)),
        "snapshot": lambda: durable_manager.record_snapshot(_snapshot(12345)),
        "failure": lambda: durable_manager.record_snapshot_failure(SESSION, "synthetic"),
        "alert": durable_manager.take_unsent_failure_alert,
        "halt": lambda: durable_manager.halt(DAILY_LOSS_LIMIT),
        "equity": lambda: durable_manager.current_equity(
            SimpleNamespace(
                base_currency="USD", equity_currency="USD",
                broker_equity=11000, account_id="DU1",
            ),
            SoftwareUSDValuation("USD", datetime.now(timezone.utc)),
        ),
        "require": lambda: _require_e0(durable_manager, account="DU-FOREIGN"),
        "verify": durable_manager.verify_durable_state,
        "load": lambda: durable_manager._load_state(SESSION),
        "save": durable_manager._save_state,
    }
    await durable_manager.close_state_source(1)
    with pytest.raises(RuntimeError, match="terminally sealed"):
        calls[operation]()
    durable_manager.assert_state_source_closed()
    assert durable_manager._state_payload() == before
    assert durable_manager.state_path.read_bytes() == raw
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE


@pytest.mark.asyncio
@pytest.mark.parametrize("attribute", ["_source_work", "require_durable_state", "_state_calls", "file_binding"])
async def test_risk_source_substitution_cannot_be_repaired_into_closure(durable_manager, attribute):
    import threading
    from vibe.trading_bot.data.owned_work import OwnedSourceWork

    durable_manager.record_snapshot(_snapshot())
    original, raw = getattr(durable_manager, attribute), durable_manager.state_path.read_bytes()
    replacement = {
        "_source_work": OwnedSourceWork(), "require_durable_state": False,
        "_state_calls": threading.local(), "file_binding": object(),
    }
    setattr(durable_manager, attribute, replacement[attribute])
    with pytest.raises(RuntimeError, match="ownership"):
        durable_manager.halt(DAILY_LOSS_LIMIT)
    setattr(durable_manager, attribute, original)
    with pytest.raises(RuntimeError, match="failed"):
        await durable_manager.close_state_source(1)
    with pytest.raises(RuntimeError):
        durable_manager.assert_state_source_closed()
    assert durable_manager.snapshot == _snapshot() and durable_manager.halted_reason is None
    assert durable_manager.state_path.read_bytes() == raw
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE


@pytest.mark.asyncio
async def test_invalid_risk_source_join_budget_does_not_seal_its_writer(durable_manager):
    durable_manager.record_snapshot(_snapshot())
    with pytest.raises(ValueError):
        await durable_manager.close_state_source(0)
    durable_manager.halt(DAILY_LOSS_LIMIT)
    assert json.loads(durable_manager.state_path.read_bytes())["halted_reason"] == DAILY_LOSS_LIMIT
    await durable_manager.close_state_source(1)


@pytest.mark.asyncio
async def test_rejected_valuation_without_state_io_is_not_a_failed_risk_writer(durable_manager):
    durable_manager.record_snapshot(_snapshot())
    account = SimpleNamespace(
        base_currency="USD", equity_currency="USD",
        broker_equity=None, account_id="DU1",
    )
    raw = durable_manager.state_path.read_bytes()
    with pytest.raises(ValueError, match=NET_LIQUIDATION_UNAVAILABLE):
        durable_manager.current_equity(account)
    assert durable_manager.state_path.read_bytes() == raw
    account.broker_equity = 11000
    assert durable_manager.current_equity(account) == 11000
    durable_manager.halt(DAILY_LOSS_LIMIT)
    assert json.loads(durable_manager.state_path.read_bytes())["halted_reason"] == DAILY_LOSS_LIMIT
    await durable_manager.close_state_source(1)


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel_caller", [False, True])
async def test_owned_risk_readback_retains_real_worker_through_bounded_close(
    durable_manager, monkeypatch, cancel_caller,
):
    import asyncio
    import threading
    import vibe.trading_bot.execution.portfolio_risk as risk_module

    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()
    entered, release = threading.Event(), threading.Event()
    reading = risk_module.read_regular_file

    def held_read(*args, **kwargs):
        entered.set()
        assert release.wait(2), "The retained worker must be explicitly released"
        return reading(*args, **kwargs)

    monkeypatch.setattr(risk_module, "read_regular_file", held_read)
    caller = asyncio.create_task(durable_manager.run_state_readback(lambda: _require_e0(durable_manager)))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        if cancel_caller:
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await caller
        with pytest.raises(RuntimeError, match="did not join"):
            await durable_manager.close_state_source(0.01)
        original_close = durable_manager._source_work._close_task
        with pytest.raises(RuntimeError):
            durable_manager.assert_state_source_closed()
        assert durable_manager.state_path.read_bytes() == raw
    finally:
        release.set()
    if not cancel_caller:
        assert await caller is durable_manager.snapshot
    await durable_manager.close_state_source(1)
    assert durable_manager._source_work._close_task is original_close
    durable_manager.assert_state_source_closed()
    assert durable_manager.state_path.read_bytes() == raw
    forbidden = Mock(side_effect=AssertionError("A sealed reader cannot start a worker"))
    with pytest.raises(RuntimeError, match="terminally sealed"):
        await durable_manager.run_state_readback(forbidden)
    forbidden.assert_not_called()


@pytest.mark.asyncio
async def test_owned_risk_readback_cannot_authorize_an_off_thread_writer(durable_manager):
    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()
    with pytest.raises(RuntimeError, match="original thread owner"):
        await durable_manager.run_state_readback(lambda: durable_manager.halt(DAILY_LOSS_LIMIT))
    assert durable_manager.state_path.read_bytes() == raw and durable_manager.halted_reason is None
    with pytest.raises(RuntimeError, match="failed"):
        await durable_manager.close_state_source(1)


@pytest.mark.asyncio
async def test_unowned_thread_cannot_borrow_risk_readback_authority(durable_manager):
    import asyncio

    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()
    with pytest.raises(RuntimeError, match="original thread owner"):
        await asyncio.to_thread(durable_manager.verify_durable_state)
    assert durable_manager.state_path.read_bytes() == raw
    assert await durable_manager.run_state_readback(lambda: _require_e0(durable_manager)) is durable_manager.snapshot
    await durable_manager.close_state_source(1)


@pytest.mark.asyncio
async def test_unsupported_durable_risk_class_cannot_claim_source_closure(durable_manager):
    class UnsupportedRisk(PortfolioRiskManager):
        pass

    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()
    unsupported = UnsupportedRisk(
        _config(), PositionSizer(risk_pct=0.01),
        state_path=durable_manager.state_path, require_durable_state=True,
        account_base_currency="USD",
    )
    with pytest.raises(RuntimeError, match="ownership"):
        await unsupported.close_state_source(1)
    assert durable_manager.state_path.read_bytes() == raw
    await durable_manager.close_state_source(1)


@pytest.mark.asyncio
async def test_legacy_risk_writers_do_not_gain_native_closure(tmp_path):
    manager = _manager(state_path=tmp_path / "legacy.json")
    manager.record_snapshot(_snapshot())
    with pytest.raises(RuntimeError, match="Legacy"):
        await manager.close_state_source(1)
    manager.halt(DAILY_LOSS_LIMIT)
    assert json.loads(manager.state_path.read_bytes())["halted_reason"] == DAILY_LOSS_LIMIT


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native risk file writer/thread owner")
async def test_native_risk_writer_refuses_foreign_thread_without_claiming_its_disposal(durable_manager):
    import asyncio

    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()
    with pytest.raises(RuntimeError, match="original thread owner"):
        await asyncio.to_thread(durable_manager.halt, DAILY_LOSS_LIMIT)
    assert durable_manager.state_path.read_bytes() == raw and durable_manager.halted_reason is None
    durable_manager.halt(DAILY_LOSS_LIMIT)
    assert json.loads(durable_manager.state_path.read_bytes())["halted_reason"] == DAILY_LOSS_LIMIT
    await durable_manager.close_state_source(1)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native risk file flush/self-seal")
async def test_native_risk_write_cannot_credit_its_own_reentrant_seal(durable_manager, monkeypatch):
    from vibe.trading_bot.core import durable_files

    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()

    def flushed(descriptor):
        durable_manager.begin_state_source_close()

    with monkeypatch.context() as scoped:
        scoped.setattr(durable_files.os, "fsync", flushed)
        durable_manager.halt(DAILY_LOSS_LIMIT)
    assert durable_manager.persistence_error == RISK_STATE_UNAVAILABLE
    assert durable_manager.state_path.read_bytes() == raw
    with pytest.raises(RuntimeError, match="failed"):
        await durable_manager.close_state_source(1)
    with pytest.raises(RuntimeError):
        durable_manager.assert_state_source_closed()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native unexpected writer failure")
async def test_unexpected_native_risk_write_failure_stays_unverified_after_retry(durable_manager, monkeypatch):
    from vibe.trading_bot.core import durable_files

    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()

    def flushed(descriptor):
        raise AssertionError("synthetic unexpected write failure")

    with monkeypatch.context() as scoped:
        scoped.setattr(durable_files.os, "fsync", flushed)
        with pytest.raises(AssertionError, match="unexpected write"):
            durable_manager.halt(DAILY_LOSS_LIMIT)
    assert durable_manager.state_path.read_bytes() == raw
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    durable_manager.halt(DAILY_LOSS_LIMIT)
    assert json.loads(durable_manager.state_path.read_bytes())["halted_reason"] == DAILY_LOSS_LIMIT
    with pytest.raises(RuntimeError, match="failed"):
        await durable_manager.close_state_source(1)


@pytest.mark.skipif(os.name != "posix", reason="Native actual file/parent descriptor authority")
@pytest.mark.parametrize("boundary", ["readback", "recovery_flush"])
def test_durable_e0_refuses_restored_root_candidate_or_foreign_flush(
    durable_manager, tmp_path, monkeypatch, boundary,
):
    from vibe.trading_bot.core import durable_files

    owner, foreign, displaced = (tmp_path / name for name in ("owner", "foreign", "displaced"))
    owner.mkdir()
    foreign.mkdir()
    durable_manager.state_path = owner / "session_risk_state.json"
    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()
    other = foreign / durable_manager.state_path.name
    other.write_bytes(raw)
    native_open = durable_files.os.open
    selected = durable_manager.state_path if boundary == "readback" else owner

    def opened(path, *args, **kwargs):
        if path != selected:
            return native_open(path, *args, **kwargs)
        owner.rename(displaced)
        foreign.rename(owner)
        try:
            descriptor = native_open(path, *args, **kwargs)
        finally:
            owner.rename(foreign)
            displaced.rename(owner)
        return descriptor

    monkeypatch.setattr(durable_files.os, "open", opened)
    if boundary == "readback":
        with pytest.raises(DurableFileError, match="readback"):
            _require_e0(durable_manager)
        assert durable_manager.snapshot == _snapshot()
    else:
        durable_manager.session_date = None
        assert durable_manager.begin_session(SESSION) is None
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    assert durable_manager.state_path.read_bytes() == raw and other.read_bytes() == raw


def test_durable_equity_requires_exact_state_readback_and_scope(durable_manager):
    durable_manager.record_snapshot(_snapshot())
    assert _require_e0(durable_manager) == _snapshot()
    restored = PortfolioRiskManager(
        _config(), PositionSizer(risk_pct=0.01),
        state_path=durable_manager.state_path, require_durable_state=True,
        account_base_currency="USD",
    )
    assert restored.begin_session(SESSION) == _snapshot()
    assert _require_e0(restored) == _snapshot()
    with pytest.raises(DurableFileError):
        _require_e0(restored, session=date(2026, 7, 21))
    with pytest.raises(DurableFileError):
        _require_e0(restored, account="DU-FOREIGN")


@pytest.mark.parametrize("change", [
    {"late": True}, {"taken_at": datetime(2026, 7, 20, 9, 24, tzinfo=ET)},
    {"taken_at": datetime(2026, 7, 20, 9, 30, tzinfo=ET)},
    {"taken_at": datetime(2026, 7, 20, 9, 27, tzinfo=ET)}, {"account_id": None},
    {"equity": float("nan")}, {"equity": float("inf")}, {"equity": True},
    {"taken_at": datetime(2026, 7, 20, 9, 25)},
    {"equity_currency": None}, {"equity_currency": "CAD"}, {"risk_valuation": {}},
])
def test_invalid_or_unavailable_preopen_equity_never_proves_admission(durable_manager, change):
    durable_manager.record_snapshot(replace(_snapshot(), **change))
    with pytest.raises(DurableFileError):
        _require_e0(durable_manager)


def test_failed_persistence_blocks_entries_without_preventing_halt_management(durable_manager, monkeypatch):
    import vibe.trading_bot.execution.portfolio_risk as risk_module

    def fail(*args):
        raise DurableFileError("synthetic")

    monkeypatch.setattr(risk_module, "atomic_write_durable", fail)
    durable_manager.record_snapshot(_snapshot())
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    with pytest.raises(DurableFileError):
        _require_e0(durable_manager)
    durable_manager.halt(DAILY_LOSS_LIMIT)
    assert durable_manager.halted_reason == DAILY_LOSS_LIMIT


def test_corrupt_old_mtime_state_is_preserved_not_rebased(durable_manager):
    raw = b"unclassified-private-synthetic"
    durable_manager.state_path.write_bytes(raw)
    old = datetime(2000, 1, 1, tzinfo=ET).timestamp()
    os.utime(durable_manager.state_path, (old, old))
    assert durable_manager.begin_session(SESSION) is None
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    durable_manager.record_snapshot(_snapshot())
    durable_manager.halt(DAILY_LOSS_LIMIT)
    assert durable_manager.state_path.read_bytes() == raw


@pytest.mark.parametrize("mutation", [
    {"failure_alerted": "false"}, {"equity": True}, {"late_snapshot": "false"},
    {"taken_at": "2026-07-20T09:25:00"}, {"extra": "unclassified-private-synthetic"},
    {"session_date": "2026-07-21", "taken_at": "2026-07-21T09:25:00-04:00"},
])
def test_strict_recovery_rejects_ambiguous_or_future_state(durable_manager, mutation, caplog):
    durable_manager.record_snapshot(_snapshot())
    data = json.loads(durable_manager.state_path.read_text())
    data.update(mutation)
    raw = json.dumps(data).encode()
    durable_manager.state_path.write_bytes(raw)
    durable_manager.session_date = None
    assert durable_manager.begin_session(SESSION) is None
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    assert durable_manager.state_path.read_bytes() == raw
    assert "unclassified-private-synthetic" not in caplog.text


def test_conflicting_readback_is_preserved_even_when_a_halt_is_recorded(durable_manager):
    durable_manager.record_snapshot(_snapshot())
    data = json.loads(durable_manager.state_path.read_text())
    data["equity"] = 12345
    raw = json.dumps(data).encode()
    durable_manager.state_path.write_bytes(raw)
    with pytest.raises(DurableFileError):
        _require_e0(durable_manager)
    durable_manager.halt(DAILY_LOSS_LIMIT)
    assert durable_manager.state_path.read_bytes() == raw
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE


def test_conflicting_equity_scope_is_not_overwritten_by_a_failure(durable_manager):
    durable_manager.record_snapshot(replace(_snapshot(), account_id="DU-FOREIGN"))
    raw = durable_manager.state_path.read_bytes()
    with pytest.raises(DurableFileError, match="account scope"):
        _require_e0(durable_manager)
    durable_manager.record_snapshot_failure(SESSION, "wrong scope")
    assert durable_manager.state_path.read_bytes() == raw


def test_cad_equity_is_preserved_not_relabelled_or_used_as_usd(durable_manager):
    durable_manager.record_snapshot(replace(_snapshot(), equity_currency="CAD"))
    raw = durable_manager.state_path.read_bytes()
    with pytest.raises(DurableFileError, match="USD whole-account"):
        _require_e0(durable_manager)
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    durable_manager.record_snapshot_failure(SESSION, "unresolved valuation units")
    durable_manager.verify_durable_state()
    data = json.loads(durable_manager.state_path.read_bytes())
    assert data["equity_currency"] == "CAD"
    assert data["equity"] == 10000
    assert data["halted_reason"] == SNAPSHOT_FAILED
    before = json.loads(raw)
    assert all(data[key] == before[key] for key in (
        "equity", "equity_currency", "account_id", "taken_at", "session_date",
    ))


def test_same_session_legacy_equity_units_are_not_guessed(durable_manager):
    legacy = _manager(state_path=durable_manager.state_path)
    legacy.record_snapshot(replace(_snapshot(), equity_currency=None))
    raw = durable_manager.state_path.read_bytes()
    assert durable_manager.begin_session(SESSION) is None
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    assert durable_manager.state_path.read_bytes() == raw


def test_duplicate_state_keys_are_not_recovered(durable_manager):
    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes().replace(
        b'"failure_alerted": false', b'"failure_alerted": false, "failure_alerted": true',
    )
    durable_manager.state_path.write_bytes(raw)
    durable_manager.session_date = None
    assert durable_manager.begin_session(SESSION) is None
    assert durable_manager.entries_blocked_reason() == RISK_STATE_UNAVAILABLE
    assert durable_manager.state_path.read_bytes() == raw


def test_loaded_snapshot_requires_a_fresh_successful_flush(durable_manager, monkeypatch):
    import vibe.trading_bot.execution.portfolio_risk as risk_module

    durable_manager.record_snapshot(_snapshot())
    raw = durable_manager.state_path.read_bytes()

    def fail(*args):
        raise DurableFileError("synthetic")

    monkeypatch.setattr(risk_module, "atomic_write_durable", fail)
    durable_manager.session_date = None
    assert durable_manager.begin_session(SESSION) is None
    assert durable_manager.state_path.read_bytes() == raw
    with pytest.raises(DurableFileError):
        _require_e0(durable_manager)


@pytest.mark.asyncio
async def test_warmup_records_actual_health_and_discards_stale_outcome():
    phase = WarmupPhaseManager(_warmup_orchestrator(_flat_mock(), _manager(), (9, 25)))
    phase._cleanup_stale_data = Mock()
    for name in (
        "_prefetch_historical_data", "_verify_broker_health", "_connect_realtime_provider",
        "_verify_bar_aggregators", "_precalculate_indicators", "_apply_carryover_position_policy",
        "_take_session_equity_snapshot",
    ):
        setattr(phase, name, AsyncMock(return_value=True))
    phase._run_health_checks = AsyncMock(return_value=({}, False))
    assert await phase.execute(send_notification=False) is True
    assert phase.last_outcome.prepared is True
    assert phase.last_outcome.healthy is False
    assert phase.last_outcome.equity_ready is False
    phase._prefetch_historical_data.side_effect = RuntimeError("synthetic")
    with pytest.raises(RuntimeError):
        await phase.execute(send_notification=False)
    assert phase.last_outcome is None


@pytest.mark.asyncio
async def test_equity_available_only_after_open_is_not_a_preopen_snapshot(durable_manager, monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module

    sent = _capture_alerts(monkeypatch, warmup_module)
    orchestrator = _warmup_orchestrator(_flat_mock(), durable_manager, (9, 29))
    account = await orchestrator.exchange.get_account()
    account = account.model_copy(update={"account_id": "DU1"})
    orchestrator.exchange.get_account = AsyncMock(return_value=account)
    orchestrator.config.broker = SimpleNamespace(ib_account_id=account.account_id)
    times = iter([
        datetime(2026, 7, 20, 9, 29, 58, tzinfo=ET),
        datetime(2026, 7, 20, 9, 30, 3, tzinfo=ET),
    ])
    monkeypatch.setattr(warmup_module, "get_market_now", lambda scheduler: next(times))
    assert await WarmupPhaseManager(orchestrator)._take_session_equity_snapshot() is False
    assert durable_manager.snapshot.late is True
    assert durable_manager.snapshot.taken_at == datetime(2026, 7, 20, 9, 30, 3, tzinfo=ET)
    assert durable_manager.halted_reason == SNAPSHOT_FAILED
    assert [item.event_type for item in sent] == ["EQUITY_SNAPSHOT_FAILED"]


@pytest.mark.asyncio
async def test_flat_cad_cash_cannot_justify_late_software_usd_e0(monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module
    _capture_alerts(monkeypatch, warmup_module)
    risk = _manager()
    risk.account_base_currency = "CAD"
    exchange = _flat_mock()
    exchange.get_fx_quote = AsyncMock()
    orchestrator = _warmup_orchestrator(exchange, risk, (10, 0))
    assert await WarmupPhaseManager(orchestrator)._take_session_equity_snapshot() is False
    assert risk.snapshot is None
    assert "Late USD E0" in risk.snapshot_error
    exchange.get_fx_quote.assert_not_awaited()


@pytest.mark.asyncio
async def test_snapshot_failure_blocks_entries_and_alerts(monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module

    sent = []

    class FakeNotifier:
        async def send_risk_alert(self, payload):
            sent.append(payload)
            return True

    @asynccontextmanager
    async def fake_context(_url):
        yield FakeNotifier()

    monkeypatch.setattr(warmup_module, "discord_notification_context", fake_context)

    class BrokenExchange:
        async def get_account(self):
            raise TimeoutError("account summary timed out")

    manager = _manager()
    orchestrator = SimpleNamespace(
        config=SimpleNamespace(
            notifications=SimpleNamespace(discord_webhook_url="https://discord.invalid/hook")
        ),
        market_scheduler=MockMarketScheduler(
            initial_date=datetime(2026, 7, 20, 9, 25), timezone="America/New_York"
        ),
        portfolio_risk_manager=manager,
        exchange=BrokenExchange(),
    )

    ok = await WarmupPhaseManager(orchestrator)._take_session_equity_snapshot()

    assert ok is False
    assert manager.entries_blocked_reason() == SNAPSHOT_FAILED
    assert [p.event_type for p in sent] == ["EQUITY_SNAPSHOT_FAILED"]
    assert "timed out" in sent[0].error

    executor, exchange = await _executor(manager)
    await exchange.set_price("AAA", 100.0)
    result = await executor.execute_signal("AAA", 1, 100.0, 99.0)
    assert not result.success
    assert SNAPSHOT_FAILED in result.reason


@pytest.mark.asyncio
async def test_warmup_snapshot_uses_net_liquidation_and_publishes_it():
    published = []

    class Exchange:
        calls = 0

        async def get_account(self):
            Exchange.calls += 1
            return SimpleNamespace(broker_equity=25_000.0, equity=25_000.0, account_id="DU1")

    async def persist(reason, account):
        published.append((reason, account.broker_equity))

    manager = _manager()
    orchestrator = SimpleNamespace(
        config=SimpleNamespace(notifications=SimpleNamespace(discord_webhook_url=None)),
        market_scheduler=MockMarketScheduler(
            initial_date=datetime(2026, 7, 20, 9, 25), timezone="America/New_York"
        ),
        portfolio_risk_manager=manager,
        exchange=Exchange(),
        _persist_dashboard_account_and_positions=persist,
    )
    phase = WarmupPhaseManager(orchestrator)

    assert await phase._take_session_equity_snapshot()
    assert await phase._take_session_equity_snapshot()  # intraday re-run

    assert manager.session_equity == 25_000.0
    assert Exchange.calls == 1
    assert published == [("session_start_equity", 25_000.0)]


# ---------------------------------------------------------------------------
# Daily loss limit
# ---------------------------------------------------------------------------

def test_daily_loss_trigger_and_reset_next_session():
    manager = _manager(daily_loss_limit_pct=0.03)
    manager.record_snapshot(_snapshot(10_000.0))

    assert not manager.check_daily_loss(9_701.0).triggered
    status = manager.check_daily_loss(9_700.0)
    assert status.triggered and status.limit == pytest.approx(-300.0)

    manager.halt(DAILY_LOSS_LIMIT, "test")
    assert manager.entries_blocked_reason() == DAILY_LOSS_LIMIT

    next_day = date(2026, 7, 21)
    manager.begin_session(next_day)
    assert manager.entries_blocked_reason() == SNAPSHOT_MISSING
    manager.record_snapshot(_snapshot(9_700.0, next_day))
    assert manager.entries_blocked_reason() is None


def _orchestrator(tmp_path) -> TradingOrchestrator:
    config = AppSettings(
        environment="test",
        database_path=str(tmp_path / "trades.db"),
        broker={"broker_type": "mock", "mode": "paper"},
        trading={"symbols": ["AAA", "BBB"]},
        dashboard={"enabled": False},
        operational_metrics={"enabled": False},
        notifications={"discord_webhook_url": "https://discord.invalid/hook"},
    )
    ruleset = SimpleNamespace(
        name="test_ruleset",
        version="1.0",
        instruments=SimpleNamespace(symbols=["AAA", "BBB"], timeframe="5m"),
    )
    return TradingOrchestrator(
        config=config,
        ruleset=ruleset,
        market_scheduler=MockMarketScheduler(
            initial_date=datetime(2026, 7, 20, 11, 0), timezone="America/New_York"
        ),
        testing_mode=True,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("close_refused", [False, True])
async def test_daily_loss_limit_cancels_entries_flattens_blocks_and_alerts(
    tmp_path, monkeypatch, close_refused,
):
    import vibe.trading_bot.core.orchestrator as orchestrator_module

    sent = []

    class FakeNotifier:
        async def send_risk_alert(self, payload):
            sent.append(payload)
            return True

    @asynccontextmanager
    async def fake_context(_url):
        yield FakeNotifier()

    monkeypatch.setattr(orchestrator_module, "discord_notification_context", fake_context)

    orchestrator = _orchestrator(tmp_path)
    manager = _manager(daily_loss_limit_pct=0.03)
    manager.record_snapshot(_snapshot(10_000.0))
    executor, exchange = await _executor(manager)
    orchestrator.exchange = exchange
    orchestrator.trade_executor = executor
    orchestrator.portfolio_risk_manager = manager

    await exchange.set_price("AAA", 100.0)
    await exchange.set_price("BBB", 50.0)
    opened = await executor.execute_signal("AAA", 1, 100.0, 98.0)
    pending = await executor.execute_signal(
        "BBB", -1, 49.0, 51.0,
        entry_order=EntryOrderIntent(order_type="stop", trigger_price=49.0),
    )
    assert opened.success and pending.pending

    await orchestrator._enforce_account_risk_limits()
    assert manager.halted_reason is None  # no loss yet

    if close_refused:
        orchestrator.strategy = SimpleNamespace(
            get_position=lambda symbol: {"side": "buy", "entry_price": 100.0},
        )
        monkeypatch.setattr(executor, "_close_position", AsyncMock(return_value=ExecutionResult(
            success=False, reason="CAD close ownership changed; reconciliation required",
        )))
    await exchange.set_price("AAA", 80.0)  # 20 shares (20% cap) x $20 = $400 > $300
    await orchestrator._enforce_account_risk_limits()

    assert manager.entries_blocked_reason() == DAILY_LOSS_LIMIT
    assert bool(await executor.account_positions()) == close_refused
    assert not executor.has_pending_entry("BBB")
    assert [p.event_type for p in sent] == ["DAILY_LOSS_LIMIT"]
    assert sent[0].flattened_symbols == ([] if close_refused else ["AAA"])
    assert sent[0].cancelled_entries == 1
    assert "all positions flattened" not in sent[0].message
    assert "account flatness is not confirmed" in sent[0].message
    if close_refused:
        assert orchestrator._pending_exit_reasons == {}

    blocked = await executor.execute_signal("BBB", 1, 50.0, 49.0)
    assert not blocked.success and DAILY_LOSS_LIMIT in blocked.reason

    await orchestrator._enforce_account_risk_limits()
    assert len(sent) == 1  # halted sessions are not re-alerted


def test_risk_alert_embed_follows_notification_standard():
    payload = RiskAlertPayload(
        event_type="DAILY_LOSS_LIMIT",
        timestamp=datetime(2026, 7, 20, 11, 0, tzinfo=ET),
        session_date="2026-07-20",
        message="limit",
        session_equity=10_000.0,
        current_equity=9_650.0,
        pnl=-350.0,
        limit=-300.0,
        cancelled_entries=1,
        flattened_symbols=["AAA"],
        version="v9.9.9",
    )
    embed = DiscordNotificationFormatter().format_risk_alert(payload)["embeds"][0]

    assert embed["color"] == 0xE74C3C
    assert embed["footer"]["text"] == "Trading Bot v9.9.9"
    assert embed["timestamp"] == payload.timestamp.isoformat()
    assert any(f["name"] == "Session P&L" for f in embed["fields"])
    assert any(f["name"] == "Close Orders Submitted" for f in embed["fields"])

    with pytest.raises(ValueError):
        RiskAlertPayload(
            event_type="NOPE", timestamp=payload.timestamp, session_date="x", message="m"
        )


# ---------------------------------------------------------------------------
# Milestone A review fixes
# ---------------------------------------------------------------------------

def _capture_alerts(monkeypatch, module):
    sent = []

    class FakeNotifier:
        async def send_risk_alert(self, payload):
            sent.append(payload)
            return True

    @asynccontextmanager
    async def fake_context(_url):
        yield FakeNotifier()

    monkeypatch.setattr(module, "discord_notification_context", fake_context)
    return sent


class NoNetLiquidationExchange(MockExchange):
    """IB reported no NetLiquidation: AccountState.equity is clamped to 0."""

    async def get_account(self):
        account = await super().get_account()
        return account.model_copy(update={"broker_equity": None, "equity": 0.0})


async def _wired_orchestrator(tmp_path, monkeypatch, exchange_cls=MockExchange, **config):
    import vibe.trading_bot.core.orchestrator as orchestrator_module

    sent = _capture_alerts(monkeypatch, orchestrator_module)
    orchestrator = _orchestrator(tmp_path)
    manager = _manager(**config)
    manager.record_snapshot(_snapshot(10_000.0))
    exchange = exchange_cls(initial_capital=10_000.0, commission_pct=0.0, partial_fill_probability=0.0)
    executor = TradeExecutor(
        exchange=exchange,
        order_manager=OrderManager(exchange=exchange),
        position_sizer=PositionSizer(risk_pct=0.01),
        risk_manager=manager,
    )
    orchestrator.exchange = exchange
    orchestrator.trade_executor = executor
    orchestrator.portfolio_risk_manager = manager
    return orchestrator, manager, executor, exchange, sent


@pytest.mark.asyncio
async def test_missing_net_liquidation_never_triggers_the_daily_loss_limit(tmp_path, monkeypatch):
    orchestrator, manager, executor, exchange, sent = await _wired_orchestrator(
        tmp_path, monkeypatch, exchange_cls=NoNetLiquidationExchange
    )
    await exchange.set_price("AAA", 100.0)
    await exchange.submit_order("AAA", "buy", 10, order_type="market", price=100.0)

    await orchestrator._enforce_account_risk_limits()

    assert manager.halted_reason is None
    assert sent == []
    assert "AAA" in await executor.account_positions()
    blocked = await executor.execute_signal("AAA", -1, 100.0, 101.0)
    assert not blocked.success and RISK_EVALUATION_FAILED in blocked.reason

    # Independently of the evaluation flag, the executor refuses to size
    # without NetLiquidation.
    manager.evaluation_error = None
    blocked = await executor.execute_signal("AAA", -1, 100.0, 101.0)
    assert not blocked.success and NET_LIQUIDATION_UNAVAILABLE in blocked.reason


def test_daily_loss_ignores_non_positive_equity():
    manager = _manager()
    manager.record_snapshot(_snapshot(10_000.0))
    assert not manager.check_daily_loss(0.0).triggered
    assert not manager.check_daily_loss(None).triggered


@pytest.mark.asyncio
async def test_risk_evaluation_errors_fail_closed_without_aborting(tmp_path, monkeypatch):
    orchestrator, manager, executor, exchange, _sent = await _wired_orchestrator(
        tmp_path, monkeypatch
    )
    manager.halt(DAILY_LOSS_LIMIT, "earlier breach")

    async def broken_positions():
        raise TimeoutError("IB positions timed out")

    monkeypatch.setattr(executor, "account_positions", broken_positions)

    await orchestrator._enforce_account_risk_limits()  # must not raise
    assert manager.evaluation_error is not None

    manager.halted_reason = None
    assert manager.entries_blocked_reason() == RISK_EVALUATION_FAILED

    monkeypatch.undo()
    await orchestrator._enforce_account_risk_limits()
    assert manager.evaluation_error is None
    assert manager.entries_blocked_reason() is None


@pytest.mark.asyncio
async def test_empty_timeout_blocks_readiness_alerts_once_and_recovers(tmp_path, monkeypatch):
    from vibe.trading_bot.api.health import HealthState, get_health_state

    monkeypatch.setattr("vibe.trading_bot.api.health._health_state", HealthState())
    orchestrator, manager, _, exchange, _ = await _wired_orchestrator(tmp_path, monkeypatch)
    notify = AsyncMock()
    monkeypatch.setattr(orchestrator, "_send_operator_alert", notify)
    healthy_get_account = exchange.get_account
    monkeypatch.setattr(exchange, "get_account", AsyncMock(side_effect=TimeoutError()))

    await orchestrator._enforce_account_risk_limits()
    await orchestrator._enforce_account_risk_limits()
    assert manager.entries_blocked_reason() == RISK_EVALUATION_FAILED
    assert "TimeoutError" in manager.evaluation_error
    assert "account_risk" in get_health_state().readiness_blockers
    assert notify.await_count == 1

    monkeypatch.setattr(exchange, "get_account", healthy_get_account)
    await orchestrator._enforce_account_risk_limits()
    assert manager.evaluation_error is None
    assert "account_risk" not in get_health_state().readiness_blockers
    monkeypatch.setattr(exchange, "get_account", AsyncMock(side_effect=TimeoutError()))
    await orchestrator._enforce_account_risk_limits()
    assert notify.await_count == 2


@pytest.mark.asyncio
async def test_upstream_loss_needs_restoration_and_fresh_account_before_ready(tmp_path, monkeypatch):
    from vibe.trading_bot.api.health import HealthState, get_health_state

    monkeypatch.setattr("vibe.trading_bot.api.health._health_state", HealthState())
    orchestrator, manager, _, exchange, _ = await _wired_orchestrator(tmp_path, monkeypatch)
    monkeypatch.setattr(orchestrator, "_send_operator_alert", AsyncMock())
    healthy_get_account = exchange.get_account
    orchestrator._on_ib_connectivity_error(-1, 1100, "upstream lost")
    assert not orchestrator._entry_dependencies_available("AAA")
    await orchestrator._enforce_account_risk_limits()
    assert "ib_upstream" in get_health_state().readiness_blockers
    assert manager.entries_blocked_reason() == RISK_EVALUATION_FAILED
    orchestrator._on_ib_connectivity_error(-1, 1102, "upstream restored")
    assert not orchestrator._entry_dependencies_available("AAA")
    monkeypatch.setattr(exchange, "get_account", AsyncMock(side_effect=TimeoutError()))
    await orchestrator._enforce_account_risk_limits()
    assert "ib_upstream" in get_health_state().readiness_blockers
    monkeypatch.setattr(exchange, "get_account", healthy_get_account)
    await orchestrator._enforce_account_risk_limits()
    assert not get_health_state().readiness_blockers
    assert orchestrator._entry_dependencies_available("AAA")


@pytest.mark.asyncio
async def test_trading_cycle_still_monitors_exits_when_risk_evaluation_fails(tmp_path, monkeypatch):
    orchestrator, manager, executor, exchange, _sent = await _wired_orchestrator(
        tmp_path, monkeypatch
    )

    async def broken_get_account():
        raise TimeoutError("account summary timed out")

    monitored = []

    async def monitor():
        monitored.append(True)

    async def noop():
        return None

    orchestrator.data_manager = SimpleNamespace()
    orchestrator.active_provider = None
    orchestrator.ruleset.instruments.symbols = []
    monkeypatch.setattr(exchange, "get_account", broken_get_account)
    monkeypatch.setattr(orchestrator, "_monitor_open_positions", monitor)
    monkeypatch.setattr(orchestrator, "_check_and_send_orb_notification", noop)
    monkeypatch.setattr(orchestrator, "_flush_elapsed_bars", noop)

    await orchestrator._trading_cycle()

    assert monitored == [True]
    assert manager.evaluation_error is not None


@pytest.mark.parametrize(
    "content",
    [
        "[1, 2, 3]",
        '{"session_date": "TODAY", "equity": 5000, "taken_at": null}',
        '{"session_date": "TODAY", "equity": "abc"}',
        "{not json",
    ],
)
def test_corrupt_state_written_today_fails_closed_and_alerts_once(tmp_path, content):
    today = datetime.now(ET).date()
    path = tmp_path / "session_risk_state.json"
    path.write_text(content.replace("TODAY", today.isoformat()), encoding="utf-8")
    manager = _manager(state_path=path)

    assert manager.begin_session(today) is None  # never raises
    assert manager.entries_blocked_reason() == SNAPSHOT_FAILED
    assert manager.take_unsent_failure_alert() is True
    assert manager.take_unsent_failure_alert() is False

    restarted = _manager(state_path=path)
    restarted.begin_session(today)
    assert restarted.entries_blocked_reason() == SNAPSHOT_FAILED
    assert restarted.take_unsent_failure_alert() is False


def test_corrupt_state_from_an_earlier_day_is_ignored(tmp_path):
    import os

    path = tmp_path / "session_risk_state.json"
    path.write_text("{not json", encoding="utf-8")
    old = datetime(2026, 7, 17, 12, 0, tzinfo=ET).timestamp()
    os.utime(path, (old, old))
    manager = _manager(state_path=path)

    manager.begin_session(SESSION)

    assert manager.halted_reason is None
    assert manager.entries_blocked_reason() == SNAPSHOT_MISSING


@pytest.mark.asyncio
async def test_pending_fill_missing_from_positions_snapshot_stays_reserved():
    manager = _manager(max_open_positions=2)
    manager.record_snapshot(_snapshot())
    executor, exchange = await _executor(manager)
    await exchange.set_price("BBB", 100.0)
    pending = await executor.execute_signal(
        "BBB", 1, 101.0, 99.0,
        entry_order=EntryOrderIntent(order_type="stop", trigger_price=101.0),
    )
    assert pending.pending
    order_id = pending.order_id
    reserved = executor.pending_exposures({})[0].notional

    # The stop fills after the caller's positions snapshot was taken.
    executor.order_manager.get_order(order_id).filled_qty = float(
        executor.get_pending_entry(order_id)["quantity"]
    )

    stale_snapshot = executor.pending_exposures({})
    assert [p.symbol for p in stale_snapshot] == ["BBB"]
    assert stale_snapshot[0].notional == pytest.approx(reserved)

    bbb = _position("BBB", "long", 10, 101.0)
    assert executor.pending_exposures({"BBB": bbb}) == []


@pytest.mark.asyncio
async def test_halted_flatten_skips_symbols_with_a_close_in_flight(tmp_path, monkeypatch):
    orchestrator, manager, executor, exchange, sent = await _wired_orchestrator(
        tmp_path, monkeypatch
    )
    await exchange.set_price("AAA", 100.0)
    await exchange.submit_order("AAA", "buy", 10, order_type="market", price=100.0)
    manager.halt(DAILY_LOSS_LIMIT, "earlier breach")
    executor._pending_closes["AAA"] = "close-1"
    attempts = []

    async def record_close(symbol, **kwargs):
        attempts.append(symbol)
        raise AssertionError("must not resubmit a close in flight")

    monkeypatch.setattr(executor, "_close_position", record_close)

    for _ in range(3):
        await orchestrator._enforce_account_risk_limits()

    assert attempts == []
    assert manager.evaluation_error is None
    assert sent == []


def _warmup_orchestrator(exchange, manager, hhmm=(9, 31), trade_executor=None):
    return SimpleNamespace(
        config=SimpleNamespace(
            notifications=SimpleNamespace(discord_webhook_url="https://discord.invalid/hook")
        ),
        market_scheduler=MockMarketScheduler(
            initial_date=datetime(2026, 7, 20, *hhmm), timezone="America/New_York"
        ),
        portfolio_risk_manager=manager,
        exchange=exchange,
        trade_executor=trade_executor,
    )


def _flat_mock() -> MockExchange:
    return MockExchange(initial_capital=10_000.0, commission_pct=0.0, partial_fill_probability=0.0)


@pytest.mark.asyncio
async def test_slow_warmup_crossing_the_open_with_a_flat_book_takes_a_late_snapshot(monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module

    sent = _capture_alerts(monkeypatch, warmup_module)
    manager = _manager()
    phase = WarmupPhaseManager(_warmup_orchestrator(_flat_mock(), manager, (9, 31)))

    assert await phase._take_session_equity_snapshot() is True

    assert manager.session_equity == 10_000.0
    assert manager.snapshot.late is True
    assert manager.snapshot.taken_at.hour == 9 and manager.snapshot.taken_at.minute == 31
    assert manager.entries_blocked_reason() is None
    assert sent == []


@pytest.mark.asyncio
async def test_late_snapshot_flag_survives_a_restart(tmp_path):
    path = tmp_path / "session_risk_state.json"
    manager = _manager(state_path=path)
    phase = WarmupPhaseManager(_warmup_orchestrator(_flat_mock(), manager, (10, 0)))
    assert await phase._take_session_equity_snapshot() is True

    restarted = _manager(state_path=path)
    restored = restarted.begin_session(SESSION)
    assert restored.late is True and restored.equity == 10_000.0


@pytest.mark.asyncio
async def test_restart_with_an_open_position_takes_no_late_snapshot_and_alerts_once(monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module

    sent = _capture_alerts(monkeypatch, warmup_module)
    exchange = _flat_mock()
    await exchange.set_price("AAA", 100.0)
    await exchange.submit_order("AAA", "buy", 10, order_type="market", price=100.0)
    manager = _manager()
    phase = WarmupPhaseManager(_warmup_orchestrator(exchange, manager, (10, 30)))

    assert await phase._take_session_equity_snapshot() is False
    assert await phase._take_session_equity_snapshot() is False

    assert manager.session_equity is None
    assert manager.entries_blocked_reason() == SNAPSHOT_FAILED
    assert "open positions: AAA" in manager.halt_detail
    assert [p.event_type for p in sent] == ["EQUITY_SNAPSHOT_FAILED"]


@pytest.mark.asyncio
async def test_restart_after_a_fill_today_takes_no_late_snapshot(monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module

    sent = _capture_alerts(monkeypatch, warmup_module)
    exchange = _flat_mock()
    await exchange.set_price("AAA", 100.0)
    await exchange.submit_order("AAA", "buy", 10, order_type="market", price=100.0)
    await exchange.submit_order("AAA", "sell", 10, order_type="market", price=100.0)
    assert await exchange.list_positions() == []  # flat, but it traded today
    manager = _manager()
    # Executions are stamped with the real clock, so use today's market date.
    now = datetime.now(ET)
    orchestrator = _warmup_orchestrator(exchange, manager, (10, 30))
    orchestrator.market_scheduler = MockMarketScheduler(
        initial_date=datetime(now.year, now.month, now.day, 23, 59),
        timezone="America/New_York",
    )

    assert await WarmupPhaseManager(orchestrator)._take_session_equity_snapshot() is False
    assert "execution(s) today" in manager.halt_detail
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_restart_with_only_cancelled_orders_today_takes_a_late_snapshot(monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module

    sent = _capture_alerts(monkeypatch, warmup_module)
    exchange = _flat_mock()
    await exchange.set_price("AAA", 100.0)
    resting = await exchange.submit_order(
        "AAA", "buy", 10, order_type="stop", price=105.0, stop_price=105.0
    )
    await exchange.cancel_order(resting.order_id)
    manager = _manager()

    phase = WarmupPhaseManager(_warmup_orchestrator(exchange, manager, (10, 30)))

    assert await phase._take_session_equity_snapshot() is True
    assert manager.snapshot.late is True
    assert sent == []


@pytest.mark.asyncio
async def test_restart_with_a_working_order_takes_no_late_snapshot(monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module

    _capture_alerts(monkeypatch, warmup_module)
    exchange = _flat_mock()
    await exchange.set_price("AAA", 100.0)
    await exchange.submit_order("AAA", "buy", 10, order_type="stop", price=105.0, stop_price=105.0)
    manager = _manager()

    phase = WarmupPhaseManager(_warmup_orchestrator(exchange, manager, (10, 30)))

    assert await phase._take_session_equity_snapshot() is False
    assert "working orders" in manager.halt_detail


@pytest.mark.asyncio
async def test_skipped_daily_loss_evaluation_keeps_entries_blocked(tmp_path, monkeypatch):
    orchestrator, manager, executor, exchange, sent = await _wired_orchestrator(
        tmp_path, monkeypatch, exchange_cls=NoNetLiquidationExchange
    )

    await orchestrator._enforce_account_risk_limits()

    assert manager.evaluation_error == NET_LIQUIDATION_UNAVAILABLE
    assert manager.entries_blocked_reason() == RISK_EVALUATION_FAILED

    orchestrator.exchange = MockExchange(
        initial_capital=10_000.0, commission_pct=0.0, partial_fill_probability=0.0
    )
    await orchestrator._enforce_account_risk_limits()
    assert manager.evaluation_error is None

@pytest.mark.asyncio
async def test_warmup_snapshot_rejects_missing_net_liquidation(monkeypatch):
    import vibe.trading_bot.core.phases.warmup as warmup_module

    sent = _capture_alerts(monkeypatch, warmup_module)

    class Exchange:
        async def get_account(self):
            return SimpleNamespace(broker_equity=None, equity=0.0, account_id="DU1")

    manager = _manager()
    orchestrator = SimpleNamespace(
        config=SimpleNamespace(
            notifications=SimpleNamespace(discord_webhook_url="https://discord.invalid/hook")
        ),
        market_scheduler=MockMarketScheduler(
            initial_date=datetime(2026, 7, 20, 9, 25), timezone="America/New_York"
        ),
        portfolio_risk_manager=manager,
        exchange=Exchange(),
    )

    assert await WarmupPhaseManager(orchestrator)._take_session_equity_snapshot() is False
    assert manager.entries_blocked_reason() == SNAPSHOT_FAILED
    assert len(sent) == 1
