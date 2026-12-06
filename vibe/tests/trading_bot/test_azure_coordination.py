"""Offline identity/read failures never reuse local cloud-state copies."""

import asyncio
import threading
from datetime import datetime, timezone

import pytest

from vibe.trading_bot.core import azure_coordination as module
from vibe.trading_bot.core.azure_coordination import AzureOwnerReader
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["identity", "token", "blob"])
async def test_coordination_outage_fails_closed_without_cache(failure):
    calls = []

    def request(url, headers):
        calls.append(url)
        if "169.254" in url:
            if failure == "identity":
                raise LifecycleBlocked("Synthetic identity outage")
            return {"access_token": "" if failure == "token" else "synthetic"}
        raise LifecycleBlocked("Synthetic Blob outage")

    reader = AzureOwnerReader("stsynthetic", request=request)
    with pytest.raises(LifecycleBlocked):
        await reader()
    assert len(calls) == (2 if failure == "blob" else 1)


@pytest.mark.asyncio
async def test_owner_observation_is_a_new_authenticated_read_not_record_age():
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)
    calls = []

    def request(url, headers):
        calls.append((url, headers))
        if "169.254" in url:
            assert headers == {"Metadata": "true"}
            return {"access_token": "synthetic"}
        assert url == "https://stsynthetic.blob.core.windows.net/control/owner.json"
        assert headers["Authorization"] == "Bearer synthetic"
        assert headers["Cache-Control"] == "no-cache"
        return {"schema": 1, "paused": False, "observed_at": "historical"}

    reader = AzureOwnerReader("stsynthetic", request=request, clock=lambda: now)
    assert (await reader())["observed_at"] == now.isoformat()
    assert (await reader())["observed_at"] == now.isoformat()
    assert len(calls) == 4


@pytest.mark.parametrize("name", ["https://other.example", "x/path", "Name", "a" * 25])
def test_no_arbitrary_token_forwarding_endpoint(name):
    with pytest.raises(LifecycleBlocked):
        AzureOwnerReader(name)


@pytest.mark.asyncio
async def test_terminal_close_forbids_future_identity_requests():
    calls = []
    reader = AzureOwnerReader("stsynthetic", request=lambda *args: calls.append(args))
    await reader.close()
    await reader.close()
    with pytest.raises(LifecycleBlocked, match="terminally closed"):
        await reader()
    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel_close", [False, True])
async def test_terminal_close_retains_pending_read_and_never_publishes_late_owner(cancel_close):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def request(url, headers):
        calls.append(url)
        if "169.254" in url:
            return {"access_token": "synthetic"}
        entered.set()
        assert release.wait(2)
        return {"schema": 1}

    reader = AzureOwnerReader("stsynthetic", request=request)
    caller = asyncio.create_task(reader())
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        closing = asyncio.create_task(reader.close())
        await asyncio.sleep(0)
        assert not closing.done()
        with pytest.raises(LifecycleBlocked, match="terminally closed"):
            await reader()
        if cancel_close:
            closing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closing
        assert reader._read_task is not None and not reader._read_task.done()
    finally:
        release.set()
    with pytest.raises(LifecycleBlocked, match="before owner publication"):
        await caller
    if not cancel_close:
        await closing
    await reader.close()
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_terminal_close_timeout_retains_reader_for_later_join(monkeypatch):
    entered, release = threading.Event(), threading.Event()
    monkeypatch.setattr(module, "OWNER_READ_TIMEOUT_SECONDS", .05)

    def request(url, headers):
        entered.set()
        assert release.wait(2)
        return {"access_token": "synthetic"} if "169.254" in url else {"schema": 1}

    reader = AzureOwnerReader("stsynthetic", request=request)
    caller = asyncio.create_task(reader())
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        with pytest.raises(LifecycleBlocked, match="bounded wait"):
            await caller
        with pytest.raises(LifecycleBlocked, match="did not drain"):
            await reader.close()
        assert reader._read_task is not None and not reader._read_task.done()
        with pytest.raises(LifecycleBlocked, match="terminally closed"):
            await reader()
    finally:
        release.set()
    await reader.close()


@pytest.mark.asyncio
async def test_failed_retained_read_cannot_be_credited_as_successful_close():
    def failed(*args):
        raise LifecycleBlocked("synthetic identity loss")

    reader = AzureOwnerReader("stsynthetic", request=failed)
    with pytest.raises(LifecycleBlocked, match="synthetic identity loss"):
        await reader()
    with pytest.raises(LifecycleBlocked, match="synthetic identity loss"):
        await reader.close()
