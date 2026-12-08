"""Bounded managed-identity Blob access; no token/body is included in errors."""

from __future__ import annotations

import asyncio
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Callable

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

OWNER_READ_TIMEOUT_SECONDS = 12


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        raise LifecycleBlocked("Coordination redirects are forbidden")


def read_json_url(url: str, headers: dict) -> dict:
    def unique(pairs):
        document = {}
        for key, value in pairs:
            if key in document:
                raise LifecycleBlocked("Duplicate coordination key is unsupported")
            document[key] = value
        return document

    def reject_constant(value):
        raise LifecycleBlocked("Nonfinite coordination JSON is unsupported")

    request = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=5) as response:
            if response.status != 200:
                raise LifecycleBlocked("Authenticated coordination read failed")
            data = response.read(1048577)
            if len(data) > 1048576:
                raise LifecycleBlocked("Coordination record exceeds its bounded schema")
            document = json.loads(data, object_pairs_hook=unique, parse_constant=reject_constant)
    except (urllib.error.URLError, UnicodeError, ValueError, OSError):
        raise LifecycleBlocked("Authenticated coordination service is unavailable") from None
    if not isinstance(document, dict):
        raise LifecycleBlocked("Coordination record must be an object")
    return document


class AzureOwnerReader:
    """No local cache/fallback; the VM has control-container read permission only."""

    def __init__(
        self, storage_name: str, request: Callable = read_json_url,
        clock: Callable = lambda: datetime.now(timezone.utc),
    ):
        if not re.fullmatch(r"[a-z0-9]{3,24}", storage_name):
            raise LifecycleBlocked("Explicit valid coordination storage account required")
        self.storage_name, self.request, self.clock = storage_name, request, clock
        self._read_task: asyncio.Task | None = None
        self._draining = False
        self._closed = False

    def _read(self) -> dict:
        token = self.request(
            "http://169.254.169.254/metadata/identity/oauth2/token"
            "?api-version=2018-02-01&resource=https%3A%2F%2Fstorage.azure.com%2F",
            {"Metadata": "true"},
        ).get("access_token")
        if not isinstance(token, str) or not token or "\r" in token or "\n" in token:
            raise LifecycleBlocked("Managed identity authorization is unavailable")
        owner = self.request(
            f"https://{self.storage_name}.blob.core.windows.net/control/owner.json",
            {
                "Authorization": f"Bearer {token}", "x-ms-version": "2023-11-03",
                "Cache-Control": "no-cache",
            },
        )
        # This timestamp describes a successful authenticated read, not the
        # last hourly controller edit or a stale file's modification time.
        owner["observed_at"] = self.clock().isoformat()
        return owner

    async def __call__(self) -> dict:
        if self._closed:
            raise LifecycleBlocked("Coordination reader is terminally closed")
        if self._draining or (self._read_task is not None and not self._read_task.done()):
            raise LifecycleBlocked("A pending coordination read must drain before another read")
        task = asyncio.create_task(asyncio.to_thread(self._read))
        self._read_task = task
        task.add_done_callback(lambda completed: None if completed.cancelled() else completed.exception())
        try:
            owner = await asyncio.wait_for(asyncio.shield(task), timeout=OWNER_READ_TIMEOUT_SECONDS)
            if self._closed:
                raise LifecycleBlocked("Coordination reader closed before owner publication")
            return owner
        except asyncio.TimeoutError:
            raise LifecycleBlocked("Coordination read exceeded its bounded wait") from None

    def begin_close(self) -> None:
        """Seal synchronously, before another task can start an identity request."""
        self._closed = True

    async def _join_read(self) -> None:
        try:
            if self._read_task is not None:
                await asyncio.wait_for(
                    asyncio.shield(self._read_task), timeout=OWNER_READ_TIMEOUT_SECONDS,
                )
        except asyncio.TimeoutError:
            raise LifecycleBlocked("Pending coordination read did not drain") from None

    async def close(self) -> None:
        """Terminally reject new reads and join retained work without publishing it."""
        self.begin_close()
        await self._join_read()

    async def drain(self) -> None:
        """Join retained work; its result is discarded, never late admission evidence."""
        if self._draining:
            raise LifecycleBlocked("Coordination drain is already pending")
        self._draining = True
        try:
            await self._join_read()
        finally:
            self._draining = False


class StorageManagedIdentity:
    """SDK token credential constrained to the same VM/storage identity endpoint."""

    def __init__(
        self, request: Callable = read_json_url,
        clock: Callable = lambda: datetime.now(timezone.utc),
    ):
        self.request, self.clock = request, clock

    def get_token(self, *scopes, **kwargs):
        from azure.core.credentials import AccessToken

        if scopes != ("https://storage.azure.com/.default",):
            raise LifecycleBlocked("Recovery credentials are restricted to Azure Storage")
        document = self.request(
            "http://169.254.169.254/metadata/identity/oauth2/token"
            "?api-version=2018-02-01&resource=https%3A%2F%2Fstorage.azure.com%2F",
            {"Metadata": "true"},
        )
        token, expiry = document.get("access_token"), document.get("expires_on")
        if (
            not isinstance(token, str) or not token or any(c in token for c in "\r\n\x00")
            or type(expiry) not in {int, str}
            or not str(expiry).isdigit() or len(str(expiry)) > 12
            or int(expiry) <= self.clock().timestamp() + 30
        ):
            raise LifecycleBlocked("Managed identity storage authorization is unavailable")
        return AccessToken(token, int(expiry))
