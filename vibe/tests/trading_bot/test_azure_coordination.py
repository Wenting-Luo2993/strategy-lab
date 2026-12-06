"""Offline identity/read failures never reuse local cloud-state copies."""

from datetime import datetime, timezone

import pytest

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
