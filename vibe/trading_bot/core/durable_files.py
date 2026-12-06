"""Restricted, read-back-verified file persistence for Linux lifecycle evidence."""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


class DurableFileError(RuntimeError):
    """A file cannot be claimed as durable; errors never include its contents."""


def _signature(row: os.stat_result) -> tuple[int, int, int, int, int]:
    return row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns


@dataclass(frozen=True)
class DurableFileReadback:
    data: bytes
    signature: tuple[int, int, int, int, int]

    @property
    def content_sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclass(frozen=True)
class DurableFileBinding:
    """Borrow original native root/parent handles; the runtime retains their lifetime."""

    path: Path
    root: Path
    root_descriptor: int
    root_identity: tuple[int, int]
    parent_descriptor: int
    parent_identity: tuple[int, int]
    initial_signature: tuple[int, int, int, int, int] | None
    expected_uid: int

    def require_current(self, path: Path) -> None:
        if (
            os.name != "posix" or path.absolute() != self.path
            or self.path.parent.parent != self.root
            or self.path.resolve() != self.path
        ):
            raise DurableFileError("Unsupported native durable-file binding")
        _require_directory(self.root, self.root_descriptor, self.root_identity)
        _require_directory(self.path.parent, self.parent_descriptor, self.parent_identity)
        named_parent = os.stat(
            self.path.parent.name, dir_fd=self.root_descriptor, follow_symlinks=False,
        )
        if (
            (named_parent.st_dev, named_parent.st_ino) != self.parent_identity
            or named_parent.st_dev != self.root_identity[0]
            or any(
                row.st_uid != self.expected_uid or stat.S_IMODE(row.st_mode) & 0o022
                for row in (os.fstat(self.root_descriptor), os.fstat(self.parent_descriptor))
            )
        ):
            raise DurableFileError("Durable-file parent is outside its original restricted root")


def read_regular_file(
    path: Path, maximum_bytes: int = 1048576, *,
    expected_uid: int | None = None, forbidden_write_bits: int = 0,
    file_binding: DurableFileBinding | None = None, initial: bool = False,
) -> bytes:
    return read_regular_file_evidence(
        path, maximum_bytes, expected_uid=expected_uid, forbidden_write_bits=forbidden_write_bits,
        file_binding=file_binding, initial=initial,
    ).data


def read_regular_file_evidence(
    path: Path, maximum_bytes: int = 1048576, *,
    expected_uid: int | None = None, forbidden_write_bits: int = 0,
    file_binding: DurableFileBinding | None = None, initial: bool = False,
) -> DurableFileReadback:
    descriptor = None
    try:
        if path.resolve() != path.absolute() or maximum_bytes <= 0:
            raise DurableFileError("Unaliased bounded state file required")
        # Descriptor and pathname ctime have different Windows semantics.
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        if file_binding is None:
            if initial:
                raise DurableFileError("Initial recovery evidence requires its native file binding")
            named = path.lstat()
            descriptor = os.open(path, flags)
        else:
            if type(file_binding) is not DurableFileBinding:
                raise DurableFileError("Unsupported native durable-file binding")
            file_binding.require_current(path)
            if initial and file_binding.initial_signature is None:
                raise DurableFileError("Initial recovery evidence requires its verified file signature")
            named = os.stat(path.name, dir_fd=file_binding.parent_descriptor, follow_symlinks=False)
            descriptor = os.open(path.name, flags, dir_fd=file_binding.parent_descriptor)
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
            or (metadata.st_dev, metadata.st_ino) != (named.st_dev, named.st_ino)
            or metadata.st_size > maximum_bytes
            or (expected_uid is not None and metadata.st_uid != expected_uid)
            or stat.S_IMODE(metadata.st_mode) & forbidden_write_bits
            or (file_binding is not None and (
                metadata.st_uid != file_binding.expected_uid
                or (initial and _signature(metadata) != file_binding.initial_signature)
            ))
        ):
            raise DurableFileError("State file is not a bounded regular file")
        with os.fdopen(descriptor, "rb") as handle:
            descriptor = None
            data = handle.read(maximum_bytes + 1)
            finished = os.fstat(handle.fileno())
            current = (
                path.lstat() if file_binding is None else os.stat(
                    path.name, dir_fd=file_binding.parent_descriptor, follow_symlinks=False,
                )
            )
            if (
                (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino)
                or (finished.st_dev, finished.st_ino) != (metadata.st_dev, metadata.st_ino)
                or not stat.S_ISREG(finished.st_mode) or finished.st_nlink != 1
                or current.st_nlink != 1
                or (expected_uid is not None and finished.st_uid != expected_uid)
                or stat.S_IMODE(finished.st_mode) & forbidden_write_bits
                or (file_binding is not None and finished.st_uid != file_binding.expected_uid)
                or path.resolve() != path.absolute()
                or (finished.st_size, finished.st_mtime_ns, finished.st_ctime_ns)
                != (metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns)
                or (current.st_size, current.st_mtime_ns, current.st_ctime_ns)
                != (named.st_size, named.st_mtime_ns, named.st_ctime_ns)
            ):
                raise DurableFileError("State file changed during readback")
            if file_binding is not None:
                file_binding.require_current(path)
        if len(data) > maximum_bytes:
            raise DurableFileError("State file exceeds its bounded schema")
        return DurableFileReadback(data, _signature(metadata))
    except DurableFileError:
        raise
    except (OSError, RuntimeError):
        raise DurableFileError("State file is unavailable") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _require_directory(path: Path, descriptor: int, identity: tuple[int, int]) -> None:
    current, opened = path.lstat(), os.fstat(descriptor)
    if (
        not stat.S_ISDIR(current.st_mode) or not stat.S_ISDIR(opened.st_mode)
        or (current.st_dev, current.st_ino) != identity
        or (opened.st_dev, opened.st_ino) != identity
        or path.resolve() != path.absolute()
    ):
        raise DurableFileError("Durable-state parent authority changed")


def atomic_write_durable(
    path: Path, data: bytes, *, file_binding: DurableFileBinding | None = None,
) -> str:
    """Flush the file and rename directory, then verify the exact restricted bytes."""
    return atomic_write_durable_evidence(path, data, file_binding=file_binding).content_sha256


def atomic_write_durable_evidence(
    path: Path, data: bytes, *, file_binding: DurableFileBinding | None = None,
) -> DurableFileReadback:
    temporary = None
    directory_descriptor = None
    parent_identity = None
    staging_identity = None
    owns_directory = file_binding is None
    try:
        if (
            not isinstance(data, bytes) or len(data) > 1048576
            or not path.parent.is_dir() or path.resolve() != path.absolute()
        ):
            raise DurableFileError("Existing unaliased durable-state directory required")
        if file_binding is None:
            parent = path.parent.lstat()
            parent_identity = parent.st_dev, parent.st_ino
            directory_descriptor = os.open(
                path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0),
            )
        else:
            if type(file_binding) is not DurableFileBinding:
                raise DurableFileError("Unsupported native durable-file binding")
            file_binding.require_current(path)
            parent_identity = file_binding.parent_identity
            directory_descriptor = file_binding.parent_descriptor
        _require_directory(path.parent, directory_descriptor, parent_identity)
        if file_binding is None:
            staging_handle = tempfile.NamedTemporaryFile(
                mode="wb", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False,
            )
            temporary = Path(staging_handle.name)
        else:
            temporary = path.parent / f".{path.name}.{uuid4().hex}.tmp"
            stage_descriptor = os.open(
                temporary.name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600, dir_fd=directory_descriptor,
            )
            try:
                staging_handle = os.fdopen(stage_descriptor, "wb")
            except BaseException:
                os.close(stage_descriptor)
                raise
        with staging_handle as handle:
            staging = os.fstat(handle.fileno())
            staging_identity = staging.st_dev, staging.st_ino
            if file_binding is not None:
                named_stage = os.stat(
                    temporary.name, dir_fd=directory_descriptor, follow_symlinks=False,
                )
                if (
                    not stat.S_ISREG(staging.st_mode) or staging.st_nlink != 1
                    or staging.st_uid != file_binding.expected_uid
                    or stat.S_IMODE(staging.st_mode) != 0o600
                    or (named_stage.st_dev, named_stage.st_ino) != staging_identity
                ):
                    raise DurableFileError("Durable-state staging lost its original directory authority")
                file_binding.require_current(path)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            finished_stage = os.fstat(handle.fileno())
        _require_directory(path.parent, directory_descriptor, parent_identity)
        if file_binding is not None:
            file_binding.require_current(path)
            named_stage = os.stat(
                temporary.name, dir_fd=directory_descriptor, follow_symlinks=False,
            )
            if (
                _signature(named_stage) != _signature(finished_stage)
                or (named_stage.st_dev, named_stage.st_ino) != staging_identity
                or not stat.S_ISREG(named_stage.st_mode) or named_stage.st_nlink != 1
                or named_stage.st_uid != file_binding.expected_uid
                or stat.S_IMODE(named_stage.st_mode) != 0o600
            ):
                raise DurableFileError("Durable-state staging changed before its native rename")
        os.replace(
            temporary.name, path.name,
            src_dir_fd=directory_descriptor, dst_dir_fd=directory_descriptor,
        )
        temporary = None
        written = path.lstat()
        if (
            (written.st_dev, written.st_ino) != staging_identity
            or not stat.S_ISREG(written.st_mode) or written.st_nlink != 1
            or stat.S_IMODE(written.st_mode) != 0o600
        ):
            raise DurableFileError("Durable-state rename did not retain its staged file")
        _require_directory(path.parent, directory_descriptor, parent_identity)
        os.fsync(directory_descriptor)
        readback = (
            read_regular_file(path) if file_binding is None
            else read_regular_file(path, file_binding=file_binding)
        )
        finished = path.lstat()
        if readback != data or (
            finished.st_dev, finished.st_ino, finished.st_size, finished.st_mtime_ns, finished.st_ctime_ns,
        ) != (
            written.st_dev, written.st_ino, written.st_size, written.st_mtime_ns, written.st_ctime_ns,
        ):
            raise DurableFileError("Durable-state readback disagrees with its write")
        _require_directory(path.parent, directory_descriptor, parent_identity)
        return DurableFileReadback(readback, _signature(written))
    except DurableFileError:
        raise
    except (OSError, RuntimeError):
        raise DurableFileError("Durable-state write or flush failed") from None
    finally:
        try:
            if temporary is not None:
                try:
                    if directory_descriptor is None or parent_identity is None or staging_identity is None:
                        raise DurableFileError("Incomplete state staging requires reconciliation")
                    _require_directory(path.parent, directory_descriptor, parent_identity)
                    current = temporary.lstat()
                    if (
                        not stat.S_ISREG(current.st_mode) or current.st_nlink != 1
                        or (current.st_dev, current.st_ino) != staging_identity
                    ):
                        raise DurableFileError("Incomplete state staging requires reconciliation")
                    os.unlink(temporary.name, dir_fd=directory_descriptor)
                except FileNotFoundError:
                    pass
                except (OSError, DurableFileError):
                    raise DurableFileError("Incomplete state staging requires reconciliation") from None
        finally:
            if directory_descriptor is not None and owns_directory:
                os.close(directory_descriptor)
