"""Actual SQLite ownership/disposal tests; no service or source operations."""

import asyncio
import os
import sqlite3
import threading

import pytest

from vibe.tests.trading_bot.test_azure_session import (
    actual_store_classes, bootstrap, file_authority_extension,
)
from vibe.tests.trading_bot.test_daily_lifecycle import calendar
from vibe.trading_bot.core import azure_session as module
from vibe.trading_bot.storage.ib_execution_store import IBExecutionStore
from vibe.trading_bot.storage.sqlite_store import ManagedSQLiteConnection
from vibe.trading_bot.storage.trade_store import TradeStore


def _connection(store):
    return store._connection() if isinstance(store, IBExecutionStore) else store._get_connection()


@pytest.mark.parametrize("store_index", range(6))
def test_all_registered_closure_disposes_held_cursors_and_refuses_reopening(tmp_path, store_index):
    store = actual_store_classes()[store_index](str(tmp_path / "store.db"))
    connection = _connection(store)
    assert isinstance(connection, ManagedSQLiteConnection)
    cursor = connection.execute("SELECT 1 UNION ALL SELECT 2")
    assert cursor.fetchone()[0] == 1
    store.seal_and_close(1)
    store.assert_connections_closed()
    for access in (lambda: cursor.fetchone(), lambda: connection.execute("SELECT 1")):
        with pytest.raises(sqlite3.ProgrammingError):
            access()
    with pytest.raises(RuntimeError, match="sealed"):
        _connection(store)
    store.seal_and_close(1)


@pytest.mark.parametrize("store_class", [TradeStore, IBExecutionStore])
def test_foreign_thread_must_dispose_its_actual_connection_before_global_closure(tmp_path, store_class):
    store = store_class(str(tmp_path / "store.db"))
    main_connection = _connection(store)
    entered, dispose = threading.Event(), threading.Event()
    errors = []

    def owner():
        try:
            connection = _connection(store)
            connection.execute("SELECT 1").fetchall()
            entered.set()
            assert dispose.wait(3)
            store.close()
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=owner)
    thread.start()
    try:
        assert entered.wait(2)
        with pytest.raises(RuntimeError, match="thread-affine"):
            store.seal_and_close(1)
        assert not main_connection._owner_closed
        with pytest.raises(RuntimeError, match="unverified"):
            store.assert_connections_closed()
        with pytest.raises(RuntimeError, match="sealed"):
            _connection(store)
    finally:
        dispose.set()
        thread.join(3)
    assert not thread.is_alive()
    assert not errors
    store.seal_and_close(1)
    store.assert_connections_closed()


@pytest.mark.parametrize("store_class", [TradeStore, IBExecutionStore])
def test_pending_transaction_is_refused_without_rollback_or_partial_close(tmp_path, store_class):
    store = store_class(str(tmp_path / "store.db"))
    connection = _connection(store)
    connection.execute("CREATE TABLE pending_test(value TEXT)")
    connection.execute("INSERT INTO pending_test VALUES ('synthetic-pending')")
    with pytest.raises(RuntimeError, match="pending transactions"):
        store.seal_and_close(1)
    assert connection.in_transaction and not connection._owner_closed
    assert connection.execute("SELECT value FROM pending_test").fetchone()[0] == "synthetic-pending"
    connection.rollback()
    store.seal_and_close(1)
    store.assert_connections_closed()


def test_legacy_rollback_on_close_cannot_be_credited_as_successful_writer_closure(tmp_path):
    store = TradeStore(str(tmp_path / "store.db"))
    connection = _connection(store)
    connection.execute("CREATE TABLE pending_test(value TEXT)")
    connection.execute("INSERT INTO pending_test VALUES ('synthetic-pending')")
    store.close()
    with pytest.raises(RuntimeError, match="lost pending writes"):
        store.seal_and_close(1)
    with pytest.raises(RuntimeError, match="unverified"):
        store.assert_connections_closed()
    with sqlite3.connect(store.db_path) as readback:
        assert readback.execute("SELECT COUNT(*) FROM pending_test").fetchone()[0] == 0


def test_active_sqlite_callback_cannot_close_the_connection_under_itself(tmp_path):
    store = TradeStore(str(tmp_path / "store.db"))
    connection = _connection(store)
    refused = []

    def callback():
        with pytest.raises(RuntimeError, match="operations or pending"):
            store.seal_and_close(1)
        refused.append(True)
        assert not connection._owner_closed
        return 1

    connection.create_function("owned_callback", 0, callback)
    assert connection.execute("SELECT owned_callback()").fetchone()[0] == 1
    assert refused == [True]
    store.seal_and_close(1)
    store.assert_connections_closed()


def test_native_backup_retains_both_actual_store_connections_during_progress(tmp_path):
    source = TradeStore(str(tmp_path / "source.db"))
    target = TradeStore(str(tmp_path / "target.db"))
    source_connection, target_connection = _connection(source), _connection(target)
    progress_calls = []

    def progress(*args):
        for store, connection in ((source, source_connection), (target, target_connection)):
            with pytest.raises(RuntimeError, match="operations or pending"):
                store.seal_and_close(0.1)
            assert not connection._owner_closed
        progress_calls.append(True)

    source_connection.backup(target_connection, pages=1, progress=progress)
    assert progress_calls
    for store in (source, target):
        store.seal_and_close(1)
        store.assert_connections_closed()


@pytest.mark.parametrize("store_class", [TradeStore, IBExecutionStore])
def test_registration_lock_timeout_seals_future_opening_without_closing_live_handle(tmp_path, store_class):
    store = store_class(str(tmp_path / "store.db"))
    connection = _connection(store)
    with store._connection_lock:
        with pytest.raises(RuntimeError, match="registration did not join"):
            store.seal_and_close(0.01)
    assert not connection._owner_closed
    with pytest.raises(RuntimeError, match="sealed"):
        _connection(store)
    with pytest.raises(RuntimeError, match="unverified"):
        store.assert_connections_closed()
    store.seal_and_close(1)
    store.assert_connections_closed()


@pytest.mark.parametrize("store_class", [TradeStore, IBExecutionStore])
@pytest.mark.parametrize("timeout", [True, 0, float("inf"), float("nan")])
def test_invalid_terminal_wait_is_rejected_before_disposal(tmp_path, store_class, timeout):
    store = store_class(str(tmp_path / "store.db"))
    connection = _connection(store)
    try:
        with pytest.raises(ValueError, match="finite positive"):
            store.seal_and_close(timeout)
        assert _connection(store) is connection
        assert not connection._owner_closed
    finally:
        store.close()


@pytest.mark.parametrize("store_class", [TradeStore, IBExecutionStore])
def test_registration_sealed_inside_opening_closes_candidate_without_publication(
    tmp_path, monkeypatch, store_class,
):
    store = store_class(str(tmp_path / "store.db"))
    store.close()
    connect = sqlite3.connect
    candidates = []

    def opening(*args, **kwargs):
        candidate = connect(*args, **kwargs)
        candidates.append(candidate)
        store._connections.begin_close()
        return candidate

    monkeypatch.setattr(sqlite3, "connect", opening)
    with pytest.raises(RuntimeError, match="sealed"):
        _connection(store)
    assert len(candidates) == 1 and candidates[0]._owner_closed
    assert getattr(store._local, "connection", None) is None
    assert not store._connections._owners
    store.seal_and_close(1)
    store.assert_connections_closed()


@pytest.mark.asyncio
async def test_journal_fingerprint_thread_disposes_new_thread_local_connection(tmp_path):
    store = IBExecutionStore(str(tmp_path / "journal.db"))
    main_connection = _connection(store)
    expected = store.durable_fingerprint()
    assert await asyncio.to_thread(store.durable_fingerprint) == expected
    assert list(store._connections._owners) == [main_connection]
    store.seal_and_close(1)
    store.assert_connections_closed()


@pytest.mark.asyncio
async def test_failed_journal_verification_worker_also_disposes_its_new_connection(tmp_path, monkeypatch):
    store = IBExecutionStore(str(tmp_path / "journal.db"))
    main_connection = _connection(store)
    verify = store.require_durable_write_state

    def fail_after_opening():
        verify()
        raise RuntimeError("Synthetic journal readback failure")

    monkeypatch.setattr(store, "require_durable_write_state", fail_after_opening)
    with pytest.raises(RuntimeError, match="Synthetic journal readback failure"):
        await asyncio.to_thread(store.durable_fingerprint)
    assert list(store._connections._owners) == [main_connection]
    assert not main_connection._owner_closed
    store.seal_and_close(1)
    store.assert_connections_closed()


def test_native_disposal_failure_stays_unverified_after_owner_repairs_handle(tmp_path, monkeypatch):
    store = TradeStore(str(tmp_path / "store.db"))
    connection = _connection(store)
    close = connection.close

    def fail_close():
        raise RuntimeError("Synthetic native disposal failure")

    monkeypatch.setattr(connection, "close", fail_close)
    with pytest.raises(RuntimeError, match="Synthetic native disposal failure"):
        store.seal_and_close(1)
    assert not connection._owner_closed
    monkeypatch.setattr(connection, "close", close)
    store.close()
    assert connection._owner_closed
    with pytest.raises(RuntimeError, match="disposal failed"):
        store.seal_and_close(1)
    with pytest.raises(RuntimeError, match="unverified"):
        store.assert_connections_closed()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered connection disposal")
@pytest.mark.parametrize("store_index", range(6))
async def test_actual_adopted_stores_close_their_registered_native_connections(bootstrap, store_index):
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    path = module._required_stores(bootstrap.settings)[store_index]
    store = actual_store_classes()[store_index](
        str(path), file_binding=runtime.bind_store(str(path)),
    )
    connection = _connection(store)
    cursor = connection.execute("SELECT value FROM inherited")
    try:
        assert cursor.fetchone()[0] == "synthetic-history"
        store.seal_and_close(1)
        store.assert_connections_closed()
        with pytest.raises(sqlite3.ProgrammingError):
            cursor.fetchone()
        with pytest.raises(RuntimeError, match="sealed"):
            _connection(store)
        with sqlite3.connect(path) as readback:
            assert readback.execute("SELECT value FROM inherited").fetchone()[0] == "synthetic-history"
    finally:
        store.close()
        await runtime.close()
        runtime._handles.close()
