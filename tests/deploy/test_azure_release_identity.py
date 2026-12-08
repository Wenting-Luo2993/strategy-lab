"""Offline source-stamp checks; image allocation/approval is separate."""

import json
import os
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from vibe.trading_bot.core import durable_files
from vibe.trading_bot.core.release_identity import (
    ReleaseIdentityError, require_image_release, write_image_metadata,
)

NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)


@pytest.mark.parametrize("revision", ["latest", "a" * 39, "A" * 40, "a" * 41, "a" * 63])
def test_nonimmutable_source_is_rejected_before_metadata_write(tmp_path, revision):
    path = tmp_path / "image.json"
    with pytest.raises(ReleaseIdentityError, match="immutable source revision"):
        write_image_metadata(path, revision, NOW)
    assert not path.exists()


def test_naive_build_time_is_not_baked(tmp_path):
    with pytest.raises(ReleaseIdentityError, match="timezone-aware"):
        write_image_metadata(tmp_path / "image.json", "a" * 40, NOW.replace(tzinfo=None))


def test_missing_image_artifact_is_not_replaced_by_an_environment_revision(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_REVISION", "a" * 40)
    with pytest.raises(ReleaseIdentityError, match="unavailable"):
        require_image_release("a" * 40, tmp_path / "missing.json")
    assert not (tmp_path / "missing.json").exists()


@pytest.fixture
def root_owned_metadata(monkeypatch):
    fstat = durable_files.os.fstat

    def owned(descriptor):
        actual = fstat(descriptor)
        metadata = SimpleNamespace(**{
            field: getattr(actual, field) for field in dir(actual) if field.startswith("st_")
        })
        metadata.st_uid = 0
        return metadata

    monkeypatch.setattr(durable_files.os, "fstat", owned)


@pytest.mark.skipif(os.name == "nt", reason="Native read-only root artifact contract")
@pytest.mark.parametrize("revision", ["a" * 40, "b" * 64])
def test_build_writer_preserves_source_and_utc_time_independent_of_process_environment(
    tmp_path, monkeypatch, root_owned_metadata, revision,
):
    path = tmp_path / "image.json"
    write_image_metadata(path, revision, NOW)
    monkeypatch.setenv("SOURCE_REVISION", "c" * 40)
    actual = require_image_release(revision, path)
    assert actual.release_sha == revision
    assert actual.built_at == NOW
    assert stat.S_IMODE(path.stat().st_mode) == 0o444
    with pytest.raises(ReleaseIdentityError, match="conflicts"):
        require_image_release("c" * 40, path)


@pytest.mark.skipif(os.name == "nt", reason="Native read-only artifact validation")
@pytest.mark.parametrize("failure", [
    "unverified", "duplicate", "schema", "naive", "nonutc", "writable", "owner", "hardlink", "oversize",
])
def test_unverified_or_changed_artifact_never_proves_a_release(
    tmp_path, monkeypatch, root_owned_metadata, failure,
):
    path = tmp_path / "image.json"
    write_image_metadata(path, "unverified" if failure == "unverified" else "a" * 40, NOW)
    if failure not in {"unverified", "writable", "owner", "hardlink"}:
        path.chmod(0o600)
        document = json.loads(path.read_bytes())
        if failure == "duplicate":
            path.write_text('{"schema":1,"schema":1,"release_sha":"' + "a" * 40 + '","built_at":"2026-12-06T00:00:00Z"}')
        elif failure == "oversize":
            path.write_text(" " * 4097)
        else:
            if failure == "schema":
                document["schema"] = True
            elif failure == "naive":
                document["built_at"] = "2026-12-06T00:00:00"
            else:
                document["built_at"] = "2026-12-06T01:00:00+01:00"
            path.write_text(json.dumps(document))
        path.chmod(0o444)
    elif failure == "writable":
        path.chmod(0o644)
    elif failure == "owner":
        fstat = durable_files.os.fstat

        def wrong_owner(descriptor):
            actual = fstat(descriptor)
            actual.st_uid = 1000
            return actual

        monkeypatch.setattr(durable_files.os, "fstat", wrong_owner)
    elif failure == "hardlink":
        os.link(path, tmp_path / "alias.json")
    with pytest.raises(ReleaseIdentityError):
        require_image_release("a" * 40, path)


@pytest.mark.skipif(os.name == "nt", reason="Native Docker build-time writer command")
def test_actual_build_writer_command_outputs_metadata_and_redacts_invalid_revision(tmp_path):
    path = tmp_path / "image.json"
    command = [sys.executable, "-B", "-m", "vibe.trading_bot.core.release_identity", "--output", str(path)]
    valid = subprocess.run(command + ["--revision", "a" * 40], capture_output=True, text=True, timeout=10)
    assert valid.returncode == 0
    assert json.loads(path.read_bytes())["release_sha"] == "a" * 40
    assert stat.S_IMODE(path.stat().st_mode) == 0o444
    invalid = subprocess.run(
        command + ["--revision", "synthetic-private-value"], capture_output=True, text=True, timeout=10,
    )
    assert invalid.returncode != 0
    assert "synthetic-private-value" not in invalid.stderr
    assert json.loads(path.read_bytes())["release_sha"] == "a" * 40


@pytest.mark.skipif(os.name == "nt", reason="Native restricted artifact post-open mutation")
@pytest.mark.parametrize("mutation", ["inplace", "replaced_path"])
def test_artifact_modified_after_bound_metadata_is_not_credited(
    tmp_path, monkeypatch, root_owned_metadata, mutation,
):
    path = tmp_path / "image.json"
    write_image_metadata(path, "a" * 40, NOW)
    fdopen = durable_files.os.fdopen

    def change_after_metadata(descriptor, *args, **kwargs):
        before = path.stat()
        document = json.loads(path.read_bytes())
        if mutation == "replaced_path":
            path.rename(tmp_path / "displaced.json")
        else:
            path.chmod(0o600)
            document["built_at"] = "2026-12-06T00:00:01Z"
        path.write_text(json.dumps(document))
        path.chmod(0o444)
        if mutation == "inplace":
            # Equal-length rewrites can share a timestamp on coarse filesystems.
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
        return fdopen(descriptor, *args, **kwargs)

    monkeypatch.setattr(durable_files.os, "fdopen", change_after_metadata)
    with pytest.raises(ReleaseIdentityError, match="unavailable"):
        require_image_release("a" * 40, path)
