"""Actual SQLite ownership/disposal tests; no service or source operations."""

import asyncio
import os
import sqlite3
import shutil
import threading
from contextlib import closing
from pathlib import Path

import pytest

from vibe.tests.trading_bot.test_azure_session import (
    actual_store_classes, bootstrap, file_authority_extension,
)
from vibe.tests.trading_bot.test_daily_lifecycle import calendar
from vibe.tests.trading_bot.test_interactive_brokers_api import terminal_broker
from vibe.trading_bot.core import azure_session as module
from vibe.trading_bot.storage.ib_execution_store import IBExecutionStore
from vibe.trading_bot.storage.sqlite_store import ManagedSQLiteConnection, ManagedSQLiteCursor
from vibe.trading_bot.storage.trade_store import TradeStore


@pytest.mark.parametrize("legacy_identity", [(None, "synthetic-account"), ("", "synthetic-account"), ("legacy-id", None)])
def test_strict_trade_reconciliation_preserves_unidentified_rows_without_numeric_identity(
    tmp_path, legacy_identity,
):
    from types import SimpleNamespace
    from vibe.trading_bot.publishing.remote_data_publisher import RemoteDataPublisher
    from vibe.trading_bot.storage.dashboard_store import PublishOutboxStore

    trades, outbox = TradeStore(str(tmp_path / "trades.db")), PublishOutboxStore(str(tmp_path / "outbox.db"))
    connection = _connection(trades)
    connection.executemany(
        """INSERT INTO trades (
           trade_id, account_id, symbol, side, quantity, entry_price,
           entry_time, created_at, updated_at)
           VALUES (?, ?, 'QQQ', 'buy', 1, 100,
           '2026-12-04T14:35:00+00:00', '2026-12-04T14:35:00+00:00', '2026-12-04T14:35:00+00:00')""",
        [("retained-trade", "synthetic-account"), legacy_identity],
    )
    connection.commit()
    retained_rows = [tuple(row) for row in connection.execute("SELECT * FROM trades ORDER BY id")]
    publisher = RemoteDataPublisher(outbox, SimpleNamespace())
    try:
        assert publisher.reconcile_sources([trades], None, strict=True) == 1
        assert outbox.get_event("trade:retained-trade") is not None
        assert outbox.count_by_status("pending") == 1
        assert trades.unidentified_publication_rows() == 1
        assert len(trades.iter_publish_events()) == 2
        assert [tuple(row) for row in connection.execute("SELECT * FROM trades ORDER BY id")] == retained_rows
    finally:
        trades.close()
        outbox.close()


@pytest.mark.parametrize("store_index", range(6))
def test_closed_inventory_losslessly_hashes_both_nonfinite_native_real_signs(tmp_path, store_index):
    store = actual_store_classes()[store_index](str(tmp_path / "store.db"))
    connection = _connection(store)
    connection.execute("CREATE TABLE unknown_history(value REAL)")
    connection.executemany("INSERT INTO unknown_history VALUES (?)", [(float("inf"),), (float("-inf"),)])
    connection.commit()
    store.seal_and_close(1)
    inventory = store.retained_inventory()
    assert inventory == store.retained_inventory()
    assert inventory["tables"]["unknown_history"]["row_count"] == 2
    assert not store._connections._owners
    with pytest.raises(RuntimeError, match="sealed"):
        _connection(store)
    with closing(sqlite3.connect(Path(store.db_path).absolute().as_uri() + "?mode=ro", uri=True)) as readback:
        assert [row[0] for row in readback.execute("SELECT value FROM unknown_history ORDER BY rowid")] == [
            float("inf"), float("-inf"),
        ]
    positive = actual_store_classes()[store_index](str(tmp_path / "positive.db"))
    negative = actual_store_classes()[store_index](str(tmp_path / "negative.db"))
    try:
        for other, value in ((positive, float("inf")), (negative, float("-inf"))):
            other_connection = _connection(other)
            other_connection.execute("CREATE TABLE unknown_history(value REAL)")
            other_connection.execute("INSERT INTO unknown_history VALUES (?)", (value,))
            other_connection.commit()
            other.seal_and_close(1)
        assert positive.retained_inventory()["tables"]["unknown_history"]["rows_sha"] != (
            negative.retained_inventory()["tables"]["unknown_history"]["rows_sha"]
        )
    finally:
        positive.close()
        negative.close()


@pytest.mark.parametrize("store_index", range(6))
def test_closed_inventory_accounts_for_unknown_blob_and_without_rowid_history(tmp_path, store_index):
    store = actual_store_classes()[store_index](str(tmp_path / "store.db"))
    connection = _connection(store)
    connection.execute("CREATE TABLE unexplained_history(key TEXT PRIMARY KEY, value BLOB) WITHOUT ROWID")
    connection.execute("INSERT INTO unexplained_history VALUES ('synthetic', ?)", (b"\x00\xff",))
    connection.commit()
    with pytest.raises(RuntimeError, match="unverified"):
        store.retained_inventory()
    fingerprint = store.durable_fingerprint() if isinstance(store, IBExecutionStore) else None
    store.seal_and_close(1)
    first = store.retained_inventory()
    assert first["tables"]["unexplained_history"]["row_count"] == 1
    assert len(first["tables"]["unexplained_history"]["rows_sha"]) == 64
    assert first == store.retained_inventory()
    assert not store._connections._owners
    with pytest.raises(RuntimeError, match="sealed"):
        _connection(store)
    if fingerprint is not None:
        assert store.durable_fingerprint() == fingerprint
        assert not store._connections._owners
    with closing(sqlite3.connect(store.db_path)) as readback:
        assert readback.execute("SELECT value FROM unexplained_history").fetchone()[0] == b"\x00\xff"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [None, "pending", "foreign_thread"])
async def test_application_closes_registered_set_only_after_real_publisher_and_inventories_all_rows(
    tmp_path, terminal_broker, failure,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import (
        _close_driver_stores, _shutdown_driver,
    )
    from vibe.tests.trading_bot.test_source_closure import _wire_owner
    from vibe.trading_bot.storage.metrics_store import MetricsStore

    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    _wire_owner(driver, api)
    driver.operational_metrics_store = MetricsStore(str(tmp_path / "metrics.db"))
    stores = [store for _, store in driver._stop_stores()]
    handles = [_connection(store) for store in stores]
    for connection in handles:
        connection.execute("CREATE TABLE unexplained_history(value TEXT)")
        connection.execute("INSERT INTO unexplained_history VALUES ('retained-synthetic')")
        connection.execute("CREATE TABLE unknown_real_history(value REAL)")
        connection.executemany("INSERT INTO unknown_real_history VALUES (?)", [(float("inf"),), (float("-inf"),)])
        connection.commit()
    target = driver.dashboard_store
    foreign_entered, foreign_dispose = threading.Event(), threading.Event()
    foreign_handles, errors = [], []
    thread = None

    def foreign_owner():
        try:
            foreign_handles.append(_connection(target))
            foreign_entered.set()
            assert foreign_dispose.wait(5)
            target.close()
        except BaseException as error:
            errors.append(error)

    if failure == "foreign_thread":
        thread = threading.Thread(target=foreign_owner)
        thread.start()
        assert foreign_entered.wait(2)
    elif failure == "pending":
        _connection(target).execute("INSERT INTO unexplained_history VALUES ('pending-synthetic')")
    caller = asyncio.create_task(driver.shutdown())
    try:
        await asyncio.wait_for(transport.close_started.wait(), 2)
        assert not driver.remote_data_publisher._closing
        assert all(not handle._owner_closed for handle in handles)
        transport.finish()
        if failure is not None:
            with pytest.raises(RuntimeError, match="pending transactions|thread-affine"):
                await asyncio.wait_for(caller, 2)
            assert not driver._registered_stores_closed
            assert driver._retained_source_inventory is None
            assert all(not handle._owner_closed for handle in handles)
            if foreign_handles:
                assert not foreign_handles[0]._owner_closed
        else:
            await asyncio.wait_for(caller, 2)
            assert driver._registered_stores_closed
            assert all(handle._owner_closed for handle in handles)
            assert driver.remote_data_publisher._close_task.done()
            inventory = driver._retained_source_inventory
            assert len(inventory["stores"]) == 6 and inventory["missing_stores"] == []
            assert inventory["publication_coverage"] == "unverified"
            for name, store in driver._stop_stores():
                store.assert_connections_closed()
                assert inventory["stores"][name]["tables"]["unexplained_history"]["row_count"] == 1
                assert inventory["stores"][name]["tables"]["unexplained_history"]["publication_role"] == (
                    "unsupported_unverified"
                )
                assert inventory["stores"][name]["tables"]["unknown_real_history"] == {
                    **store.retained_inventory()["tables"]["unknown_real_history"],
                    "publication_role": "unsupported_unverified",
                }
            api.assert_closure_current(driver._azure_broker_closure)
    finally:
        transport.finish()
        foreign_dispose.set()
        if thread is not None:
            thread.join(3)
            assert not thread.is_alive() and not errors
        if failure == "pending":
            handles[3].rollback()
        await asyncio.gather(caller, return_exceptions=True)
        _close_driver_stores(driver)
        api.execution_store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", ["store", "registry", "path", "publisher", "publisher_outbox"])
async def test_first_stop_rejects_store_or_publisher_authority_replacement_before_sdk_close(
    tmp_path, terminal_broker, replacement,
):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import (
        _close_driver_stores, _shutdown_driver,
    )
    from vibe.tests.trading_bot.test_source_closure import _wire_owner
    from vibe.trading_bot.storage.sqlite_store import SQLiteConnectionRegistry

    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    _wire_owner(driver, api)
    original_store, original_publisher = driver.dashboard_outbox_store, driver.remote_data_publisher
    original_registry = original_store._connections
    original_path = original_store.db_path
    driver.request_shutdown()
    if replacement == "store":
        driver.dashboard_outbox_store = None
    elif replacement == "registry":
        original_store._connections = SQLiteConnectionRegistry()
    elif replacement == "path":
        original_store.db_path = tmp_path / "foreign.db"
    elif replacement == "publisher":
        driver.remote_data_publisher = SimpleNamespace(close=AsyncMock())
    else:
        original_publisher.outbox_store = None
    try:
        with pytest.raises(RuntimeError, match="store/publisher stop ownership changed"):
            await driver.shutdown()
        assert not transport.close_started.is_set()
        assert api.ib.isConnected()
        assert not original_publisher._closing
        assert not driver._registered_stores_closed
    finally:
        original_store._connections, original_store.db_path = original_registry, original_path
        driver.dashboard_outbox_store, driver.remote_data_publisher = original_store, original_publisher
        original_publisher.outbox_store = original_store
        _close_driver_stores(driver)


def _connection(store):
    return store._connection() if isinstance(store, IBExecutionStore) else store._get_connection()


def test_direct_managed_cursor_disposal_releases_its_actual_wal_reader(tmp_path):
    store = TradeStore(str(tmp_path / "store.db"))
    connection = _connection(store)
    connection.execute("CREATE TABLE held_reader(value INTEGER)")
    connection.executemany("INSERT INTO held_reader VALUES (?)", [(1,), (2,), (3,)])
    connection.commit()
    cursor = ManagedSQLiteCursor(connection)
    cursor.execute("SELECT value FROM held_reader")
    assert cursor.fetchone()[0] == 1
    assert cursor in connection._cursors
    with closing(sqlite3.connect(store.db_path, timeout=0.1)) as independent_writer:
        independent_writer.execute("INSERT INTO held_reader VALUES (4)")
        independent_writer.commit()
        store.seal_and_close(1)
        store.assert_connections_closed()
        assert independent_writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
        assert independent_writer.execute("SELECT COUNT(*) FROM held_reader").fetchone()[0] == 4
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        cursor.fetchone()


def test_direct_managed_cursor_cannot_rebind_its_native_connection_owner(tmp_path):
    first, second = TradeStore(str(tmp_path / "first.db")), TradeStore(str(tmp_path / "second.db"))
    cursor = ManagedSQLiteCursor(_connection(first))
    with pytest.raises(RuntimeError, match="rebinding"):
        cursor.__init__(_connection(second))
    with pytest.raises(RuntimeError, match="rebinding"):
        _connection(first).__init__(str(second.db_path))
    assert cursor.connection is _connection(first)
    first.seal_and_close(1)
    assert not _connection(second)._owner_closed
    second.seal_and_close(1)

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
        assert store.retained_inventory()["tables"]["inherited"]["row_count"] == 1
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


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native inventory candidate authority")
@pytest.mark.parametrize("replacement", ["root", "file"])
async def test_closed_inventory_rejects_restored_path_foreign_candidate(bootstrap, monkeypatch, replacement):
    root = bootstrap.roots["data/trading-bot"]
    path = module._required_stores(bootstrap.settings)[0]
    foreign_root, displaced_root = root.with_name("inventory-foreign"), root.with_name("inventory-displaced")
    shutil.copytree(root, foreign_root)
    foreign_path = foreign_root / path.relative_to(root)
    with closing(sqlite3.connect(foreign_path)) as connection:
        connection.execute("UPDATE inherited SET value = 'foreign-synthetic'")
        connection.commit()
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    store = TradeStore(str(path), file_binding=runtime.bind_store(str(path)))
    store.seal_and_close(1)
    expected = store.retained_inventory()
    original_bytes, foreign_bytes = path.read_bytes(), foreign_path.read_bytes()
    displaced_file = path.with_suffix(".inventory-displaced")
    connect, candidates = sqlite3.connect, []

    def opening(database, *args, **kwargs):
        if str(database) != path.absolute().as_uri() + "?mode=ro":
            return connect(database, *args, **kwargs)
        if replacement == "root":
            root.rename(displaced_root)
            foreign_root.rename(root)
        else:
            path.rename(displaced_file)
            foreign_path.rename(path)
        try:
            candidate = connect(database, *args, **kwargs)
            candidates.append(candidate)
            return candidate
        finally:
            if replacement == "root":
                root.rename(foreign_root)
                displaced_root.rename(root)
            else:
                path.rename(foreign_path)
                displaced_file.rename(path)

    monkeypatch.setattr(sqlite3, "connect", opening)
    try:
        with pytest.raises(sqlite3.OperationalError, match="connection file changed"):
            store.retained_inventory()
        assert len(candidates) == 1
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            candidates[0].execute("SELECT 1")
        assert path.read_bytes() == original_bytes and foreign_path.read_bytes() == foreign_bytes
        monkeypatch.setattr(sqlite3, "connect", connect)
        assert store.retained_inventory() == expected
        store.assert_connections_closed()
    finally:
        for candidate in candidates:
            candidate.close()
        await runtime.close()
        runtime._handles.close()
