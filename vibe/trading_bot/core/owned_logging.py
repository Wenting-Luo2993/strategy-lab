"""Owned logging IO and initial recovery authority, not snapshot certification."""

from __future__ import annotations

import asyncio
import errno
import logging
import math
import os
import stat
import sys
import threading
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from vibe.trading_bot.core.durable_files import DurableFileError, _require_directory, _signature
from vibe.trading_bot.data.owned_work import OwnedSourceWork
from vibe.trading_bot.core.recovery_sets import MAX_COMPONENTS


def _require_close_timeout(timeout_seconds: float) -> None:
    if (
        isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
    ):
        raise ValueError("Logging close requires a finite positive timeout")


@dataclass(frozen=True)
class LoggingRecoveryBinding:
    directory: Path
    root: Path
    root_descriptor: int
    root_identity: tuple[int, int]
    directory_identity: tuple[int, int] | None
    files: tuple[tuple[str, tuple[int, int, int, int, int]], ...]
    expected_uid: int

    def __post_init__(self) -> None:
        if (
            self.root != self.root.absolute() or self.directory != self.directory.absolute()
            or (self.directory != self.root and self.directory.parent != self.root)
            or type(self.root_descriptor) is not int or self.root_descriptor < 0
            or type(self.expected_uid) is not int or self.expected_uid < 0
            or type(self.root_identity) is not tuple
            or type(self.files) is not tuple or len(self.files) > MAX_COMPONENTS
            or (self.directory_identity is None and (self.files or self.directory == self.root))
        ):
            raise ValueError("Unsupported recovered logging binding")
        for identity in (self.root_identity, self.directory_identity):
            if identity is not None and (
                type(identity) is not tuple or len(identity) != 2
                or any(type(value) is not int or value < 0 for value in identity)
            ):
                raise ValueError("Unsupported recovered logging directory identity")
        names = set()
        for name, signature in self.files:
            if (
                not isinstance(name, str) or not name or Path(name).name != name
                or "\\" in name
                or name in {".", ".."} or name in names
                or type(signature) is not tuple or len(signature) != 5
                or any(type(value) is not int for value in signature)
                or any(value < 0 for value in signature[:3])
            ):
                raise ValueError("Unsupported recovered logging file signature")
            names.add(name)

    def require_root(self) -> None:
        if os.name != "posix":
            raise DurableFileError("Recovered logging requires native Linux authority")
        _require_directory(self.root, self.root_descriptor, self.root_identity)
        row = os.fstat(self.root_descriptor)
        if row.st_uid != self.expected_uid or stat.S_IMODE(row.st_mode) & 0o022:
            raise DurableFileError("Restricted recovered logging root required")

    def require_directory(self, descriptor: int, identity: tuple[int, int]) -> None:
        self.require_root()
        if self.directory_identity is not None and identity != self.directory_identity:
            raise DurableFileError("Original recovered logging directory required")
        _require_directory(self.directory, descriptor, identity)
        named = (
            os.fstat(self.root_descriptor) if self.directory == self.root else os.stat(
                self.directory.name, dir_fd=self.root_descriptor, follow_symlinks=False,
            )
        )
        if (
            (named.st_dev, named.st_ino) != identity or named.st_dev != self.root_identity[0]
            or named.st_uid != self.expected_uid or stat.S_IMODE(named.st_mode) & 0o022
        ):
            raise DurableFileError("Logging directory is outside its original recovered root")

    def signature(self, name: str) -> tuple[int, int, int, int, int] | None:
        return next((signature for selected, signature in self.files if selected == name), None)


class OwnedRotatingFileHandler(RotatingFileHandler):
    def __init__(
        self, filename: str, *, maxBytes: int, backupCount: int,
        recovery: LoggingRecoveryBinding | None = None,
    ):
        self._initializing = True
        self._source_work = self._work_owner = OwnedSourceWork()
        self._calls = self._context_owner = threading.local()
        self._count_lock = self._count_owner = threading.Lock()
        self._active_calls = 0
        self._join_caller: asyncio.Task | None = None
        self._disposed = False
        self._directory = self._directory_owner = None
        self._directory_handles = self._directory_handles_owner = ExitStack()
        self._recovery = self._recovery_owner = recovery
        self.stream = None
        try:
            if recovery is not None:
                if (
                    type(recovery) is not LoggingRecoveryBinding
                    or recovery.directory != Path(filename).absolute().parent
                ):
                    raise DurableFileError("Original recovered logging parent required")
                recovery.require_root()
                if recovery.directory_identity is None:
                    os.mkdir(recovery.directory.name, 0o700, dir_fd=recovery.root_descriptor)
                    recovery.require_root()
                    os.fsync(recovery.root_descriptor)
                    recovery.require_root()
                descriptor = (
                    os.dup(recovery.root_descriptor) if recovery.directory == recovery.root
                    else os.open(
                        recovery.directory.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=recovery.root_descriptor,
                    )
                )
                self._directory_handles_owner.callback(os.close, descriptor)
                row = os.fstat(descriptor)
                identity = (
                    recovery.directory_identity if recovery.directory_identity is not None
                    else (row.st_dev, row.st_ino)
                )
                recovery.require_directory(descriptor, identity)
                if recovery.directory_identity is None and os.listdir(descriptor):
                    raise DurableFileError("New logging directory contains unadopted history")
                self._directory = self._directory_owner = (
                    recovery.directory, descriptor, identity, recovery.expected_uid,
                )
                self._require_directory_owner()
            elif os.name == "posix":
                parent = Path(filename).absolute().parent
                row = parent.lstat()
                descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                self._directory_handles_owner.callback(os.close, descriptor)
                self._directory = self._directory_owner = (
                    parent, descriptor, (row.st_dev, row.st_ino), os.getuid(),
                )
                self._require_directory_owner()
            super().__init__(filename, maxBytes=maxBytes, backupCount=backupCount)
        except BaseException:
            stream = getattr(self, "stream", None)
            try:
                if stream is not None:
                    stream.close()
            finally:
                self._directory_handles_owner.close()
            raise
        self._lock_owner = self.lock
        self._configuration = self._configuration_owner = (
            self.baseFilename, self.mode, self.encoding, self.errors, self.delay,
            self.maxBytes, self.backupCount, self.rotator, self.namer,
        )
        self._initializing = False

    def _remember_stream(self, stream) -> None:
        row = os.fstat(stream.fileno())
        if self._directory_owner is not None:
            self._require_directory_owner()
            named = os.stat(
                Path(self.baseFilename).name, dir_fd=self._directory_owner[1], follow_symlinks=False,
            )
            if (
                not stat.S_ISREG(row.st_mode) or row.st_nlink != 1
                or row.st_uid != self._directory_owner[3] or stat.S_IMODE(row.st_mode) & 0o022
                or _signature(row) != _signature(named)
            ):
                raise RuntimeError("Logging candidate does not belong to its original directory")
        self._stream_owner = self._stream_reference = (stream, stream.fileno(), row.st_dev, row.st_ino)

    def _require_directory_owner(self) -> None:
        if (
            self._directory is not self._directory_owner
            or self._directory_handles is not self._directory_handles_owner
            or self._recovery is not self._recovery_owner
        ):
            self._work_owner.mark_failed()
            raise RuntimeError("Logging directory ownership changed")
        if self._directory_owner is None or self._disposed:
            return
        parent, descriptor, identity, uid = self._directory_owner
        try:
            if self._recovery_owner is not None:
                self._recovery_owner.require_directory(descriptor, identity)
            _require_directory(parent, descriptor, identity)
            row = os.fstat(descriptor)
            if row.st_uid != uid or stat.S_IMODE(row.st_mode) & 0o022:
                raise DurableFileError("Restricted logging directory required")
        except (DurableFileError, OSError):
            self._work_owner.mark_failed()
            raise RuntimeError("Logging directory authority changed") from None

    def _require_owner(self, *, check_stream: bool | None = None) -> None:
        if (
            type(self) is not OwnedRotatingFileHandler
            or self._source_work is not self._work_owner
            or self.lock is not self._lock_owner
            or self._calls is not self._context_owner
            or self._count_lock is not self._count_owner
            or self._configuration is not self._configuration_owner
            or self._stream_owner is not self._stream_reference
            or self._directory is not self._directory_owner
            or self._directory_handles is not self._directory_handles_owner
            or self._recovery is not self._recovery_owner
            or type(self._active_calls) is not int or self._active_calls < 0
            or self._configuration != (
                self.baseFilename, self.mode, self.encoding, self.errors, self.delay,
                self.maxBytes, self.backupCount, self.rotator, self.namer,
            )
        ):
            self._work_owner.mark_failed()
            raise RuntimeError("Logging writer ownership changed")
        if check_stream is None:
            check_stream = not self._active_calls and not getattr(self._context_owner, "depth", 0)
        if not self._disposed and check_stream:
            self._require_directory_owner()
            stream, descriptor, device, inode = self._stream_reference
            try:
                row = os.fstat(descriptor)
                if (
                    self.stream is not stream or stream.closed or stream.fileno() != descriptor
                    or (row.st_dev, row.st_ino) != (device, inode)
                ):
                    raise RuntimeError("Logging stream ownership changed")
                if self._directory_owner is not None:
                    named = os.stat(
                        Path(self.baseFilename).name, dir_fd=self._directory_owner[1],
                        follow_symlinks=False,
                    )
                    if (named.st_dev, named.st_ino) != (device, inode):
                        raise RuntimeError("Logging named stream ownership changed")
            except (RuntimeError, OSError, ValueError):
                self._work_owner.mark_failed()
                raise RuntimeError("Logging stream ownership changed") from None
        elif self._disposed and (self.stream is not None or not self._stream_reference[0].closed):
            self._work_owner.mark_failed()
            raise RuntimeError("Closed logging stream ownership changed")

    @contextmanager
    def _operation(self):
        context = self._context_owner
        depth = getattr(context, "depth", 0)
        with self._count_owner:
            self._require_owner(check_stream=False)
            if not depth:
                self._work_owner.require_live()
            self._active_calls += 1
        context.depth = depth + 1
        completed = False
        try:
            self._require_owner()
            yield
            completed = True
        finally:
            if not completed:
                self._work_owner.mark_failed()
            try:
                with self._lock_owner:
                    self._require_owner(check_stream=not depth)
            except BaseException:
                self._work_owner.mark_failed()
                raise
            finally:
                context.depth = depth
                with self._count_owner:
                    self._active_calls -= 1

    def _open(self):
        if not self._initializing and not getattr(self._context_owner, "depth", 0):
            self._work_owner.mark_failed()
            raise RuntimeError("Logging file open requires an owned operation")
        if self._directory_owner is None:
            stream = super()._open()
        else:
            self._require_directory_owner()
            parent, directory, _, _ = self._directory_owner
            filename = Path(self.baseFilename)
            if filename.parent != parent:
                raise RuntimeError("Logging filename is outside its original directory")
            flags = os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
            try:
                named = os.stat(filename.name, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                named = None
                flags |= os.O_CREAT | os.O_EXCL
            expected = None
            if self._initializing and self._recovery_owner is not None:
                expected = self._recovery_owner.signature(filename.name)
                if (
                    (named is None) != (expected is None)
                    or (named is not None and _signature(named) != expected)
                ):
                    raise DurableFileError("Initial logging file differs from recovered history")
            descriptor = os.open(filename.name, flags, 0o600, dir_fd=directory)
            try:
                row = os.fstat(descriptor)
                if (
                    not stat.S_ISREG(row.st_mode) or row.st_nlink != 1
                    or row.st_uid != self._directory_owner[3] or stat.S_IMODE(row.st_mode) & 0o022
                    or (named is not None and _signature(row) != _signature(named))
                    or (expected is not None and _signature(row) != expected)
                ):
                    raise RuntimeError("Logging opened candidate ownership changed")
                self._require_directory_owner()
                stream = os.fdopen(descriptor, self.mode, encoding=self.encoding, errors=self.errors)
            except BaseException:
                os.close(descriptor)
                raise
        try:
            self._remember_stream(stream)
        except BaseException:
            stream.close()
            raise
        return stream

    def handle(self, record: logging.LogRecord):
        with self._operation():
            accepted = self.filter(record)
            if isinstance(accepted, logging.LogRecord):
                record = accepted
            if accepted:
                with self._lock_owner:
                    self._require_owner(check_stream=True)
                    self.emit(record)
            return accepted

    def emit(self, record: logging.LogRecord) -> None:
        with self._operation():
            with self._lock_owner:
                self._require_owner(check_stream=True)
                super().emit(record)

    def doRollover(self) -> None:
        with self._operation():
            with self._lock_owner:
                self._require_owner(check_stream=True)
                if self._directory_owner is None:
                    super().doRollover()
                    return
                if self.stream is not None:
                    self.stream.close()
                    self.stream = None
                if self.backupCount > 0:
                    for index in range(self.backupCount - 1, 0, -1):
                        source = self.rotation_filename(f"{self.baseFilename}.{index}")
                        destination = self.rotation_filename(f"{self.baseFilename}.{index + 1}")
                        if self._exists(source):
                            if self._exists(destination):
                                self._remove(destination)
                            self._rename(source, destination)
                    destination = self.rotation_filename(f"{self.baseFilename}.1")
                    if self._exists(destination):
                        self._remove(destination)
                    self.rotate(self.baseFilename, destination)
                if not self.delay:
                    self.stream = self._open()

    def _relative_name(self, filename: str) -> str:
        if self._disposed or not getattr(self._context_owner, "depth", 0):
            self._work_owner.mark_failed()
            raise RuntimeError("Logging rotation requires an owned operation")
        self._require_owner(check_stream=False)
        self._require_directory_owner()
        path = Path(filename)
        if path.parent != self._directory_owner[0]:
            raise RuntimeError("Logging rotation is outside its original directory")
        return path.name

    def _exists(self, filename: str) -> bool:
        name = self._relative_name(filename)
        try:
            row = os.stat(name, dir_fd=self._directory_owner[1], follow_symlinks=False)
        except FileNotFoundError:
            return False
        if (
            not stat.S_ISREG(row.st_mode) or row.st_nlink != 1
            or row.st_uid != self._directory_owner[3] or stat.S_IMODE(row.st_mode) & 0o022
        ):
            self._work_owner.mark_failed()
            raise RuntimeError("Logging rotation candidate ownership changed")
        return True

    def _remove(self, filename: str) -> None:
        name = self._relative_name(filename)
        if not self._exists(filename):
            raise RuntimeError("Logging rotation candidate disappeared")
        os.unlink(name, dir_fd=self._directory_owner[1])
        self._require_directory_owner()

    def _rename(self, source: str, destination: str) -> None:
        original, successor = self._relative_name(source), self._relative_name(destination)
        if not self._exists(source):
            raise RuntimeError("Logging rotation source disappeared")
        self._exists(destination)
        os.rename(
            original, successor,
            src_dir_fd=self._directory_owner[1], dst_dir_fd=self._directory_owner[1],
        )
        self._require_directory_owner()

    def rotate(self, source: str, dest: str) -> None:
        with self._operation():
            with self._lock_owner:
                self._require_owner(check_stream=self._context_owner.depth == 1)
                if self._directory_owner is None:
                    super().rotate(source, dest)
                elif self.rotator is not None:
                    raise RuntimeError("Custom native logging rotators are unsupported")
                elif self._exists(source):
                    self._rename(source, dest)

    def flush(self) -> None:
        if self._initializing or self._disposed:
            return
        with self._operation():
            with self._lock_owner:
                self._require_owner(check_stream=True)
                super().flush()

    def handleError(self, record: logging.LogRecord) -> None:
        self._work_owner.mark_failed()
        sys.stderr.write("Owned logging persistence failed; closure requires reconciliation\n")
        super().handleError(record)

    def _dispose(self) -> None:
        self._require_owner()
        stream, descriptor, _, _ = self._stream_reference
        context = self._context_owner
        context.depth = 1
        try:
            logging.FileHandler.close(self)
            if not stream.closed:
                raise RuntimeError("Original logging stream did not close")
            try:
                os.fstat(descriptor)
            except OSError as error:
                if error.errno != errno.EBADF:
                    raise
            else:
                raise RuntimeError("Original logging descriptor did not close")
            if self._directory_owner is not None:
                parent_descriptor = self._directory_owner[1]
                self._directory_handles_owner.close()
                try:
                    os.fstat(parent_descriptor)
                except OSError as error:
                    if error.errno != errno.EBADF:
                        raise
                else:
                    raise RuntimeError("Original logging directory descriptor did not close")
            self._disposed = True
        except BaseException:
            self._work_owner.mark_failed()
            raise
        finally:
            context.depth = 0
        self._require_owner()

    async def _finish_close(self, require_current: Callable[[], None]) -> None:
        with self._count_owner:
            self._work_owner.begin_close()
        while True:
            require_current()
            self._require_owner()
            with self._count_owner:
                active = self._active_calls
            if not active:
                break
            await asyncio.sleep(.005)
        if self._work_owner._failed:
            raise RuntimeError("Logging writer failed; reconciliation is required")
        with self._lock_owner:
            require_current()
            self._dispose()
            require_current()

    async def close_source(
        self, timeout_seconds: float, require_current: Callable[[], None] | None = None,
    ) -> None:
        _require_close_timeout(timeout_seconds)
        self._require_owner()
        if getattr(self._context_owner, "depth", 0):
            self._work_owner.mark_failed()
            self._work_owner.begin_close()
            raise RuntimeError("An active logging operation cannot join itself")
        if self._join_caller is None:
            guard = self._require_owner if require_current is None else require_current
            self._join_caller = asyncio.create_task(self._work_owner.run(lambda: self._finish_close(guard)))
        try:
            await asyncio.wait_for(asyncio.shield(self._join_caller), timeout_seconds)
        except asyncio.TimeoutError:
            raise RuntimeError("Logging writer did not join; reconciliation is required") from None
        self._require_owner()
        await self._work_owner.close(timeout_seconds)
        self.assert_closed()

    def assert_closed(self) -> None:
        self._require_owner()
        self._work_owner.assert_closed()
        if not self._disposed or self._active_calls:
            raise RuntimeError("Logging handle closure is unverified")

    def close(self) -> None:
        # Interpreter/configuration cleanup cannot earn application closure credit.
        if self._initializing:
            super().close()
            return
        if self._disposed:
            return
        self._work_owner.mark_failed()
        self._work_owner.begin_close()
        if getattr(self._context_owner, "depth", 0):
            raise RuntimeError("An active logging operation cannot dispose itself")
        with self._lock_owner:
            self._dispose()


def _file_routes() -> tuple:
    loggers = (logging.getLogger(), *(
        value for value in logging.root.manager.loggerDict.copy().values()
        if isinstance(value, logging.Logger)
    ))
    return tuple(
        (logger, tuple(handler for handler in logger.handlers if isinstance(handler, logging.FileHandler)))
        for logger in loggers
        if any(isinstance(handler, logging.FileHandler) for handler in logger.handlers)
    )


class OwnedLoggingSource:
    def __init__(self, handler: OwnedRotatingFileHandler):
        if type(handler) is not OwnedRotatingFileHandler:
            raise RuntimeError("Logging source requires the actual owned file handler")
        self.handler = self._handler_owner = handler
        self._routes = self._routes_owner = _file_routes()
        self._detached = False
        self._failed = False
        self.require_current()

    def require_current(self) -> None:
        try:
            if (
                type(self) is not OwnedLoggingSource or self.handler is not self._handler_owner
                or self._routes is not self._routes_owner or self._failed
            ):
                raise RuntimeError("Logging source ownership changed")
            self._handler_owner._require_owner()
            if self._handler_owner._work_owner._failed:
                raise RuntimeError("Logging writer failed; reconciliation is required")
            if self._detached:
                if _file_routes():
                    raise RuntimeError("Sealed logging routes changed")
            elif (
                _file_routes() != self._routes_owner or not self._routes_owner
                or any(
                    handler is not self._handler_owner
                    for _, handlers in self._routes_owner for handler in handlers
                    if isinstance(handler, logging.FileHandler)
                )
            ):
                raise RuntimeError("Unowned logging file route")
        except (RuntimeError, OSError, ValueError):
            self._failed = True
            self._handler_owner._work_owner.mark_failed()
            raise

    async def close(
        self, timeout_seconds: float, require_current: Callable[[], None] | None = None,
    ) -> None:
        _require_close_timeout(timeout_seconds)
        self.require_current()
        if not self._detached:
            for logger, _ in self._routes_owner:
                logger.removeHandler(self._handler_owner)
            self._detached = True

        def guard() -> None:
            self.require_current()
            if require_current is not None:
                require_current()

        await self._handler_owner.close_source(timeout_seconds, guard)
        self.require_current()
        self._handler_owner.assert_closed()

    def assert_closed(self) -> None:
        self.require_current()
        if not self._detached:
            raise RuntimeError("Logging routes have not joined")
        self._handler_owner.assert_closed()
