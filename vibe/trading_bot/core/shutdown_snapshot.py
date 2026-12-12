"""Configured recovery snapshots, not arbitrary live-tree backup certification."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from typing import Callable

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked
from vibe.trading_bot.core.recovery_sets import MAX_COMPONENTS, component_name
from vibe.trading_bot.storage.sqlite_store import file_signature


def require_nonsecret_files(
    files: dict[str, Path], secrets: tuple[str, ...], check: Callable[[], None],
) -> None:
    """Refuse known credential bytes; commissioned classification still governs opaque files."""
    values = tuple(value.encode("utf-8") for value in secrets if value)
    if not values:
        raise LifecycleBlocked("Approved credential exclusions are unavailable")
    overlap = max(map(len, values)) - 1
    for path in files.values():
        check()
        with path.open("rb") as stream:
            tail = b""
            while chunk := stream.read(1048576):
                check()
                selected = tail + chunk
                if any(value in selected for value in values):
                    raise LifecycleBlocked("Recovery candidate contains excluded credential data")
                tail = selected[-overlap:] if overlap else b""
    check()


def tree_files(roots: dict[str, Path], check: Callable[[], None]) -> dict[str, Path]:
    files = {}
    for prefix, root in roots.items():
        check()
        if root.resolve() != root.absolute() or not root.is_dir() or root.is_symlink():
            raise LifecycleBlocked("Configured recovery root is unavailable or aliased")
        device = root.stat().st_dev
        for parent, directories, names in os.walk(root, followlinks=False):
            check()
            for name in (*directories, *names):
                path = Path(parent) / name
                row = path.lstat()
                if path.is_symlink() or row.st_dev != device:
                    raise LifecycleBlocked("Configured recovery tree contains an alias or foreign mount")
                if not (stat.S_ISDIR(row.st_mode) or stat.S_ISREG(row.st_mode)):
                    raise LifecycleBlocked("Configured recovery tree contains a special file")
            for name in names:
                path = Path(parent) / name
                if name == ".azure-runtime.lock" and path.parent == root and prefix == "data/trading-bot":
                    continue
                relative = component_name(prefix + "/" + path.relative_to(root).as_posix())
                files[relative] = path
                if len(files) > MAX_COMPONENTS:
                    raise LifecycleBlocked("Configured recovery inventory exceeds its bound")
    return files


def backup_database(source: Path, target: Path, check: Callable[[], None]) -> None:
    """SQLite online backup consolidates committed WAL content without copying SHM."""
    check()
    before = source.lstat()
    if (
        not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
        or source.resolve() != source.absolute()
    ):
        raise LifecycleBlocked("Configured database is missing or aliased")
    with closing(sqlite3.connect(source.absolute().as_uri() + "?mode=ro", uri=True, timeout=5)) as reader:
        if reader.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise LifecycleBlocked("Configured database failed complete integrity verification")
        with closing(sqlite3.connect(target)) as destination:
            reader.backup(destination, pages=256, progress=lambda *args: check(), sleep=.01)
            # A restored read-only WAL database would create unmanifested sidecars.
            if destination.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise LifecycleBlocked("Recovery database could not become a standalone snapshot")
            if destination.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise LifecycleBlocked("Recovery database failed restore integrity verification")
    check()
    if (source.stat().st_dev, source.stat().st_ino) != (before.st_dev, before.st_ino):
        raise LifecycleBlocked("Configured database changed identity during backup")
    with target.open("rb") as stream:
        os.fsync(stream.fileno())


def copy_file(source: Path, target: Path, check: Callable[[], None]) -> None:
    check()
    before = source.lstat()
    if (
        not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
        or source.resolve() != source.absolute()
    ):
        raise LifecycleBlocked("Configured recovery file is missing or aliased")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(source, flags)
    with os.fdopen(descriptor, "rb") as reader:
        if file_signature(os.fstat(reader.fileno())) != file_signature(before):
            raise LifecycleBlocked("Configured recovery file changed before copying")
        with target.open("xb") as writer:
            while chunk := reader.read(1048576):
                check()
                writer.write(chunk)
            writer.flush()
            os.fsync(writer.fileno())
        if (
            file_signature(os.fstat(reader.fileno())) != file_signature(before)
            or file_signature(source.lstat()) != file_signature(before)
        ):
            raise LifecycleBlocked("Configured recovery file changed while copying")
    check()
    def checksum(path):
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1048576):
                check()
                digest.update(chunk)
        return digest.digest()

    if checksum(target) != checksum(source) or file_signature(source.lstat()) != file_signature(before):
        raise LifecycleBlocked("Recovery file failed complete local readback")


def snapshot(
    roots: dict[str, Path], databases: set[Path], destination: Path,
    check: Callable[[], None], *, gateway_files: set[str] | None = None,
) -> dict[str, Path]:
    """Snapshot caller-quiesced configured sources; Gateway requires reviewed classification."""
    files = tree_files(roots, check)
    databases = {path.absolute() for path in databases}
    if not databases or not databases.issubset({path.absolute() for path in files.values()}):
        raise LifecycleBlocked("Required configured database history is incomplete")
    gateway = {name for name in files if name.startswith("gateway/")}
    if any(prefix.startswith("gateway/") for prefix in roots) and (
        gateway_files is None or gateway != gateway_files
    ):
        raise LifecycleBlocked("Gateway inventory lacks complete reviewed non-secret classification")
    sidecars = {Path(str(path) + suffix) for path in databases for suffix in ("-wal", "-shm")}
    result = {}
    for name, source in files.items():
        check()
        if source.absolute() in sidecars:
            continue
        if source.suffix == ".db" and source.absolute() not in databases:
            raise LifecycleBlocked("Unconfigured database requires source classification")
        target = destination.joinpath(*name.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if source.absolute() in databases:
            backup_database(source, target, check)
        else:
            copy_file(source, target, check)
        target.chmod(0o600)
        result[name] = target
    if tree_files(roots, check) != files:
        raise LifecycleBlocked("Configured namespace changed during snapshot")
    return result
