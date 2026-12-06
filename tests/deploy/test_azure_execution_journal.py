"""Durable journal readback faults; synthetic SQLite only, no broker connection."""

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from vibe.trading_bot.storage.ib_execution_store import IBExecutionStore


@pytest.fixture
def journal(tmp_path):
    store = IBExecutionStore(str(tmp_path / "journal.db"))
    store.upsert_execution({
        "execution_id": "synthetic", "broker_order_id": "101", "account_id": "DU-SYNTHETIC",
        "symbol": "QQQ", "side": "buy", "quantity": 1, "price": 100,
        "filled_at": datetime(2026, 12, 4, 15, tzinfo=timezone.utc),
        "trade_currency": "USD", "commission": 1, "commission_currency": "USD",
    })
    yield store
    store.close()


def test_committed_wal_readback_survives_reopen_and_detects_commission_change(journal):
    assert journal.db_path.with_name(journal.db_path.name + "-wal").stat().st_size > 0
    original = journal.durable_fingerprint()
    journal.close()
    assert journal.durable_fingerprint() == original
    row = journal.get_execution("synthetic")
    journal.upsert_execution({**row, "commission": 2})
    assert journal.durable_fingerprint() != original


@pytest.mark.parametrize("failure", ["uncommitted", "weak_sync", "corrupt_schema"])
def test_journal_cannot_certify_uncommitted_or_weak_or_corrupt_state(journal, failure):
    connection = journal._connection()
    if failure == "uncommitted":
        connection.execute("UPDATE ib_executions SET price=200")
    elif failure == "weak_sync":
        connection.execute("PRAGMA synchronous=OFF")
    else:
        connection.execute("PRAGMA writable_schema=ON")
        connection.execute("UPDATE sqlite_master SET sql='invalid' WHERE name='ib_executions'")
        connection.commit()
    with pytest.raises((RuntimeError, sqlite3.Error)):
        journal.durable_fingerprint()


def test_hardlinked_journal_is_not_verified(journal, tmp_path):
    os.link(journal.db_path, tmp_path / "alias.db")
    with pytest.raises(RuntimeError, match="aliased"):
        journal.durable_fingerprint()


@pytest.mark.skipif(os.name == "nt", reason="Native Linux replacement of an open SQLite inode")
def test_replaced_open_journal_is_not_rebound_to_new_disk_file(journal, tmp_path):
    journal.db_path.rename(tmp_path / "displaced.db")
    journal.db_path.write_bytes(b"not the opened journal")
    with pytest.raises(RuntimeError, match="replaced"):
        journal.durable_fingerprint()
    with ThreadPoolExecutor(max_workers=1) as worker:
        with pytest.raises(RuntimeError, match="replaced"):
            worker.submit(journal.durable_fingerprint).result(timeout=6)


@pytest.mark.skipif(os.name == "nt", reason="Native Linux replacement inside a second-thread SQLite open")
def test_connect_window_replacement_cannot_publish_or_rebind_a_new_connection(journal, tmp_path, monkeypatch):
    import vibe.trading_bot.storage.ib_execution_store as module

    original_connection = journal._connection()
    first_binding = journal._file_identity
    clone_path = tmp_path / "valid-clone.db"
    with sqlite3.connect(clone_path) as clone:
        original_connection.backup(clone)
        clone.execute("PRAGMA journal_mode=DELETE")
        assert clone.execute("PRAGMA quick_check").fetchone() == ("ok",)
    clone.close()
    connect = sqlite3.connect
    candidates = []

    def replace_in_connect_window(*args, **kwargs):
        os.replace(clone_path, journal.db_path)
        candidate = connect(*args, **kwargs)
        candidates.append(candidate)
        return candidate

    def second_thread():
        with pytest.raises(RuntimeError, match="replaced during connection opening"):
            journal._connection()
        assert getattr(journal._local, "connection", None) is None
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            candidates[0].execute("SELECT 1")

    with monkeypatch.context() as scoped:
        scoped.setattr(module.sqlite3, "connect", replace_in_connect_window)
        with ThreadPoolExecutor(max_workers=1) as worker:
            worker.submit(second_thread).result(timeout=6)
    assert journal._file_identity == first_binding
    assert original_connection.execute("SELECT COUNT(*) FROM ib_executions").fetchone()[0] == 1


@pytest.mark.skipif(os.name == "nt", reason="Native Linux symlink path contract")
def test_symlink_journal_is_not_verified(journal, tmp_path):
    alias = tmp_path / "alias.db"
    alias.symlink_to(journal.db_path)
    journal.db_path = alias
    with pytest.raises(RuntimeError, match="aliased|replaced"):
        journal.durable_fingerprint()


def test_journal_verification_stops_at_deadline(journal, monkeypatch):
    import vibe.trading_bot.storage.ib_execution_store as module

    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=Mock(side_effect=[0] + [6] * 1000)))
    with pytest.raises((RuntimeError, TimeoutError, sqlite3.Error)):
        journal.durable_fingerprint()


def test_journal_verification_lock_is_bounded(journal):
    with journal._lock:
        with pytest.raises(TimeoutError, match="lock timed out"):
            journal.durable_fingerprint()
