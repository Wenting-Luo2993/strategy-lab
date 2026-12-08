"""Offline retained-reader faults; draining is not shutdown authorization."""

import asyncio
import threading
from datetime import datetime, timezone

import pytest

from vibe.trading_bot.core import azure_coordination
from vibe.trading_bot.core.azure_coordination import AzureOwnerReader
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked


def test_owner_reader_always_fetches_authenticated_state_without_local_fallback():
    calls = []
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)

    def request(url, headers):
        calls.append((url, headers))
        if "oauth2/token" in url:
            return {"access_token": "synthetic-token"}
        return {"generation": len(calls)}

    async def run():
        reader = AzureOwnerReader("syntheticstorage", request=request, clock=lambda: now)
        await reader.drain()
        assert calls == []
        assert (await reader()) == {"generation": 2, "observed_at": now.isoformat()}
        assert (await reader())["generation"] == 4
        await reader.drain()

    asyncio.run(run())
    assert len(calls) == 4
    assert calls[1][0] == "https://syntheticstorage.blob.core.windows.net/control/owner.json"
    assert calls[1][1]["Authorization"] == "Bearer synthetic-token"
    assert calls[1][1]["Cache-Control"] == "no-cache"


@pytest.mark.parametrize("stop", ["cancel", "timeout"])
def test_interrupted_owner_read_is_retained_blocks_overlap_and_never_returns_late_state(monkeypatch, stop):
    entered, release = threading.Event(), threading.Event()
    calls = []
    monkeypatch.setattr(azure_coordination, "OWNER_READ_TIMEOUT_SECONDS", 0.02)

    def request(url, headers):
        calls.append(url)
        if "oauth2/token" in url:
            return {"access_token": "synthetic-token"}
        if len(calls) == 2:
            entered.set()
            if not release.wait(2):
                raise RuntimeError("Synthetic worker was not released")
        return {"generation": len(calls)}

    async def run():
        reader = AzureOwnerReader("syntheticstorage", request=request)
        caller = asyncio.create_task(reader())
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            if stop == "cancel":
                caller.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await caller
            else:
                with pytest.raises(LifecycleBlocked, match="bounded wait"):
                    await caller
            assert reader._read_task is not None and not reader._read_task.cancelled()
            draining = asyncio.create_task(reader.drain())
            await asyncio.sleep(0)
            draining.cancel()
            with pytest.raises(asyncio.CancelledError):
                await draining
            assert not reader._read_task.cancelled()
            with pytest.raises(LifecycleBlocked, match="pending coordination read"):
                await reader()
            with pytest.raises(LifecycleBlocked, match="did not drain"):
                await reader.drain()
            assert len(calls) == 2
            release.set()
            await reader.drain()
            assert (await reader())["generation"] == 4
        finally:
            release.set()
            if not caller.done():
                caller.cancel()
            await reader.drain()

    asyncio.run(run())


def test_shutdown_drain_excludes_new_reads_and_surfaces_worker_failure():
    entered, release = threading.Event(), threading.Event()

    def request(url, headers):
        entered.set()
        if not release.wait(2):
            raise RuntimeError("Synthetic worker was not released")
        raise LifecycleBlocked("Authenticated coordination service is unavailable")

    async def run():
        reader = AzureOwnerReader("syntheticstorage", request=request)
        caller = asyncio.create_task(reader())
        assert await asyncio.to_thread(entered.wait, 1)
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
        draining = asyncio.create_task(reader.drain())
        await asyncio.sleep(0)
        try:
            with pytest.raises(LifecycleBlocked, match="pending coordination read"):
                await reader()
            with pytest.raises(LifecycleBlocked, match="already pending"):
                await reader.drain()
        finally:
            release.set()
        with pytest.raises(LifecycleBlocked, match="unavailable"):
            await draining

    asyncio.run(run())
