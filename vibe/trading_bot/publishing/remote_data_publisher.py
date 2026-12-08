"""In-process publisher for live dashboard outbox events."""

from __future__ import annotations

import asyncio
import logging
import math
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, Iterable, Optional, Protocol

from vibe.trading_bot.release_metadata import release_metadata
from vibe.trading_bot.storage.dashboard_store import (
    PublicationAcknowledgement,
    PublishOutboxEvent,
    PublishOutboxStore,
)

logger = logging.getLogger(__name__)


class PublishOutcome(str, Enum):
    """Result of a remote write after destination-side version fencing."""

    APPLIED = "applied"
    STALE_REJECTED = "stale_rejected"


class RemotePublishDestination(Protocol):
    """Remote write destination used by RemoteDataPublisher."""

    async def publish(self, event: Dict[str, Any]) -> Optional[PublishOutcome | PublicationAcknowledgement]:
        """Publish a claimed event; legacy None/enum results contain no provenance."""
        ...


class SupabaseRestDestination:
    """Supabase REST destination using service-role credentials."""

    TABLE_BY_AGGREGATE = {
        "account": "accounts",
        "trade": "trades",
        "order_event": "order_events",
        "price_bar": "price_bars",
        "equity_snapshot": "equity_snapshots",
        "position": "positions",
        "metric": "operational_metrics",
        "strategy_annotation": "strategy_annotations",
    }

    CONFLICT_BY_AGGREGATE = {
        "account": "account_id",
        "trade": "trade_id",
        "order_event": "event_id",
        "price_bar": "symbol,timeframe,bar_start",
        "equity_snapshot": "snapshot_id",
        "position": "position_id",
        "metric": "metric_id",
        "strategy_annotation": "annotation_id",
    }

    PAYLOAD_COLUMNS_BY_AGGREGATE = {
        "equity_snapshot": {
            "snapshot_id",
            "account_id",
            "timestamp",
            "net_liquidation",
            "cash",
            "buying_power",
            "realized_pnl",
            "unrealized_pnl",
            "base_currency",
            "net_liquidation_currency",
            "cash_currency",
            "buying_power_currency",
            "realized_pnl_currency",
            "unrealized_pnl_currency",
            "pnl_provenance",
            "realized_pnl_provenance",
            "unrealized_pnl_provenance",
            "pnl_version",
            "local_realized_pnl",
            "local_realized_pnl_currency",
            "granularity",
            "period_start",
            "event_type",
            "source",
        },
        "position": {
            "position_id",
            "account_id",
            "symbol",
            "quantity",
            "side",
            "avg_cost",
            "market_price",
            "unrealized_pnl",
            "instrument_currency",
            "unrealized_pnl_currency",
            "updated_at",
        },
        "metric": {
            "metric_id",
            "metric_name",
            "metric_value",
            "dimensions",
            "timestamp",
        },
    }

    def __init__(
        self,
        url: str,
        service_key: str,
        request_timeout_seconds: float = 10.0,
        release: Optional[Dict[str, str]] = None,
    ):
        self.url = url.rstrip("/")
        self.service_key = service_key
        self.request_timeout_seconds = request_timeout_seconds
        self.release = dict(release or release_metadata())

    async def publish(self, event: Dict[str, Any]) -> PublicationAcknowledgement:
        try:
            import aiohttp
        except ImportError as exc:
            raise ImportError("aiohttp is required for SupabaseRestDestination") from exc

        headers = {
            "apikey": self.service_key,
            "Authorization": f"Bearer {self.service_key}",
            "Content-Type": "application/json",
            # The returned row is required to tell an applied update from the
            # OLD row returned by the server-side stale-version fence.
            "Prefer": "resolution=merge-duplicates,return=representation",
        }
        timeout = aiohttp.ClientTimeout(total=self.request_timeout_seconds)

        async with aiohttp.ClientSession(timeout=timeout) as session:
            aggregate_type = event["aggregate_type"]
            if aggregate_type == "equity_snapshot_delete":
                snapshot_ids = event["payload"].get("snapshot_ids")
                if not isinstance(snapshot_ids, list) or any(
                    not isinstance(item, str) or not item or any(char in item for char in ',()"\\')
                    or any(ord(char) < 32 or ord(char) == 127 for char in item)
                    for item in snapshot_ids
                ):
                    raise RuntimeError("Supabase retention deletion requires explicit valid snapshot identities")
                endpoint = f"{self.url}/rest/v1/equity_snapshots"
                event_sha = PublicationAcknowledgement.event_digest(event)
                identity = {"snapshot_ids": snapshot_ids}
                if not snapshot_ids:
                    return self._acknowledgement(
                        event, event_sha, PublishOutcome.APPLIED, "noop", None,
                        identity, endpoint, {"method": "NOOP", **identity},
                    )
                request_document = {
                    "method": "DELETE", "snapshot_id": f"in.({','.join(snapshot_ids)})",
                    "readback": {"select": "snapshot_id", "limit": "1", "cache_control": "no-cache"},
                }
                request = session.delete(
                    endpoint,
                    params={"snapshot_id": f"in.({','.join(snapshot_ids)})"},
                    headers=headers,
                )
            else:
                table = self.TABLE_BY_AGGREGATE[aggregate_type]
                on_conflict = self.CONFLICT_BY_AGGREGATE[aggregate_type]
                payload = self._payload_for_aggregate(aggregate_type, event["payload"])
                version = event.get("publication_version")
                if type(version) is not int or not 0 < version <= 9223372036854775807:
                    raise RuntimeError("Supabase publication requires a positive bigint version")
                payload["publication_version"] = version
                identity_columns = on_conflict.split(",")
                if any(
                    not isinstance(payload.get(column), str) or not payload[column]
                    for column in identity_columns
                ):
                    raise RuntimeError("Supabase publication conflict identity is missing")
                expected_identity = {column: payload[column] for column in identity_columns}
                if "bar_start" in expected_identity:
                    self._bar_start_instant(expected_identity["bar_start"])
                event_sha = PublicationAcknowledgement.event_digest(event)
                endpoint = f"{self.url}/rest/v1/{table}?on_conflict={on_conflict}"
                request_document = {"method": "POST", "payload": payload}
                request = session.post(endpoint, json=payload, headers=headers)
            async with request as response:
                if 200 <= response.status < 300:
                    if aggregate_type == "equity_snapshot_delete":
                        await self._require_deleted(session, endpoint, headers, snapshot_ids)
                        return self._acknowledgement(
                            event, event_sha, PublishOutcome.APPLIED, "delete", None,
                            identity, endpoint, request_document,
                        )
                    rows = await self._acknowledgement_rows(response)
                    outcome = self._upsert_outcome(rows, version, expected_identity)
                    return self._acknowledgement(
                        event, event_sha, outcome, "upsert", rows[0]["publication_version"],
                        expected_identity, endpoint, request_document,
                    )
                raise RuntimeError(f"Supabase publish failed: status={response.status}")

    def _acknowledgement(
        self, event: Dict[str, Any], event_sha: str, outcome: PublishOutcome, operation: str,
        returned_version: Optional[int], identity: Dict[str, Any], endpoint: str,
        request_document: Dict[str, Any],
    ) -> PublicationAcknowledgement:
        return PublicationAcknowledgement(
            outcome=outcome.value, operation=operation,
            publication_version=event["publication_version"], returned_version=returned_version,
            event_id_sha=PublicationAcknowledgement.digest(event["event_id"]),
            event_sha=event_sha, payload_sha=PublicationAcknowledgement.digest(event["payload"]),
            identity_sha=PublicationAcknowledgement.digest(identity),
            endpoint_sha=PublicationAcknowledgement.digest(endpoint),
            request_sha=PublicationAcknowledgement.digest(request_document),
            code_revision=self.release.get("git_commit"),
            validated_at=datetime.now(timezone.utc),
        )

    @staticmethod
    async def _acknowledgement_rows(response: Any) -> Any:
        try:
            return await response.json(content_type=None)
        except (ValueError, TypeError):
            raise RuntimeError("Supabase acknowledgement could not be decoded") from None

    async def _require_deleted(
        self, session: Any, endpoint: str, headers: Dict[str, str], snapshot_ids: list[str],
    ) -> None:
        async with session.get(
            endpoint, headers={**headers, "Cache-Control": "no-cache"},
            params={"select": "snapshot_id", "snapshot_id": f"in.({','.join(snapshot_ids)})", "limit": "1"},
        ) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError(f"Supabase deletion readback failed: status={response.status}")
            rows = await self._acknowledgement_rows(response)
            if not isinstance(rows, list) or rows:
                raise RuntimeError("Supabase deletion readback did not confirm absence")

    def _payload_for_aggregate(self, aggregate_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        columns = self.PAYLOAD_COLUMNS_BY_AGGREGATE.get(aggregate_type)
        filtered = (
            dict(payload)
            if columns is None
            else {key: value for key, value in payload.items() if key in columns}
        )
        filtered.update(self.release)
        return filtered

    @staticmethod
    def _bar_start_instant(value: Any) -> datetime:
        if not isinstance(value, str):
            raise RuntimeError("Supabase timestamp identity must be an aware valid instant")
        try:
            instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise RuntimeError("Supabase timestamp identity must be an aware valid instant") from None
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise RuntimeError("Supabase timestamp identity must be an aware valid instant")
        return instant

    @classmethod
    def _upsert_outcome(
        cls, rows: Any, expected_version: int, expected_identity: Dict[str, Any],
    ) -> PublishOutcome:
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise RuntimeError("Supabase acknowledgement must contain exactly one row")
        row = rows[0]
        returned_version = row.get("publication_version")
        if type(returned_version) is not int or not 0 < returned_version <= 9223372036854775807:
            raise RuntimeError("Supabase acknowledgement publication version is invalid")
        if not expected_identity or any(column not in row for column in expected_identity):
            raise RuntimeError("Supabase acknowledgement conflict identity is incomplete")
        for column, expected in expected_identity.items():
            returned = row[column]
            if column == "bar_start":
                if cls._bar_start_instant(expected) != cls._bar_start_instant(returned):
                    raise RuntimeError("Supabase acknowledgement conflict identity does not match")
            elif type(returned) is not type(expected) or returned != expected:
                raise RuntimeError("Supabase acknowledgement conflict identity does not match")
        if returned_version < expected_version:
            raise RuntimeError("Supabase acknowledgement publication version is older than the submitted version")
        return (
            PublishOutcome.APPLIED
            if returned_version == expected_version
            else PublishOutcome.STALE_REJECTED
        )


@dataclass
class PublishBatchResult:
    claimed: int = 0
    published: int = 0
    failed: int = 0
    dead_lettered: int = 0
    stale_rejected: int = 0


class RemoteDataPublisher:
    """Drain dashboard outbox rows and publish them outside the trading path."""

    def __init__(
        self,
        outbox_store: PublishOutboxStore,
        destination: RemotePublishDestination,
        wake_event: Optional[asyncio.Event] = None,
        batch_size: int = 25,
        poll_interval_seconds: float = 300.0,
        max_attempts: int = 5,
        retry_base_seconds: float = 30.0,
        circuit_breaker_failures: int = 5,
        circuit_breaker_cooldown_seconds: float = 300.0,
        claimed_by: str = "remote-data-publisher",
        published_retention_days: int = 7,
        prune_batch_size: int = 500,
        prune_interval_seconds: float = 3600.0,
        claim_timeout_seconds: float = 300.0,
    ):
        self.outbox_store = outbox_store
        self.destination = destination
        self.wake_event = wake_event or asyncio.Event()
        self.batch_size = batch_size
        self.poll_interval_seconds = poll_interval_seconds
        self.max_attempts = max_attempts
        self.retry_base_seconds = retry_base_seconds
        self.circuit_breaker_failures = circuit_breaker_failures
        self.circuit_breaker_cooldown_seconds = circuit_breaker_cooldown_seconds
        self.claimed_by = claimed_by
        self.published_retention_days = published_retention_days
        self.prune_batch_size = prune_batch_size
        self.prune_interval_seconds = prune_interval_seconds
        self.claim_timeout_seconds = claim_timeout_seconds
        self._stop_event = asyncio.Event()
        self._task: Optional[asyncio.Task] = None
        self._consecutive_failures = 0
        self._circuit_open_until: Optional[datetime] = None
        self._last_prune_at: Optional[datetime] = None
        self._flush_lock = asyncio.Lock()
        self._flush_tasks: set[asyncio.Task] = set()
        self._loop_tasks: set[asyncio.Task] = set()
        self._destination_tasks: set[asyncio.Future] = set()
        self._closing = False
        self._producer_failed = False
        self._close_task: Optional[asyncio.Task] = None

    def _require_live(self) -> None:
        if self._closing:
            raise RuntimeError("Dashboard publisher is terminally closed")

    def _worker_done(self, task: asyncio.Task, retained: set[asyncio.Task]) -> None:
        if task not in retained:
            return
        retained.discard(task)
        if task.cancelled() or task.exception() is not None:
            self._producer_failed = True
            logger.error("Retained dashboard publisher worker failed; terminal reconciliation is required")

    async def start(self) -> None:
        self._require_live()
        if self._task is None or self._task.done():
            self._reset_stale_claims()
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run())
            self._loop_tasks.add(self._task)
            self._task.add_done_callback(lambda task: self._worker_done(task, self._loop_tasks))

    async def stop(self) -> None:
        self._stop_event.set()
        self.wake_event.set()
        if self._task is not None:
            await asyncio.shield(self._task)

    async def _close_owned(self) -> None:
        while True:
            workers = self._flush_tasks | self._loop_tasks | self._destination_tasks
            if self._task is not None:
                workers = workers | {self._task}
            pending = tuple(task for task in workers if not task.done())
            if not pending:
                break
            await asyncio.gather(*(asyncio.shield(task) for task in pending), return_exceptions=True)
        for retained in (self._flush_tasks, self._loop_tasks):
            for task in tuple(retained):
                self._worker_done(task, retained)
        if self._task is not None and (self._task.cancelled() or self._task.exception() is not None):
            self._producer_failed = True
        if self._producer_failed:
            raise RuntimeError("Dashboard publisher worker failed; terminal reconciliation is required")

    @staticmethod
    def _close_done(task: asyncio.Task) -> None:
        if task.cancelled() or task.exception() is not None:
            logger.error("Dashboard publisher terminal close failed; no shutdown proof")

    async def close(self, timeout_seconds: float) -> None:
        """Seal/join publisher-owned writers, retaining work on caller interruption.

        Joining does not prove remote delivery, source-writer closure, durable
        backup, or receipt readiness. Failed/retryable/dead-letter/stale rows
        require independent publication/recovery evidence.
        """
        self._begin_close(timeout_seconds)
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close_owned())
            self._close_task.add_done_callback(self._close_done)
        await self._join_close(timeout_seconds)

    def _begin_close(self, timeout_seconds: float) -> None:
        if (
            isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
        ):
            raise ValueError("A finite positive publisher close wait is required")
        current = asyncio.current_task()
        if (
            current is self._task or current is self._close_task
            or current in self._flush_tasks or current in self._loop_tasks
            or current in self._destination_tasks
        ):
            self._producer_failed = True
            raise RuntimeError("A publisher worker cannot join its own terminal closure")
        self._closing = True
        self._stop_event.set()
        self.wake_event.set()

    async def _join_close(self, timeout_seconds: float) -> None:
        assert self._close_task is not None
        try:
            await asyncio.wait_for(asyncio.shield(self._close_task), timeout=timeout_seconds)
        except asyncio.TimeoutError as exc:
            if self._close_task.done():
                raise RuntimeError("Dashboard terminal close failed; no shutdown proof") from exc
            raise RuntimeError("Dashboard writers did not drain; retained close still requires joining") from None
        if self._producer_failed or self._flush_tasks or self._loop_tasks or self._destination_tasks:
            raise RuntimeError("Dashboard terminal closure was invalidated")

    async def finalize_sources(
        self, source_stores: Iterable[Any], timeout_seconds: float, max_batches: int,
    ) -> Dict[str, Any]:
        """Seal/join, repair supplied readers and drain with explicit delivery evidence.

        This is not complete source inventory, consistent backup or receipt proof.
        Interrupted callers retain the original finalization worker; close() joins it.
        """
        self._require_live()
        self._require_flush_limits(timeout_seconds, max_batches)
        self._begin_close(timeout_seconds)
        try:
            sources = tuple(source_stores)
        except BaseException:
            self._producer_failed = True
            raise
        self._close_task = asyncio.create_task(self._finalize_owned(sources, timeout_seconds, max_batches))
        self._close_task.add_done_callback(self._close_done)
        await self._join_close(timeout_seconds)
        return self._close_task.result()

    async def _finalize_owned(
        self, sources: tuple[Any, ...], timeout_seconds: float, max_batches: int,
    ) -> Dict[str, Any]:
        await self._close_owned()
        completed = False
        try:
            events = self._strict_source_events(sources, None)
            enqueued = self.outbox_store.enqueue_many(events, retry_unchanged_dead_letter=False)
            await self._flush_pending_unlocked(time.monotonic() + timeout_seconds, max_batches)
            report = {
                "supplied_readers": len(sources), "reconciled_events": enqueued,
                "source_coverage": "unverified",
                "outbox": self.outbox_store.publication_evidence_report(events),
            }
            completed = True
            return report
        finally:
            if not completed:
                self._producer_failed = True

    async def _run(self) -> None:
        while not self._stop_event.is_set():
            self.wake_event.clear()
            await asyncio.shield(self._start_flush(timeout_seconds=30.0, max_batches=1))
            if self._stop_event.is_set():
                break
            self.run_retention_maintenance()
            try:
                await asyncio.wait_for(self.wake_event.wait(), timeout=self.poll_interval_seconds)
            except asyncio.TimeoutError:
                pass

    def _circuit_is_open(self) -> bool:
        if self._circuit_open_until is None:
            return False
        if datetime.now(timezone.utc) >= self._circuit_open_until:
            self._circuit_open_until = None
            self._consecutive_failures = 0
            return False
        return True

    def _retry_at(self, attempts_after_failure: int) -> datetime:
        delay = self.retry_base_seconds * (2 ** max(attempts_after_failure - 1, 0))
        return datetime.now(timezone.utc) + timedelta(seconds=delay)

    async def flush_pending(self, timeout_seconds: float, max_batches: int) -> PublishBatchResult:
        """Serialize drains so an older remote write cannot overtake a newer one."""
        task = self._start_flush(timeout_seconds, max_batches)
        try:
            return await asyncio.wait_for(asyncio.shield(task), timeout_seconds)
        except asyncio.TimeoutError:
            raise RuntimeError("Dashboard flush did not join; retained worker requires reconciliation") from None

    def _start_flush(self, timeout_seconds: float, max_batches: int) -> asyncio.Task:
        self._require_live()
        self._require_flush_limits(timeout_seconds, max_batches)
        task = asyncio.create_task(self._flush_owned(time.monotonic() + timeout_seconds, max_batches))
        self._flush_tasks.add(task)
        task.add_done_callback(lambda worker: self._worker_done(worker, self._flush_tasks))
        return task

    @staticmethod
    def _require_flush_limits(timeout_seconds: float, max_batches: int) -> None:
        if (
            isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
            or type(max_batches) is not int or max_batches <= 0
        ):
            raise ValueError("Publisher flush requires a finite positive wait and positive integer batch limit")

    async def _flush_owned(self, deadline: float, max_batches: int) -> PublishBatchResult:
        async with self._flush_lock:
            return await self._flush_pending_unlocked(deadline, max_batches)

    async def _flush_pending_unlocked(
        self,
        deadline: float,
        max_batches: int,
    ) -> PublishBatchResult:
        self._reset_stale_claims()
        result = PublishBatchResult()
        batches = 0

        while batches < max_batches and time.monotonic() < deadline:
            if self._circuit_is_open():
                break
            batch = self.outbox_store.claim_pending(limit=self.batch_size, claimed_by=self.claimed_by)
            if not batch:
                break
            batches += 1
            result.claimed += len(batch)
            for event in batch:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    task = asyncio.ensure_future(self.destination.publish(event))
                    self._destination_tasks.add(task)
                    try:
                        response = await asyncio.wait_for(task, remaining)
                    finally:
                        self._destination_tasks.discard(task)
                    acknowledgement = response if isinstance(response, PublicationAcknowledgement) else None
                    outcome = PublishOutcome(acknowledgement.outcome) if acknowledgement else response
                    # Backward-compatible custom destinations historically
                    # returned None on success. Supabase always returns an
                    # explicit fenced outcome.
                    if outcome is not None and not isinstance(outcome, PublishOutcome):
                        raise RuntimeError("Destination returned an unsupported publication outcome")
                    if outcome == PublishOutcome.STALE_REJECTED:
                        marked = self.outbox_store.mark_stale_rejected(
                            event["event_id"],
                            expected_payload_version=int(event["payload_version"]),
                            acknowledgement=acknowledgement,
                        )
                        self._consecutive_failures = 0
                        if marked:
                            result.stale_rejected += 1
                        continue
                    marked = self.outbox_store.mark_published(
                        event["event_id"],
                        expected_payload_version=int(event["payload_version"]),
                        acknowledgement=acknowledgement,
                    )
                    self._consecutive_failures = 0
                    if marked:
                        result.published += 1
                except Exception as exc:
                    error = str(exc) or type(exc).__name__
                    attempts_after_failure = int(event.get("attempts") or 0) + 1
                    self.outbox_store.record_failure(event, error)
                    self._consecutive_failures += 1
                    if attempts_after_failure >= self.max_attempts:
                        marked = self.outbox_store.mark_dead_letter(
                            event["event_id"],
                            error,
                            expected_payload_version=int(event["payload_version"]),
                        )
                        if marked:
                            result.dead_lettered += 1
                    else:
                        marked = self.outbox_store.mark_failed(
                            event["event_id"],
                            error,
                            self._retry_at(attempts_after_failure),
                            expected_payload_version=int(event["payload_version"]),
                        )
                        if marked:
                            result.failed += 1
                    if self._consecutive_failures >= self.circuit_breaker_failures:
                        self._circuit_open_until = datetime.now(timezone.utc) + timedelta(
                            seconds=self.circuit_breaker_cooldown_seconds
                        )
                        logger.warning("Remote publisher circuit opened until %s", self._circuit_open_until)
                        break
        return result

    def _reset_stale_claims(self) -> int:
        claimed_before = datetime.now(timezone.utc) - timedelta(
            seconds=self.claim_timeout_seconds
        )
        try:
            reset = self.outbox_store.reset_stale_publishing(claimed_before)
        except sqlite3.Error:
            self._producer_failed = True
            raise
        if reset:
            logger.warning("Reset %s stale dashboard publication claims", reset)
        return reset

    def reconcile_sources(
        self, source_stores: Iterable[Any], trading_day: Any, *, strict: bool = False,
        retry_unchanged_dead_letter: bool = True,
    ) -> int:
        """Validate supplied readers before strict enqueue; counts are not delivery proof."""
        self._require_live()
        return self._reconcile_sources(
            source_stores, trading_day, strict=strict,
            retry_unchanged_dead_letter=retry_unchanged_dead_letter,
        )

    def _reconcile_sources(
        self, source_stores: Iterable[Any], trading_day: Any, *, strict: bool,
        retry_unchanged_dead_letter: bool = True,
    ) -> int:
        if not strict:
            enqueued = 0
            for source_store in source_stores:
                if not hasattr(source_store, "iter_publish_events"):
                    continue
                events = list(source_store.iter_publish_events(trading_day))
                enqueued += self.outbox_store.enqueue_many(
                    [event for event in events if isinstance(event, PublishOutboxEvent)],
                    retry_unchanged_dead_letter=retry_unchanged_dead_letter,
                )
            if enqueued:
                self.wake_event.set()
            return enqueued
        completed = False
        try:
            validated_events = self._strict_source_events(source_stores, trading_day)
            enqueued = self.outbox_store.enqueue_many(
                validated_events, retry_unchanged_dead_letter=retry_unchanged_dead_letter,
            )
            if enqueued:
                self.wake_event.set()
            completed = True
            return enqueued
        finally:
            if not completed:
                self._producer_failed = True

    @staticmethod
    def _strict_source_events(source_stores: Iterable[Any], trading_day: Any) -> list[PublishOutboxEvent]:
        from vibe.trading_bot.storage.trade_store import TradeStore

        validated_events: list[PublishOutboxEvent] = []
        for source_store in source_stores:
            reader = (
                source_store.iter_strict_publish_events if isinstance(source_store, TradeStore)
                else getattr(source_store, "iter_publish_events", None)
            )
            if not callable(reader):
                raise ValueError("Strict publication reconciliation requires every source reader")
            events = list(reader(trading_day))
            for event in events:
                if not isinstance(event, PublishOutboxEvent):
                    raise ValueError("Strict publication reconciliation requires typed source events")
                event.require_source_contract()
            validated_events.extend(events)
        return validated_events

    def prune_published_before(self, cutoff_timestamp: datetime | str, batch_size: Optional[int] = None) -> int:
        self._require_live()
        try:
            return self.outbox_store.prune_published_before(
                cutoff_timestamp,
                batch_size=batch_size or self.prune_batch_size,
            )
        except sqlite3.Error:
            self._producer_failed = True
            raise

    def run_retention_maintenance(self, *, force: bool = False, max_batches: int = 10) -> int:
        """Prune old confirmed rows in bounded batches and report operational timing."""
        self._require_live()
        now = datetime.now(timezone.utc)
        if (
            not force
            and self._last_prune_at is not None
            and (now - self._last_prune_at).total_seconds() < self.prune_interval_seconds
        ):
            return 0
        started = time.monotonic()
        cutoff = now - timedelta(days=self.published_retention_days)
        deleted = 0
        try:
            for _ in range(max_batches):
                batch_deleted = self.prune_published_before(cutoff)
                deleted += batch_deleted
                if batch_deleted < self.prune_batch_size:
                    break
        except sqlite3.Error:
            logger.exception("Published outbox pruning failed")
            return 0
        self._last_prune_at = now
        logger.info(
            "Published outbox pruning complete: deleted=%s duration_ms=%.1f cutoff=%s",
            deleted,
            (time.monotonic() - started) * 1000.0,
            cutoff.isoformat(),
        )
        return deleted

    def publish_cooldown_summary(self) -> Dict[str, int]:
        return self.outbox_store.status_counts(distinguish_recovered=True)