"""Offline retained historical work, cache and aggregation closure regressions."""

import asyncio
import errno
import hashlib
import logging
import io
import os
import pickle
import shutil
import sqlite3
import threading
from contextlib import ExitStack, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pandas as pd
import pytest

from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import (
    _close_driver_stores, _shutdown_driver,
)
from vibe.tests.trading_bot.test_interactive_brokers_api import terminal_broker
from vibe.tests.trading_bot.test_daily_lifecycle import calendar, fixture
from vibe.trading_bot.data.aggregator import BarAggregator
from vibe.trading_bot.data.manager import DataManager
from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider
from vibe.trading_bot.data.providers.yahoo import YahooDataProvider
from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine
from vibe.trading_bot.publishing.remote_data_publisher import RemoteDataPublisher
from vibe.common.indicators.engine import IncrementalIndicatorEngine, IndicatorState
from vibe.trading_bot.core import owned_indicator_state as indicator_module
from vibe.trading_bot.core import durable_files
from vibe.trading_bot.core.owned_logging import LoggingRecoveryBinding, OwnedLoggingSource, OwnedRotatingFileHandler
from vibe.trading_bot.core import owned_logging as logging_module


NOW = datetime(2026, 7, 20, 13, 35, tzinfo=timezone.utc)


@pytest.fixture
def logging_source(tmp_path, monkeypatch, request):
    loggers = (logging.getLogger(), *(
        item for item in logging.root.manager.loggerDict.values()
        if isinstance(item, logging.Logger)
    ))
    for logger in loggers:
        monkeypatch.setattr(logger, "handlers", [
            item for item in logger.handlers if not isinstance(item, logging.FileHandler)
        ])
    output = io.StringIO()
    console = logging.StreamHandler(output)
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [console])
    monkeypatch.setattr(root, "level", logging.INFO)
    parent = tmp_path
    if getattr(request, "param", False):
        parent = tmp_path / "owned-logs"
        parent.mkdir()
    handler = OwnedRotatingFileHandler(str(parent / "retained.log"), maxBytes=64, backupCount=5)
    root.addHandler(handler)
    source = OwnedLoggingSource(handler)
    try:
        yield source, output
    finally:
        root.removeHandler(handler)
        handler.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native logging parent acquisition")
@pytest.mark.parametrize("candidate", ["directory", "identical", "different", "wrong_kind", "wrapper"])
async def test_native_logging_constructor_closes_wrong_candidates_and_wrapper_failure(
    tmp_path, monkeypatch, candidate,
):
    parent, foreign = tmp_path / "original", tmp_path / "foreign"
    parent.mkdir()
    foreign.mkdir()
    path, foreign_path = parent / "retained.log", foreign / "retained.log"
    path.write_bytes(b"original retained history")
    foreign_path.write_bytes(path.read_bytes() if candidate == "identical" else b"foreign retained history")
    actual_open, actual_fdopen, actual_close = os.open, os.fdopen, os.close
    acquired, disposed = [], []

    def opened(name, flags, *args, **kwargs):
        if candidate == "directory" and Path(name) == parent:
            descriptor = actual_open(foreign, os.O_RDONLY | os.O_DIRECTORY)
        elif kwargs.get("dir_fd") is not None and name == path.name:
            if candidate in {"identical", "different"}:
                descriptor = actual_open(foreign_path, os.O_WRONLY | os.O_APPEND)
            elif candidate == "wrong_kind":
                descriptor = actual_open(foreign, os.O_RDONLY | os.O_DIRECTORY)
            else:
                descriptor = actual_open(name, flags, *args, **kwargs)
        else:
            descriptor = actual_open(name, flags, *args, **kwargs)
        if Path(name) == parent or kwargs.get("dir_fd") is not None:
            acquired.append(descriptor)
        return descriptor

    def fdopen(descriptor, *args, **kwargs):
        if candidate == "wrapper":
            raise OSError(errno.EIO, "synthetic wrapper construction failure")
        return actual_fdopen(descriptor, *args, **kwargs)

    def closed(descriptor):
        if descriptor in acquired:
            disposed.append(descriptor)
        return actual_close(descriptor)

    original, other = path.read_bytes(), foreign_path.read_bytes()
    monkeypatch.setattr(logging_module.os, "open", opened)
    monkeypatch.setattr(logging_module.os, "fdopen", fdopen)
    monkeypatch.setattr(logging_module.os, "close", closed)
    with pytest.raises((RuntimeError, OSError)):
        OwnedRotatingFileHandler(str(path), maxBytes=64, backupCount=5)
    assert len(acquired) == (1 if candidate == "directory" else 2)
    assert sorted(disposed) == sorted(acquired)
    for descriptor in acquired:
        with pytest.raises(OSError) as closed:
            os.fstat(descriptor)
        assert closed.value.errno == errno.EBADF
    assert path.read_bytes() == original and foreign_path.read_bytes() == other


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native parent-relative logging open/rotation")
@pytest.mark.parametrize("logging_source", [True], indirect=True)
@pytest.mark.parametrize("boundary", ["open", "rename"])
async def test_native_logging_open_and_rotation_stay_in_original_parent_across_restored_swap(
    logging_source, tmp_path, monkeypatch, boundary,
):
    source, _ = logging_source
    handler, parent = source.handler, Path(source.handler.baseFilename).parent
    foreign, displaced = tmp_path / "foreign-logs", tmp_path / "displaced-logs"
    shutil.copytree(parent, foreign)
    (foreign / "retained.log").write_bytes(b"foreign retained history")
    history = {path.name: path.read_bytes() for path in foreign.iterdir()}
    actual_open, actual_rename = os.open, os.rename
    invoked = False

    def swap(operation, *args, **kwargs):
        nonlocal invoked
        invoked = True
        parent.rename(displaced)
        foreign.rename(parent)
        try:
            return operation(*args, **kwargs)
        finally:
            parent.rename(foreign)
            displaced.rename(parent)

    def opened(name, flags, *args, **kwargs):
        if not invoked and kwargs.get("dir_fd") == handler._directory_owner[1]:
            return swap(actual_open, name, flags, *args, **kwargs)
        return actual_open(name, flags, *args, **kwargs)

    def renamed(original, successor, *args, **kwargs):
        if not invoked and kwargs.get("src_dir_fd") == handler._directory_owner[1]:
            return swap(actual_rename, original, successor, *args, **kwargs)
        return actual_rename(original, successor, *args, **kwargs)

    handler.handle(logging.makeLogRecord({"msg": "first actual record " + "x" * 30}))
    monkeypatch.setattr(logging_module.os, "open", opened)
    monkeypatch.setattr(logging_module.os, "rename", renamed)
    handler.handle(logging.makeLogRecord({"msg": "second actual record " + "y" * 30}))
    assert invoked
    assert "second actual record" in (parent / "retained.log").read_text()
    assert "first actual record" in (parent / "retained.log.1").read_text()
    assert {path.name: path.read_bytes() for path in foreign.iterdir()} == history
    parent_descriptor, stream_descriptor = handler._directory_owner[1], handler.stream.fileno()
    await source.close(1)
    source.assert_closed()
    for descriptor in (parent_descriptor, stream_descriptor):
        with pytest.raises(OSError) as closed:
            os.fstat(descriptor)
        assert closed.value.errno == errno.EBADF
    with pytest.raises(RuntimeError, match="owned operation"):
        handler._remove(str(parent / "retained.log"))
    assert "second actual record" in (parent / "retained.log").read_text()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native logging parent authority")
@pytest.mark.parametrize("logging_source", [True], indirect=True)
async def test_native_logging_parent_swap_refuses_write_and_restoration_credit(logging_source, tmp_path):
    source, _ = logging_source
    handler, parent = source.handler, Path(source.handler.baseFilename).parent
    foreign, displaced = tmp_path / "foreign-logs", tmp_path / "displaced-logs"
    shutil.copytree(parent, foreign)
    history = (parent / "retained.log").read_bytes()
    parent.rename(displaced)
    foreign.rename(parent)
    try:
        with pytest.raises(RuntimeError, match="directory authority"):
            handler.handle(logging.makeLogRecord({"msg": "must not reach either tree"}))
    finally:
        parent.rename(foreign)
        displaced.rename(parent)
    assert (parent / "retained.log").read_bytes() == (foreign / "retained.log").read_bytes() == history
    assert os.fstat(handler._directory_owner[1]) and os.fstat(handler.stream.fileno())
    with pytest.raises(RuntimeError, match="ownership|failed"):
        await source.close(1)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native logging directory disposer")
async def test_native_logging_directory_disposer_substitution_keeps_original_handles(logging_source):
    source, _ = logging_source
    handler = source.handler
    original, replacement = handler._directory_handles, ExitStack()
    descriptor, parent_descriptor = handler.stream.fileno(), handler._directory_owner[1]
    handler._directory_handles = replacement
    try:
        with pytest.raises(RuntimeError, match="ownership"):
            await source.close(1)
        assert os.fstat(descriptor) and os.fstat(parent_descriptor)
        handler._directory_handles = original
        with pytest.raises(RuntimeError, match="ownership|failed"):
            await source.close(1)
        assert os.fstat(descriptor) and os.fstat(parent_descriptor)
    finally:
        handler._directory_handles = original
        replacement.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native logging parent disposal failure")
async def test_native_logging_parent_disposal_failure_cannot_gain_closure_on_retry(
    logging_source, monkeypatch,
):
    source, _ = logging_source
    handler = source.handler
    parent_descriptor, stream_descriptor = handler._directory_owner[1], handler.stream.fileno()
    actual_close = handler._directory_handles_owner.close

    def failed():
        raise OSError(errno.EIO, "synthetic original directory disposal failure")

    try:
        with monkeypatch.context() as context:
            context.setattr(handler._directory_handles_owner, "close", failed)
            with pytest.raises(OSError):
                await source.close(1)
        assert os.fstat(parent_descriptor) and handler._work_owner._failed
        with pytest.raises(OSError) as closed:
            os.fstat(stream_descriptor)
        assert closed.value.errno == errno.EBADF
        with pytest.raises(RuntimeError):
            await source.close(1)
        with pytest.raises(RuntimeError):
            source.assert_closed()
    finally:
        actual_close()
        handler._disposed = True


@pytest.fixture
def recovered_logging_owner(logging_source):
    previous, output = logging_source
    root = logging.getLogger()
    path = Path(previous.handler.baseFilename)
    root.removeHandler(previous.handler)
    previous.handler.close()
    with ExitStack() as handles:
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        handles.callback(os.close, descriptor)
        row = os.fstat(descriptor)
        binding = LoggingRecoveryBinding(
            path.parent, path.parent, descriptor, (row.st_dev, row.st_ino), (row.st_dev, row.st_ino),
            ((path.name, durable_files._signature(path.stat())),), os.getuid(),
        )
        handler = OwnedRotatingFileHandler(str(path), maxBytes=64, backupCount=5, recovery=binding)
        root.addHandler(handler)
        source = OwnedLoggingSource(handler)
        try:
            yield source, output
        finally:
            root.removeHandler(handler)
            handler.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered logging first-file authority")
@pytest.mark.parametrize("change", ["identical", "different", "missing", "unadopted"])
async def test_recovered_logging_constructor_refuses_changed_missing_or_unadopted_file(
    logging_source, tmp_path, change,
):
    root, directory = tmp_path / "recovered-logs", tmp_path / "recovered-logs" / "production"
    directory.mkdir(parents=True)
    path, retained = directory / "trading_bot.log", tmp_path / "original-active.log"
    path.write_bytes(b"original retained history\n")
    with ExitStack() as handles:
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        handles.callback(os.close, descriptor)
        row, parent = os.fstat(descriptor), directory.stat()
        binding = LoggingRecoveryBinding(
            directory, root, descriptor, (row.st_dev, row.st_ino), (parent.st_dev, parent.st_ino),
            () if change == "unadopted" else ((path.name, durable_files._signature(path.stat())),),
            os.getuid(),
        )
        original = path.read_bytes()
        if change != "unadopted":
            path.rename(retained)
            if change != "missing":
                path.write_bytes(original if change == "identical" else b"foreign history\n")
        history = {item: item.read_bytes() for item in tmp_path.rglob("*") if item.is_file()}
        with pytest.raises(durable_files.DurableFileError, match="recovered history"):
            OwnedRotatingFileHandler(str(path), maxBytes=64, backupCount=5, recovery=binding)
        assert {item: item.read_bytes() for item in tmp_path.rglob("*") if item.is_file()} == history
        assert os.fstat(descriptor)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native borrowed recovered logging root")
@pytest.mark.parametrize("change", ["intact", "foreign_dup", "restored_root"])
async def test_recovered_logging_root_acquisition_retains_original_borrowed_authority(
    logging_source, tmp_path, monkeypatch, change,
):
    previous, _ = logging_source
    root = tmp_path / "recovered-logs"
    root.mkdir()
    path = root / "trading_bot.log"
    path.write_bytes(b"original retained history\n")
    foreign, displaced = tmp_path / "foreign-logs", tmp_path / "original-logs"
    shutil.copytree(root, foreign)
    history = (foreign / path.name).read_bytes()
    with ExitStack() as handles:
        root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        handles.callback(os.close, root_fd)
        row = os.fstat(root_fd)
        binding = LoggingRecoveryBinding(
            root, root, root_fd, (row.st_dev, row.st_ino), (row.st_dev, row.st_ino),
            ((path.name, durable_files._signature(path.stat())),), os.getuid(),
        )
        acquired, actual_dup = [], os.dup

        def duplicate(descriptor):
            if descriptor != root_fd:
                return actual_dup(descriptor)
            if change == "foreign_dup":
                owned = os.open(foreign, os.O_RDONLY | os.O_DIRECTORY)
            elif change == "restored_root":
                root.rename(displaced)
                foreign.rename(root)
                try:
                    owned = actual_dup(descriptor)
                finally:
                    root.rename(foreign)
                    displaced.rename(root)
            else:
                owned = actual_dup(descriptor)
            acquired.append(owned)
            return owned

        monkeypatch.setattr(logging_module.os, "dup", duplicate)
        if change == "foreign_dup":
            with pytest.raises(durable_files.DurableFileError, match="authority"):
                OwnedRotatingFileHandler(str(path), maxBytes=64, backupCount=5, recovery=binding)
            with pytest.raises(OSError) as closed:
                os.fstat(acquired[0])
            assert closed.value.errno == errno.EBADF
            assert path.read_bytes() == history
        else:
            handler = OwnedRotatingFileHandler(str(path), maxBytes=64, backupCount=5, recovery=binding)
            logging.getLogger().removeHandler(previous.handler)
            previous.handler.close()
            logging.getLogger().addHandler(handler)
            source = OwnedLoggingSource(handler)
            stream_fd = handler.stream.fileno()
            try:
                handler.handle(logging.makeLogRecord({"msg": "owned recovered write"}))
                await source.close(1)
                source.assert_closed()
                for descriptor in (acquired[0], stream_fd):
                    with pytest.raises(OSError) as closed:
                        os.fstat(descriptor)
                    assert closed.value.errno == errno.EBADF
                assert b"owned recovered write" in path.read_bytes()
            finally:
                logging.getLogger().removeHandler(handler)
                handler.close()
        assert (foreign / path.name).read_bytes() == history
        assert os.fstat(root_fd)


@pytest.mark.asyncio
async def test_owned_logging_keeps_rotation_and_console_but_seals_actual_handle(logging_source, tmp_path):
    source, output = logging_source
    logging.info("first retained record %s", "x" * 40)
    logging.info("second retained record %s", "y" * 40)
    descriptor = source.handler.stream.fileno()
    assert "second retained record" in (tmp_path / "retained.log").read_text()
    assert "first retained record" in (tmp_path / "retained.log.1").read_text()
    await source.close(1)
    source.assert_closed()
    with pytest.raises(OSError):
        os.fstat(descriptor)
    history = {path.name: path.read_bytes() for path in tmp_path.glob("retained.log*")}
    logging.error("console remains available after sealing")
    assert "console remains available" in output.getvalue()
    with pytest.raises(RuntimeError, match="sealed"):
        source.handler.handle(logging.makeLogRecord({"msg": "forbidden late file emit"}))
    with pytest.raises(RuntimeError, match="owned operation"):
        source.handler._open()
    assert {path.name: path.read_bytes() for path in tmp_path.glob("retained.log*")} == history


@pytest.mark.asyncio
@pytest.mark.parametrize("abandon", ["timeout", "cancel"])
async def test_owned_logging_joins_actual_thread_emit_after_caller_abandons(logging_source, abandon, tmp_path):
    source, _ = logging_source
    entered, release = threading.Event(), threading.Event()

    class BlockingFormatter(logging.Formatter):
        def format(self, record):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("Test writer was not released")
            return super().format(record)

    source.handler.setFormatter(BlockingFormatter())
    writer = asyncio.create_task(asyncio.to_thread(
        source.handler.handle, logging.makeLogRecord({"msg": "actual delayed writer"}),
    ))
    closing = None
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        descriptor = source.handler.stream.fileno()
        closing = asyncio.create_task(source.close(.02 if abandon == "timeout" else 1))
        if abandon == "timeout":
            with pytest.raises(RuntimeError, match="did not join"):
                await closing
        else:
            await asyncio.sleep(.01)
            closing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closing
        retained = source.handler._join_caller
        assert retained is not None and not retained.done()
        assert os.fstat(descriptor).st_ino == source.handler._stream_owner[3]
        with pytest.raises(RuntimeError, match="unverified"):
            source.assert_closed()
        release.set()
        await writer
        await source.close(1)
        assert source.handler._join_caller is retained
        source.assert_closed()
        assert (tmp_path / "retained.log").read_text() == "actual delayed writer\n"
        with pytest.raises(OSError):
            os.fstat(descriptor)
    finally:
        release.set()
        await asyncio.gather(*(item for item in (writer, closing) if item is not None), return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("exit_failure", [False, True])
@pytest.mark.parametrize("phase", ["entry", "exit"])
async def test_logging_join_waits_for_actual_operation_exit_guard_and_classification(
    logging_source, monkeypatch, exit_failure, tmp_path, phase,
):
    source, _ = logging_source
    handler, main_thread = source.handler, threading.get_ident()
    descriptor = handler.stream.fileno()
    written, flushed, guarded, release = (
        threading.Event(), threading.Event(), threading.Event(), threading.Event(),
    )
    real_write, real_flush, real_fstat = handler.stream.write, handler.stream.flush, logging_module.os.fstat

    def write(message):
        result = real_write(message)
        written.set()
        return result

    def flush():
        result = real_flush()
        flushed.set()
        return result

    def fstat(selected):
        result = real_fstat(selected)
        if (
            selected == descriptor and threading.get_ident() != main_thread
            and (
                phase == "entry" or (
                    written.is_set() and flushed.is_set()
                    and handler._active_calls <= 1 and getattr(handler._context_owner, "depth", 0) <= 1
                )
            )
            and not guarded.is_set()
        ):
            guarded.set()
            if not release.wait(2):
                raise OSError("Test exit guard was not released")
            if exit_failure:
                raise OSError(errno.EIO, "synthetic actual native exit guard failure")
        return result

    monkeypatch.setattr(handler.stream, "write", write)
    monkeypatch.setattr(handler.stream, "flush", flush)
    monkeypatch.setattr(logging_module.os, "fstat", fstat)
    writer = asyncio.create_task(asyncio.to_thread(
        handler.handle, logging.makeLogRecord({"msg": "actual exit record"}),
    ))
    try:
        assert await asyncio.to_thread(guarded.wait, 1)
        assert not writer.done()
        with pytest.raises(RuntimeError, match="did not join"):
            await source.close(.02)
        assert not handler.stream.closed and real_fstat(descriptor)
        with pytest.raises(RuntimeError, match="unverified"):
            source.assert_closed()
        retained = handler._join_caller
        release.set()
        if exit_failure:
            with pytest.raises(RuntimeError, match="stream ownership"):
                await writer
            with pytest.raises(RuntimeError):
                await source.close(1)
            assert not handler.stream.closed and real_fstat(descriptor)
            assert handler._work_owner._failed and handler._active_calls == 0
        else:
            await writer
            await source.close(1)
            assert handler._join_caller is retained
            source.assert_closed()
            assert not handler._work_owner._failed and handler._active_calls == 0
            with pytest.raises(OSError):
                real_fstat(descriptor)
        expected = "" if phase == "entry" and exit_failure else "actual exit record\n"
        assert (tmp_path / "retained.log").read_text() == expected
    finally:
        release.set()
        await asyncio.gather(*(
            item for item in (writer, handler._join_caller) if item is not None
        ), return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [-1, True, "1"])
async def test_logging_registration_refuses_invalid_count_before_native_write(
    logging_source, tmp_path, count,
):
    source, _ = logging_source
    handler = source.handler
    descriptor = handler.stream.fileno()
    history = (tmp_path / "retained.log").read_bytes()
    handler._active_calls = count
    try:
        with pytest.raises(RuntimeError, match="writer ownership"):
            handler.handle(logging.makeLogRecord({"msg": "forbidden invalid-count record"}))
        assert handler._active_calls is count and handler._work_owner._failed
        assert not handler.stream.closed and os.fstat(descriptor)
        assert (tmp_path / "retained.log").read_bytes() == history
    finally:
        handler._active_calls = 0
    with pytest.raises(RuntimeError, match="writer failed"):
        await source.close(1)
    assert not handler.stream.closed and os.fstat(descriptor)
    assert (tmp_path / "retained.log").read_bytes() == history


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["stream", "lock", "routes", "disposer"])
async def test_owned_logging_refuses_owner_substitution_and_restoration_credit(
    logging_source, tmp_path, change,
):
    source, _ = logging_source
    handler = source.handler
    handler.handle(logging.makeLogRecord({"msg": "retained original"}))
    raw = (tmp_path / "retained.log").read_bytes()
    stream, descriptor, _, inode = handler._stream_owner
    original_lock, original_routes = handler.lock, source._routes
    original_disposer = handler._stream_owner
    foreign = (tmp_path / "foreign.log").open("a")
    try:
        if change == "stream":
            handler.stream = foreign
        elif change == "lock":
            handler.lock = threading.RLock()
        elif change == "disposer":
            handler._stream_owner = tuple(list(handler._stream_owner))
        else:
            source._routes = tuple(list(source._routes))
        with pytest.raises(RuntimeError, match="ownership"):
            await source.close(1)
        assert os.fstat(descriptor).st_ino == inode and not foreign.closed
        handler.stream, handler.lock, source._routes = stream, original_lock, original_routes
        handler._stream_owner = original_disposer
        with pytest.raises(RuntimeError):
            await source.close(1)
        with pytest.raises(RuntimeError):
            source.assert_closed()
        assert (tmp_path / "retained.log").read_bytes() == raw
        assert (tmp_path / "foreign.log").read_bytes() == b""
    finally:
        handler.stream, handler.lock, source._routes = stream, original_lock, original_routes
        handler._stream_owner = original_disposer
        foreign.close()


@pytest.mark.asyncio
async def test_logging_disposal_failure_preserves_original_handle_and_cannot_be_retried(
    logging_source, monkeypatch,
):
    source, _ = logging_source
    stream = source.handler.stream
    descriptor = stream.fileno()
    try:
        with monkeypatch.context() as context:
            context.setattr(stream, "close", lambda: None)
            with pytest.raises(RuntimeError, match="did not close"):
                await source.close(1)
        assert not stream.closed and os.fstat(descriptor)
        source.handler.stream = stream
        with pytest.raises(RuntimeError):
            await source.close(1)
        with pytest.raises(RuntimeError):
            source.assert_closed()
    finally:
        source.handler.stream = stream


@pytest.mark.asyncio
async def test_invalid_logging_join_does_not_detach_or_close_original_writer(logging_source):
    source, _ = logging_source
    descriptor = source.handler.stream.fileno()
    with pytest.raises(ValueError, match="positive timeout"):
        await source.close(0)
    assert source.handler in logging.getLogger().handlers
    assert not source._detached and os.fstat(descriptor)
    assert not source.handler._work_owner._closing
    await source.close(1)
    source.assert_closed()


@pytest.mark.asyncio
async def test_logging_route_substitution_during_actual_join_refuses_before_handle_disposal(
    logging_source, tmp_path,
):
    source, _ = logging_source
    entered, release = threading.Event(), threading.Event()

    class BlockingFormatter(logging.Formatter):
        def format(self, record):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("Test writer was not released")
            return super().format(record)

    source.handler.setFormatter(BlockingFormatter())
    writer = asyncio.create_task(asyncio.to_thread(
        source.handler.handle, logging.makeLogRecord({"msg": "original pending writer"}),
    ))
    closing = None
    foreign = logging.FileHandler(tmp_path / "foreign.log")
    foreign.setLevel(logging.CRITICAL)
    root = logging.getLogger()
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        descriptor = source.handler.stream.fileno()
        closing = asyncio.create_task(source.close(1))
        await asyncio.sleep(.01)
        root.addHandler(foreign)
        with pytest.raises(RuntimeError, match="routes"):
            await asyncio.wait_for(closing, 1)
        assert not source.handler.stream.closed and os.fstat(descriptor)
        root.removeHandler(foreign)
        release.set()
        await writer
        with pytest.raises(RuntimeError):
            await source.close(1)
        assert (tmp_path / "foreign.log").read_bytes() == b""
    finally:
        root.removeHandler(foreign)
        release.set()
        await asyncio.gather(*(item for item in (writer, closing) if item is not None), return_exceptions=True)
        foreign.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("verbose_errors", [True, False])
async def test_owned_logging_actual_write_failure_is_visible_and_cannot_earn_closure(
    logging_source, monkeypatch, capsys, verbose_errors,
):
    source, _ = logging_source
    stream = source.handler.stream

    def failed(message):
        raise OSError("synthetic actual stream write failure")

    with monkeypatch.context() as context:
        context.setattr(logging, "raiseExceptions", verbose_errors)
        context.setattr(stream, "write", failed)
        source.handler.handle(logging.makeLogRecord({"msg": "failed writer"}))
    assert source.handler._work_owner._failed
    assert "logging" in capsys.readouterr().err.lower()
    with pytest.raises(RuntimeError, match="writer failed"):
        await source.close(1)
    assert not stream.closed


@pytest.mark.asyncio
async def test_owned_logging_self_seal_refuses_before_actual_write(logging_source, tmp_path, capsys):
    source, _ = logging_source

    class SelfSealingFormatter(logging.Formatter):
        def format(self, record):
            closing = source.handler.close_source(1)
            try:
                closing.send(None)
            finally:
                closing.close()
            return super().format(record)

    source.handler.setFormatter(SelfSealingFormatter())
    source.handler.handle(logging.makeLogRecord({"msg": "must not be written"}))
    assert "cannot join itself" in capsys.readouterr().err
    assert (tmp_path / "retained.log").read_bytes() == b""
    with pytest.raises(RuntimeError, match="writer failed"):
        await source.close(1)
    assert not source.handler.stream.closed


@pytest.mark.asyncio
async def test_actual_sdk_stop_refuses_legacy_log_writer_before_disposal(fixture, monkeypatch, tmp_path):
    from vibe.tests.trading_bot.test_azure_session import actual_stop_driver

    driver, runtime, broker, transport, _ = actual_stop_driver(fixture, monkeypatch, tmp_path)
    handler = logging.FileHandler(tmp_path / "retained.log")
    driver.logging_source = handler
    handler.handle(logging.makeLogRecord({"msg": "retained history", "levelno": logging.INFO}))
    raw = (tmp_path / "retained.log").read_bytes()
    stopping = asyncio.create_task(driver.shutdown())
    try:
        async def stopped_or_refused():
            while not stopping.done() and not transport.close_started.is_set():
                await asyncio.sleep(.001)

        await asyncio.wait_for(stopped_or_refused(), 2)
        assert not transport.close_started.is_set()
        with pytest.raises(RuntimeError, match="logging"):
            await stopping
        assert broker.ib.isConnected() and (tmp_path / "retained.log").read_bytes() == raw
        assert driver._retained_source_inventory is None
    finally:
        transport.finish()
        await asyncio.gather(stopping, return_exceptions=True)
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        handler.close()
        broker.ib.disconnect()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["none", "source", "route", "lock", "directory", "directory_disposer", "recovery"])
async def test_actual_sdk_stop_joins_original_logging_or_refuses_before_disposal(
    fixture, monkeypatch, tmp_path, logging_source, change, request,
):
    from vibe.tests.trading_bot.test_azure_session import actual_stop_driver

    driver, runtime, broker, transport, _ = actual_stop_driver(fixture, monkeypatch, tmp_path)
    if change == "recovery" and os.name == "posix":
        logging_source = request.getfixturevalue("recovered_logging_owner")
    source, output = logging_source
    driver.logging_source = source
    descriptor = source.handler.stream.fileno()
    driver.request_shutdown()
    original_lock = source.handler.lock
    original_directory = source.handler._directory
    original_disposer = source.handler._directory_handles
    original_recovery = source.handler._recovery
    parent_descriptor = original_directory[1] if original_directory is not None else None
    replacement_disposer = ExitStack()
    stopping = None
    if change == "source":
        driver.logging_source = None
    elif change == "route":
        logging.getLogger().removeHandler(source.handler)
    elif change == "lock":
        source.handler.lock = threading.RLock()
    elif change == "directory":
        source.handler._directory = object()
    elif change == "directory_disposer":
        source.handler._directory_handles = replacement_disposer
    elif change == "recovery":
        source.handler._recovery = object()
    try:
        if change == "none":
            stopping = asyncio.create_task(driver.shutdown())
            await asyncio.wait_for(transport.close_started.wait(), 2)
            source.assert_closed()
            with pytest.raises(OSError):
                os.fstat(descriptor)
            if parent_descriptor is not None:
                with pytest.raises(OSError) as closed:
                    os.fstat(parent_descriptor)
                assert closed.value.errno == errno.EBADF
            logging.warning("SDK terminal continuation remains visible")
            assert "SDK terminal continuation" in output.getvalue()
            transport.finish()
            await asyncio.wait_for(stopping, 2)
            assert driver._retained_source_inventory["logging"] == {
                "status": "joined_known_logging_calls", "file_inventory": "unverified",
                "recovered_source_coverage": "unverified", "final_projection": "unverified",
            }
        else:
            with pytest.raises(RuntimeError, match="logging|Logging"):
                await driver.shutdown()
            assert broker.ib.isConnected() and not transport.close_started.is_set()
            assert driver._retained_source_inventory is None
            assert os.fstat(descriptor).st_ino == source.handler._stream_owner[3]
            if parent_descriptor is not None:
                row = os.fstat(parent_descriptor)
                assert (row.st_dev, row.st_ino) == original_directory[2]
            driver.logging_source, source.handler.lock = source, original_lock
            source.handler._directory = original_directory
            if change == "directory_disposer":
                replacement_disposer.close()
            source.handler._directory_handles = original_disposer
            source.handler._recovery = original_recovery
            if change == "route":
                logging.getLogger().addHandler(source.handler)
            with pytest.raises(RuntimeError, match="logging|Logging"):
                await driver.shutdown()
        driver.remote_data_publisher.destination.publish.assert_not_awaited()
    finally:
        driver.logging_source, source.handler.lock = source, original_lock
        source.handler._directory = original_directory
        if change == "directory_disposer":
            replacement_disposer.close()
        source.handler._directory_handles = original_disposer
        source.handler._recovery = original_recovery
        transport.finish()
        if driver._shutdown_task is not None:
            await asyncio.gather(driver._shutdown_task, return_exceptions=True)
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        broker.ib.disconnect()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.fixture
def indicator_source(tmp_path):
    parent = tmp_path / "indicator-parent"
    parent.mkdir()
    store = indicator_module.OwnedIndicatorStateStore(parent / "state", expected_uid=os.getuid())
    try:
        yield store
    finally:
        store._handles_owner.close()


@pytest.fixture
def recovered_indicator_source(tmp_path):
    from vibe.trading_bot.core import durable_files

    root = tmp_path / "recovered"
    parent, directory = root / "local", root / "local" / "indicator_state"
    directory.mkdir(parents=True)
    state = IndicatorState("ema", {"length": 2}, "QQQ", "5m")
    path, risk = directory / "retained.pkl", parent / "session_risk_state.json"
    durable_files.atomic_write_durable(risk, b"{}")
    durable_files.atomic_write_durable(path, pickle.dumps(state))
    with ExitStack() as handles:
        root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        handles.callback(os.close, root_fd)
        parent_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
        handles.callback(os.close, parent_fd)
        root_row, parent_row, directory_row = root.stat(), parent.stat(), directory.stat()
        binding = durable_files.DurableFileBinding(
            risk, root, root_fd, (root_row.st_dev, root_row.st_ino),
            parent_fd, (parent_row.st_dev, parent_row.st_ino),
            durable_files._signature(risk.stat()), os.getuid(),
        )
        assert durable_files.read_regular_file(risk, file_binding=binding, initial=True) == b"{}"
        recovery = indicator_module.IndicatorRecoveryBinding(
            directory, binding, (directory_row.st_dev, directory_row.st_ino),
            (("retained", durable_files._signature(path.stat())),),
        )
        source = indicator_module.OwnedIndicatorStateStore(
            directory, expected_uid=os.getuid(), recovery=recovery,
        )
        try:
            yield SimpleNamespace(
                source=source, root=root, parent=parent, directory=directory,
                path=path, state=state, recovery=recovery,
            )
        finally:
            source._handles_owner.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered indicator file authority")
@pytest.mark.parametrize("operation", ["load", "save"])
@pytest.mark.parametrize("change", ["identical", "different", "missing", "unadopted"])
async def test_recovered_indicator_first_io_refuses_changed_missing_or_unadopted_history(
    recovered_indicator_source, tmp_path, change, operation,
):
    fixture = recovered_indicator_source
    source, key, path = fixture.source, "retained", fixture.path
    original = path.read_bytes()
    displaced = tmp_path / "original-indicator.pkl"
    if change == "unadopted":
        key, path = "foreign", fixture.directory / "foreign.pkl"
        durable_files.atomic_write_durable(path, pickle.dumps(fixture.state))
    else:
        path.rename(displaced)
        if change != "missing":
            raw = original if change == "identical" else pickle.dumps(
                IndicatorState("ema", {"length": 3}, "QQQ", "5m"),
            )
            durable_files.atomic_write_durable(path, raw)
    history = {item: item.read_bytes() for item in tmp_path.rglob("*") if item.is_file()}
    with pytest.raises(RuntimeError, match="failed"):
        source.load(key) if operation == "load" else source.save(key, fixture.state)
    assert {item: item.read_bytes() for item in tmp_path.rglob("*") if item.is_file()} == history
    if change != "unadopted":
        if path.exists():
            path.rename(tmp_path / "foreign-indicator.pkl")
        displaced.rename(path)
        assert path.read_bytes() == original
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)
    assert not source._handles_closed
    assert os.fstat(source._authority[0]) and os.fstat(source._authority[2])


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered indicator file authority")
@pytest.mark.parametrize("first", ["load", "save"])
async def test_recovered_indicator_first_read_updates_and_new_seeds_keep_borrowed_parent_open(
    recovered_indicator_source, first,
):
    fixture = recovered_indicator_source
    source = fixture.source
    if first == "save":
        source.save("retained", fixture.state)
    assert source.load("retained") == fixture.state
    assert source.load("new_seed") is None
    changed = IndicatorState("ema", {"length": 3}, "QQQ", "5m")
    source.save("retained", changed)
    source.save("new_seed", fixture.state)
    assert source.load("retained") == changed and source.load("new_seed") == fixture.state
    borrowed = fixture.recovery.parent.parent_descriptor
    assert source._authority[0] != borrowed
    await source.close(1)
    source.assert_closed()
    for descriptor in (source._authority[0], source._authority[2]):
        with pytest.raises(OSError) as closed:
            os.fstat(descriptor)
        assert closed.value.errno == errno.EBADF
    assert os.fstat(borrowed).st_ino == fixture.recovery.parent.parent_identity[1]


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered indicator complete IO guards")
async def test_indicator_inventory_retains_initial_and_written_files_without_decoding_unknowns(
    recovered_indicator_source, monkeypatch,
):
    fixture = recovered_indicator_source
    source = fixture.source
    source.save("new_seed", fixture.state)
    unknown = fixture.directory / "unknown.pkl"
    unknown.write_bytes(b"synthetic undecodable retained history")
    fifo = fixture.directory / "unknown.fifo"
    os.mkfifo(fifo)
    actual_read, read_names = indicator_module.read_regular_file_evidence, []

    def read(path, **kwargs):
        read_names.append(path.name)
        return actual_read(path, **kwargs)

    monkeypatch.setattr(indicator_module, "read_regular_file_evidence", read)
    await source.close(1)
    inventory = source.retained_file_inventory()
    assert inventory["provenance"] == "native_bound"
    assert inventory["source_coverage"] == inventory["projection"] == "unverified"
    assert sorted(read_names) == ["new_seed.pkl", "retained.pkl"]
    for name in read_names:
        raw = (fixture.directory / name).read_bytes()
        assert inventory["files"][name] == {
            "publication_role": "local_only", "size_bytes": len(raw),
            "content_sha256": hashlib.sha256(raw).hexdigest(), "projection": "unverified",
        }
    for name in ("unknown.pkl", "unknown.fifo"):
        assert inventory["files"][name]["publication_role"] == "unsupported_unverified"
        assert inventory["files"][name]["content_sha256"] is None
    inventory["files"].clear()
    assert len(source.retained_file_inventory()["files"]) == 4
    assert "retained" not in source._verified_keys
    for descriptor in (source._authority[0], source._authority[2]):
        with pytest.raises(OSError) as closed:
            os.fstat(descriptor)
        assert closed.value.errno == errno.EBADF
    assert os.fstat(fixture.recovery.parent.parent_descriptor)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native retained indicator inventory provenance")
@pytest.mark.parametrize("change", ["identical", "different", "missing", "same_inode"])
@pytest.mark.parametrize("operation", ["close", "load", "save"])
async def test_indicator_inventory_refuses_changed_owned_io_and_keeps_failure_after_restoration(
    recovered_indicator_source, tmp_path, change, operation,
):
    fixture = recovered_indicator_source
    source = fixture.source
    source.save("retained", fixture.state)
    raw = fixture.path.read_bytes()
    displaced = tmp_path / "owned-indicator.pkl"
    if change == "same_inode":
        with fixture.path.open("r+b") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        row = fixture.path.stat()
        os.utime(fixture.path, ns=(row.st_atime_ns, row.st_mtime_ns + 1000000))
    else:
        fixture.path.rename(displaced)
        if change != "missing":
            durable_files.atomic_write_durable(
                fixture.path, raw if change == "identical" else pickle.dumps(
                    IndicatorState("ema", {"length": 3}, "QQQ", "5m"),
                ),
            )
    history = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    if operation != "close":
        with pytest.raises(RuntimeError, match="failed"):
            source.load("retained") if operation == "load" else source.save("retained", fixture.state)
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)
    assert source._file_inventory is None and source._work_owner._failed and not source._handles_closed
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == history
    for offset in (0, 2):
        row = os.fstat(source._authority[offset])
        assert (row.st_dev, row.st_ino) == source._authority[offset + 1]
    if change != "same_inode":
        if fixture.path.exists():
            fixture.path.rename(tmp_path / "foreign-indicator.pkl")
        displaced.rename(fixture.path)
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)
    with pytest.raises(RuntimeError, match="unverified"):
        source.retained_file_inventory()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native indicator inventory candidate readback")
async def test_indicator_inventory_rechecks_earlier_candidate_after_later_actual_read(
    recovered_indicator_source, monkeypatch,
):
    fixture = recovered_indicator_source
    source = fixture.source
    source.save("a_seed", fixture.state)
    earlier = fixture.directory / "a_seed.pkl"
    actual_read = indicator_module.read_regular_file_evidence

    def read(path, **kwargs):
        evidence = actual_read(path, **kwargs)
        if path == fixture.path:
            with earlier.open("r+b") as handle:
                handle.write(b"late mutation")
                handle.flush()
                os.fsync(handle.fileno())
            row = earlier.stat()
            os.utime(earlier, ns=(row.st_atime_ns, row.st_mtime_ns + 1000000))
        return evidence

    monkeypatch.setattr(indicator_module, "read_regular_file_evidence", read)
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)
    assert source._file_inventory is None and not source._handles_closed
    assert earlier.read_bytes().startswith(b"late mutation")
    assert os.fstat(source._authority[0]) and os.fstat(source._authority[2])


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native retained indicator inventory worker")
@pytest.mark.parametrize("interruption", ["timeout", "cancel"])
async def test_indicator_inventory_original_worker_survives_interrupted_join_without_disposal(
    recovered_indicator_source, monkeypatch, interruption,
):
    source = recovered_indicator_source.source
    entered, release = threading.Event(), threading.Event()
    actual_read, reads = indicator_module.read_regular_file_evidence, []

    def read(path, **kwargs):
        evidence = actual_read(path, **kwargs)
        reads.append(path.name)
        entered.set()
        if not release.wait(3):
            raise RuntimeError("Original inventory read was not released")
        return evidence

    monkeypatch.setattr(indicator_module, "read_regular_file_evidence", read)
    caller = asyncio.create_task(source.close(.2 if interruption == "timeout" else 1))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        original_task = source._inventory_task
        original_join = source._work_owner._close_task
        assert original_task is not None and original_join is not None
        if interruption == "cancel":
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await caller
        else:
            with pytest.raises(RuntimeError, match="did not join"):
                await caller
        assert not original_task.done() and not original_join.done()
        assert source._work_owner._threads and not source._handles_closed and source._calls == 1
        assert os.fstat(source._authority[0]) and os.fstat(source._authority[2])
        assert not source._work_owner._failed
        with pytest.raises(RuntimeError, match="sealed"):
            source.save("forbidden_seed", recovered_indicator_source.state)
        release.set()
        await source.close(1)
        assert source._inventory_task is original_task and source._work_owner._close_task is original_join
        assert reads == ["retained.pkl"]
        assert source.retained_file_inventory()["files"]["retained.pkl"]["publication_role"] == "local_only"
        for descriptor in (source._authority[0], source._authority[2]):
            with pytest.raises(OSError) as closed:
                os.fstat(descriptor)
            assert closed.value.errno == errno.EBADF
    finally:
        release.set()
        await asyncio.gather(caller, return_exceptions=True)
        if source._inventory_task is not None:
            await asyncio.gather(source._inventory_task, return_exceptions=True)
        if source._work_owner._close_task is not None:
            await asyncio.gather(source._work_owner._close_task, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native indicator readback has no writer authority")
async def test_indicator_inventory_refuses_unregistered_executor_call(recovered_indicator_source):
    fixture = recovered_indicator_source
    raw = fixture.path.read_bytes()
    with pytest.raises(RuntimeError, match="Original retained"):
        await asyncio.to_thread(fixture.source._read_file_inventory)
    assert fixture.path.read_bytes() == raw and fixture.source._calls == 0
    assert fixture.source._inventory_task is None and fixture.source._file_inventory is None
    assert fixture.source._work_owner._failed and not fixture.source._handles_closed
    with pytest.raises(RuntimeError, match="source failed"):
        await fixture.source.close(1)
    assert os.fstat(fixture.source._authority[0]) and os.fstat(fixture.source._authority[2])


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native indicator readback has no writer authority")
async def test_indicator_inventory_worker_cannot_write_state(
    recovered_indicator_source, monkeypatch,
):
    fixture = recovered_indicator_source
    actual_read = indicator_module.read_regular_file_evidence

    def read(path, **kwargs):
        evidence = actual_read(path, **kwargs)
        fixture.source.save("forbidden", fixture.state)
        return evidence

    monkeypatch.setattr(indicator_module, "read_regular_file_evidence", read)
    with pytest.raises(RuntimeError, match="source failed"):
        await fixture.source.close(1)
    assert not (fixture.directory / "forbidden.pkl").exists()
    assert fixture.source._work_owner._failed and not fixture.source._handles_closed
    assert fixture.source._file_inventory is None


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered indicator complete IO guards")
@pytest.mark.parametrize("change", ["none", "runtime", "file_records"])
async def test_actual_sdk_indicator_inventory_joins_original_readback_and_application_before_disposal(
    fixture, recovered_indicator_source, monkeypatch, tmp_path, change,
):
    from vibe.tests.trading_bot.test_azure_session import actual_stop_driver

    driver, runtime, broker, transport, _ = actual_stop_driver(fixture, monkeypatch, tmp_path)
    recovered = recovered_indicator_source
    source = recovered.source
    driver.indicator_engine = IncrementalIndicatorEngine(source.state_dir, source)
    actual_read = indicator_module.read_regular_file_evidence
    entered, release = threading.Event(), threading.Event()
    original_records = source._file_records

    def read(path, **kwargs):
        evidence = actual_read(path, **kwargs)
        entered.set()
        if not release.wait(3):
            raise RuntimeError("Original application inventory was not released")
        return evidence

    monkeypatch.setattr(indicator_module, "read_regular_file_evidence", read)
    driver.request_shutdown()
    stopping = asyncio.create_task(driver.shutdown())
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        assert source._work_owner._threads and not transport.close_started.is_set()
        assert os.fstat(source._authority[0]) and os.fstat(source._authority[2])
        if change == "runtime":
            driver.azure_runtime = None
        elif change == "file_records":
            source._file_records = dict(original_records)
        if change == "none":
            release.set()
            await asyncio.wait_for(transport.close_started.wait(), 2)
            source.assert_closed()
            transport.finish()
            await asyncio.wait_for(stopping, 2)
            inventory = driver._retained_source_inventory["indicator_state"]["file_inventory"]
            assert inventory["provenance"] == "native_bound"
            assert inventory["files"]["retained.pkl"]["content_sha256"] == hashlib.sha256(
                recovered.path.read_bytes(),
            ).hexdigest()
        else:
            with pytest.raises(RuntimeError, match="ownership"):
                await asyncio.wait_for(stopping, 1)
            assert broker.ib.isConnected() and not transport.close_started.is_set()
            assert not source._handles_closed and source._work_owner._failed
            assert os.fstat(source._authority[0]) and os.fstat(source._authority[2])
            driver.azure_runtime, source._file_records = runtime, original_records
            release.set()
            with pytest.raises(RuntimeError):
                await driver.shutdown()
            assert driver._retained_source_inventory is None
        driver.remote_data_publisher.destination.publish.assert_not_awaited()
    finally:
        driver.azure_runtime, source._file_records = runtime, original_records
        release.set()
        await asyncio.gather(stopping, return_exceptions=True)
        if source._inventory_task is not None:
            await asyncio.gather(source._inventory_task, return_exceptions=True)
        if source._work_owner._close_task is not None:
            await asyncio.gather(source._work_owner._close_task, return_exceptions=True)
        transport.finish()
        if driver._shutdown_task is not None:
            await asyncio.gather(driver._shutdown_task, return_exceptions=True)
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        broker.ib.disconnect()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered indicator complete IO guards")
@pytest.mark.parametrize("phase", ["entry", "exit"])
async def test_recovered_indicator_call_remains_registered_through_native_parent_guards(
    recovered_indicator_source, monkeypatch, phase,
):
    fixture = recovered_indicator_source
    source = fixture.source
    real_fstat, real_read = os.fstat, indicator_module.read_regular_file_evidence
    read_completed, invoked = False, False

    def read(*args, **kwargs):
        nonlocal read_completed
        result = real_read(*args, **kwargs)
        read_completed = True
        return result

    def fstat(descriptor):
        nonlocal invoked
        result = real_fstat(descriptor)
        if (
            descriptor == fixture.recovery.parent.root_descriptor and not invoked
            and source._calls and (phase == "entry" or read_completed)
        ):
            invoked = True
            closing = source.close(1)
            try:
                closing.send(None)
            finally:
                closing.close()
        return result

    monkeypatch.setattr(indicator_module, "read_regular_file_evidence", read)
    monkeypatch.setattr(indicator_module.os, "fstat", fstat)
    history = fixture.path.read_bytes()
    with pytest.raises(RuntimeError, match="cannot join itself"):
        source.load("retained")
    assert invoked and source._calls == 0 and source._work_owner._failed
    assert not source._handles_closed and fixture.path.read_bytes() == history
    assert real_fstat(source._authority[0]) and real_fstat(source._authority[2])
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered indicator parent authority")
async def test_recovered_indicator_root_swap_refuses_io_and_preserves_restored_histories(
    recovered_indicator_source, tmp_path,
):
    fixture = recovered_indicator_source
    clone, displaced = tmp_path / "foreign-root", tmp_path / "displaced-root"
    shutil.copytree(fixture.root, clone)
    original = fixture.path.read_bytes()
    fixture.root.rename(displaced)
    clone.rename(fixture.root)
    try:
        with pytest.raises(indicator_module.DurableFileError):
            indicator_module.OwnedIndicatorStateStore(
                fixture.directory, expected_uid=os.getuid(), recovery=fixture.recovery,
            )
        with pytest.raises(RuntimeError, match="parent authority"):
            fixture.source.load("retained")
    finally:
        fixture.root.rename(clone)
        displaced.rename(fixture.root)
    assert fixture.path.read_bytes() == (clone / "local" / "indicator_state" / "retained.pkl").read_bytes() == original
    with pytest.raises(RuntimeError, match="source failed"):
        await fixture.source.close(1)


@pytest.mark.skipif(os.name != "posix", reason="Native recovered indicator acquired descriptor")
def test_recovered_indicator_constructor_closes_foreign_dup_without_closing_borrowed_parent(
    recovered_indicator_source, tmp_path, monkeypatch,
):
    fixture = recovered_indicator_source
    foreign = tmp_path / "foreign-directory"
    foreign.mkdir()
    descriptor = os.open(foreign, os.O_RDONLY | os.O_DIRECTORY)
    monkeypatch.setattr(indicator_module.os, "dup", lambda original: descriptor)
    with pytest.raises(indicator_module.DurableFileError):
        indicator_module.OwnedIndicatorStateStore(
            fixture.directory, expected_uid=os.getuid(), recovery=fixture.recovery,
        )
    with pytest.raises(OSError) as closed:
        os.fstat(descriptor)
    assert closed.value.errno == errno.EBADF
    assert os.fstat(fixture.recovery.parent.parent_descriptor)
    assert fixture.source.load("retained") == fixture.state


@pytest.mark.skipif(os.name != "posix", reason="Native recovered indicator first directory creation")
@pytest.mark.parametrize("failure", ["late_candidate", "flush"])
def test_recovered_indicator_first_directory_failure_retains_history_and_closes_acquired_root(
    recovered_indicator_source, monkeypatch, failure,
):
    fixture = recovered_indicator_source
    directory = fixture.parent / "first_state"
    recovery = indicator_module.IndicatorRecoveryBinding(directory, fixture.recovery.parent, None, ())
    history = fixture.path.read_bytes()
    acquired = []
    real_dup, real_flush = os.dup, os.fsync

    def dup(descriptor):
        result = real_dup(descriptor)
        acquired.append(result)
        return result

    def flush(descriptor):
        real_flush(descriptor)
        raise OSError(errno.EIO, "synthetic original-parent flush failure")

    monkeypatch.setattr(indicator_module.os, "dup", dup)
    if failure == "late_candidate":
        directory.mkdir()
        (directory / "unknown").write_bytes(b"retained unknown history")
    else:
        monkeypatch.setattr(indicator_module.os, "fsync", flush)
    with pytest.raises((indicator_module.DurableFileError, OSError)):
        indicator_module.OwnedIndicatorStateStore(directory, expected_uid=os.getuid(), recovery=recovery)
    assert len(acquired) == 1
    with pytest.raises(OSError) as closed:
        os.fstat(acquired[0])
    assert closed.value.errno == errno.EBADF
    assert os.fstat(recovery.parent.parent_descriptor) and fixture.path.read_bytes() == history
    if failure == "late_candidate":
        assert (directory / "unknown").read_bytes() == b"retained unknown history"
    else:
        assert list(directory.iterdir()) == []
        monkeypatch.setattr(indicator_module.os, "fsync", real_flush)
        with pytest.raises(indicator_module.DurableFileError, match="Unadopted"):
            indicator_module.OwnedIndicatorStateStore(directory, expected_uid=os.getuid(), recovery=recovery)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["source", "runtime", "directory_disposer", "recovery"])
async def test_actual_sdk_logging_join_rechecks_original_application_before_native_disposal(
    fixture, monkeypatch, tmp_path, logging_source, change, request,
):
    from vibe.tests.trading_bot.test_azure_session import actual_stop_driver

    driver, runtime, broker, transport, _ = actual_stop_driver(fixture, monkeypatch, tmp_path)
    if change == "recovery" and os.name == "posix":
        logging_source = request.getfixturevalue("recovered_logging_owner")
    source, _ = logging_source
    driver.logging_source = source
    original_disposer, replacement_disposer = source.handler._directory_handles, ExitStack()
    original_directory = source.handler._directory_owner
    original_recovery = source.handler._recovery
    for name, logger in logging.root.manager.loggerDict.copy().items():
        if isinstance(logger, logging.Logger) and name.startswith(("vibe.", "ib_insync.")):
            monkeypatch.setattr(logger, "disabled", True)
    entered, release = threading.Event(), threading.Event()

    class BlockingFormatter(logging.Formatter):
        def format(self, record):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("Test writer was not released")
            return super().format(record)

    source.handler.setFormatter(BlockingFormatter())
    writer = asyncio.create_task(asyncio.to_thread(
        source.handler.handle, logging.makeLogRecord({"msg": "actual original application writer"}),
    ))
    stopping = None
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        descriptor = source.handler.stream.fileno()
        stopping = asyncio.create_task(driver.shutdown())

        async def joining():
            while not source._detached:
                if stopping.done():
                    await stopping
                await asyncio.sleep(.001)

        await asyncio.wait_for(joining(), 1)
        if change == "source":
            driver.logging_source = None
        elif change == "runtime":
            driver.azure_runtime = None
        elif change == "directory_disposer":
            source.handler._directory_handles = replacement_disposer
        else:
            source.handler._recovery = object()
        with pytest.raises(RuntimeError, match="ownership"):
            await asyncio.wait_for(stopping, 1)
        assert broker.ib.isConnected() and not transport.close_started.is_set()
        assert not source.handler.stream.closed and os.fstat(descriptor)
        if original_directory is not None:
            row = os.fstat(original_directory[1])
            assert (row.st_dev, row.st_ino) == original_directory[2]
        driver.logging_source, driver.azure_runtime = source, runtime
        source.handler._directory_handles = original_disposer
        source.handler._recovery = original_recovery
        release.set()
        await writer
        with pytest.raises(RuntimeError):
            await driver.shutdown()
        assert driver._retained_source_inventory is None
    finally:
        driver.logging_source, driver.azure_runtime = source, runtime
        source.handler._directory_handles = original_disposer
        source.handler._recovery = original_recovery
        replacement_disposer.close()
        release.set()
        await asyncio.gather(*(item for item in (writer, stopping) if item is not None), return_exceptions=True)
        transport.finish()
        if driver._shutdown_task is not None:
            await asyncio.gather(driver._shutdown_task, return_exceptions=True)
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        broker.ib.disconnect()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native indicator file IO")
async def test_native_indicator_backend_preserves_shared_values_and_seals_known_calls(indicator_source):
    source = indicator_source
    configured = [{"name": "ema", "params": {"length": 2}}]
    frame = pd.DataFrame({"open": [100., 102.], "high": [101., 103.],
                          "low": [99., 101.], "close": [100., 102.], "volume": [1, 2]})
    engine = IncrementalIndicatorEngine(source.state_dir, source)
    legacy = IncrementalIndicatorEngine()
    pd.testing.assert_frame_equal(
        engine.update(frame, 0, configured, "QQQ", "5m"),
        legacy.update(frame, 0, configured, "QQQ", "5m"),
    )
    assert engine.get_indicator("QQQ", "5m", "ema", {"length": 2}).ema_state["value"] == pytest.approx(101 + 1 / 3)
    state = engine.get_indicator("QQQ", "5m", "ema", {"length": 2})
    engine.clear_states()
    assert engine.get_indicator("QQQ", "5m", "ema", {"length": 2}) == state
    path = source.state_dir / "ema_QQQ_5m_length_2.pkl"
    raw = path.read_bytes()
    await source.close(1)
    source.assert_closed()
    for descriptor in (source._authority[0], source._authority[2]):
        with pytest.raises(OSError):
            os.fstat(descriptor)
    for operation in (
        lambda: engine.update(frame, 0, configured, "QQQ", "5m"),
        engine.clear_states,
        lambda: engine.get_indicator("QQQ", "5m", "ema", {"length": 2}),
        lambda: source.save("ema_QQQ_5m_length_2", state),
    ):
        with pytest.raises(RuntimeError, match="sealed"):
            operation()
    assert engine.states == {} and path.read_bytes() == raw


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native failed indicator history")
@pytest.mark.parametrize("phase", ["before", "during_join"])
async def test_indicator_close_retains_original_disposer_and_refuses_restoration_credit(
    indicator_source, phase,
):
    source = indicator_source
    source.save("retained", IndicatorState("ema", {"length": 2}, "QQQ", "5m"))
    original, replacement = source._handles, ExitStack()
    raw = (source.state_dir / "retained.pkl").read_bytes()
    release = asyncio.Event()
    worker = (
        asyncio.create_task(source._source_work.run(release.wait))
        if phase == "during_join" else None
    )
    closing = None
    try:
        if phase == "before":
            source._handles = replacement
        closing = asyncio.create_task(source.close(1))
        if phase == "during_join":
            async def joining():
                while source._source_work._close_task is None:
                    await asyncio.sleep(0)

            await asyncio.wait_for(joining(), 1)
            source._handles = replacement
            release.set()
        with pytest.raises(RuntimeError, match="ownership"):
            await closing
        assert not source._handles_closed
        for offset in (0, 2):
            row = os.fstat(source._authority[offset])
            assert (row.st_dev, row.st_ino) == source._authority[offset + 1]
        source._handles = original
        with pytest.raises(RuntimeError, match="source failed|unverified"):
            await source.close(1)
        with pytest.raises(RuntimeError, match="unverified"):
            source.assert_closed()
        assert (source.state_dir / "retained.pkl").read_bytes() == raw
    finally:
        release.set()
        source._handles = original
        await asyncio.gather(*(item for item in (worker, closing) if item is not None), return_exceptions=True)
        replacement.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native failed indicator history")
async def test_indicator_handle_disposal_failure_cannot_be_retried_into_closure(indicator_source, monkeypatch):
    source = indicator_source

    def failed():
        raise OSError("synthetic native handle close failure")

    with monkeypatch.context() as context:
        context.setattr(source._handles, "close", failed)
        with pytest.raises(OSError):
            await source.close(1)
    assert not source._handles_closed
    with pytest.raises(RuntimeError, match="unverified"):
        await source.close(1)
    with pytest.raises(RuntimeError, match="unverified"):
        source.assert_closed()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native failed indicator history")
@pytest.mark.parametrize("abandon", ["timeout", "cancel"])
async def test_indicator_close_retains_original_handles_until_owned_work_joins(indicator_source, abandon):
    source = indicator_source
    release = asyncio.Event()
    caller = asyncio.create_task(source._source_work.run(release.wait))
    await asyncio.sleep(0)
    closing = asyncio.create_task(source.close(.01 if abandon == "timeout" else 1))
    try:
        if abandon == "timeout":
            with pytest.raises(RuntimeError, match="did not join"):
                await closing
        else:
            await asyncio.sleep(0)
            closing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closing
        retained = source._source_work._close_task
        assert retained is not None and not retained.done()
        assert not source._handles_closed
        assert os.fstat(source._authority[0]).st_ino == source._authority[1][1]
        with pytest.raises(RuntimeError, match="unverified"):
            source.assert_closed()
        release.set()
        await caller
        await source.close(1)
        assert source._source_work._close_task is retained
        source.assert_closed()
        with pytest.raises(OSError):
            os.fstat(source._authority[0])
    finally:
        release.set()
        await asyncio.gather(caller, closing, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native failed indicator history")
async def test_native_indicator_io_cannot_seal_itself_during_actual_file_flush(indicator_source, monkeypatch):
    source = indicator_source
    state = IndicatorState("ema", {"length": 2}, "QQQ", "5m")
    source.save("retained", state)
    raw = (source.state_dir / "retained.pkl").read_bytes()

    def flush(descriptor):
        closing = source.close(1)
        try:
            closing.send(None)
        finally:
            closing.close()

    monkeypatch.setattr(indicator_module.os, "fsync", flush)
    with pytest.raises(RuntimeError, match="persistence failed"):
        source.save("retained", state)
    assert (source.state_dir / "retained.pkl").read_bytes() == raw
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native bounded indicator calls")
async def test_missing_indicator_state_and_invalid_keys_do_not_invent_history(indicator_source):
    source = indicator_source
    assert source.load("not_yet_seeded") is None
    with pytest.raises(ValueError, match="state key"):
        source.load("../foreign")
    with pytest.raises(ValueError, match="positive timeout"):
        await source.close(0)
    state = IndicatorState("ema", {"length": 2}, "QQQ", "5m")
    source.save("retained", state)
    assert source.load("retained") == state
    await source.close(1)
    source.assert_closed()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native failed indicator history")
@pytest.mark.parametrize("failure", ["corrupt", "wrong_type", "write"])
async def test_native_indicator_io_failure_preserves_history_and_cannot_be_repaired_into_closure(
    indicator_source, monkeypatch, failure,
):
    source = indicator_source
    state = IndicatorState("ema", {"length": 2}, "QQQ", "5m")
    path = source.state_dir / "retained.pkl"
    if failure == "write":
        source.save("retained", state)
        raw = path.read_bytes()

        def failed(*args, **kwargs):
            raise OSError("synthetic file IO")

        with monkeypatch.context() as context:
            context.setattr(indicator_module, "atomic_write_durable_evidence", failed)
            with pytest.raises(RuntimeError, match="persistence failed"):
                source.save("retained", state)
        assert path.read_bytes() == raw
        source.save("retained", state)
    else:
        raw = b"unknown retained history" if failure == "corrupt" else pickle.dumps({"unknown": True})
        path.write_bytes(raw)
        with pytest.raises(RuntimeError, match="readback failed"):
            source.load("retained")
        assert path.read_bytes() == raw
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)
    with pytest.raises(RuntimeError, match="unverified"):
        source.assert_closed()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native indicator ownership")
@pytest.mark.parametrize("operation", ["load", "save"])
async def test_indicator_io_cannot_borrow_constructor_thread(indicator_source, operation):
    source = indicator_source
    state = IndicatorState("ema", {"length": 2}, "QQQ", "5m")
    source.save("retained", state)
    raw = (source.state_dir / "retained.pkl").read_bytes()
    with pytest.raises(RuntimeError, match="ownership"):
        await asyncio.to_thread(source.load if operation == "load" else source.save,
                                "retained", *(() if operation == "load" else (state,)))
    assert (source.state_dir / "retained.pkl").read_bytes() == raw
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Actual native indicator parent authority")
@pytest.mark.parametrize("operation", ["load", "save"])
async def test_indicator_io_refuses_foreign_constructor_parent_and_preserves_both_histories(
    indicator_source, tmp_path, operation,
):
    source = indicator_source
    state = IndicatorState("ema", {"length": 2}, "QQQ", "5m")
    source.save("retained", state)
    original = source.state_dir.parent
    clone, displaced = tmp_path / "foreign-indicators", tmp_path / "displaced-indicators"
    shutil.copytree(original, clone)
    raw = (source.state_dir / "retained.pkl").read_bytes()
    original.rename(displaced)
    clone.rename(original)
    try:
        with pytest.raises(RuntimeError, match="failed"):
            source.load("retained") if operation == "load" else source.save("retained", state)
    finally:
        original.rename(clone)
        displaced.rename(original)
    assert (source.state_dir / "retained.pkl").read_bytes() == (clone / "state" / "retained.pkl").read_bytes() == raw
    with pytest.raises(RuntimeError, match="source failed"):
        await source.close(1)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native actual indicator/application ownership")
@pytest.mark.parametrize("change", [
    "none", "backend", "states", "handles", "recovery", "verified_keys", "file_records", "failed_io",
])
async def test_actual_sdk_stop_retains_original_indicator_source_and_joins_before_disposal(
    fixture, monkeypatch, tmp_path, change,
):
    from vibe.tests.trading_bot.test_azure_session import actual_stop_driver

    driver, runtime, broker, transport, _ = actual_stop_driver(fixture, monkeypatch, tmp_path)
    source = indicator_module.OwnedIndicatorStateStore(tmp_path / "indicator-state", expected_uid=os.getuid())
    engine = driver.indicator_engine = IncrementalIndicatorEngine(source.state_dir, source)
    state = IndicatorState("ema", {"length": 2}, "QQQ", "5m")
    source.save("retained", state)
    raw = (source.state_dir / "retained.pkl").read_bytes()
    if change == "failed_io":
        (source.state_dir / "unknown.pkl").write_bytes(b"unknown retained history")
        with pytest.raises(RuntimeError):
            source.load("unknown")
    driver.request_shutdown()
    if change == "backend":
        engine.state_store = None
    elif change == "states":
        engine.states = {}
    elif change == "handles":
        source._handles = ExitStack()
    elif change == "recovery":
        source._recovery = object()
    elif change == "verified_keys":
        source._verified_keys = set(source._verified_keys)
    elif change == "file_records":
        source._file_records = dict(source._file_records)
    try:
        if change in {"backend", "states", "handles", "recovery", "verified_keys", "file_records"}:
            with pytest.raises(RuntimeError, match="indicator stop ownership"):
                await driver.shutdown()
            assert driver._shutdown_task is None and not transport.close_started.is_set()
            engine.state_store = source
            engine.states = driver._shutdown_owner.indicators.states
            source._recovery = driver._shutdown_owner.indicators.recovery
            source._verified_keys = driver._shutdown_owner.indicators.verified_keys
            source._file_records = driver._shutdown_owner.indicators.file_records
            if change == "handles":
                source._handles.close()
                source._handles = driver._shutdown_owner.indicators.disposer
        if change != "none":
            with pytest.raises(RuntimeError, match="Indicator state source failed"):
                await driver.shutdown()
            assert broker.ib.isConnected() and not transport.close_started.is_set()
            assert driver._retained_source_inventory is None
            if change == "handles":
                for offset in (0, 2):
                    row = os.fstat(source._authority[offset])
                    assert (row.st_dev, row.st_ino) == source._authority[offset + 1]
        else:
            stopping = asyncio.create_task(driver.shutdown())
            await asyncio.wait_for(transport.close_started.wait(), 2)
            source.assert_closed()
            with pytest.raises(RuntimeError, match="sealed"):
                engine._save_state("retained", state)
            transport.finish()
            await asyncio.wait_for(stopping, 2)
            assert driver._retained_source_inventory["indicator_state"] == {
                "status": "joined_known_state_calls",
                "file_inventory": {"provenance": "unverified", "inventory": "unverified"},
                "recovered_source_coverage": "unverified", "final_projection": "unverified",
            }
        assert (source.state_dir / "retained.pkl").read_bytes() == raw
        driver.remote_data_publisher.destination.publish.assert_not_awaited()
    finally:
        engine.state_store = source
        engine.states = driver._shutdown_owner.indicators.states
        source._recovery = driver._shutdown_owner.indicators.recovery
        source._verified_keys = driver._shutdown_owner.indicators.verified_keys
        source._file_records = driver._shutdown_owner.indicators.file_records
        if change == "handles":
            source._handles.close()
            source._handles = driver._shutdown_owner.indicators.disposer
        transport.finish()
        if driver._shutdown_task is not None:
            await asyncio.gather(driver._shutdown_task, return_exceptions=True)
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        source._handles.close()
        broker.ib.disconnect()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_actual_sdk_stop_refuses_unowned_indicator_writer_before_disposal(
    fixture, monkeypatch, tmp_path,
):
    from vibe.common.indicators.engine import IncrementalIndicatorEngine, IndicatorState
    from vibe.tests.trading_bot.test_azure_session import actual_stop_driver

    driver, runtime, broker, transport, _ = actual_stop_driver(fixture, monkeypatch, tmp_path)
    engine = driver.indicator_engine = IncrementalIndicatorEngine(tmp_path / "indicator-state")
    engine._save_state("retained", IndicatorState("ema", {"length": 2}, "QQQ", "5m"))
    path = engine.state_dir / "retained.pkl"
    raw = path.read_bytes()
    try:
        with pytest.raises(RuntimeError, match="indicator"):
            await asyncio.wait_for(driver.shutdown(), 2)
        assert broker.ib.isConnected() and not transport.close_started.is_set()
        assert driver._retained_source_inventory is None and path.read_bytes() == raw
    finally:
        transport.finish()
        if driver._shutdown_task is not None:
            await asyncio.gather(driver._shutdown_task, return_exceptions=True)
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        broker.ib.disconnect()
        broker.execution_store.close()
        _close_driver_stores(driver)


def _history():
    frame = pd.DataFrame({
        "Open": [100.0], "High": [101.0], "Low": [99.0], "Close": [100.5], "Volume": [10],
    }, index=pd.DatetimeIndex([NOW - timedelta(minutes=5)], name="Date"))
    return frame


def _source(tmp_path, monkeypatch, fetch):
    provider = YahooDataProvider(max_retries=0, retry_backoff_base=0)
    monkeypatch.setattr(provider, "_fetch_historical_sync", fetch)
    return provider, DataManager(provider, tmp_path / "cache")


@pytest.mark.asyncio
@pytest.mark.parametrize("abandon", ["cancel", "timeout"])
async def test_historical_close_joins_real_thread_cache_and_callback_after_caller_abandons(
    tmp_path, monkeypatch, abandon,
):
    entered, release = threading.Event(), threading.Event()
    callback_entered, callback_release = asyncio.Event(), asyncio.Event()

    def fetch(*args):
        entered.set()
        assert release.wait(3)
        return _history()

    provider, manager = _source(tmp_path, monkeypatch, fetch)

    async def callback(event):
        callback_entered.set()
        await callback_release.wait()

    manager.on_data_update(callback)
    caller = asyncio.create_task(manager.get_merged_data("AAPL", "5m"))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        if abandon == "cancel":
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await caller
        else:
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(caller, 0.01)
        with pytest.raises(RuntimeError, match="did not join"):
            await manager.close(0.01)
        with pytest.raises(RuntimeError, match="sealed"):
            await manager.add_real_time_bar("AAPL", "5m", {})
        with pytest.raises(RuntimeError, match="sealed"):
            manager.on_data_update(callback)
        release.set()
        await asyncio.wait_for(callback_entered.wait(), 2)
        assert (tmp_path / "cache" / "AAPL_5m.parquet").exists()
        with pytest.raises(RuntimeError, match="unverified"):
            manager.assert_closed()
        callback_release.set()
        await manager.close(2)
        await provider.close(2)
        manager.assert_closed()
        provider.assert_closed()
        assert len(pd.read_parquet(tmp_path / "cache" / "AAPL_5m.parquet")) == 1
        with pytest.raises(RuntimeError, match="sealed"):
            await provider.get_bars("AAPL")
    finally:
        release.set()
        callback_release.set()
        await manager.close(2)
        await provider.close(2)


@pytest.mark.asyncio
async def test_cancelled_owned_provider_task_does_not_hide_running_thread(tmp_path, monkeypatch):
    entered, release = threading.Event(), threading.Event()

    def fetch(*args):
        entered.set()
        assert release.wait(3)
        return _history()

    provider, _ = _source(tmp_path, monkeypatch, fetch)
    caller = asyncio.create_task(provider.get_historical("AAPL"))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        next(iter(provider._source_work._tasks)).cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
        with pytest.raises(RuntimeError, match="did not join"):
            await provider.close(0.01)
        assert provider._source_work._threads
        release.set()
        with pytest.raises(RuntimeError, match="source failed"):
            await provider.close(2)
        assert not provider._source_work._threads
        with pytest.raises(RuntimeError, match="unverified"):
            provider.assert_closed()
    finally:
        release.set()
        if not caller.done():
            await asyncio.gather(caller, return_exceptions=True)

@pytest.mark.asyncio
async def test_current_price_retains_its_other_executor_path_after_cancellation(monkeypatch):
    import vibe.trading_bot.data.providers.yahoo as yahoo_module

    entered, release = threading.Event(), threading.Event()

    class Ticker:
        def history(self, **kwargs):
            entered.set()
            assert release.wait(3)
            return _history()

    monkeypatch.setattr(yahoo_module.yf, "Ticker", lambda symbol: Ticker())
    provider = YahooDataProvider(max_retries=0)
    caller = asyncio.create_task(provider.get_current_price("AAPL"))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
        with pytest.raises(RuntimeError, match="did not join"):
            await provider.close(0.01)
        assert provider._source_work._threads
        release.set()
        await provider.close(2)
        provider.assert_closed()
    finally:
        release.set()
        await provider.close(2)


@pytest.mark.asyncio
async def test_handled_provider_retry_can_join_but_callback_failure_is_sticky(tmp_path, monkeypatch):
    attempts = 0

    def fetch(*args):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("Synthetic transient transport failure")
        return _history()

    provider, manager = _source(tmp_path, monkeypatch, fetch)
    provider.max_retries = 1

    async def callback(event):
        raise RuntimeError("Synthetic callback failure")

    manager.on_data_update(callback)
    with pytest.raises(RuntimeError, match="callback failure"):
        await manager.get_data("AAPL")
    assert attempts == 2
    await provider.close(2)
    provider.assert_closed()
    with pytest.raises(RuntimeError, match="source failed"):
        await manager.close(2)
    with pytest.raises(RuntimeError, match="source failed"):
        await manager.close(2)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["parquet", "metadata"])
async def test_cache_logged_write_failure_prevents_data_source_closure(
    tmp_path, monkeypatch, failure,
):
    provider, manager = _source(tmp_path, monkeypatch, lambda *args: _history())
    if failure == "parquet":
        monkeypatch.setattr(
            pd.DataFrame, "to_parquet",
            lambda *args, **kwargs: (_ for _ in ()).throw(OSError("Synthetic disk failure")),
        )
    else:
        import vibe.trading_bot.data.cache as cache_module
        monkeypatch.setattr(
            cache_module.json, "dump",
            lambda *args, **kwargs: (_ for _ in ()).throw(OSError("Synthetic metadata failure")),
        )
    with pytest.raises(RuntimeError, match="cache persistence failed"):
        await manager.get_data("AAPL")
    with pytest.raises(RuntimeError, match="source failed"):
        await manager.close(2)
    with pytest.raises(RuntimeError, match="cache persistence failed"):
        manager.cache.close(2)
    await provider.close(2)


@pytest.mark.parametrize("elapsed", [False, True])
def test_aggregator_close_projects_only_elapsed_bar_and_refuses_late_mutation(elapsed):
    aggregator = BarAggregator("5m", "America/New_York")
    emitted = []
    aggregator.on_bar_complete(emitted.append)
    start = NOW - timedelta(minutes=5) if elapsed else NOW
    aggregator.add_trade(start, 100, 1)
    result = aggregator.close(NOW, 1)
    aggregator.assert_closed()
    assert len(emitted) == int(elapsed)
    assert (result is not None) is elapsed
    if not elapsed:
        assert aggregator.current_bar.trade_count == 1
    assert aggregator.close(NOW + timedelta(minutes=5), 1) is None
    for mutation in (
        lambda: aggregator.add_trade(NOW, 100, 1),
        lambda: aggregator.on_bar_complete(emitted.append),
        aggregator.flush, aggregator.reset,
        lambda: aggregator.flush_if_elapsed(NOW),
    ):
        with pytest.raises(RuntimeError, match="sealed"):
            mutation()


@pytest.mark.asyncio
async def test_aggregator_join_waits_for_actual_thread_callback_and_retains_timeout():
    aggregator = BarAggregator("5m", "America/New_York")
    entered, release = threading.Event(), threading.Event()
    emitted = []

    def callback(bar):
        entered.set()
        assert release.wait(3)
        emitted.append(bar)

    aggregator.on_bar_complete(callback)
    aggregator.add_trade(NOW - timedelta(minutes=5), 100, 1)
    worker = asyncio.create_task(asyncio.to_thread(aggregator.add_trade, NOW, 101, 2))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        with pytest.raises(RuntimeError, match="did not join"):
            await asyncio.to_thread(aggregator.join_callbacks, 0.01)
        with pytest.raises(RuntimeError, match="unverified"):
            # Avoid blocking the event loop on the still-running callback lock.
            await asyncio.to_thread(aggregator.assert_closed)
    finally:
        release.set()
        await worker
    await asyncio.to_thread(aggregator.join_callbacks, 1)
    assert aggregator.close(NOW, 1) is None
    aggregator.assert_closed()
    assert len(emitted) == 1


@pytest.mark.parametrize("failure", ["exception", "self_join", "async_callback"])
def test_aggregator_callback_failure_never_becomes_successful_closure(failure):
    aggregator = BarAggregator("5m", "America/New_York")

    def callback(bar):
        if failure == "self_join":
            aggregator.close(NOW, 1)
        raise RuntimeError("Synthetic callback failure")

    async def async_callback(bar):
        pytest.fail("Async callback must not start")

    aggregator.on_bar_complete(async_callback if failure == "async_callback" else callback)
    aggregator.add_trade(NOW - timedelta(minutes=5), 100, 1)
    with pytest.raises(RuntimeError, match="callback|join itself"):
        aggregator.add_trade(NOW, 101, 2)
    with pytest.raises(RuntimeError, match="projection failed"):
        aggregator.close(NOW, 1)
    with pytest.raises(RuntimeError, match="unverified"):
        aggregator.assert_closed()


def _wire_owner(driver, api):
    driver.config.broker.ib_account_id = api.account_id
    driver.config.broker.ib_client_id = api.client_id
    driver._shared_ib_broker = api
    driver.exchange = InteractiveBrokersExecutionEngine(api)
    driver.azure_runtime.entry_guard = api.entry_guard = object()
    driver.azure_runtime._startup_broker = api
    driver.active_provider = InteractiveBrokersDataProvider(api, owns_broker_lifecycle=False)
    driver.remote_data_publisher = RemoteDataPublisher(
        driver.dashboard_outbox_store,
        type("Destination", (), {"publish": AsyncMock(side_effect=AssertionError("No remote service"))})(),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("abandon", ["cancel", "timeout"])
async def test_actual_application_waits_for_data_callback_before_owning_ib_close(
    tmp_path, monkeypatch, terminal_broker, abandon,
):
    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    _wire_owner(driver, api)
    provider, manager = _source(tmp_path, monkeypatch, lambda *args: _history())
    driver.data_manager = manager
    entered, release, joining = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def callback(event):
        entered.set()
        await release.wait()

    manager.on_data_update(callback)
    data_caller = asyncio.create_task(manager.get_data("AAPL"))
    await asyncio.wait_for(entered.wait(), 2)
    original_close = manager.close

    async def retained_close(timeout_seconds):
        joining.set()
        await original_close(timeout_seconds)

    monkeypatch.setattr(manager, "close", retained_close)
    caller = asyncio.create_task(driver.shutdown())
    try:
        await asyncio.wait_for(joining.wait(), 2)
        if abandon == "cancel":
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await caller
        else:
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(caller, 0.01)
        assert not driver._shutdown_task.done()
        assert not transport.close_started.is_set()
        assert not driver.remote_data_publisher._closing
        release.set()
        await data_caller
        await asyncio.wait_for(transport.close_started.wait(), 2)
        manager.assert_closed()
        provider.assert_closed()
        manager.cache.assert_closed()
        with pytest.raises(RuntimeError, match="sealed"):
            manager.cache.clear()
        transport.finish()
        await asyncio.wait_for(asyncio.shield(driver._shutdown_task), 2)
    finally:
        release.set()
        transport.finish()
        await asyncio.gather(data_caller, caller, return_exceptions=True)
        if driver._shutdown_task is not None:
            await asyncio.gather(driver._shutdown_task, return_exceptions=True)
        _close_driver_stores(driver)

@pytest.mark.asyncio
async def test_legacy_cleanup_also_joins_newly_retained_source_before_generic_exchange_close(
    tmp_path, monkeypatch,
):
    driver = _shutdown_driver(tmp_path)
    driver.azure_runtime = None
    provider, manager = _source(tmp_path, monkeypatch, lambda *args: _history())
    driver.data_manager = manager
    entered, release = asyncio.Event(), asyncio.Event()

    async def callback(event):
        entered.set()
        await release.wait()

    manager.on_data_update(callback)
    data_caller = asyncio.create_task(manager.get_data("AAPL"))
    await asyncio.wait_for(entered.wait(), 2)
    data_caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await data_caller
    caller = asyncio.create_task(driver.shutdown())
    try:
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(asyncio.shield(caller), 0.02)
        driver.exchange.close.assert_not_awaited()
        driver.remote_data_publisher.close.assert_not_awaited()
        release.set()
        await asyncio.wait_for(caller, 2)
        driver.exchange.close.assert_awaited_once()
        manager.assert_closed()
        provider.assert_closed()
        manager.cache.assert_closed()
    finally:
        release.set()
        await asyncio.gather(caller, return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    "manager", "provider", "cache", "aggregator", "manager_work", "provider_work",
    "cache_lock", "cache_path", "aggregator_lock", "aggregator_callback", "manager_callback",
])
async def test_first_stop_rejects_data_owner_replacement_before_any_ib_disconnect(
    tmp_path, monkeypatch, terminal_broker, change,
):
    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    _wire_owner(driver, api)
    _, manager = _source(tmp_path, monkeypatch, lambda *args: _history())
    driver.data_manager = manager
    driver.bar_aggregators["AAPL"] = BarAggregator()
    driver.request_shutdown()
    if change == "manager":
        driver.data_manager = None
    elif change == "provider":
        manager.provider = YahooDataProvider()
    elif change == "cache":
        manager.cache = object()
    elif change == "aggregator":
        driver.bar_aggregators["AAPL"] = BarAggregator()
    elif change in {"manager_work", "provider_work"}:
        from vibe.trading_bot.data.owned_work import OwnedSourceWork
        target = manager if change == "manager_work" else manager.provider
        target._source_work = OwnedSourceWork()
    elif change == "cache_lock":
        manager.cache._mutation_lock = threading.RLock()
    elif change == "cache_path":
        manager.cache.cache_dir = tmp_path / "foreign"
    elif change == "aggregator_lock":
        driver.bar_aggregators["AAPL"]._mutation_lock = threading.RLock()
    elif change == "manager_callback":
        manager.on_data_update(AsyncMock())
    else:
        driver.bar_aggregators["AAPL"].on_bar_complete(lambda bar: None)
    driver.active_provider.disconnect = AsyncMock(wraps=driver.active_provider.disconnect)
    try:
        with pytest.raises(RuntimeError, match="data stop ownership changed"):
            await driver.shutdown()
        driver.active_provider.disconnect.assert_not_awaited()
        assert not transport.close_started.is_set()
        assert api.ib.isConnected()
    finally:
        _close_driver_stores(driver)

@pytest.mark.asyncio
async def test_failed_data_owner_capture_still_fences_original_runtime(tmp_path, terminal_broker):
    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    _wire_owner(driver, api)
    runtime = driver.azure_runtime
    driver.bar_aggregators = object()
    try:
        with pytest.raises(AttributeError):
            driver.request_shutdown()
        runtime.begin_close.assert_called_once()
        runtime.invalidate_admission.assert_called_once_with("stopping")
        assert driver._shutdown_event.is_set()
        assert not driver._running
        assert not transport.close_started.is_set()
    finally:
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", ["same", "removed", "same_guard_clone"])
async def test_failed_first_capture_cannot_rebind_on_repaired_shutdown_retry(
    tmp_path, terminal_broker, replacement,
):
    from types import SimpleNamespace

    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    _wire_owner(driver, api)
    runtime = driver.azure_runtime
    driver.bar_aggregators = object()
    driver.active_provider.disconnect = AsyncMock(wraps=driver.active_provider.disconnect)
    driver.exchange.close = AsyncMock(wraps=driver.exchange.close)
    driver.remote_data_publisher.close = AsyncMock(wraps=driver.remote_data_publisher.close)
    try:
        with pytest.raises(AttributeError):
            driver.request_shutdown()
        driver.bar_aggregators = {}
        if replacement == "removed":
            driver.azure_runtime = None
        elif replacement == "same_guard_clone":
            driver.azure_runtime = SimpleNamespace(**vars(runtime))
            assert driver.azure_runtime.entry_guard is runtime.entry_guard
        for _ in range(2):
            with pytest.raises(RuntimeError, match="First application stop capture failed"):
                await driver.shutdown()
        with pytest.raises(RuntimeError, match="First application stop capture failed"):
            driver._require_shutdown_owner()
        with pytest.raises(RuntimeError, match="First application stop capture failed"):
            await driver._shutdown_application()
        runtime.begin_close.assert_called_once()
        runtime.invalidate_admission.assert_called_once_with("stopping")
        assert driver._shutdown_capture_failed
        assert driver._shutdown_owner is None
        assert driver._shutdown_task is None
        driver.active_provider.disconnect.assert_not_awaited()
        driver.exchange.close.assert_not_awaited()
        driver.remote_data_publisher.close.assert_not_awaited()
        assert not transport.close_started.is_set()
        assert api.ib.isConnected()
    finally:
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("self_join", ["manager", "cache"])
async def test_source_self_join_is_an_explicit_sticky_failure(tmp_path, monkeypatch, self_join):
    provider, manager = _source(tmp_path, monkeypatch, lambda *args: _history())
    if self_join == "manager":
        async def callback(event):
            await manager.close(1)
        manager.on_data_update(callback)
    else:
        original = manager.cache._save_metadata

        def self_closing_metadata(*args):
            manager.cache.close(1)
            original(*args)

        monkeypatch.setattr(manager.cache, "_save_metadata", self_closing_metadata)
    with pytest.raises(RuntimeError, match="join itself|cache persistence failed"):
        await manager.get_data("AAPL")
    with pytest.raises(RuntimeError, match="source failed"):
        await manager.close(1)
    await provider.close(1)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [None, "projection", "cache"])
async def test_actual_application_finishes_elapsed_bar_on_owner_loop_or_refuses_terminal(
    tmp_path, monkeypatch, terminal_broker, failure,
):
    api, transport, _ = terminal_broker
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    _wire_owner(driver, api)
    _, manager = _source(tmp_path, monkeypatch, lambda *args: _history())
    driver.data_manager = manager
    aggregator = BarAggregator("5m", "America/New_York")
    threads = []

    def completed(bar):
        threads.append(threading.get_ident())
        driver._handle_completed_bar("AAPL", bar)

    aggregator.on_bar_complete(completed)
    aggregator.add_trade(NOW - timedelta(minutes=5), 100, 1)
    driver.bar_aggregators["AAPL"] = aggregator
    if failure == "projection":
        def fail_projection(bar):
            raise RuntimeError("Synthetic final bar persistence failure")
        monkeypatch.setattr(driver.dashboard_price_store, "upsert_bar", fail_projection)
    elif failure == "cache":
        manager.cache._write_failed = True
    caller = asyncio.create_task(driver.shutdown())
    try:
        if failure is not None:
            with pytest.raises(RuntimeError, match="persistence failure|cache persistence failed"):
                await asyncio.wait_for(caller, 2)
            assert not transport.close_started.is_set()
            assert not driver.remote_data_publisher._closing
            assert getattr(driver, "_azure_broker_closure", None) is None
        else:
            await asyncio.wait_for(transport.close_started.wait(), 2)
            assert threads == [threading.get_ident()]
            aggregator.assert_closed()
            assert driver.dashboard_price_store._get_connection().execute(
                "SELECT COUNT(*) FROM price_bars WHERE is_complete = 1"
            ).fetchone()[0] == 1
            transport.finish()
            await asyncio.wait_for(caller, 2)
            with closing(sqlite3.connect(
                driver.dashboard_outbox_store.db_path.absolute().as_uri() + "?mode=ro", uri=True,
            )) as readback:
                assert readback.execute(
                    "SELECT COUNT(*) FROM publish_outbox WHERE status = 'failed'"
                ).fetchone()[0] == 1
            assert driver._final_publication_report["outbox"]["classifications"]["failed"] == 1
    finally:
        transport.finish()
        await asyncio.gather(caller, return_exceptions=True)
        _close_driver_stores(driver)
