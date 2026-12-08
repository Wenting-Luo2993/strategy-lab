"""Actual Linux file/directory flushes plus synthetic failures; no cloud access."""

import hashlib
import os
import shutil
import stat
from contextlib import ExitStack

import pytest

from vibe.trading_bot.core import durable_files as files

LINUX = pytest.mark.skipif(os.name != "posix", reason="Linux directory/alias semantics")


@pytest.fixture
def native_file_binding(tmp_path):
    root = tmp_path / "data"
    parent = root / "local"
    parent.mkdir(parents=True)
    target = parent / "state.json"
    target.write_bytes(b"original")
    with ExitStack() as handles:
        root_descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        handles.callback(os.close, root_descriptor)
        parent_descriptor = os.open("local", os.O_RDONLY | os.O_DIRECTORY, dir_fd=root_descriptor)
        handles.callback(os.close, parent_descriptor)
        root_row, parent_row = os.fstat(root_descriptor), os.fstat(parent_descriptor)
        binding = files.DurableFileBinding(
            target, root, root_descriptor, (root_row.st_dev, root_row.st_ino),
            parent_descriptor, (parent_row.st_dev, parent_row.st_ino),
            files._signature(target.stat()), os.getuid(),
        )
        yield binding


@LINUX
def test_constructor_directory_binding_cannot_claim_missing_recovery_signature(native_file_binding):
    from dataclasses import replace

    binding = replace(native_file_binding, initial_signature=None)
    assert files.read_regular_file(binding.path, file_binding=binding) == b"original"
    with pytest.raises(files.DurableFileError, match="verified file signature"):
        files.read_regular_file(binding.path, file_binding=binding, initial=True)
    assert binding.path.read_bytes() == b"original"


@LINUX
def test_bound_file_replacement_keeps_original_borrowed_directory_owners(native_file_binding):
    binding = native_file_binding
    assert files.read_regular_file(binding.path, file_binding=binding, initial=True) == b"original"
    assert files.atomic_write_durable(binding.path, b"current", file_binding=binding) == hashlib.sha256(b"current").hexdigest()
    assert files.read_regular_file(binding.path, file_binding=binding) == b"current"
    with pytest.raises(files.DurableFileError):
        files.read_regular_file(binding.path, file_binding=binding, initial=True)
    assert os.fstat(binding.root_descriptor).st_ino == binding.root_identity[1]
    assert os.fstat(binding.parent_descriptor).st_ino == binding.parent_identity[1]
    assert sorted(path.name for path in binding.path.parent.iterdir()) == [binding.path.name]


@LINUX
@pytest.mark.parametrize("foreign_bytes", [b"unknown replacement", b"current"])
def test_bound_flush_cannot_rename_replacement_staging_into_original_file(
    native_file_binding, tmp_path, monkeypatch, foreign_bytes,
):
    binding = native_file_binding
    retained = tmp_path / "retained-staging"
    flushed = os.fsync
    replacement = []

    def flush(descriptor):
        flushed(descriptor)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            pytest.fail("Replaced staging must not reach the directory flush")
        staged = next(binding.path.parent.glob(f".{binding.path.name}.*.tmp"))
        staged.rename(retained)
        staged.write_bytes(foreign_bytes)
        staged.chmod(0o600)
        replacement.append(staged)

    monkeypatch.setattr(files.os, "fsync", flush)
    with pytest.raises(files.DurableFileError, match="reconciliation"):
        files.atomic_write_durable(binding.path, b"current", file_binding=binding)
    assert binding.path.read_bytes() == b"original"
    assert retained.read_bytes() == b"current"
    assert replacement[0].read_bytes() == foreign_bytes
    binding.require_current(binding.path)


@LINUX
@pytest.mark.parametrize("operation", ["read", "write"])
def test_bound_file_refuses_cross_call_foreign_root_even_with_identical_bytes(
    native_file_binding, tmp_path, operation,
):
    binding = native_file_binding
    clone, displaced = tmp_path / "foreign-data", tmp_path / "displaced-data"
    shutil.copytree(binding.root, clone)
    binding.root.rename(displaced)
    clone.rename(binding.root)
    try:
        with pytest.raises(files.DurableFileError):
            if operation == "read":
                files.read_regular_file(binding.path, file_binding=binding)
            else:
                files.atomic_write_durable(binding.path, b"must-not-write", file_binding=binding)
    finally:
        binding.root.rename(clone)
        displaced.rename(binding.root)
    assert binding.path.read_bytes() == (clone / "local" / binding.path.name).read_bytes() == b"original"
    binding.require_current(binding.path)


@LINUX
@pytest.mark.parametrize("operation", ["read", "write"])
def test_bound_native_access_stays_in_original_parent_during_restored_root_swap(
    native_file_binding, tmp_path, monkeypatch, operation,
):
    binding = native_file_binding
    clone, displaced = tmp_path / "foreign-data", tmp_path / "displaced-data"
    shutil.copytree(binding.root, clone)
    foreign_file = clone / "local" / binding.path.name
    foreign_file.write_bytes(b"foreign-retained-history")
    opening, descriptors = os.open, []

    def opened(name, flags, *args, **kwargs):
        if kwargs.get("dir_fd") != binding.parent_descriptor:
            return opening(name, flags, *args, **kwargs)
        binding.root.rename(displaced)
        clone.rename(binding.root)
        try:
            descriptor = opening(name, flags, *args, **kwargs)
            descriptors.append(os.fstat(descriptor))
            return descriptor
        finally:
            binding.root.rename(clone)
            displaced.rename(binding.root)

    monkeypatch.setattr(files.os, "open", opened)
    if operation == "read":
        assert files.read_regular_file(binding.path, file_binding=binding) == b"original"
    else:
        assert files.atomic_write_durable(binding.path, b"current", file_binding=binding) == hashlib.sha256(b"current").hexdigest()
        assert binding.path.read_bytes() == b"current"
    assert descriptors and foreign_file.read_bytes() == b"foreign-retained-history"
    binding.require_current(binding.path)


@LINUX
@pytest.mark.parametrize("operation", ["read", "write"])
def test_bound_file_rejects_actual_foreign_descriptor_before_read_or_write(
    native_file_binding, tmp_path, monkeypatch, operation,
):
    binding = native_file_binding
    foreign = tmp_path / "foreign-state.json"
    foreign.write_bytes(b"original")
    foreign.chmod(0o600)
    opening, candidates = os.open, []

    def opened(name, flags, *args, **kwargs):
        if kwargs.get("dir_fd") != binding.parent_descriptor:
            return opening(name, flags, *args, **kwargs)
        if flags & os.O_CREAT:
            os.close(opening(name, flags, *args, **kwargs))
        descriptor = opening(foreign, os.O_RDWR)
        candidates.append(descriptor)
        return descriptor

    monkeypatch.setattr(files.os, "open", opened)
    with pytest.raises(files.DurableFileError):
        if operation == "read":
            files.read_regular_file(binding.path, file_binding=binding)
        else:
            files.atomic_write_durable(binding.path, b"must-not-write", file_binding=binding)
    assert candidates and binding.path.read_bytes() == foreign.read_bytes() == b"original"
    for descriptor in candidates:
        with pytest.raises(OSError):
            os.fstat(descriptor)
    binding.require_current(binding.path)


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
        def replace(*args, **kwargs):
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
    monkeypatch.setattr(files.os, "unlink", fail)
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

    def replace(*args, **kwargs):
        native(*args, **kwargs)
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


@LINUX
@pytest.mark.parametrize("restricted", [False, True])
@pytest.mark.parametrize("foreign_bytes", [b"foreign", b"original"])
def test_read_refuses_actual_foreign_candidate_after_root_restoration(
    tmp_path, monkeypatch, restricted, foreign_bytes,
):
    owner, foreign, displaced = (tmp_path / name for name in ("owner", "foreign", "displaced"))
    owner.mkdir()
    foreign.mkdir()
    target, other = owner / "state.json", foreign / "state.json"
    target.write_bytes(b"original")
    other.write_bytes(foreign_bytes)
    native_open = files.os.open
    candidates = []

    def opened(path, *args, **kwargs):
        if path != target:
            return native_open(path, *args, **kwargs)
        owner.rename(displaced)
        foreign.rename(owner)
        try:
            descriptor = native_open(path, *args, **kwargs)
            candidates.append(descriptor)
        finally:
            owner.rename(foreign)
            displaced.rename(owner)
        return descriptor

    monkeypatch.setattr(files.os, "open", opened)
    options = {"expected_uid": os.getuid(), "forbidden_write_bits": 0o022} if restricted else {}
    with pytest.raises(files.DurableFileError):
        files.read_regular_file(target, **options)
    assert target.read_bytes() == b"original" and other.read_bytes() == foreign_bytes
    for descriptor in candidates:
        with pytest.raises(OSError):
            os.fstat(descriptor)


@LINUX
def test_write_refuses_foreign_parent_descriptor_even_after_root_restoration(tmp_path, monkeypatch):
    owner, foreign, displaced = (tmp_path / name for name in ("owner", "foreign", "displaced"))
    owner.mkdir()
    foreign.mkdir()
    target = owner / "state.json"
    target.write_bytes(b"previous")
    native_open, native_fsync = files.os.open, files.os.fsync
    directory_flushes = []

    def opened(path, *args, **kwargs):
        if path != owner:
            return native_open(path, *args, **kwargs)
        owner.rename(displaced)
        foreign.rename(owner)
        try:
            descriptor = native_open(path, *args, **kwargs)
        finally:
            owner.rename(foreign)
            displaced.rename(owner)
        return descriptor

    def flushed(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            directory_flushes.append(os.fstat(descriptor).st_ino)
        native_fsync(descriptor)

    monkeypatch.setattr(files.os, "open", opened)
    monkeypatch.setattr(files.os, "fsync", flushed)
    with pytest.raises(files.DurableFileError):
        files.atomic_write_durable(target, b"current")
    assert directory_flushes == []
    assert target.read_bytes() in (b"previous", b"current")
    assert list(foreign.iterdir()) == []


@LINUX
def test_identical_bytes_cannot_credit_native_rename_into_a_foreign_destination(tmp_path, monkeypatch):
    owner, foreign = tmp_path / "owner", tmp_path / "foreign"
    owner.mkdir()
    foreign.mkdir()
    target, other = owner / "state.json", foreign / "state.json"
    target.write_bytes(b"current")
    original_inode = target.stat().st_ino
    native_replace = files.os.replace

    def replaced(source, destination, **kwargs):
        native_replace(source, other, **kwargs)

    monkeypatch.setattr(files.os, "replace", replaced)
    with pytest.raises(files.DurableFileError):
        files.atomic_write_durable(target, b"current")
    assert target.stat().st_ino == original_inode and target.read_bytes() == b"current"
    assert other.read_bytes() == b"current" and other.stat().st_ino != original_inode
    assert list(owner.iterdir()) == [target]


@LINUX
def test_failed_flush_never_deletes_a_replacement_at_the_staging_name(tmp_path, monkeypatch):
    target, retained = tmp_path / "state.json", tmp_path / "retained-staging"
    target.write_bytes(b"previous")
    staging = []

    def flushed(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            pytest.fail("A failed file flush must not reach the directory flush")
        path = next(tmp_path.glob(".state.json.*.tmp"))
        staging.append(path)
        path.rename(retained)
        path.write_bytes(b"unknown replacement")
        raise OSError("synthetic file flush failure")

    monkeypatch.setattr(files.os, "fsync", flushed)
    with pytest.raises(files.DurableFileError, match="reconciliation"):
        files.atomic_write_durable(target, b"current")
    assert target.read_bytes() == b"previous" and retained.read_bytes() == b"current"
    assert staging[0].read_bytes() == b"unknown replacement"


@LINUX
def test_native_rename_stays_on_its_retained_parent_during_restored_root_swap(tmp_path, monkeypatch):
    owner, foreign, displaced = (tmp_path / name for name in ("owner", "foreign", "displaced"))
    owner.mkdir()
    foreign.mkdir()
    target, other = owner / "state.json", foreign / "state.json"
    target.write_bytes(b"previous")
    other.write_bytes(b"unknown history")
    native_replace = files.os.replace

    def replaced(*args, **kwargs):
        owner.rename(displaced)
        foreign.rename(owner)
        try:
            native_replace(*args, **kwargs)
        finally:
            owner.rename(foreign)
            displaced.rename(owner)

    monkeypatch.setattr(files.os, "replace", replaced)
    assert files.atomic_write_durable(target, b"current") == hashlib.sha256(b"current").hexdigest()
    assert target.read_bytes() == b"current" and other.read_bytes() == b"unknown history"
    assert list(owner.iterdir()) == [target]


@LINUX
def test_native_staging_cleanup_cannot_follow_a_restored_foreign_root(tmp_path, monkeypatch):
    owner, foreign, displaced = (tmp_path / name for name in ("owner", "foreign", "displaced"))
    owner.mkdir()
    foreign.mkdir()
    target = owner / "state.json"
    target.write_bytes(b"previous")
    native_unlink = files.os.unlink
    unknown = []

    def flushed(descriptor):
        raise OSError("synthetic file flush failure")

    def removed(path, *args, **kwargs):
        other = foreign / files.Path(path).name
        other.write_bytes(b"unknown history")
        unknown.append(other)
        owner.rename(displaced)
        foreign.rename(owner)
        try:
            native_unlink(path, *args, **kwargs)
        finally:
            owner.rename(foreign)
            displaced.rename(owner)

    with monkeypatch.context() as scoped:
        scoped.setattr(files.os, "fsync", flushed)
        scoped.setattr(files.os, "unlink", removed)
        with pytest.raises(files.DurableFileError):
            files.atomic_write_durable(target, b"current")
    assert target.read_bytes() == b"previous" and unknown[0].read_bytes() == b"unknown history"
    assert list(owner.iterdir()) == [target]
