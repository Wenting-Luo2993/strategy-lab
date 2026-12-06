"""Shared local SQLite connections and explicitly adopted file bindings."""

from __future__ import annotations

import os
import sqlite3
import stat
import threading
import math
import weakref
import hashlib
import json
from contextlib import closing
from time import monotonic
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from typing import Any, Callable, TypeVar


T = TypeVar("T")


def _sqlite_call(method: Callable[..., T]) -> Callable[..., T]:
    @wraps(method)
    def guarded(self, *args: Any, **kwargs: Any) -> T:
        owner = self if isinstance(self, ManagedSQLiteConnection) else self.connection
        if not isinstance(owner, ManagedSQLiteConnection):
            raise RuntimeError("SQLite operation has no retained connection owner")
        owner._active_calls += 1
        try:
            return method(self, *args, **kwargs)
        finally:
            owner._active_calls -= 1

    return guarded


class ManagedSQLiteCursor(sqlite3.Cursor):
    def __init__(self, connection: sqlite3.Connection):
        if hasattr(self, "_registered_owner"):
            raise RuntimeError("Managed SQLite cursor rebinding is unsupported")
        if not isinstance(connection, ManagedSQLiteConnection):
            raise RuntimeError("Managed SQLite cursor requires its retained connection owner")
        super().__init__(connection)
        self._registered_owner = connection
        connection._cursors.add(self)

    execute = _sqlite_call(sqlite3.Cursor.execute)
    executemany = _sqlite_call(sqlite3.Cursor.executemany)
    executescript = _sqlite_call(sqlite3.Cursor.executescript)
    fetchone = _sqlite_call(sqlite3.Cursor.fetchone)
    fetchmany = _sqlite_call(sqlite3.Cursor.fetchmany)
    fetchall = _sqlite_call(sqlite3.Cursor.fetchall)
    __next__ = _sqlite_call(sqlite3.Cursor.__next__)


class ManagedSQLiteConnection(sqlite3.Connection):
    """Keep native thread affinity; retain cursors for actual terminal disposal."""

    def __init__(self, *args: Any, **kwargs: Any):
        if hasattr(self, "_owner_closed"):
            raise RuntimeError("Managed SQLite connection rebinding is unsupported")
        super().__init__(*args, **kwargs)
        self._cursors: weakref.WeakSet[sqlite3.Cursor] = weakref.WeakSet()
        self._active_calls = 0
        self._owner_closed = False
        self._closed_with_pending_writes = False

    def cursor(self, factory=None) -> sqlite3.Cursor:
        if factory is not None and factory is not ManagedSQLiteCursor:
            raise RuntimeError("Untracked SQLite cursor factories are unsupported")
        return super().cursor(ManagedSQLiteCursor)

    def execute(self, *args: Any, **kwargs: Any) -> sqlite3.Cursor:
        return self.cursor().execute(*args, **kwargs)

    def executemany(self, *args: Any, **kwargs: Any) -> sqlite3.Cursor:
        return self.cursor().executemany(*args, **kwargs)

    def executescript(self, *args: Any, **kwargs: Any) -> sqlite3.Cursor:
        return self.cursor().executescript(*args, **kwargs)

    commit = _sqlite_call(sqlite3.Connection.commit)
    rollback = _sqlite_call(sqlite3.Connection.rollback)
    __exit__ = _sqlite_call(sqlite3.Connection.__exit__)

    @_sqlite_call
    def backup(self, target: sqlite3.Connection, *args: Any, **kwargs: Any) -> None:
        if isinstance(target, ManagedSQLiteConnection):
            target._active_calls += 1
        try:
            super().backup(target, *args, **kwargs)
        finally:
            if isinstance(target, ManagedSQLiteConnection):
                target._active_calls -= 1

    def blobopen(self, *args: Any, **kwargs: Any):
        raise RuntimeError("Untracked SQLite blob handles are unsupported")

    def deserialize(self, *args: Any, **kwargs: Any):
        raise RuntimeError("SQLite database rebinding is unsupported")

    def close(self) -> None:
        if self._owner_closed:
            return
        if self._active_calls:
            raise RuntimeError("An active SQLite operation cannot close its own connection")
        self._closed_with_pending_writes = self.in_transaction
        for cursor in list(self._cursors):
            cursor.close()
        super().close()
        self._owner_closed = True


class SQLiteConnectionRegistry:
    """All registration/disposal occurs under the store's connection lock."""

    def __init__(self):
        self._owners: dict[ManagedSQLiteConnection, threading.Thread] = {}
        self._sealed = threading.Event()
        self._failed = False

    def begin_close(self) -> None:
        self._sealed.set()

    def require_live(self) -> None:
        if self._sealed.is_set():
            raise RuntimeError("SQLite connection registration is terminally sealed")

    def register(self, connection: sqlite3.Connection) -> None:
        self.require_live()
        if not isinstance(connection, ManagedSQLiteConnection):
            raise RuntimeError("SQLite candidate has no retained cursor/connection authority")
        self._owners[connection] = threading.current_thread()

    def close_current(self, connection: ManagedSQLiteConnection) -> None:
        try:
            connection.close()
        except BaseException:
            self._failed = True
            raise
        self._failed |= connection._closed_with_pending_writes
        self._owners.pop(connection, None)

    def seal_and_close(self, *, require_authority: bool) -> None:
        self.require_ready_to_close(require_authority=require_authority)
        for connection in list(self._owners):
            self.close_current(connection)

    def require_ready_to_close(self, *, require_authority: bool) -> None:
        self.begin_close()
        for connection in list(self._owners):
            if connection._owner_closed:
                self._failed |= connection._closed_with_pending_writes
                del self._owners[connection]
        if self._failed:
            raise RuntimeError("SQLite connection disposal failed or lost pending writes; reconciliation is required")
        if any(owner is not threading.current_thread() for owner in self._owners.values()):
            raise RuntimeError("SQLite connection owners have not disposed their thread-affine handles")
        if any(connection._active_calls or connection.in_transaction for connection in self._owners):
            raise RuntimeError("SQLite operations or pending transactions have not joined")
        # Validate the entire set before closing any connection.
        if require_authority:
            for connection in self._owners:
                require_connection_authority(connection)

    def assert_closed(self) -> None:
        if not self._sealed.is_set() or self._failed or self._owners:
            raise RuntimeError("All registered SQLite connection closure is unverified")


def require_close_timeout(timeout_seconds: float) -> None:
    if (
        isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
    ):
        raise ValueError("SQLite closure requires a finite positive timeout")


FILE_AUTHORITY_EXTENSION = Path(__file__).with_name("sqlite_file_authority.so")


def install_connection_authority(connection: sqlite3.Connection) -> None:
    """Load reviewed native VFS verification without leaving loading enabled."""
    connection.enable_load_extension(True)
    try:
        connection.load_extension(str(FILE_AUTHORITY_EXTENSION))
    finally:
        connection.enable_load_extension(False)


def require_connection_authority(connection: sqlite3.Connection) -> None:
    row = connection.execute("SELECT strategy_lab_file_current()").fetchone()
    if row is None or row[0] != 1:
        raise RuntimeError("Adopted SQLite connection authority could not be verified")


def retained_sqlite_inventory(path: Path, binding: SQLiteFileBinding | None) -> dict[str, Any]:
    """Bound every retained table, including unsupported history, without exporting rows."""
    deadline = monotonic() + 5
    if binding is not None:
        binding.require_current(path, initial=False)
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
        or path.resolve() != path.absolute()
    ):
        raise RuntimeError("Retained SQLite inventory requires an unaliased regular file")
    identity = info.st_dev, info.st_ino
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=5)) as connection:
        if binding is not None:
            binding.require_current(path, initial=False)
            install_connection_authority(connection)
        connection.row_factory = sqlite3.Row
        connection.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
        connection.execute("BEGIN")
        if [tuple(row) for row in connection.execute("PRAGMA quick_check")] != [("ok",)]:
            raise RuntimeError("Retained SQLite inventory integrity verification failed")
        schema = [dict(row) for row in connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
        )]
        tables = {}
        for item in schema:
            if item["type"] != "table":
                continue
            name = item["name"]
            quoted = '"' + name.replace('"', '""') + '"'
            rows = []
            for row in connection.execute(f"SELECT * FROM {quoted}"):
                if monotonic() >= deadline:
                    raise TimeoutError("Retained SQLite inventory timed out")
                values = [
                    {"sqlite_blob": value.hex()} if isinstance(value, bytes)
                    else {"sqlite_real": value.hex()} if isinstance(value, float) and not math.isfinite(value)
                    else value
                    for value in row
                ]
                rows.append(hashlib.sha256(json.dumps(
                    values, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
                ).encode()).hexdigest())
            tables[name] = {
                "row_count": len(rows),
                "rows_sha": hashlib.sha256("".join(sorted(rows)).encode()).hexdigest(),
            }
        if binding is not None:
            binding.require_current(path, initial=False)
            require_connection_authority(connection)
        info = path.lstat()
        if (
            (info.st_dev, info.st_ino) != identity or info.st_nlink != 1
            or path.resolve() != path.absolute() or monotonic() >= deadline
        ):
            raise RuntimeError("Retained SQLite inventory identity or deadline was invalidated")
        return {
            "schema_sha": hashlib.sha256(json.dumps(
                schema, sort_keys=True, separators=(",", ":"), allow_nan=False,
            ).encode()).hexdigest(),
            "tables": tables,
        }


def file_signature(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@dataclass(frozen=True)
class SQLiteFileBinding:
    """Retained recovery file/root descriptors; not a writer-closure proof."""

    path: Path
    signature: tuple[int, int, int, int, int]
    descriptor: int
    root: Path
    root_descriptor: int
    root_identity: tuple[int, int]
    sidecars: tuple[tuple[Path, tuple[int, int, int, int, int] | None], ...] = ()

    def require_current(self, path: Path, *, initial: bool) -> None:
        if path.absolute() != self.path or self.root not in self.path.parents:
            raise RuntimeError("SQLite path conflicts with its verified recovery binding")
        root, opened_root = self.root.lstat(), os.fstat(self.root_descriptor)
        if (
            not stat.S_ISDIR(root.st_mode)
            or (root.st_dev, root.st_ino) != self.root_identity
            or (opened_root.st_dev, opened_root.st_ino) != self.root_identity
            or self.root.resolve() != self.root
        ):
            raise RuntimeError("Verified recovery root was replaced before SQLite access")
        current, opened = self.path.lstat(), os.fstat(self.descriptor)
        if (
            not stat.S_ISREG(current.st_mode) or not stat.S_ISREG(opened.st_mode)
            or current.st_nlink != 1 or opened.st_nlink != 1
            or (current.st_dev, current.st_ino) != self.signature[:2]
            or (opened.st_dev, opened.st_ino) != self.signature[:2]
            or self.path.resolve() != self.path
        ):
            raise RuntimeError("Adopted SQLite file was replaced or aliased")
        if initial and (
            file_signature(current) != self.signature or file_signature(opened) != self.signature
        ):
            raise RuntimeError("Adopted SQLite state changed after verified recovery")
        if initial:
            for sidecar, expected in self.sidecars:
                try:
                    info = sidecar.lstat()
                except FileNotFoundError:
                    if expected is not None:
                        raise RuntimeError("Adopted SQLite sidecar disappeared after verified recovery") from None
                else:
                    if (
                        expected is None or file_signature(info) != expected
                        or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    ):
                        raise RuntimeError("Adopted SQLite sidecar changed after verified recovery")


class SQLiteStore:
    """Thread-local WAL helper; adopted stores never create missing files."""

    def __init__(
        self, db_path: str, timeout: float = 30.0, *,
        file_binding: SQLiteFileBinding | None = None,
        busy_timeout_ms: int | None = 5000,
    ):
        self.db_path = Path(db_path)
        self.file_binding = file_binding
        if file_binding is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            file_binding.require_current(self.db_path, initial=True)
        self.timeout = timeout
        self._busy_timeout_ms = busy_timeout_ms
        self._adoption_opened = False
        self._local = threading.local()
        self._lock = threading.Lock()
        self._connection_lock = threading.Lock()
        self._connections = SQLiteConnectionRegistry()
        self._init_schema()

    def _require_binding(self, *, initial: bool) -> None:
        if self.file_binding is not None:
            self.file_binding.require_current(self.db_path, initial=initial)

    def _get_connection(self) -> sqlite3.Connection:
        with self._connection_lock:
            self._connections.require_live()
            self._require_binding(initial=not self._adoption_opened)
            if getattr(self._local, "connection", None) is None:
                mode = "rw" if self.file_binding is not None else "rwc"
                candidate = sqlite3.connect(
                    self.db_path.absolute().as_uri() + f"?mode={mode}",
                    uri=True, timeout=self.timeout, factory=ManagedSQLiteConnection,
                )
                try:
                    # Recheck before any PRAGMA/schema operation can modify an
                    # unverified replacement or the original recovery state.
                    self._require_binding(initial=not self._adoption_opened)
                    if self.file_binding is not None:
                        install_connection_authority(candidate)
                    candidate.row_factory = sqlite3.Row
                    candidate.execute("PRAGMA journal_mode=WAL")
                    if self.file_binding is not None:
                        candidate.execute("PRAGMA synchronous=FULL")
                    if self._busy_timeout_ms is not None:
                        candidate.execute(f"PRAGMA busy_timeout={self._busy_timeout_ms}")
                    self._require_binding(initial=False)
                    if self.file_binding is not None:
                        require_connection_authority(candidate)
                    self._connections.register(candidate)
                    self._local.connection = candidate
                    self._adoption_opened = True
                except BaseException:
                    candidate.close()
                    raise
            elif self.file_binding is not None:
                require_connection_authority(self._local.connection)
            return self._local.connection

    def _init_schema(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        """Dispose this owner's handles; this does not seal other registration."""
        with self._connection_lock:
            if getattr(self._local, "connection", None) is not None:
                self._connections.close_current(self._local.connection)
                self._local.connection = None

    def seal_and_close(self, timeout_seconds: float) -> None:
        require_close_timeout(timeout_seconds)
        self._connections.begin_close()
        if not self._connection_lock.acquire(timeout=timeout_seconds):
            raise RuntimeError("SQLite connection registration did not join")
        try:
            self._require_binding(initial=False)
            self._connections.seal_and_close(require_authority=self.file_binding is not None)
            self._local.connection = None
            self._connections.assert_closed()
        finally:
            self._connection_lock.release()

    def assert_connections_closed(self) -> None:
        with self._connection_lock:
            self._connections.assert_closed()

    def retained_inventory(self) -> dict[str, Any]:
        self.assert_connections_closed()
        return retained_sqlite_inventory(self.db_path, self.file_binding)
