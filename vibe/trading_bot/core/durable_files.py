"""Restricted, read-back-verified file persistence for Linux lifecycle evidence."""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from pathlib import Path


class DurableFileError(RuntimeError):
    """A file cannot be claimed as durable; errors never include its contents."""


def read_regular_file(path: Path, maximum_bytes: int = 1048576) -> bytes:
    descriptor = None
    try:
        if path.resolve() != path.absolute() or maximum_bytes <= 0:
            raise DurableFileError("Unaliased bounded state file required")
        descriptor = os.open(
            path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
            or metadata.st_size > maximum_bytes
        ):
            raise DurableFileError("State file is not a bounded regular file")
        with os.fdopen(descriptor, "rb") as handle:
            descriptor = None
            data = handle.read(maximum_bytes + 1)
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


def atomic_write_durable(path: Path, data: bytes) -> str:
    """Flush the file and rename directory, then verify the exact restricted bytes."""
    temporary = None
    try:
        if (
            not isinstance(data, bytes) or len(data) > 1048576
            or not path.parent.is_dir() or path.resolve() != path.absolute()
        ):
            raise DurableFileError("Existing unaliased durable-state directory required")
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
        descriptor = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        if read_regular_file(path) != data:
            raise DurableFileError("Durable-state readback disagrees with its write")
        return hashlib.sha256(data).hexdigest()
    except DurableFileError:
        raise
    except (OSError, RuntimeError):
        raise DurableFileError("Durable-state write or flush failed") from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                raise DurableFileError("Incomplete state staging requires reconciliation") from None
