"""Retain data-source work until the underlying operation actually finishes."""

from __future__ import annotations

import asyncio
import logging
import math
from functools import wraps
from typing import Any, Awaitable, Callable, Protocol, TypeVar


logger = logging.getLogger(__name__)
T = TypeVar("T")


class OwnedSourceWork:
    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()
        self._threads: set[asyncio.Future] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._closing = False
        self._failed = False
        self._close_task: asyncio.Task | None = None

    def _require_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = loop
        elif self._loop is not loop:
            raise RuntimeError("Data source work belongs to a different event loop")

    def require_live(self) -> None:
        if self._closing:
            raise RuntimeError("Data source is terminally sealed")

    def mark_failed(self) -> None:
        self._failed = True

    def _task_done(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if task.cancelled() or task.exception() is not None:
            self._failed = True
            logger.error("Retained data source operation failed; terminal joining is unverified")

    def _thread_done(self, future: asyncio.Future) -> None:
        self._threads.discard(future)
        if future.cancelled():
            self._failed = True
            logger.error("Retained data source thread future was cancelled")
        else:
            # A retry may handle an executor failure; the owning task determines
            # success, but abandoned exceptions must still be retrieved.
            future.exception()

    def start(self, operation: Callable[[], Awaitable[T]]) -> asyncio.Task[T]:
        """Register before sealing; the original task retains executor work."""
        self._require_loop()
        if asyncio.current_task() not in self._tasks:
            self.require_live()
        task = asyncio.create_task(operation())
        self._tasks.add(task)
        task.add_done_callback(self._task_done)
        return task

    async def run(self, operation: Callable[[], Awaitable[T]]) -> T:
        task = self.start(operation)
        return await asyncio.shield(task)

    async def run_thread(self, operation: Callable[..., T], *args: Any) -> T:
        self._require_loop()
        if asyncio.current_task() not in self._tasks:
            raise RuntimeError("Executor work requires an owned data source operation")
        future = asyncio.get_running_loop().run_in_executor(None, operation, *args)
        self._threads.add(future)
        future.add_done_callback(self._thread_done)
        return await asyncio.shield(future)

    def begin_close(self) -> None:
        self._closing = True

    async def _join(self) -> None:
        while self._tasks or self._threads:
            # Completed futures may not yield to their queued done callbacks.
            for task in tuple(self._tasks):
                if task.done():
                    self._task_done(task)
            for future in tuple(self._threads):
                if future.done():
                    self._thread_done(future)
            if not self._tasks and not self._threads:
                break
            await asyncio.gather(
                *(asyncio.shield(item) for item in (*self._tasks, *self._threads)),
                return_exceptions=True,
            )
        if self._failed:
            raise RuntimeError("Retained data source failed; reconciliation is required")

    async def close(
        self, timeout_seconds: float, require_current: Callable[[], None] | None = None,
    ) -> None:
        if (
            isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
        ):
            raise ValueError("Data source close requires a finite positive timeout")
        self._require_loop()
        self.begin_close()
        if asyncio.current_task() in self._tasks:
            self._failed = True
            raise RuntimeError("An owned data source operation cannot join itself")
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._join())
            self._close_task.add_done_callback(self._close_done)
        if require_current is not None:
            deadline = asyncio.get_running_loop().time() + timeout_seconds
            while True:
                try:
                    require_current()
                except BaseException:
                    self.mark_failed()
                    raise
                if self._close_task.done():
                    await asyncio.shield(self._close_task)
                    return
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise RuntimeError("Retained data source did not join; reconciliation is required")
                await asyncio.wait({self._close_task}, timeout=min(.01, remaining))
        try:
            await asyncio.wait_for(asyncio.shield(self._close_task), timeout_seconds)
        except asyncio.TimeoutError:
            raise RuntimeError("Retained data source did not join; reconciliation is required") from None

    @staticmethod
    def _close_done(task: asyncio.Task) -> None:
        if task.cancelled() or task.exception() is not None:
            logger.error("Retained data source closure failed; no writer-closure evidence")

    def assert_closed(self) -> None:
        if (
            not self._closing or self._close_task is None or not self._close_task.done()
            or self._close_task.cancelled() or self._close_task.exception() is not None
            or self._tasks or self._threads or self._failed
        ):
            raise RuntimeError("Retained data source closure is unverified")


class _SourceOwner(Protocol):
    _source_work: OwnedSourceWork


def owned_source_operation(method: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
    @wraps(method)
    async def retained(self: _SourceOwner, *args: Any, **kwargs: Any) -> T:
        return await self._source_work.run(lambda: method(self, *args, **kwargs))

    return retained
