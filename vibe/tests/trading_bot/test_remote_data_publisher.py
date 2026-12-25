"""Tests for remote dashboard outbox publishing."""

import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from vibe.trading_bot.publishing.remote_data_publisher import (
    PublishOutcome,
    RemoteDataPublisher,
    SupabaseRestDestination,
)
from vibe.trading_bot.storage.dashboard_store import (
    PublicationAcknowledgement, PublishOutboxEvent, PublishOutboxStore,
)
from vibe.trading_bot.publishing.recover_metrics import apply_recovery, main as recovery_main, recovery_plan


class FakeDestination:
    def __init__(self, failures_before_success: int = 0):
        self.failures_before_success = failures_before_success
        self.published = []

    async def publish(self, event):
        if self.failures_before_success > 0:
            self.failures_before_success -= 1
            raise RuntimeError("remote unavailable")
        self.published.append(event)


class BlockingDestination(FakeDestination):
    def __init__(self):
        super().__init__()
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def publish(self, event):
        self.started.set()
        await self.release.wait()
        await super().publish(event)


def _event(event_id: str = "trade:1", next_retry_at: datetime | None = None) -> PublishOutboxEvent:
    event_time = datetime(2026, 7, 20, 13, 30)
    return PublishOutboxEvent(
        event_id=event_id,
        event_type="upsert",
        aggregate_type="trade",
        aggregate_id="1",
        destination="supabase",
        payload={"trade_id": "1", "entry_time": event_time.isoformat()},
        original_event_timestamp=event_time,
        next_retry_at=next_retry_at or event_time,
    )


def _http_response(rows, status=200):
    response = MagicMock()
    response.status = status
    response.json = AsyncMock(return_value=rows)
    response.text = AsyncMock(return_value="synthetic-private-response")
    response.__aenter__.return_value = response
    return response


@pytest.fixture
def supabase_http(monkeypatch):
    import aiohttp

    session = MagicMock()
    session.__aenter__.return_value = session
    response = _http_response([])
    session.post.return_value = response
    session.delete.return_value = response
    session.get.return_value = response
    monkeypatch.setattr(aiohttp, "ClientSession", Mock(return_value=session))
    return session, response


@pytest.fixture
def claimed_deletion(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))

    def claim(snapshot_ids):
        outbox.enqueue_event(PublishOutboxEvent(
            event_id="delete:synthetic", event_type="delete",
            aggregate_type="equity_snapshot_delete", aggregate_id="synthetic",
            destination="supabase", payload={"snapshot_ids": snapshot_ids},
            original_event_timestamp=datetime(2026, 7, 20, 13, 30),
        ))
        return outbox.claim_pending(1, "synthetic-destination")[0]

    yield claim
    outbox.close()


def test_supabase_destination_filters_non_schema_metadata_for_snapshots():
    release = {
        "code_version": "1.4.11",
        "git_commit": "abc123",
        "deployment_id": "deployment-1",
    }
    destination = SupabaseRestDestination(
        "https://example.supabase.co",
        "service-key",
        release=release,
    )

    equity_payload = destination._payload_for_aggregate(
        "equity_snapshot",
        {
            "snapshot_id": "snap-1",
            "account_id": "acct",
            "timestamp": "2026-07-27T17:03:38Z",
            "net_liquidation": 10000,
            "source": "bot",
            "reason": "poll",
        },
    )
    position_payload = destination._payload_for_aggregate(
        "position",
        {
            "position_id": "acct:QQQ",
            "account_id": "acct",
            "symbol": "QQQ",
            "quantity": -1,
            "side": "short",
            "updated_at": "2026-07-27T17:03:38Z",
            "reason": "poll",
        },
    )

    assert "reason" not in equity_payload
    assert "reason" not in position_payload
    assert equity_payload["snapshot_id"] == "snap-1"
    assert position_payload["position_id"] == "acct:QQQ"
    assert {key: equity_payload[key] for key in release} == release
    assert {key: position_payload[key] for key in release} == release
    metric_payload = destination._payload_for_aggregate(
        "metric",
        {
            "metric_id": "exec-1:slippage_bps",
            "metric_name": "slippage_bps",
            "metric_value": 1.2,
            "timestamp": "2026-07-27T17:03:38Z",
            "unexpected": "discard",
        },
    )
    assert destination.CONFLICT_BY_AGGREGATE["metric"] == "metric_id"
    assert metric_payload["metric_id"] == "exec-1:slippage_bps"
    assert {key: metric_payload[key] for key in release} == release
    assert "unexpected" not in metric_payload


@pytest.mark.parametrize("aggregate_type", SupabaseRestDestination.TABLE_BY_AGGREGATE)
def test_supabase_destination_adds_release_identity_to_every_aggregate(aggregate_type):
    release = {
        "code_version": "1.4.11",
        "git_commit": "abc123",
        "deployment_id": "deployment-1",
    }
    destination = SupabaseRestDestination(
        "https://example.supabase.co",
        "service-key",
        release=release,
    )

    payload = destination._payload_for_aggregate(aggregate_type, {})

    assert payload == release


def test_outbox_store_indexes_publication_ledger_identity(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))

    index = outbox._get_connection().execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'index'
          AND name = 'idx_publication_ledger_logical_event'
        """
    ).fetchone()

    assert index is not None


def test_supabase_destination_distinguishes_applied_from_stale_fenced_rows():
    assert SupabaseRestDestination._upsert_outcome(
        [{"publication_version": 7, "trade_id": "1"}],
        7, {"trade_id": "1"},
    ) == PublishOutcome.APPLIED
    assert SupabaseRestDestination._upsert_outcome(
        [{"publication_version": 8, "trade_id": "1"}],
        7, {"trade_id": "1"},
    ) == PublishOutcome.STALE_REJECTED
    with pytest.raises(RuntimeError, match="exactly one row"):
        SupabaseRestDestination._upsert_outcome([], 7, {"trade_id": "1"})


@pytest.mark.asyncio
@pytest.mark.parametrize("rows", [
    [], None, {}, [None], [{"trade_id": "1"}],
    [{"trade_id": "1", "publication_version": True}],
    [{"trade_id": "1", "publication_version": 1.5}],
    [{"trade_id": "1", "publication_version": "1"}],
    [{"trade_id": "1", "publication_version": 0}],
    [{"trade_id": "synthetic-private-other", "publication_version": 1}],
    [{"publication_version": 1}],
    [{"trade_id": "1", "publication_version": 1}] * 2,
])
async def test_invalid_supabase_ack_is_retryable_not_stale_or_published(tmp_path, supabase_http, rows):
    session, response = supabase_http
    response.json.return_value = rows
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = SupabaseRestDestination("https://example.supabase.co", "synthetic-key")
    publisher = RemoteDataPublisher(outbox, destination)
    result = await publisher.flush_pending(5, 1)
    assert result.failed == 1 and result.published == result.stale_rejected == 0
    row = outbox.get_event("trade:1")
    assert row["status"] == "failed" and not outbox.is_published("trade:1")
    assert len(outbox.get_failures("trade:1")) == 1
    assert "synthetic-private" not in row["last_error"]
    assert session.post.call_count == 1
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("version,payload", [
    (None, {"trade_id": "1"}), (True, {"trade_id": "1"}), (0, {"trade_id": "1"}), (1, {}),
])
async def test_supabase_upsert_rejects_invalid_version_or_missing_scope_before_request(
    supabase_http, version, payload,
):
    session, _ = supabase_http
    destination = SupabaseRestDestination("https://example.supabase.co", "synthetic-key")
    with pytest.raises(RuntimeError, match="requires|conflict"):
        await destination.publish({
            "aggregate_type": "trade", "payload": payload, "publication_version": version,
        })
    session.post.assert_not_called()


@pytest.mark.asyncio
async def test_supabase_absent_version_is_not_defaulted(supabase_http):
    session, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    destination = SupabaseRestDestination("https://example.supabase.co", "synthetic-key")
    with pytest.raises(RuntimeError, match="bigint version"):
        await destination.publish({"aggregate_type": "trade", "payload": {"trade_id": "1"}})
    session.post.assert_not_called()


@pytest.mark.asyncio
async def test_supabase_absent_version_claim_fails_durably_without_history_rewrite(
    tmp_path, supabase_http, monkeypatch,
):
    session, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    claim_pending = outbox.claim_pending

    def legacy_claim(**kwargs):
        rows = claim_pending(**kwargs)
        for row in rows:
            row.pop("publication_version")
        return rows

    monkeypatch.setattr(outbox, "claim_pending", legacy_claim)
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    result = await publisher.flush_pending(5, 1)
    row = outbox.get_event("trade:1")
    assert result.failed == 1 and result.published == result.stale_rejected == 0
    assert row["status"] == "failed" and not outbox.is_published("trade:1")
    assert row["payload"] == _event().payload and row["publication_version"] == 1
    assert len(outbox.get_failures("trade:1")) == len(outbox.get_event_successors("trade:1")) == 1
    session.post.assert_not_called()
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("version,expected_status", [(1, "published"), (2, "superseded")])
async def test_supabase_ack_checks_claim_identity_and_remote_version(
    tmp_path, supabase_http, version, expected_status,
):
    session, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": version}]
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = SupabaseRestDestination("https://example.supabase.co", "synthetic-key")
    result = await RemoteDataPublisher(outbox, destination).flush_pending(5, 1)
    assert outbox.get_event("trade:1")["status"] == expected_status
    assert result.failed == 0
    assert result.published == int(version == 1)
    assert result.stale_rejected == int(version == 2)
    assert session.post.call_args.kwargs["json"]["publication_version"] == 1
    acknowledgement = outbox.get_publication_acknowledgement("trade:1")
    assert acknowledgement.publication_version == 1 and acknowledgement.returned_version == version
    assert acknowledgement.outcome == ("applied" if version == 1 else "stale_rejected")
    assert acknowledgement.payload_sha == PublicationAcknowledgement.digest(_event().payload)
    outbox.close()


def test_supabase_older_row_is_not_a_verified_newer_version_fence():
    with pytest.raises(RuntimeError, match="older than"):
        SupabaseRestDestination._upsert_outcome(
            [{"trade_id": "1", "publication_version": 6}], 7, {"trade_id": "1"},
        )


@pytest.mark.parametrize("returned", ["2026-07-20T13:30:00+00:00", "2026-07-20T09:30:00-04:00"])
def test_supabase_price_bar_ack_accepts_equivalent_aware_timestamp_identity(returned):
    identity = {"symbol": "QQQ", "timeframe": "5m", "bar_start": "2026-07-20T13:30:00Z"}
    assert SupabaseRestDestination._upsert_outcome(
        [{**identity, "bar_start": returned, "publication_version": 1}], 1, identity,
    ) == PublishOutcome.APPLIED


@pytest.mark.parametrize("returned", ["2026-07-20T13:35:00Z", "2026-07-20T13:30:00", None])
def test_supabase_price_bar_ack_does_not_guess_wrong_or_naive_identity(returned):
    identity = {"symbol": "QQQ", "timeframe": "5m", "bar_start": "2026-07-20T13:30:00Z"}
    with pytest.raises(RuntimeError, match="identity"):
        SupabaseRestDestination._upsert_outcome(
            [{**identity, "bar_start": returned, "publication_version": 1}], 1, identity,
        )


@pytest.mark.parametrize("timestamp", ["2026-07-20T13:30:00", "not-a-timestamp"])
def test_supabase_equal_invalid_timestamp_evidence_is_not_an_instant(timestamp):
    identity = {"symbol": "QQQ", "timeframe": "5m", "bar_start": timestamp}
    with pytest.raises(RuntimeError, match="timestamp identity"):
        SupabaseRestDestination._upsert_outcome(
            [{**identity, "publication_version": 1}], 1, identity,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("submitted,returned,posts,published", [
    ("2026-07-20T13:30:00Z", "2026-07-20T13:30:00Z", 1, 1),
    ("2026-07-20T13:30:00Z", "2026-07-20T09:30:00-04:00", 1, 1),
    ("2026-07-20T13:30:00", "2026-07-20T13:30:00", 0, 0),
    ("not-a-timestamp", "not-a-timestamp", 0, 0),
    ("2026-07-20T13:30:00Z", "2026-07-20T13:30:00", 1, 0),
    ("2026-07-20T13:30:00Z", "not-a-timestamp", 1, 0),
])
async def test_supabase_price_bar_timestamp_evidence_preserves_unsupported_history(
    tmp_path, supabase_http, submitted, returned, posts, published,
):
    session, response = supabase_http
    payload = {"symbol": "QQQ", "timeframe": "5m", "bar_start": submitted}
    response.json.return_value = [{**payload, "bar_start": returned, "publication_version": 1}]
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(PublishOutboxEvent(
        event_id="price:synthetic", event_type="upsert", aggregate_type="price_bar",
        aggregate_id="synthetic", destination="supabase", payload=payload,
        original_event_timestamp=datetime(2026, 7, 20, 13, 30),
    ))
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    result = await publisher.flush_pending(5, 1)
    row = outbox.get_event("price:synthetic")
    assert result.published == published and result.failed == 1 - published
    assert result.stale_rejected == 0
    assert row["status"] == ("published" if published else "failed")
    assert outbox.is_published("price:synthetic") == bool(published)
    assert row["payload"] == payload and row["publication_version"] == 1
    assert len(outbox.get_event_successors("price:synthetic")) == 1
    assert len(outbox.get_failures("price:synthetic")) == 1 - published
    assert session.post.call_count == posts
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["http", "decode"])
async def test_supabase_failure_does_not_persist_private_response_body(tmp_path, supabase_http, failure):
    _, response = supabase_http
    if failure == "http":
        response.status = 502
    else:
        response.json.side_effect = ValueError("synthetic-private-response")
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    assert (await publisher.flush_pending(5, 1)).failed == 1
    assert "synthetic-private" not in outbox.get_event("trade:1")["last_error"]
    response.text.assert_not_called()
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("readback", [[], [{"snapshot_id": "synthetic-snapshot"}], None])
async def test_supabase_retention_delete_requires_absence_readback(supabase_http, claimed_deletion, readback):
    session, _ = supabase_http
    session.get.return_value = _http_response(readback)
    destination = SupabaseRestDestination("https://example.supabase.co", "synthetic-key")
    event = claimed_deletion(["synthetic-snapshot"])
    if readback == []:
        assert (await destination.publish(event)).outcome == PublishOutcome.APPLIED
    else:
        with pytest.raises(RuntimeError, match="did not confirm absence"):
            await destination.publish(event)
    assert session.delete.call_count == session.get.call_count == 1
    assert session.get.call_args.kwargs["headers"]["Cache-Control"] == "no-cache"
    assert session.get.call_args.kwargs["params"] == {
        "select": "snapshot_id", "snapshot_id": "in.(synthetic-snapshot)", "limit": "1",
    }


@pytest.mark.asyncio
async def test_cancelled_delete_flush_keeps_readback_and_local_ack_owned(tmp_path, supabase_http):
    session, _ = supabase_http
    readback = _http_response([])
    started, release = asyncio.Event(), asyncio.Event()

    async def verify(**kwargs):
        started.set()
        await release.wait()
        return []

    readback.json.side_effect = verify
    session.get.return_value = readback
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(PublishOutboxEvent(
        event_id="delete:synthetic", event_type="delete",
        aggregate_type="equity_snapshot_delete", aggregate_id="synthetic",
        destination="supabase", payload={"snapshot_ids": ["synthetic-snapshot"]},
        original_event_timestamp=datetime(2026, 7, 20, 13, 30),
    ))
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    flushing = asyncio.create_task(publisher.flush_pending(5, 1))
    await asyncio.wait_for(started.wait(), 1)
    flushing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await flushing
    assert outbox.get_event("delete:synthetic")["status"] == "publishing"
    assert not outbox.is_published("delete:synthetic")
    release.set()
    await publisher.close(1)
    assert outbox.get_event("delete:synthetic")["status"] == "published"
    acknowledgement = outbox.get_publication_acknowledgement("delete:synthetic")
    assert acknowledgement.operation == "delete" and acknowledgement.returned_version is None
    outbox.close()


@pytest.mark.asyncio
async def test_supabase_retention_delete_failed_readback_remains_retryable(tmp_path, supabase_http):
    session, _ = supabase_http
    session.get.return_value = _http_response([], status=503)
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(PublishOutboxEvent(
        event_id="delete:synthetic", event_type="delete",
        aggregate_type="equity_snapshot_delete", aggregate_id="synthetic",
        destination="supabase", payload={"snapshot_ids": ["synthetic-snapshot"]},
        original_event_timestamp=datetime(2026, 7, 20, 13, 30),
    ))
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    assert (await publisher.flush_pending(5, 1)).failed == 1
    assert outbox.get_event("delete:synthetic")["status"] == "failed"
    assert not outbox.is_published("delete:synthetic")
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [
    {}, {"snapshot_ids": "synthetic"}, {"snapshot_ids": [1]},
    {"snapshot_ids": ["synthetic,other"]}, {"snapshot_ids": ["synthetic\\other"]},
    {"snapshot_ids": ["synthetic\nother"]},
])
async def test_supabase_retention_delete_rejects_ambiguous_input_before_request(supabase_http, payload):
    session, _ = supabase_http
    destination = SupabaseRestDestination("https://example.supabase.co", "synthetic-key")
    with pytest.raises(RuntimeError, match="explicit valid"):
        await destination.publish({"aggregate_type": "equity_snapshot_delete", "payload": payload})
    session.delete.assert_not_called()
    session.get.assert_not_called()


@pytest.mark.asyncio
async def test_explicit_empty_supabase_retention_delete_remains_idempotent(supabase_http, claimed_deletion):
    session, _ = supabase_http
    destination = SupabaseRestDestination("https://example.supabase.co", "synthetic-key")
    acknowledgement = await destination.publish(claimed_deletion([]))
    assert acknowledgement.outcome == PublishOutcome.APPLIED and acknowledgement.operation == "noop"
    session.delete.assert_not_called()
    session.get.assert_not_called()


@pytest.mark.asyncio
async def test_verified_acknowledgement_survives_pruning_and_reopening(tmp_path, supabase_http):
    session, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    path = str(tmp_path / "outbox.db")
    outbox = PublishOutboxStore(path)
    outbox.enqueue_event(_event())
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    assert (await publisher.flush_pending(5, 1)).published == 1
    acknowledgement = outbox.get_publication_acknowledgement("trade:1")
    assert acknowledgement.request_sha == PublicationAcknowledgement.digest({
        "method": "POST", "payload": session.post.call_args.kwargs["json"],
    })
    await publisher.close(1)
    assert outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(seconds=1)) == 1
    outbox.close()
    reopened = PublishOutboxStore(path)
    assert reopened.get_event("trade:1") is None
    assert reopened.get_publication_acknowledgement("trade:1") == acknowledgement
    reopened.close()


@pytest.mark.asyncio
async def test_foreign_acknowledgement_cannot_publish_another_immutable_event(tmp_path, supabase_http):
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    event = outbox.claim_pending(1, "synthetic")[0]
    acknowledgement = await SupabaseRestDestination(
        "https://example.supabase.co", "synthetic-key",
    ).publish(event)
    with pytest.raises(ValueError, match="immutable event"):
        outbox.mark_published(
            event["event_id"], expected_payload_version=event["payload_version"],
            acknowledgement=replace(acknowledgement, event_sha="0" * 64),
        )
    assert outbox.get_event(event["event_id"])["status"] == "publishing"
    assert outbox.get_publication_acknowledgement(event["event_id"]) is None
    assert not outbox.is_published(event["event_id"])
    outbox.close()


@pytest.mark.asyncio
async def test_acknowledgement_and_published_status_roll_back_with_ledger_failure(tmp_path, supabase_http):
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    event = outbox.claim_pending(1, "synthetic")[0]
    acknowledgement = await SupabaseRestDestination(
        "https://example.supabase.co", "synthetic-key",
    ).publish(event)
    outbox._get_connection().execute("""
        CREATE TRIGGER synthetic_ledger_failure BEFORE INSERT ON publication_ledger
        BEGIN SELECT RAISE(ABORT, 'synthetic ledger failure'); END
    """)
    with pytest.raises(sqlite3.IntegrityError, match="synthetic ledger"):
        outbox.mark_published(
            event["event_id"], expected_payload_version=event["payload_version"],
            acknowledgement=acknowledgement,
        )
    assert outbox.get_event(event["event_id"])["status"] == "publishing"
    assert outbox.get_publication_acknowledgement(event["event_id"]) is None
    assert not outbox.is_published(event["event_id"])
    outbox.close()


def test_legacy_published_history_migration_does_not_manufacture_provenance(tmp_path):
    path = str(tmp_path / "outbox.db")
    outbox = PublishOutboxStore(path)
    outbox.enqueue_event(_event())
    outbox.mark_published("trade:1", datetime(2026, 7, 20, 13, 30))
    original = dict(outbox._get_connection().execute("SELECT * FROM publication_ledger").fetchone())
    outbox.close()
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE publication_ledger DROP COLUMN acknowledgement_json")
        conn.execute("ALTER TABLE publication_ledger DROP COLUMN publication_version")
        conn.execute("ALTER TABLE publication_ledger DROP COLUMN immutable_event_sha")
        conn.execute("ALTER TABLE publication_ledger DROP COLUMN publication_operation")
        conn.execute("ALTER TABLE publish_outbox DROP COLUMN acknowledgement_json")
    original["publication_version"] = None
    original["immutable_event_sha"] = None
    original["publication_operation"] = None
    reopened = PublishOutboxStore(path)
    assert dict(reopened._get_connection().execute("SELECT * FROM publication_ledger").fetchone()) == original
    assert reopened.is_published("trade:1")
    assert reopened.get_publication_acknowledgement("trade:1") is None
    reopened.close()


@pytest.mark.parametrize("conflict", ["payload", "version", "lineage"])
def test_retained_ledger_conflict_is_not_rewritten(tmp_path, conflict):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    outbox.mark_published("trade:1", datetime(2026, 7, 20, 13, 30))
    conn = outbox._get_connection()
    original = dict(conn.execute("SELECT * FROM publication_ledger").fetchone())
    column, value = {
        "payload": ("payload_json", json.dumps({"trade_id": "changed"})),
        "version": ("publication_version", 2),
        "lineage": ("logical_event_id", "different-event"),
    }[conflict]
    with conn:
        conn.execute(f"UPDATE publish_outbox SET {column} = ? WHERE event_id = ?", (value, "trade:1"))
    with pytest.raises(ValueError, match="immutable retained ledger"):
        outbox.mark_published("trade:1")
    assert dict(conn.execute("SELECT * FROM publication_ledger").fetchone()) == original
    assert outbox.get_publication_acknowledgement("trade:1") is None
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
async def test_missing_retained_binding_uses_original_row_or_stays_unverified(
    tmp_path, supabase_http, pruned,
):
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    path = str(tmp_path / "outbox.db")
    outbox = PublishOutboxStore(path)
    outbox.enqueue_event(_event())
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    assert (await publisher.flush_pending(5, 1)).published == 1
    acknowledgement = outbox.get_publication_acknowledgement("trade:1")
    await publisher.close(1)
    if pruned:
        assert outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(seconds=1)) == 1
    outbox.close()
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE publication_ledger DROP COLUMN immutable_event_sha")
        conn.execute("ALTER TABLE publication_ledger DROP COLUMN publication_operation")
    reopened = PublishOutboxStore(path)
    assert reopened.get_publication_acknowledgement("trade:1") == (None if pruned else acknowledgement)
    binding = reopened._get_connection().execute(
        "SELECT immutable_event_sha, publication_operation FROM publication_ledger WHERE event_id = ?",
        ("trade:1",),
    ).fetchone()
    assert tuple(binding) == (None, None)
    reopened.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
@pytest.mark.parametrize("conflict", ["foreign_event_sha", "self_consistent_delete"])
async def test_consistent_foreign_binding_is_rejected_before_and_after_pruning(
    tmp_path, supabase_http, pruned, conflict,
):
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    assert (await publisher.flush_pending(5, 1)).published == 1
    acknowledgement = outbox.get_publication_acknowledgement("trade:1")
    await publisher.close(1)
    if pruned:
        assert outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(seconds=1)) == 1
        assert outbox.get_event("trade:1") is None
    modified = (
        replace(acknowledgement, event_sha="0" * 64)
        if conflict == "foreign_event_sha"
        else replace(acknowledgement, operation="delete", returned_version=None)
    )
    with outbox._get_connection() as conn:
        conn.execute(
            "UPDATE publication_ledger SET acknowledgement_json = ? WHERE event_id = ?",
            (json.dumps(modified.as_document()), "trade:1"),
        )
    with pytest.raises(ValueError, match="binding|immutable event"):
        outbox.get_publication_acknowledgement("trade:1")
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("conflict", [
    "payload", "event", "version", "outcome", "schema", "version_type", "time", "digest", "operation",
])
async def test_corrupted_retained_acknowledgement_does_not_become_verified_history(
    tmp_path, supabase_http, conflict,
):
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic-key"),
    )
    assert (await publisher.flush_pending(5, 1)).published == 1
    acknowledgement = outbox.get_publication_acknowledgement("trade:1")
    if conflict == "payload":
        document = replace(acknowledgement, payload_sha="0" * 64).as_document()
    elif conflict == "event":
        document = replace(acknowledgement, event_id_sha="0" * 64).as_document()
    elif conflict == "version":
        document = replace(acknowledgement, publication_version=2, returned_version=2).as_document()
    elif conflict == "outcome":
        document = replace(acknowledgement, outcome="stale_rejected", returned_version=2).as_document()
    elif conflict == "schema":
        document = {**acknowledgement.as_document(), "schema": True}
    else:
        field, value = {
            "version_type": ("publication_version", True),
            "time": ("validated_at", "2026-07-20T13:30:00"),
            "digest": ("event_sha", "invalid"),
            "operation": ("operation", "delete"),
        }[conflict]
        document = {**acknowledgement.as_document(), field: value}
    with outbox._get_connection() as conn:
        conn.execute(
            "UPDATE publication_ledger SET acknowledgement_json = ? WHERE event_id = ?",
            (json.dumps(document), "trade:1"),
        )
    with pytest.raises(ValueError, match="Publication acknowledgement|Deletion/no-op evidence"):
        outbox.get_publication_acknowledgement("trade:1")
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", [True, "applied", {}])
async def test_unsupported_custom_destination_result_does_not_acknowledge(tmp_path, outcome):
    class InvalidDestination:
        async def publish(self, event):
            return outcome

    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    publisher = RemoteDataPublisher(outbox, InvalidDestination())
    assert (await publisher.flush_pending(5, 1)).failed == 1
    assert not outbox.is_published("trade:1")
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
async def test_flush_pending_publishes_and_marks_rows_published(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = FakeDestination()
    publisher = RemoteDataPublisher(outbox, destination, batch_size=10)

    result = await publisher.flush_pending(timeout_seconds=5, max_batches=1)
    row = outbox.get_event("trade:1")

    assert result.claimed == 1
    assert result.published == 1
    assert row["status"] == "published"
    assert row["original_event_timestamp"] == "2026-07-20T13:30:00"
    assert destination.published[0]["payload"]["trade_id"] == "1"
    outbox.close()


@pytest.mark.asyncio
async def test_cancelled_flush_retains_remote_ack_and_serializes_later_flush(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    outbox.enqueue_event(_event("trade:2"))
    destination = BlockingDestination()
    publisher = RemoteDataPublisher(outbox, destination, batch_size=1)
    first = asyncio.create_task(publisher.flush_pending(5, 1))
    await destination.started.wait()
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    second = asyncio.create_task(publisher.flush_pending(5, 1))
    await asyncio.sleep(0)
    assert not second.done()
    assert outbox.get_event("trade:1")["status"] == "publishing"
    assert outbox.get_event("trade:2")["status"] == "pending"
    destination.release.set()
    assert (await second).published == 1
    await publisher.close(1)
    assert [row["event_id"] for row in destination.published] == ["trade:1", "trade:2"]
    assert outbox.status_counts() == {"published": 2}
    outbox.close()


@pytest.mark.asyncio
async def test_cancelled_ordinary_stop_does_not_cancel_loop_or_inflight_ack(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = BlockingDestination()
    publisher = RemoteDataPublisher(outbox, destination)
    await publisher.start()
    await destination.started.wait()
    stopping = asyncio.create_task(publisher.stop())
    await asyncio.sleep(0)
    stopping.cancel()
    with pytest.raises(asyncio.CancelledError):
        await stopping
    assert publisher._task is not None and not publisher._task.cancelled()
    assert not publisher._task.done()
    destination.release.set()
    await publisher.stop()
    assert outbox.get_event("trade:1")["status"] == "published"
    await publisher.start()
    await publisher.stop()
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["cancel", "timeout"])
async def test_terminal_close_retains_loop_flush_and_ack_after_interruption(tmp_path, interruption):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = BlockingDestination()
    publisher = RemoteDataPublisher(outbox, destination)
    await publisher.start()
    await destination.started.wait()
    closing = asyncio.create_task(publisher.close(.01 if interruption == "timeout" else 1))
    await asyncio.sleep(0)
    assert publisher._closing
    if interruption == "cancel":
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing
    else:
        with pytest.raises(RuntimeError, match="retained close"):
            await closing
    assert publisher._close_task is not None and not publisher._close_task.done()
    assert publisher._task is not None and not publisher._task.done()
    destination.release.set()
    await publisher.close(1)
    assert publisher._task.done() and not publisher._flush_tasks
    assert outbox.get_event("trade:1")["status"] == "published"
    with pytest.raises(RuntimeError, match="terminally closed"):
        await publisher.start()
    with pytest.raises(RuntimeError, match="terminally closed"):
        await publisher.flush_pending(1, 1)
    with pytest.raises(RuntimeError, match="terminally closed"):
        publisher.reconcile_sources([], "2026-07-20")
    with pytest.raises(RuntimeError, match="terminally closed"):
        publisher.run_retention_maintenance(force=True)
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
async def test_terminal_join_does_not_turn_retryable_outage_into_delivery(tmp_path):
    path = str(tmp_path / "outbox.db")
    outbox = PublishOutboxStore(path)
    outbox.enqueue_event(_event())
    publisher = RemoteDataPublisher(outbox, FakeDestination(1))
    assert (await publisher.flush_pending(5, 1)).failed == 1
    await publisher.close(1)
    assert publisher.publish_cooldown_summary() == {"failed": 1}
    assert not outbox.is_published("trade:1")
    failures = outbox.get_failures("trade:1")
    outbox.close()
    restarted = PublishOutboxStore(path)
    assert restarted.get_event("trade:1")["status"] == "failed"
    assert restarted.get_failures("trade:1") == failures
    restarted.close()


@pytest.mark.asyncio
async def test_terminal_join_checks_finished_failure_before_done_hook(tmp_path):
    async def broken():
        raise RuntimeError("Synthetic flush failure")

    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    failed = asyncio.create_task(broken())
    await asyncio.sleep(0)
    publisher._flush_tasks.add(failed)
    with pytest.raises(RuntimeError, match="worker failed"):
        await publisher.close(1)
    assert publisher._producer_failed
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["start", "prune", "maintenance"])
async def test_caught_or_synchronous_outbox_writer_failure_blocks_terminal_proof(tmp_path, monkeypatch, operation):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    failure = Mock(side_effect=sqlite3.OperationalError("Synthetic outbox writer failure"))
    if operation == "start":
        monkeypatch.setattr(outbox, "reset_stale_publishing", failure)
        with pytest.raises(sqlite3.OperationalError):
            await publisher.start()
    else:
        monkeypatch.setattr(outbox, "prune_published_before", failure)
        if operation == "maintenance":
            assert publisher.run_retention_maintenance(force=True) == 0
        else:
            with pytest.raises(sqlite3.OperationalError):
                publisher.prune_published_before(datetime(2026, 7, 20))
    with pytest.raises(RuntimeError, match="worker failed"):
        await publisher.close(1)
    assert publisher._producer_failed and not publisher._flush_tasks
    outbox.close()


@pytest.mark.asyncio
async def test_cancelled_owned_flush_cannot_report_terminal_success(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = BlockingDestination()
    publisher = RemoteDataPublisher(outbox, destination)
    flushing = asyncio.create_task(publisher.flush_pending(5, 1))
    await destination.started.wait()
    next(iter(publisher._flush_tasks)).cancel()
    with pytest.raises(asyncio.CancelledError):
        await flushing
    with pytest.raises(RuntimeError, match="worker failed"):
        await publisher.close(1)
    assert outbox.get_event("trade:1")["status"] == "publishing"
    assert not outbox.is_published("trade:1") and not publisher._flush_tasks
    outbox.close()


@pytest.mark.asyncio
async def test_failed_loop_still_joins_independent_flush_and_persists_ack(tmp_path):
    async def broken():
        raise RuntimeError("Synthetic loop failure")

    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = BlockingDestination()
    publisher = RemoteDataPublisher(outbox, destination)
    publisher._task = asyncio.create_task(broken())
    await asyncio.sleep(0)
    flushing = asyncio.create_task(publisher.flush_pending(5, 1))
    await destination.started.wait()
    closing = asyncio.create_task(publisher.close(1))
    await asyncio.sleep(0)
    assert not closing.done()
    destination.release.set()
    assert (await flushing).published == 1
    with pytest.raises(RuntimeError, match="worker failed"):
        await closing
    assert not publisher._flush_tasks
    assert outbox.get_event("trade:1")["status"] == "published"
    outbox.close()


@pytest.mark.asyncio
async def test_restarted_loop_cannot_forget_failure_before_old_done_hook(tmp_path, monkeypatch):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    calls = 0

    async def run():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("Synthetic prior loop failure")
        await publisher._stop_event.wait()

    monkeypatch.setattr(publisher, "_run", run)
    await publisher.start()
    previous = publisher._task
    await asyncio.sleep(0)
    assert previous.done()
    await publisher.start()
    assert publisher._task is not previous
    with pytest.raises(RuntimeError, match="worker failed"):
        await publisher.close(1)
    assert not publisher._loop_tasks and not publisher._flush_tasks
    outbox.close()


@pytest.mark.asyncio
async def test_publisher_worker_self_join_is_rejected_without_deadlock(tmp_path):
    class SelfJoiningDestination:
        async def publish(self, event):
            await publisher.close(1)

    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    publisher = RemoteDataPublisher(outbox, SelfJoiningDestination())
    assert (await publisher.flush_pending(5, 1)).failed == 1
    with pytest.raises(RuntimeError, match="worker failed"):
        await publisher.close(1)
    assert outbox.get_event("trade:1")["status"] == "failed"
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [0, float("nan"), True])
async def test_invalid_terminal_wait_does_not_seal_publisher(tmp_path, timeout):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    with pytest.raises(ValueError, match="finite positive"):
        await publisher.close(timeout)
    assert not publisher._closing and publisher._close_task is None
    assert (await publisher.flush_pending(1, 1)).claimed == 0
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
async def test_final_source_repair_uses_actual_destination_and_retains_strict_acknowledgements(tmp_path, supabase_http):
    from vibe.trading_bot.storage.metrics_store import MetricsStore

    source = MetricsStore(str(tmp_path / "metrics.db"))
    source.record_metric("trade", "commission", 0.75, timestamp="2026-07-20T13:30:00+00:00",
                         idempotency_key="synthetic:commission")
    source.record_metric("health", "legacy", 1)
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    session, _ = supabase_http
    session.post.side_effect = lambda _url, *, json, **_kwargs: _http_response([{
        "metric_id": json["metric_id"], "publication_version": json["publication_version"],
    }])
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    try:
        assert outbox.get_event("metric:synthetic:commission") is None
        report = await publisher.finalize_sources([source], 1, 2)
        assert report["reconciled_events"] == 1 and report["supplied_readers"] == 1
        assert report["source_coverage"] == "unverified"
        assert report["outbox"]["classifications"]["applied_upsert"] == 1
        assert source.unidentified_publication_rows() == 1
        row = outbox.get_event("metric:synthetic:commission")
        acknowledgement = outbox.get_publication_acknowledgement(row["event_id"])
        acknowledgement.require_event(row, "applied")
        await publisher.close(1)
        with pytest.raises(RuntimeError, match="terminally closed"):
            publisher.reconcile_sources([source], None, strict=True)
    finally:
        source.close()
        outbox.close()


@pytest.mark.asyncio
async def test_final_retryable_backlog_cold_replays_original_version_and_failure_history(tmp_path, supabase_http):
    from vibe.trading_bot.storage.metrics_store import MetricsStore

    source_path, outbox_path = str(tmp_path / "metrics.db"), str(tmp_path / "outbox.db")
    source, outbox = MetricsStore(source_path), PublishOutboxStore(outbox_path)
    source.record_metric("trade", "commission", .75, timestamp="2026-07-20T13:30:00+00:00",
                         idempotency_key="synthetic:commission")
    _, response = supabase_http
    response.status = 503
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"), retry_base_seconds=0,
    )
    report = await publisher.finalize_sources([source], 1, 1)
    assert report["outbox"]["classifications"]["failed"] == 1
    original = outbox.get_event("metric:synthetic:commission")
    failures = outbox.get_failures()
    source.seal_and_close(1)
    outbox.seal_and_close(1)
    source, outbox = MetricsStore(source_path), PublishOutboxStore(outbox_path)
    response.status = 200
    response.json.return_value = [{"metric_id": "synthetic:commission",
                                  "publication_version": original["publication_version"]}]
    restarted = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    try:
        assert outbox.get_event(original["event_id"]) == original
        report = await restarted.finalize_sources([source], 1, 1)
        assert report["reconciled_events"] == 0
        assert report["outbox"]["classifications"]["applied_upsert"] == 1
        row = outbox.get_event(original["event_id"])
        assert row["payload"] == original["payload"] and row["publication_version"] == original["publication_version"]
        outbox.get_publication_acknowledgement(row["event_id"]).require_event(row, "applied")
        assert outbox.get_failures() == failures
        assert len(outbox.get_event_successors(original["event_id"])) == 1
    finally:
        source.close()
        outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["cancel", "timeout"])
async def test_final_source_repair_retains_joined_worker_after_interrupted_wait(tmp_path, interruption):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event("trade:old"))
    source = Mock()
    source.iter_publish_events.return_value = [_event("trade:repaired")]
    destination = BlockingDestination()
    publisher = RemoteDataPublisher(outbox, destination, batch_size=1)
    await publisher.start()
    await destination.started.wait()
    finalizing = asyncio.create_task(publisher.finalize_sources(
        [source], .1 if interruption == "timeout" else 1, 2,
    ))
    await asyncio.sleep(0)
    if interruption == "cancel":
        finalizing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await finalizing
    else:
        with pytest.raises(RuntimeError, match="retained close"):
            await finalizing
    assert publisher._closing and not publisher._close_task.done()
    assert outbox.get_event("trade:repaired") is None
    with pytest.raises(RuntimeError, match="terminally closed"):
        await publisher.flush_pending(1, 1)
    destination.release.set()
    await publisher.close(1)
    assert publisher._close_task.result()["outbox"]["classifications"]["published_unverified"] == 2
    assert outbox.get_event("trade:repaired")["status"] == "published"
    assert not publisher._flush_tasks and not publisher._loop_tasks and not publisher._destination_tasks
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [None, {"value": float("inf")}])
async def test_final_source_malformed_suffix_has_zero_enqueue_and_sticky_failure(tmp_path, payload):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    source = Mock()
    source.iter_publish_events.return_value = [_event(), replace(_event("trade:bad"), payload=payload)]
    destination = FakeDestination()
    publisher = RemoteDataPublisher(outbox, destination)
    try:
        with pytest.raises(ValueError):
            await publisher.finalize_sources([source], 1, 1)
        assert publisher._producer_failed and publisher._closing
        assert outbox.status_counts() == {} and destination.published == []
        assert outbox._get_connection().execute("SELECT COUNT(*) FROM publication_version_watermarks").fetchone()[0] == 0
        with pytest.raises(ValueError):
            await publisher.close(1)
    finally:
        outbox.close()


@pytest.mark.asyncio
async def test_destination_timeout_is_durable_unacknowledged_failure_and_releases_owned_child(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = BlockingDestination()
    publisher = RemoteDataPublisher(outbox, destination)
    try:
        try:
            await publisher.flush_pending(.02, 1)
        except RuntimeError as exc:
            assert "retained worker" in str(exc)
        await publisher.close(1)
        assert outbox.get_event("trade:1")["status"] == "failed"
        assert outbox.get_publication_acknowledgement("trade:1") is None
        assert outbox.get_failures("trade:1")[0]["error"] == "TimeoutError"
        assert not publisher._destination_tasks and not publisher._flush_tasks
    finally:
        outbox.close()


@pytest.mark.asyncio
async def test_queued_flush_cannot_renew_original_monotonic_budget_after_join(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event("trade:first"))
    outbox.enqueue_event(_event("trade:second"))
    destination = BlockingDestination()
    publisher = RemoteDataPublisher(outbox, destination, batch_size=1)
    first = asyncio.create_task(publisher.flush_pending(1, 1))
    await destination.started.wait()
    with pytest.raises(RuntimeError, match="retained worker"):
        await publisher.flush_pending(.01, 1)
    await asyncio.sleep(.02)
    destination.release.set()
    await first
    await publisher.close(1)
    assert [event["event_id"] for event in destination.published] == ["trade:first"]
    assert outbox.get_event("trade:second")["status"] == "pending"
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout,batches", [(0, 1), (1, True), (1, 0)])
async def test_invalid_final_flush_limits_leave_original_publisher_live(tmp_path, timeout, batches):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    with pytest.raises(ValueError, match="finite positive"):
        await publisher.finalize_sources([], timeout, batches)
    assert not publisher._closing and publisher._close_task is None
    await publisher.close(1)
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("azure", [True, False])
async def test_cooldown_actual_trade_repair_preserves_azure_dead_letters_and_legacy_retry(
    tmp_path, supabase_http, azure,
):
    from types import SimpleNamespace
    from vibe.trading_bot.core.azure_session import AzureSessionRuntime
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager
    from vibe.trading_bot.storage.trade_store import TradeStore

    source = TradeStore(str(tmp_path / "trades.db"))
    stamp = "2026-07-20T13:30:00+00:00"
    conn = source._get_connection()
    conn.execute(
        """INSERT INTO trades(trade_id,account_id,symbol,side,quantity,entry_price,
           entry_time,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        ("known", "synthetic-account", "QQQ", "buy", 1, 100, stamp, stamp, stamp),
    )
    conn.commit()
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    original_event = list(source.iter_strict_publish_events("2026-07-20"))[0]
    outbox.enqueue_event(original_event)
    claim = outbox.claim_pending(1, "synthetic")[0]
    outbox.mark_dead_letter(claim["event_id"], "retained failure", expected_payload_version=claim["payload_version"])
    original, failures = outbox.get_event(original_event.event_id), outbox.get_failures()
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    session, response = supabase_http
    response.json.side_effect = lambda **kwargs: [session.post.call_args.kwargs["json"]]
    runtime = AzureSessionRuntime() if azure else None
    if runtime is not None:
        runtime.identity = SimpleNamespace(session="2026-07-20")
    manager = CooldownPhaseManager(SimpleNamespace(
        _testing_mode=True, azure_runtime=runtime, ruleset=None,
        market_scheduler=SimpleNamespace(now=lambda: datetime(2026, 7, 21 if azure else 20, tzinfo=timezone.utc)),
        config=SimpleNamespace(notifications=SimpleNamespace(discord_webhook_url=None)),
        remote_data_publisher=publisher, trade_store=source,
    ))
    try:
        if azure:
            await manager.finalize_reports_for_stop(2)
            assert outbox.get_event(original_event.event_id) == original
            assert len(outbox.get_event_successors(original_event.event_id)) == 1
            session.post.assert_not_called()
        else:
            await manager._flush_dashboard_publisher()
            successor = outbox.get_event_successors(original_event.event_id)[-1]
            assert successor["successor_version"] == 1 and successor["publication_version"] == 2
            assert successor["status"] == "published"
            session.post.assert_called_once()
        assert outbox.get_failures() == failures
        assert source.get_trade_by_id(1)["trade_id"] == "known"
    finally:
        await publisher.close(2)
        source.close()
        outbox.close()


@pytest.mark.asyncio
async def test_azure_terminal_report_does_not_publish_fabricated_legacy_trade_identity(tmp_path, supabase_http):
    from types import SimpleNamespace
    from vibe.trading_bot.core.azure_session import AzureSessionRuntime
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager
    from vibe.trading_bot.storage.trade_store import TradeStore

    source = TradeStore(str(tmp_path / "trades.db"))
    stamp = "2026-07-20T13:30:00+00:00"
    conn = source._get_connection()
    conn.execute(
        """INSERT INTO trades(symbol,side,quantity,entry_price,entry_time,created_at,updated_at)
           VALUES ('QQQ','buy',1,100,?,?,?)""", (stamp, stamp, stamp),
    )
    conn.commit()
    original = source.get_trade_by_id(1)
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    runtime = AzureSessionRuntime()
    runtime.identity = SimpleNamespace(session="2026-07-20")
    manager = CooldownPhaseManager(SimpleNamespace(
        _testing_mode=True, azure_runtime=runtime, ruleset=None,
        market_scheduler=SimpleNamespace(now=lambda: datetime(2026, 7, 21, tzinfo=timezone.utc)),
        config=SimpleNamespace(notifications=SimpleNamespace(discord_webhook_url=None)),
        remote_data_publisher=publisher, trade_store=source,
    ))
    try:
        await manager.finalize_reports_for_stop(2)
        assert outbox.status_counts() == {} and outbox.get_event("trade:1") is None
        assert source.get_trade_by_id(1) == original
        assert source.unidentified_publication_rows() == 1
        supabase_http[0].post.assert_not_called()
    finally:
        await publisher.close(2)
        source.close()
        outbox.close()


@pytest.mark.asyncio
async def test_azure_terminal_report_repairs_retained_sources_with_original_session_after_midnight(tmp_path, supabase_http):
    from types import SimpleNamespace
    from vibe.trading_bot.core.azure_session import AzureSessionRuntime
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager
    from vibe.trading_bot.storage.trade_store import TradeStore
    from vibe.trading_bot.storage.metrics_store import MetricsStore

    source = TradeStore(str(tmp_path / "trades.db"))
    metrics = MetricsStore(str(tmp_path / "metrics.db"))
    conn = source._get_connection()
    for trade_id, day in (("original-session", 20), ("next-session", 21)):
        stamp = f"2026-07-{day}T13:30:00+00:00"
        conn.execute(
            """INSERT INTO trades(trade_id,account_id,symbol,side,quantity,entry_price,
               entry_time,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (trade_id, "synthetic-account", "QQQ", "buy", 1, 100, stamp, stamp, stamp),
        )
    conn.commit()
    metrics.record_metric(
        "trade", "commission", 1.25, {"execution_id": "retained"},
        "2026-07-20T13:30:00+00:00", "retained:commission",
    )
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    session, response = supabase_http
    response.json.side_effect = lambda **kwargs: [session.post.call_args.kwargs["json"]]
    runtime = AzureSessionRuntime()
    runtime.identity = SimpleNamespace(session="2026-07-20")
    supplied = SimpleNamespace(iter_publish_events=Mock(return_value=[]))
    manager = CooldownPhaseManager(SimpleNamespace(
        _testing_mode=True, azure_runtime=runtime, ruleset=None,
        market_scheduler=SimpleNamespace(now=lambda: datetime(2026, 7, 21, tzinfo=timezone.utc)),
        config=SimpleNamespace(notifications=SimpleNamespace(discord_webhook_url=None)),
        remote_data_publisher=publisher, dashboard_store=supplied,
        trade_store=source, operational_metrics_store=metrics,
    ))
    try:
        await manager.finalize_reports_for_stop(2)
        for event_id in ("trade:original-session", "trade:next-session", "metric:retained:commission"):
            row = outbox.get_event(event_id)
            assert row["status"] == "published" and row["publication_version"] == 1
            outbox.get_publication_acknowledgement(event_id).require_event(row, "applied")
        supplied.iter_publish_events.assert_called_once_with("2026-07-20")
        assert outbox.get_event("trade:next-session")["original_event_timestamp"] == "2026-07-21T13:30:00+00:00"
        assert session.post.call_count == 3
    finally:
        await publisher.close(2)
        source.close()
        metrics.close()
        outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", [{"payload": None}, {"event_type": None}])
async def test_azure_terminal_report_validates_typed_suffix_before_any_source_enqueue(
    tmp_path, supabase_http, invalid,
):
    from types import SimpleNamespace
    from vibe.trading_bot.core.azure_session import AzureSessionRuntime
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager

    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    runtime = AzureSessionRuntime()
    runtime.identity = SimpleNamespace(session="2026-07-20")
    source = SimpleNamespace(iter_publish_events=lambda day: [_event("trade:valid-prefix")])
    malformed = SimpleNamespace(iter_publish_events=lambda day: [
        replace(_event("trade:invalid-suffix"), **invalid),
    ])
    manager = CooldownPhaseManager(SimpleNamespace(
        _testing_mode=True, azure_runtime=runtime, ruleset=None,
        market_scheduler=SimpleNamespace(now=lambda: datetime(2026, 7, 21, tzinfo=timezone.utc)),
        config=SimpleNamespace(notifications=SimpleNamespace(discord_webhook_url=None)),
        remote_data_publisher=publisher, dashboard_store=source, operational_metrics_store=malformed,
    ))
    try:
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await manager.finalize_reports_for_stop(2)
        retained = manager._finalize_task
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await manager.finalize_reports_for_stop(2)
        assert manager._finalize_task is retained and publisher._producer_failed
        assert outbox.status_counts() == {} and not publisher.wake_event.is_set()
        for table in ("publication_version_watermarks", "publication_ledger"):
            assert outbox._get_connection().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        supabase_http[0].post.assert_not_called()
        with pytest.raises(RuntimeError, match="publisher worker failed"):
            await publisher.close(2)
    finally:
        outbox.close()


@pytest.mark.asyncio
async def test_final_source_repair_does_not_automatically_revive_unchanged_dead_letter(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    event = _event()
    outbox.enqueue_event(event)
    claim = outbox.claim_pending(1, "synthetic")[0]
    outbox.mark_dead_letter(claim["event_id"], "synthetic", expected_payload_version=claim["payload_version"])
    original = outbox.get_event(event.event_id)
    source = Mock()
    source.iter_publish_events.return_value = [event]
    destination = FakeDestination()
    publisher = RemoteDataPublisher(outbox, destination)
    try:
        report = await publisher.finalize_sources([source], 1, 1)
        assert report["reconciled_events"] == 0 and report["outbox"]["classifications"]["dead_letter"] == 1
        assert outbox.get_event(event.event_id) == original and destination.published == []
        assert len(outbox.get_event_successors(event.event_id)) == 1
    finally:
        outbox.close()


@pytest.mark.asyncio
async def test_failed_final_source_capture_cannot_rebind_after_repair(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())

    def broken_sources():
        yield Mock(iter_publish_events=Mock(return_value=[_event()]))
        raise RuntimeError("Synthetic incomplete source capture")

    try:
        with pytest.raises(RuntimeError, match="incomplete source capture"):
            await publisher.finalize_sources(broken_sources(), 1, 1)
        with pytest.raises(RuntimeError, match="terminally closed"):
            await publisher.finalize_sources([], 1, 1)
        with pytest.raises(RuntimeError, match="worker failed"):
            await publisher.close(1)
        assert publisher._producer_failed and outbox.status_counts() == {}
    finally:
        outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
@pytest.mark.parametrize("source_change", [None, "payload", "aggregate_id", "event_type", "destination"])
async def test_source_envelope_evidence_requires_exact_binding_before_and_after_prune(
    tmp_path, supabase_http, pruned, source_change,
):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    event = _event()
    outbox.enqueue_event(event)
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    await publisher.flush_pending(1, 1)
    if pruned:
        assert outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1)) == 1
    expected = event
    if source_change is not None:
        expected = replace(event, **{source_change: {
            "payload": {"trade_id": "foreign"}, "aggregate_id": "foreign",
            "event_type": "delete", "destination": "foreign",
        }[source_change]})
    try:
        report = outbox.publication_evidence_report([expected])
        assert report["classifications"]["applied_upsert"] == 1
        source = report["supplied_sources"]
        assert source["classifications"] == {
            "applied_upsert" if source_change is None else "source_mismatch_unverified": 1,
        }
        assert source["envelopes"] == 1 and source["complete_source_coverage"] == "unverified"
        assert source == outbox.publication_evidence_report([expected])["supplied_sources"]
    finally:
        await publisher.close(1)
        outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
async def test_legacy_published_status_never_becomes_source_acknowledgement(tmp_path, pruned):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    event = _event()
    outbox.enqueue_event(event)
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    await publisher.flush_pending(1, 1)
    if pruned:
        outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1))
    try:
        report = outbox.publication_evidence_report([event])
        source = report["supplied_sources"]["classifications"]
        assert source == {"publication_unverified": 1}
        assert report["classifications"]["published_unverified"] == 1
        assert outbox.get_publication_acknowledgement(event.event_id) is None
    finally:
        await publisher.close(1)
        outbox.close()


@pytest.mark.asyncio
async def test_final_publisher_report_uses_captured_source_envelopes_not_just_global_status(tmp_path, supabase_http):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    source = Mock(iter_publish_events=Mock(return_value=[_event()]))
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    try:
        report = await publisher.finalize_sources([source], 1, 1)
        assert report["outbox"]["supplied_sources"]["classifications"] == {"applied_upsert": 1}
        source.iter_publish_events.assert_called_once_with(None)
        assert report["source_coverage"] == "unverified"
    finally:
        outbox.close()


@pytest.mark.asyncio
async def test_real_loop_budget_timeout_recovers_and_finalizes_original_retryable_event(tmp_path, supabase_http):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    event = _event()
    outbox.enqueue_event(event)
    _, response = supabase_http
    timed_out, recovered = asyncio.Event(), asyncio.Event()
    calls = 0

    async def read_response(**_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            try:
                await asyncio.Event().wait()
            finally:
                timed_out.set()
        recovered.set()
        return [{"trade_id": "1", "publication_version": 1}]

    response.json.side_effect = read_response
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"),
        retry_base_seconds=0,
    )
    source = Mock(iter_publish_events=Mock(return_value=[event]))
    try:
        await publisher.start()
        await asyncio.wait_for(timed_out.wait(), 32)
        for _ in range(100):
            if outbox.get_event(event.event_id)["status"] == "failed":
                break
            await asyncio.sleep(.01)
        assert outbox.get_event(event.event_id)["status"] == "failed"
        assert outbox.get_failures(event.event_id)[0]["error"] == "TimeoutError"
        assert not publisher._producer_failed and not publisher._task.done()
        publisher.wake_event.set()
        await asyncio.wait_for(recovered.wait(), 2)
        report = await publisher.finalize_sources([source], 1, 1)
        assert report["reconciled_events"] == 0
        assert report["outbox"]["supplied_sources"]["classifications"] == {"applied_upsert": 1}
        assert report["outbox"]["failure_history_rows"] == 1
        assert outbox.get_event(event.event_id)["publication_version"] == 1
        assert len(outbox.get_event_successors(event.event_id)) == 1
        assert not publisher._producer_failed and not publisher._destination_tasks and not publisher._flush_tasks
        await publisher.close(1)
    finally:
        await publisher.close(1)
        outbox.close()


@pytest.mark.asyncio
async def test_source_evidence_does_not_invent_missing_legacy_binding_from_watermark(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    event = _event()
    outbox.enqueue_event(event)
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    await publisher.flush_pending(1, 1)
    outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1))
    connection = outbox._get_connection()
    connection.execute(
        "UPDATE publication_ledger SET publication_version=NULL, immutable_event_sha=NULL, publication_operation=NULL"
    )
    connection.execute("UPDATE publication_version_watermarks SET high_water_mark=99")
    connection.commit()
    try:
        report = outbox.publication_evidence_report([event])
        assert report["supplied_sources"]["classifications"] == {"legacy_binding_unverified": 1}
        assert report["classifications"]["published_unverified"] == 1
    finally:
        await publisher.close(1)
        outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
async def test_foreign_event_cannot_gain_source_binding_through_logical_alias(tmp_path, supabase_http, pruned):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event("trade:foreign"))
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    await publisher.flush_pending(1, 1)
    connection = outbox._get_connection()
    connection.execute("UPDATE publication_ledger SET logical_event_id='trade:original'")
    connection.commit()
    if pruned:
        outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1))
    try:
        report = outbox.publication_evidence_report([_event("trade:original")])
        assert report["classifications"]["applied_upsert"] == 1
        assert report["supplied_sources"]["classifications"] == {"source_mismatch_unverified": 1}
    finally:
        await publisher.close(1)
        outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
async def test_successor_shaped_original_id_cannot_be_relabelled_as_another_source(
    tmp_path, supabase_http, pruned,
):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    original = _event("trade:original::successor::1")
    outbox.enqueue_event(original)
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    try:
        await publisher.flush_pending(1, 1)
        assert outbox.publication_evidence_report([original])["supplied_sources"]["classifications"] == {
            "applied_upsert": 1,
        }
        connection = outbox._get_connection()
        connection.execute(
            "UPDATE publication_ledger SET logical_event_id='trade:original', successor_version=1"
        )
        connection.commit()
        if pruned:
            assert outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1)) == 1
        report = outbox.publication_evidence_report([_event("trade:original")])
        assert report["classifications"]["applied_upsert"] == 1
        assert report["supplied_sources"]["classifications"] == {"source_mismatch_unverified": 1}
        assert outbox.get_publication_acknowledgement(original.event_id) is not None
    finally:
        await publisher.close(1)
        outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
@pytest.mark.parametrize("original_id", ["trade:original", "trade:original::successor::1"])
async def test_legitimate_successors_retain_independent_original_source_binding(
    tmp_path, supabase_http, pruned, original_id,
):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    original = _event(original_id)
    _, response = supabase_http
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    try:
        outbox.enqueue_event(original)
        response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
        await publisher.flush_pending(1, 1)
        successor = replace(original, payload={**original.payload, "synthetic_updated": True})
        outbox.enqueue_event(successor)
        response.json.return_value = [{"trade_id": "1", "publication_version": 2}]
        await publisher.flush_pending(1, 1)
        if pruned:
            assert outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1)) == 2
        report = outbox.publication_evidence_report([successor])
        assert report["classifications"]["applied_upsert"] == 2
        assert report["supplied_sources"]["classifications"] == {"applied_upsert": 1}
        assert outbox.publication_evidence_report([original])["supplied_sources"]["classifications"] == {
            "source_mismatch_unverified": 1,
        }
    finally:
        await publisher.close(1)
        outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
async def test_missing_original_lineage_stays_unknown_on_store_reopen(tmp_path, supabase_http, pruned):
    path = tmp_path / "outbox.db"
    outbox = PublishOutboxStore(str(path))
    source = _event()
    outbox.enqueue_event(source)
    _, response = supabase_http
    response.json.return_value = [{"trade_id": "1", "publication_version": 1}]
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    await publisher.flush_pending(1, 1)
    await publisher.close(1)
    connection = outbox._get_connection()
    connection.execute("UPDATE publish_outbox SET immutable_lineage_sha=NULL")
    connection.execute("UPDATE publication_ledger SET immutable_lineage_sha=NULL")
    connection.commit()
    if pruned:
        outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1))
    outbox.close()
    reopened = PublishOutboxStore(str(path))
    try:
        report = reopened.publication_evidence_report([source])
        assert report["classifications"]["applied_upsert"] == 1
        assert report["supplied_sources"]["classifications"] == {"legacy_binding_unverified": 1}
        assert reopened._get_connection().execute(
            "SELECT immutable_lineage_sha FROM publication_ledger"
        ).fetchone()[0] is None
    finally:
        reopened.close()


def _failed_metric(outbox, name="metric:AMZN", error=None):
    observed = datetime(2026, 11, 16, 21, 6)
    event = PublishOutboxEvent(
        event_id=name, event_type="upsert", aggregate_type="metric",
        aggregate_id=name, destination="supabase",
        payload={"metric_id": name, "metric_name": "parity_symbol_matched",
                 "timestamp": observed.isoformat()},
        original_event_timestamp=observed, next_retry_at=observed,
    )
    outbox.enqueue_event(event)
    claimed = outbox.claim_pending(1, "worker", now=observed)[0]
    error = error or 'Supabase publish failed: status=409 body=' + json.dumps({
        "code": "23505",
        "message": 'duplicate key value violates unique constraint "operational_metrics_pkey"',
        "details": 'Key (metric_name, "timestamp")=(parity_symbol_matched, 2026-11-16) already exists.',
    })
    outbox.record_failure(claimed, error)
    outbox.mark_dead_letter(claimed["event_id"], error,
                           expected_payload_version=claimed["payload_version"])
    return event


@pytest.mark.asyncio
async def test_metric_recovery_preserves_evidence_and_resolves_only_after_publication(tmp_path):
    path = tmp_path / "outbox.db"
    outbox = PublishOutboxStore(str(path))
    _failed_metric(outbox)
    original = outbox.get_event("metric:AMZN")
    failures = outbox.get_failures()
    before = path.read_bytes()
    summary, _ = recovery_plan(path)
    assert path.read_bytes() == before
    assert summary["eligible"] == 1
    assert apply_recovery(path, summary["plan_sha"]) == 1
    rows = outbox.get_event_successors("metric:AMZN")
    assert rows[0] == original
    assert rows[1]["payload"] == original["payload"]
    assert rows[1]["original_event_timestamp"] == original["original_event_timestamp"]
    assert rows[1]["publication_version"] > original["publication_version"]
    assert outbox.get_failures() == failures
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    assert publisher.publish_cooldown_summary()["dead_letter"] == 1
    result = await publisher.flush_pending(timeout_seconds=5, max_batches=1)
    assert result.published == 1
    assert publisher.publish_cooldown_summary() == {
        "recovered_dead_letter": 1, "published": 1,
    }
    outbox.prune_published_before(datetime(2100, 1, 1))
    assert publisher.publish_cooldown_summary() == {"recovered_dead_letter": 1}
    assert recovery_plan(path)[0]["eligible"] == 0
    assert outbox.count_by_status("dead_letter") == 1
    outbox.close()


def test_metric_recovery_excludes_other_failures_and_rejects_stale_preview(tmp_path):
    path = tmp_path / "outbox.db"
    outbox = PublishOutboxStore(str(path))
    event = _failed_metric(outbox)
    _failed_metric(outbox, "metric:MSFT", error="network unavailable")
    plan, candidates = recovery_plan(path)
    assert [row["event_id"] for row in candidates] == ["metric:AMZN"]
    outbox.enqueue_event(event)
    with pytest.raises(ValueError, match="plan changed"):
        apply_recovery(path, plan["plan_sha"])
    with pytest.raises(ValueError, match="predecessor changed"):
        outbox.enqueue_event(event, expected_dead_letter_id="metric:AMZN")
    assert len(outbox.get_event_successors("metric:AMZN")) == 2
    assert recovery_plan(path)[0]["eligible"] == 0
    outbox.close()


def test_metric_recovery_apply_requires_schema_and_preview_confirmation(tmp_path):
    with pytest.raises(SystemExit) as exc:
        recovery_main(["--apply", "--outbox-db", str(tmp_path / "missing.db")])
    assert exc.value.code == 2
    assert not (tmp_path / "missing.db").exists()


@pytest.mark.asyncio
async def test_concurrent_publishers_cannot_overtake_inflight_predecessor(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    started = asyncio.Event()
    release = asyncio.Event()
    remote_versions = []

    class DelayedDestination:
        async def publish(self, event):
            version = event["payload"].get("version", 1)
            if version == 1:
                started.set()
                await release.wait()
            remote_versions.append(version)

    first = RemoteDataPublisher(
        outbox,
        DelayedDestination(),
        claimed_by="first",
    )
    second = RemoteDataPublisher(
        outbox,
        DelayedDestination(),
        claimed_by="second",
    )
    first_flush = asyncio.create_task(
        first.flush_pending(timeout_seconds=5, max_batches=1)
    )
    await started.wait()
    outbox.enqueue_event(PublishOutboxEvent(
        event_id="trade:1",
        event_type="upsert",
        aggregate_type="trade",
        aggregate_id="1",
        destination="supabase",
        payload={
            "trade_id": "1",
            "entry_time": "2026-07-20T13:30:00",
            "version": 2,
        },
        original_event_timestamp=datetime(2026, 7, 20, 13, 31),
        next_retry_at=datetime(2026, 7, 20, 13, 31),
    ))

    blocked = await second.flush_pending(timeout_seconds=1, max_batches=1)
    assert blocked.claimed == 0
    release.set()
    await first_flush
    published = await second.flush_pending(timeout_seconds=5, max_batches=1)

    assert published.published == 1
    assert remote_versions == [1, 2]
    assert outbox.get_event("trade:1")["status"] == "published"
    outbox.close()


@pytest.mark.asyncio
async def test_flush_pending_records_failure_and_schedules_retry(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = FakeDestination(failures_before_success=1)
    publisher = RemoteDataPublisher(outbox, destination, max_attempts=3, retry_base_seconds=1)

    result = await publisher.flush_pending(timeout_seconds=5, max_batches=1)
    row = outbox.get_event("trade:1")
    failures = outbox.get_failures("trade:1")

    assert result.failed == 1
    assert row["status"] == "failed"
    assert row["attempts"] == 1
    assert row["last_error"] == "remote unavailable"
    assert failures[0]["error"] == "remote unavailable"
    assert row["original_event_timestamp"] == "2026-07-20T13:30:00"
    outbox.close()


@pytest.mark.asyncio
async def test_flush_pending_recovers_stale_publishing_claim(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    old = datetime(2020, 1, 1)
    outbox.enqueue_event(_event(next_retry_at=old))
    assert len(outbox.claim_pending(1, "crashed-worker", now=old)) == 1
    destination = FakeDestination()
    publisher = RemoteDataPublisher(
        outbox,
        destination,
        claim_timeout_seconds=1,
    )

    result = await publisher.flush_pending(timeout_seconds=5, max_batches=1)

    assert result.published == 1
    assert outbox.get_event("trade:1")["status"] == "published"


@pytest.mark.asyncio
async def test_flush_pending_dead_letters_after_max_attempts(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    destination = FakeDestination(failures_before_success=1)
    publisher = RemoteDataPublisher(outbox, destination, max_attempts=1)

    result = await publisher.flush_pending(timeout_seconds=5, max_batches=1)
    row = outbox.get_event("trade:1")

    assert result.dead_lettered == 1
    assert row["status"] == "dead_letter"
    assert row["last_error"] == "remote unavailable"
    outbox.close()


def test_reconcile_sources_enqueues_publish_events_and_wakes_publisher(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())

    class SourceStore:
        def iter_publish_events(self, trading_day):
            assert trading_day == "2026-07-20"
            return [_event("trade:reconciled")]

    enqueued = publisher.reconcile_sources([SourceStore()], "2026-07-20")

    assert enqueued == 1
    assert outbox.count_by_status("pending") == 1
    assert publisher.wake_event.is_set()
    outbox.close()


@pytest.mark.parametrize("invalid_source", ["missing", "noncallable", "wrong_event", "broken_reader"])
def test_strict_reconciliation_refuses_incomplete_sources_before_any_enqueue(tmp_path, invalid_source):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    good = Mock()
    good.iter_publish_events.return_value = [_event("trade:valid")]
    bad = object()
    if invalid_source == "noncallable":
        bad = Mock(iter_publish_events=None)
    elif invalid_source == "wrong_event":
        bad = Mock()
        bad.iter_publish_events.return_value = [_event("trade:prefix"), {"event_id": "not-typed"}]
    elif invalid_source == "broken_reader":
        bad = Mock()
        bad.iter_publish_events.side_effect = sqlite3.OperationalError("Synthetic source failure")
    with pytest.raises((ValueError, sqlite3.OperationalError)):
        publisher.reconcile_sources([good, bad], "2026-07-20", strict=True)
    assert outbox.count_by_status("pending") == 0
    assert not publisher.wake_event.is_set()
    assert publisher._producer_failed
    outbox.close()


@pytest.mark.asyncio
async def test_reconciled_metrics_keep_remote_identity_corrections_and_legacy_unknowns(tmp_path, supabase_http):
    from vibe.trading_bot.storage.metrics_store import MetricsStore

    metrics = MetricsStore(str(tmp_path / "metrics.db"))
    key = "synthetic-execution:commission"
    dimensions = {"execution_id": "synthetic-execution", "commission_currency": "USD"}
    metrics.record_metric("trade", "commission", 0.0, dimensions, "2026-07-20T13:30:00+00:00", key)
    metrics.record_metric("trade", "commission", 1.25, dimensions, "2026-07-20T13:30:00+00:00", key)
    metrics.record_metric("health", "historical-latency", 4.0, timestamp="2026-07-19T13:30:00+00:00")
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    session, response = supabase_http
    response.json.side_effect = lambda **kwargs: [session.post.call_args.kwargs["json"]]
    assert publisher.reconcile_sources([metrics], "2026-07-20", strict=True) == 1
    assert metrics.unidentified_publication_rows() == 1
    event = outbox.get_event(f"metric:{key}")
    assert event["aggregate_id"] == key
    assert event["payload"] == {
        "metric_id": key, "metric_name": "commission", "metric_value": 1.25,
        "dimensions": dimensions, "timestamp": "2026-07-20T13:30:00+00:00",
    }
    assert (await publisher.flush_pending(5, 1)).published == 1
    outbox.get_publication_acknowledgement(event["event_id"]).require_event(event, "applied")
    assert metrics.get_metrics(metric_type="health")[0]["idempotency_key"] is None
    assert metrics.get_metrics(metric_type="health")[0]["metric_name"] == "historical-latency"
    metrics.close()
    outbox.close()


@pytest.mark.asyncio
async def test_corrected_commission_pending_then_zero_replaces_one_remote_metric(tmp_path, supabase_http):
    from vibe.trading_bot.storage.metrics_store import MetricsStore

    metrics = MetricsStore(str(tmp_path / "metrics.db"))
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(
        outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"),
    )
    session, response = supabase_http
    key = "synthetic-execution:commission"
    dimensions = {"execution_id": "synthetic-execution", "commission_currency": "USD"}
    remote_rows = {}

    def synthetic_remote_upsert(**_kwargs):
        payload = dict(session.post.call_args.kwargs["json"])
        current = remote_rows.get(payload["metric_id"])
        if current is None or payload["publication_version"] >= current["publication_version"]:
            remote_rows[payload["metric_id"]] = payload
        return [dict(remote_rows[payload["metric_id"]])]

    response.json.side_effect = synthetic_remote_upsert

    async def publish(metric_name, metric_value):
        metrics.record_metric(
            "trade", metric_name, metric_value, dimensions,
            "2026-07-20T13:30:00+00:00", key,
        )
        assert publisher.reconcile_sources([metrics], "2026-07-20", strict=True) == 1
        result = await publisher.flush_pending(5, 1)
        assert result.published == 1 and result.stale_rejected == result.failed == 0

    try:
        await publish("commission", 0.75)
        await publish("commission_pending", 1.0)
        await publish("commission", 0.0)

        posted = [call.kwargs["json"] for call in session.post.call_args_list]
        assert [row["metric_id"] for row in posted] == [key, key, key]
        assert [(row["metric_name"], row["metric_value"]) for row in posted] == [
            ("commission", 0.75),
            ("commission_pending", 1.0),
            ("commission", 0.0),
        ]
        assert [row["publication_version"] for row in posted] == [1, 2, 3]
        assert len(remote_rows) == 1
        assert remote_rows[key]["metric_name"] == "commission"
        assert remote_rows[key]["metric_value"] == 0.0
        successors = outbox.get_event_successors(f"metric:{key}")
        assert len(successors) == 3
        assert all(row["status"] == "published" for row in successors)
    finally:
        await publisher.close(1)
        metrics.close()
        outbox.close()


@pytest.mark.parametrize("invalid_field", [
    {"payload": None}, {"event_type": None}, {"aggregate_id": ""},
    {"payload": {"unsupported": object()}}, {"original_event_timestamp": None},
])
def test_strict_typed_source_contract_refuses_a_malformed_suffix_without_allocating_versions(
    tmp_path, invalid_field,
):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    source = Mock()
    source.iter_publish_events.return_value = [
        _event("trade:valid-prefix"), replace(_event("trade:invalid-suffix"), **invalid_field),
    ]
    with pytest.raises((ValueError, TypeError)):
        publisher.reconcile_sources([source], "2026-07-20", strict=True)
    assert publisher._producer_failed
    assert not publisher.wake_event.is_set()
    conn = outbox._get_connection()
    for table in ("publish_outbox", "publication_ledger", "publication_version_watermarks"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    source.iter_publish_events.return_value = [_event("trade:valid-prefix")]
    assert publisher.reconcile_sources([source], "2026-07-20", strict=True) == 1
    assert publisher._producer_failed
    outbox.close()


def test_strict_metric_reconciliation_refuses_corrupt_durable_dimensions(tmp_path):
    from vibe.trading_bot.storage.metrics_store import MetricsStore

    metrics = MetricsStore(str(tmp_path / "metrics.db"))
    metrics.record_metric("trade", "commission", 1.0, idempotency_key="synthetic:commission")
    conn = metrics._get_connection()
    conn.execute("UPDATE metrics SET dimensions = '[]'")
    conn.commit()
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, FakeDestination())
    with pytest.raises(ValueError, match="dimensions must be an object"):
        publisher.reconcile_sources([metrics], "2026-07-20", strict=True)
    assert publisher._producer_failed
    assert outbox.count_by_status("pending") == 0
    assert conn.execute("SELECT dimensions FROM metrics").fetchone()[0] == "[]"
    metrics.close()
    outbox.close()


@pytest.mark.asyncio
async def test_publication_report_distinguishes_delivery_backlog_and_retained_history(tmp_path, supabase_http):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    session, response = supabase_http
    for event in (
        _event("trade:ack"),
        PublishOutboxEvent(
            "delete:ack", "delete", "equity_snapshot_delete", "synthetic-delete",
            "supabase", {"snapshot_ids": ["synthetic-snapshot"]},
            "2026-07-20T13:30:00+00:00",
        ),
        PublishOutboxEvent(
            "delete:noop", "delete", "equity_snapshot_delete", "synthetic-noop",
            "supabase", {"snapshot_ids": []},
            "2026-07-20T13:30:00+00:00",
        ),
    ):
        outbox.enqueue_event(event)
        response.json.side_effect = (
            (lambda **kwargs: [session.post.call_args.kwargs["json"]])
            if event.event_type == "upsert" else (lambda **kwargs: [])
        )
        assert (await publisher.flush_pending(5, 1)).published == 1

    outbox.enqueue_event(_event("trade:remote-stale"))
    response.json.side_effect = lambda **kwargs: [{
        **session.post.call_args.kwargs["json"],
        "publication_version": session.post.call_args.kwargs["json"]["publication_version"] + 1,
    }]
    assert (await publisher.flush_pending(5, 1)).stale_rejected == 1
    outbox.enqueue_event(_event("trade:legacy"))
    assert outbox.mark_published("trade:legacy")
    old = _event("trade:local-predecessor")
    outbox.enqueue_event(old)
    outbox.enqueue_event(replace(old, payload={**old.payload, "quantity": 2}))
    for status in ("pending", "failed", "publishing", "dead_letter", "superseded"):
        event_id = f"trade:{status}"
        outbox.enqueue_event(_event(event_id))
        outbox._get_connection().execute(
            "UPDATE publish_outbox SET status = ? WHERE event_id = ?", (status, event_id),
        )
        outbox._get_connection().commit()
    assert outbox.record_failure(outbox.get_event("trade:failed"), "Synthetic remote outage") > 0
    failures = outbox.get_failures("trade:failed")
    before = outbox.publication_evidence_report()
    expected = {
        "applied_upsert": 1, "applied_delete": 1, "applied_noop": 1,
        "published_unverified": 1, "superseded_remote_stale": 1,
        "superseded_local_successor_present": 1, "superseded_unverified": 1,
        "pending": 2, "failed": 1, "publishing": 1, "dead_letter": 1,
    }
    assert before["classifications"] == expected
    assert before["outbox_rows"] == sum(expected.values())
    assert before["ledger_only_rows"] == 0
    assert before["failure_history_rows"] == 1
    assert outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1), 100) == 4
    after = outbox.publication_evidence_report()
    assert after["classifications"] == expected
    assert after["outbox_rows"] == before["outbox_rows"] - 4
    assert after["ledger_only_rows"] == 4
    assert outbox.get_failures("trade:failed") == failures
    outbox.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pruned", [False, True])
async def test_publication_report_refuses_corrupt_complete_event_binding(tmp_path, supabase_http, pruned):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    publisher = RemoteDataPublisher(outbox, SupabaseRestDestination("https://example.supabase.co", "synthetic"))
    session, response = supabase_http
    response.json.side_effect = lambda **kwargs: [session.post.call_args.kwargs["json"]]
    outbox.enqueue_event(_event())
    assert (await publisher.flush_pending(5, 1)).published == 1
    if pruned:
        assert outbox.prune_published_before(datetime.now(timezone.utc) + timedelta(days=1), 1) == 1
    conn = outbox._get_connection()
    evidence = json.loads(conn.execute(
        "SELECT acknowledgement_json FROM publication_ledger WHERE event_id = 'trade:1'",
    ).fetchone()[0])
    evidence["event_sha"] = "a" * 64
    conn.execute(
        "UPDATE publication_ledger SET acknowledgement_json = ? WHERE event_id = 'trade:1'",
        (json.dumps(evidence),),
    )
    conn.commit()
    with pytest.raises(ValueError, match="immutable binding"):
        outbox.publication_evidence_report()
    outbox.close()


@pytest.mark.asyncio
async def test_prune_published_before_only_deletes_published_rows(tmp_path):
    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    old_time = datetime(2026, 7, 20, 13, 30)
    outbox.enqueue_event(_event("trade:published", old_time))
    outbox.enqueue_event(_event("trade:pending", datetime.utcnow() + timedelta(days=1)))
    publisher = RemoteDataPublisher(outbox, FakeDestination(), batch_size=1)

    await publisher.flush_pending(timeout_seconds=5, max_batches=1)
    published_row = outbox.get_event("trade:published")

    deleted = publisher.prune_published_before(datetime.fromisoformat(published_row["published_at"]) + timedelta(seconds=1))

    assert deleted == 1
    assert outbox.get_event("trade:published") is None
    assert outbox.get_event("trade:pending") is not None
    outbox.close()


@pytest.mark.asyncio
async def test_stale_remote_fence_is_never_marked_published(tmp_path):
    class StaleDestination:
        async def publish(self, event):
            return PublishOutcome.STALE_REJECTED

    outbox = PublishOutboxStore(str(tmp_path / "outbox.db"))
    outbox.enqueue_event(_event())
    result = await RemoteDataPublisher(outbox, StaleDestination()).flush_pending(
        timeout_seconds=5,
        max_batches=1,
    )

    row = outbox.get_event("trade:1")
    assert result.published == 0
    assert result.stale_rejected == 1
    assert row["status"] == "superseded"
    assert outbox.is_published("trade:1") is False


def test_publication_version_survives_publish_prune_and_restart(tmp_path):
    path = str(tmp_path / "outbox.db")
    published_at = datetime(2026, 7, 20, 13, 30)
    first = PublishOutboxStore(path)
    first.enqueue_event(_event())
    assert first.get_event("trade:1")["publication_version"] == 1
    first.mark_published("trade:1", published_at)
    assert first.prune_published_before(published_at + timedelta(seconds=1)) == 1
    first.close()

    restarted = PublishOutboxStore(path)
    corrected = PublishOutboxEvent(
        **{
            **_event().__dict__,
            "payload": {"trade_id": "1", "entry_time": "2026-07-20T13:30:00", "pnl": 2.0},
        }
    )
    assert restarted.enqueue_event(corrected) is True
    row = restarted.get_event("trade:1")
    assert row["event_id"] == "trade:1::successor::1"
    assert row["publication_version"] == 2


def test_publication_version_allocation_is_atomic_across_store_instances(tmp_path):
    path = str(tmp_path / "outbox.db")
    first = PublishOutboxStore(path)
    second = PublishOutboxStore(path)
    now = datetime(2026, 7, 20, 13, 30)

    def enqueue(store, event_id):
        return store.enqueue_event(PublishOutboxEvent(
            event_id=event_id,
            event_type="upsert",
            aggregate_type="account",
            aggregate_id="DU123",
            destination="supabase",
            payload={"account_id": "DU123", "display_name": event_id},
            original_event_timestamp=now,
        ))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda args: enqueue(*args),
            ((first, "account:first"), (second, "account:second")),
        ))

    assert results == [True, True]
    versions = [
        row[0]
        for row in first._get_connection().execute(
            "SELECT publication_version FROM publish_outbox ORDER BY publication_version"
        ).fetchall()
    ]
    assert versions == [1, 2]