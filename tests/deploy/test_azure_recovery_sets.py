"""Synthetic private recovery storage; no Azure connection or source data."""

import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest

from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked
from vibe.trading_bot.core.recovery_sets import VerifiedRecoverySets


class MemoryStorage:
    def __init__(self):
        self.objects = {}
        self.fail_upload = False
        self.corrupt_readback = False
        self.fail_delete = False
        self.locked = False

    @contextmanager
    def exclusive(self):
        if self.locked:
            raise LifecycleBlocked("synthetic overlapping recovery")
        self.locked = True
        try:
            yield
        finally:
            self.locked = False

    def create(self, name, source):
        if self.fail_upload:
            raise OSError("synthetic upload failure")
        assert name not in self.objects
        self.objects[name] = source.read_bytes()

    def maintain_lease(self):
        assert self.locked

    def read(self, name, limit):
        body = self.objects[name]
        assert len(body) <= limit
        return body

    def verify(self, name, size, sha256):
        import hashlib

        body = self.objects.get(name)
        return not self.corrupt_readback and body is not None and len(body) == size and hashlib.sha256(body).hexdigest() == sha256

    def list_names(self, prefix):
        return [name for name in self.objects if name.startswith(prefix)]

    def delete(self, name, size, sha256):
        if self.fail_delete:
            raise OSError("synthetic deletion failure")
        assert self.verify(name, size, sha256)
        del self.objects[name]


@pytest.fixture
def snapshot(tmp_path):
    database = tmp_path / "consistent.db"
    database.write_bytes(b"synthetic consistent snapshot")
    journal = tmp_path / "risk.json"
    journal.write_text('{"synthetic":true}')
    return {"data/trades.db": database, "data/risk.json": journal}


def identity(day="2026-12-07"):
    return Identity(
        session=day,
        vm_id="/subscriptions/synthetic/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/vm",
        boot_id="synthetic-boot", release_sha="a" * 40, config_sha="b" * 64,
        calendar_sha="c" * 64, owner_generation=1, image_sha="d" * 64,
    )


def commit(manager, snapshot, day="2026-12-07", hour=22):
    return manager.commit(snapshot, identity(day), datetime.fromisoformat(day).replace(hour=hour, tzinfo=timezone.utc))


def test_long_pause_retains_entire_latest_set_until_verified_successor(snapshot):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    latest = commit(manager, snapshot)
    before = dict(storage.objects)
    # No elapsed-time deletion, including an operator pause of six months.
    assert manager.prune(latest) == []
    assert manager.verify(latest)["identity"]["session"] == "2026-12-07"
    assert storage.objects == before
    successor = commit(manager, snapshot, "2027-06-07")
    assert manager.prune(successor) == []
    assert manager.verify(latest)
    assert manager.verify(successor)


@pytest.mark.parametrize("fault", ["upload", "readback", "manifest"])
def test_failed_replacement_never_prunes_or_changes_latest_verified_set(snapshot, monkeypatch, fault):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    latest = commit(manager, snapshot)
    prior = dict(storage.objects)
    if fault == "upload":
        storage.fail_upload = True
    elif fault == "readback":
        storage.corrupt_readback = True
    else:
        original = storage.read
        monkeypatch.setattr(storage, "read", lambda name, limit: original(name, limit) + b"corrupt")
    with pytest.raises((OSError, LifecycleBlocked)):
        commit(manager, snapshot, "2027-06-07")
    assert all(storage.objects[name] == body for name, body in prior.items())
    assert latest in storage.objects


def test_retention_counts_fourteen_completed_sessions_not_elapsed_days(snapshot):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    first = datetime(2026, 10, 1, tzinfo=timezone.utc)
    manifests = []
    for week in range(16):
        day = (first + timedelta(days=7 * week)).date().isoformat()
        manifests.append(commit(manager, snapshot, day))
    unknown = "sets/2026-09-01/" + "f" * 32 + "/data/unfinished.db"
    storage.objects[unknown] = b"unverified interrupted upload"
    removed = manager.prune(manifests[-1])
    assert len(removed) == 6
    assert all(name not in storage.objects for name in manifests[:2])
    assert all(manager.verify(name) for name in manifests[2:])
    assert unknown in storage.objects


def test_same_session_replacement_requires_complete_newest_set(snapshot):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    previous = commit(manager, snapshot, hour=21)
    latest = commit(manager, snapshot, hour=22)
    with pytest.raises(LifecycleBlocked, match="newest"):
        manager.prune(previous)
    removed = manager.prune(latest)
    assert previous in removed
    assert manager.verify(latest)


def test_corrupt_history_blocks_pruning_without_harming_successor(snapshot):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    previous = commit(manager, snapshot)
    latest = commit(manager, snapshot, "2027-06-07")
    prior_data = previous.removesuffix("manifest.json") + "data/trades.db"
    storage.objects[prior_data] = b"corrupt"
    before = dict(storage.objects)
    with pytest.raises(LifecycleBlocked, match="complete"):
        manager.prune(latest)
    assert storage.objects == before
    assert manager.verify(latest)


def test_failed_prune_keeps_complete_newest_set(snapshot):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    previous = commit(manager, snapshot, hour=21)
    latest = commit(manager, snapshot, hour=22)
    storage.fail_delete = True
    with pytest.raises(OSError):
        manager.prune(latest)
    assert manager.verify(previous)
    assert manager.verify(latest)


@pytest.mark.parametrize("name", [
    "secrets/key", "data/../secret", "data/.env", "data/key.env",
    "data/secrets/key", "data/runtime/key", "data/tws_password",
    "data\\trades.db", "/data/trades.db", "data//trades.db", "data/line\nname",
])
def test_unreviewed_or_secret_snapshot_paths_fail_before_upload(snapshot, name):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    with pytest.raises(LifecycleBlocked):
        commit(manager, {name: next(iter(snapshot.values()))})
    assert storage.objects == {}


@pytest.mark.parametrize("mutation", ["schema_bool", "size_bool", "digest", "extra", "session", "future_type"])
def test_manifest_tampering_blocks_retention(snapshot, mutation):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    name = commit(manager, snapshot)
    body = json.loads(storage.objects[name])
    if mutation == "schema_bool":
        body["schema"] = True
    elif mutation == "size_bool":
        body["files"]["data/trades.db"]["size"] = True
    elif mutation == "digest":
        body["files"]["data/trades.db"]["sha256"] = "latest"
    elif mutation == "extra":
        body["unreviewed"] = True
    elif mutation == "session":
        body["identity"]["session"] = "2026-12-08"
    else:
        body["created_at"] = False
    storage.objects[name] = json.dumps(body).encode()
    with pytest.raises(LifecycleBlocked):
        manager.prune(name)


def test_changed_source_after_snapshot_hash_blocks_manifest_publication(snapshot, monkeypatch):
    storage = MemoryStorage()
    manager = VerifiedRecoverySets(storage)
    original = storage.create

    def mutate_before_upload(name, source):
        if name.endswith("trades.db"):
            source.write_bytes(b"changed after consistent snapshot hash")
        original(name, source)

    monkeypatch.setattr(storage, "create", mutate_before_upload)
    with pytest.raises(LifecycleBlocked, match="readback"):
        commit(manager, snapshot)
    assert not any(name.endswith("/manifest.json") for name in storage.objects)
