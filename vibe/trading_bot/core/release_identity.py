"""Baked image-source evidence, never an image digest or admission authorization."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from vibe.trading_bot.core.durable_files import (
    DurableFileError, atomic_write_durable, read_regular_file,
)

IMAGE_METADATA_PATH = Path(__file__).resolve().parents[3] / "image-release.json"


class ReleaseIdentityError(RuntimeError):
    """An immutable expected source revision cannot be established."""


def _revision(value: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value) is None:
        raise ReleaseIdentityError("A complete immutable source revision is required")
    return value


@dataclass(frozen=True)
class ImageRelease:
    release_sha: str
    built_at: datetime


def write_image_metadata(path: Path, revision: str, built_at: datetime) -> None:
    """Build-only operation; unverified legacy builds remain explicitly unverified."""
    if built_at.tzinfo is None or built_at.utcoffset() is None:
        raise ReleaseIdentityError("Image build time must be timezone-aware")
    source = None if revision == "unverified" else _revision(revision)
    body = json.dumps({
        "schema": 1, "release_sha": source,
        "built_at": built_at.astimezone(timezone.utc).isoformat(),
    }, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    try:
        atomic_write_durable(path, body)
        path.chmod(0o444)
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except (OSError, DurableFileError):
        raise ReleaseIdentityError("Image release metadata could not be baked") from None


def require_image_release(expected_sha: str, path: Path = IMAGE_METADATA_PATH) -> ImageRelease:
    """Require the root-owned read-only image artifact, not an environment override."""
    expected_sha = _revision(expected_sha)

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ReleaseIdentityError("Duplicate image release metadata key")
            result[key] = value
        return result

    try:
        body = read_regular_file(
            path, maximum_bytes=4096, expected_uid=0, forbidden_write_bits=0o222,
        )
        document = json.loads(body, object_pairs_hook=unique)
        if (
            not isinstance(document, dict)
            or set(document) != {"schema", "release_sha", "built_at"}
            or type(document["schema"]) is not int or document["schema"] != 1
            or _revision(document["release_sha"]) != expected_sha
        ):
            raise ReleaseIdentityError("Baked image source revision conflicts with the expected release")
        built_at = datetime.fromisoformat(document["built_at"])
        if built_at.tzinfo is None or built_at.utcoffset() != timezone.utc.utcoffset(built_at):
            raise ReleaseIdentityError("Baked image build time must be UTC")
    except (DurableFileError, ValueError, TypeError, KeyError):
        raise ReleaseIdentityError("Verified baked image release metadata is unavailable") from None
    return ImageRelease(expected_sha, built_at)


def main() -> int:
    parser = argparse.ArgumentParser(description="Bake non-secret source metadata during image construction")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        write_image_metadata(args.output, args.revision, datetime.now(timezone.utc))
    except ReleaseIdentityError:
        print("Image release metadata validation failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
