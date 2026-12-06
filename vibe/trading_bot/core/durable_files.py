"""Restricted, read-back-verified file persistence for Linux lifecycle evidence."""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from pathlib import Path


class DurableFileError(RuntimeError):
    """A file cannot be claimed as durable; errors never include its contents."""


def read_regular_file(
    path: Path, maximum_bytes: int = 1048576, *,
    expected_uid: int | None = None, forbidden_write_bits: int = 0,
) -> bytes:
    descriptor = None
    try:
        if path.resolve() != path.absolute() or maximum_bytes <= 0:
            raise DurableFileError("Unaliased bounded state file required")
        # Descriptor and pathname ctime have different Windows semantics.
        named = path.lstat()
        descriptor = os.open(
            path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
            or (metadata.st_dev, metadata.st_ino) != (named.st_dev, named.st_ino)
            or metadata.st_size > maximum_bytes
            or (expected_uid is not None and metadata.st_uid != expected_uid)
            or stat.S_IMODE(metadata.st_mode) & forbidden_write_bits
        ):
            raise DurableFileError("State file is not a bounded regular file")
        with os.fdopen(descriptor, "rb") as handle:
            descriptor = None
            data = handle.read(maximum_bytes + 1)
            finished = os.fstat(handle.fileno())
            current = path.lstat()
            if (
                (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino)
                or (finished.st_dev, finished.st_ino) != (metadata.st_dev, metadata.st_ino)
                or not stat.S_ISREG(finished.st_mode) or finished.st_nlink != 1
                or current.st_nlink != 1
                or (expected_uid is not None and finished.st_uid != expected_uid)
                or stat.S_IMODE(finished.st_mode) & forbidden_write_bits
                or path.resolve() != path.absolute()
                or (finished.st_size, finished.st_mtime_ns, finished.st_ctime_ns)
                != (metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns)
                or (current.st_size, current.st_mtime_ns, current.st_ctime_ns)
                != (named.st_size, named.st_mtime_ns, named.st_ctime_ns)
            ):
                raise DurableFileError("State file changed during readback")
        if len(data) > maximum_bytes:
            raise DurableFileError("State file exceeds its bounded schema")
        return data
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


def atomic_write_durable(path: Path, data: bytes) -> str:
    """Flush the file and rename directory, then verify the exact restricted bytes."""
    temporary = None
    directory_descriptor = None
    parent_identity = None
    staging_identity = None
    try:
        if (
            not isinstance(data, bytes) or len(data) > 1048576
            or not path.parent.is_dir() or path.resolve() != path.absolute()
        ):
            raise DurableFileError("Existing unaliased durable-state directory required")
        parent = path.parent.lstat()
        parent_identity = parent.st_dev, parent.st_ino
        directory_descriptor = os.open(
            path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0),
        )
        _require_directory(path.parent, directory_descriptor, parent_identity)
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temporary = Path(handle.name)
            staging = os.fstat(handle.fileno())
            staging_identity = staging.st_dev, staging.st_ino
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _require_directory(path.parent, directory_descriptor, parent_identity)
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
        readback = read_regular_file(path)
        finished = path.lstat()
        if readback != data or (
            finished.st_dev, finished.st_ino, finished.st_size, finished.st_mtime_ns, finished.st_ctime_ns,
        ) != (
            written.st_dev, written.st_ino, written.st_size, written.st_mtime_ns, written.st_ctime_ns,
        ):
            raise DurableFileError("Durable-state readback disagrees with its write")
        _require_directory(path.parent, directory_descriptor, parent_identity)
        return hashlib.sha256(data).hexdigest()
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
            if directory_descriptor is not None:
                os.close(directory_descriptor)
