"""Shared local SQLite connections and explicitly adopted file bindings."""

from __future__ import annotations

import os
import sqlite3
import stat
import threading
from dataclasses import dataclass
from pathlib import Path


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
        self._init_schema()

    def _require_binding(self, *, initial: bool) -> None:
        if self.file_binding is not None:
            self.file_binding.require_current(self.db_path, initial=initial)

    def _get_connection(self) -> sqlite3.Connection:
        with self._connection_lock:
            self._require_binding(initial=not self._adoption_opened)
            if getattr(self._local, "connection", None) is None:
                mode = "rw" if self.file_binding is not None else "rwc"
                candidate = sqlite3.connect(
                    self.db_path.absolute().as_uri() + f"?mode={mode}",
                    uri=True, timeout=self.timeout,
                )
                try:
                    # Recheck before any PRAGMA/schema operation can modify an
                    # unverified replacement or the original recovery state.
                    self._require_binding(initial=not self._adoption_opened)
                    candidate.row_factory = sqlite3.Row
                    candidate.execute("PRAGMA journal_mode=WAL")
                    if self.file_binding is not None:
                        candidate.execute("PRAGMA synchronous=FULL")
                    if self._busy_timeout_ms is not None:
                        candidate.execute(f"PRAGMA busy_timeout={self._busy_timeout_ms}")
                    self._require_binding(initial=False)
                    self._local.connection = candidate
                    self._adoption_opened = True
                except BaseException:
                    candidate.close()
                    raise
            return self._local.connection

    def _init_schema(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        """Close only this thread's connection; other writers are not joined."""
        if getattr(self._local, "connection", None) is not None:
            self._local.connection.close()
            self._local.connection = None
