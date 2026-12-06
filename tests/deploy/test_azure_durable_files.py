"""Actual Linux file/directory flushes plus synthetic failures; no cloud access."""

import hashlib
import os
import stat

import pytest

from vibe.trading_bot.core import durable_files as files

LINUX = pytest.mark.skipif(os.name != "posix", reason="Linux directory/alias semantics")


@LINUX
def test_replacement_is_restricted_and_read_back_after_both_flushes(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    target.write_bytes(b"previous")
    calls = []
    native = files.os.fsync

    def flush(descriptor):
        calls.append("directory" if stat.S_ISDIR(os.fstat(descriptor).st_mode) else "file")
        native(descriptor)

    monkeypatch.setattr(files.os, "fsync", flush)
    assert files.atomic_write_durable(target, b"current") == hashlib.sha256(b"current").hexdigest()
    assert calls == ["file", "directory"]
    assert files.read_regular_file(target) == b"current"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("failure", ["file_flush", "replace", "directory_flush", "readback"])
@LINUX
def test_failed_write_never_returns_proof_or_leaves_normal_staging(tmp_path, monkeypatch, failure):
    target = tmp_path / "state.json"
    target.write_bytes(b"previous")
    native = files.os.fsync

    def flush(descriptor):
        directory = stat.S_ISDIR(os.fstat(descriptor).st_mode)
        if failure == ("directory_flush" if directory else "file_flush"):
            raise OSError("synthetic private text must not escape")
        native(descriptor)

    monkeypatch.setattr(files.os, "fsync", flush)
    if failure == "replace":
        def replace(*args):
            raise OSError("synthetic private text must not escape")
        monkeypatch.setattr(files.os, "replace", replace)
    if failure == "readback":
        monkeypatch.setattr(files, "read_regular_file", lambda path: b"conflict")
    with pytest.raises(files.DurableFileError) as error:
        files.atomic_write_durable(target, b"current")
    assert "private" not in str(error.value)
    assert target.read_bytes() == (b"previous" if failure in {"file_flush", "replace"} else b"current")
    assert list(tmp_path.iterdir()) == [target]


@LINUX
def test_cleanup_failure_is_explicit_and_preserves_the_unknown_staging(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    target.write_bytes(b"previous")

    def fail(*args, **kwargs):
        raise OSError("synthetic")

    monkeypatch.setattr(files.os, "replace", fail)
    monkeypatch.setattr(files.Path, "unlink", fail)
    with pytest.raises(files.DurableFileError, match="reconciliation"):
        files.atomic_write_durable(target, b"current")
    assert target.read_bytes() == b"previous"
    assert len(list(tmp_path.iterdir())) == 2


@LINUX
@pytest.mark.parametrize("alias", ["symlink", "ancestor", "hardlink"])
def test_read_rejects_aliases(tmp_path, alias):
    source = tmp_path / "original"
    source.write_bytes(b"synthetic")
    target = tmp_path / "alias"
    if alias == "symlink":
        target.symlink_to(source)
    elif alias == "ancestor":
        target.symlink_to(tmp_path, target_is_directory=True)
        target = target / "original"
    else:
        os.link(source, target)
    with pytest.raises(files.DurableFileError):
        files.read_regular_file(target)


def test_oversized_or_nonregular_state_is_not_read(tmp_path):
    target = tmp_path / "state.json"
    target.write_bytes(b"12345")
    with pytest.raises(files.DurableFileError):
        files.read_regular_file(target, maximum_bytes=4)
    with pytest.raises(files.DurableFileError):
        files.read_regular_file(tmp_path)

@LINUX
def test_fifo_state_is_rejected_without_waiting_for_a_writer(tmp_path):
    target = tmp_path / "fifo"
    os.mkfifo(target)
    with pytest.raises(files.DurableFileError):
        files.read_regular_file(target)


def test_missing_parent_or_nonbytes_input_cannot_create_state(tmp_path):
    missing = tmp_path / "missing"
    with pytest.raises(files.DurableFileError):
        files.atomic_write_durable(missing / "state.json", b"synthetic")
    assert not missing.exists()
    for payload in ("unclassified-private-synthetic", b"x" * 1048577):
        with pytest.raises(files.DurableFileError):
            files.atomic_write_durable(tmp_path / "state.json", payload)
    assert list(tmp_path.iterdir()) == []


@LINUX
def test_ambiguous_replace_keeps_the_new_file_but_never_returns_durability(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    target.write_bytes(b"previous")
    native = files.os.replace

    def replace(*args):
        native(*args)
        raise OSError("synthetic acknowledgement loss")

    monkeypatch.setattr(files.os, "replace", replace)
    with pytest.raises(files.DurableFileError):
        files.atomic_write_durable(target, b"current")
    assert target.read_bytes() == b"current"
    assert list(tmp_path.iterdir()) == [target]


def test_descriptor_closes_when_metadata_verification_fails(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    target.write_bytes(b"synthetic")
    closed = []
    native = files.os.close

    def fail(descriptor):
        raise OSError("synthetic")

    def close(descriptor):
        closed.append(descriptor)
        native(descriptor)

    with monkeypatch.context() as scoped:
        scoped.setattr(files.os, "fstat", fail)
        scoped.setattr(files.os, "close", close)
        with pytest.raises(files.DurableFileError):
            files.read_regular_file(target)
    assert len(closed) == 1
