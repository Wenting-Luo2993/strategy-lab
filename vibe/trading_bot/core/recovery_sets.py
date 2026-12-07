"""Immutable private recovery sets; elapsed time never authorizes their deletion."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import uuid
from contextlib import AbstractContextManager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Callable, Protocol

from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, aware

MAX_MANIFEST_BYTES = 1048576
MAX_COMPONENTS = 1024
RETAINED_SESSIONS = 14
SET_NAME = re.compile(r"sets/(\d{4}-\d{2}-\d{2})/([0-9a-f]{32})/manifest\.json")
CHECKPOINT_NAME = re.compile(r"checkpoints/(\d{4}-\d{2}-\d{2})/([0-9a-f]{32})/manifest\.json")


class RecoveryStorage(Protocol):
    """Authenticated operations, without overwriting immutable object names."""

    def create(self, name: str, source: Path) -> None: ...
    def exclusive(self) -> AbstractContextManager: ...
    def maintain_lease(self) -> None: ...
    def read(self, name: str, limit: int) -> bytes: ...
    def verify(self, name: str, size: int, sha256: str) -> bool: ...
    def list_names(self, prefix: str) -> list[str]: ...
    def delete(self, name: str, size: int, sha256: str) -> None: ...


def file_digest(path: Path, progress: Callable[[], None]) -> tuple[int, str]:
    sha = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1048576):
            progress()
            size += len(chunk)
            sha.update(chunk)
    return size, sha.hexdigest()


def component_name(name: str) -> str:
    parts = PurePosixPath(name).parts if isinstance(name, str) else ()
    forbidden = {"secrets", "credentials", "runtime", "tws_password"}
    if (
        not parts or len(parts) < 2 or parts[0] not in {"data", "logs", "deployment", "gateway"}
        or len(name) > 512 or "\\" in name or PurePosixPath(name).as_posix() != name
        or any(part in {".", ".."} or part.startswith(".") for part in parts)
        or any(part.lower() in forbidden or part.lower().endswith(".env") for part in parts)
        or any(ord(character) < 32 or ord(character) == 127 for character in name)
    ):
        raise LifecycleBlocked("Recovery component is outside the reviewed non-secret paths")
    return name


def parse_manifest(data: bytes, name: str, *, checkpoint: bool = False) -> dict:
    match = (CHECKPOINT_NAME if checkpoint else SET_NAME).fullmatch(name)
    if match is None or len(data) > MAX_MANIFEST_BYTES:
        raise LifecycleBlocked("Recovery manifest name/size is invalid")

    def unique(pairs):
        document = {}
        for key, value in pairs:
            if key in document:
                raise LifecycleBlocked("Duplicate recovery manifest key")
            document[key] = value
        return document

    def reject_constant(value):
        raise LifecycleBlocked("Nonfinite recovery manifest value")

    try:
        document = json.loads(data, object_pairs_hook=unique, parse_constant=reject_constant)
        if (
            not isinstance(document, dict)
            or set(document) != {"schema", "identity", "created_at", "files"}
            or type(document["schema"]) is not int or document["schema"] != 1
        ):
            raise LifecycleBlocked("Unsupported recovery manifest schema")
        identity_fields = document["identity"]
        if (
            not isinstance(identity_fields, dict)
            or set(identity_fields) != set(Identity.__dataclass_fields__)
            or any(
                type(value) is not (int if key == "owner_generation" else str)
                for key, value in identity_fields.items()
            )
        ):
            raise LifecycleBlocked("Recovery manifest identity field types are invalid")
        identity = Identity(**identity_fields)
        created_at = aware(datetime.fromisoformat(document["created_at"]))
        if identity.session != match[1] or created_at.date().isoformat() < identity.session:
            raise LifecycleBlocked("Recovery set session/creation identity conflicts")
        files = document["files"]
        if not isinstance(files, dict) or not 1 <= len(files) <= MAX_COMPONENTS:
            raise LifecycleBlocked("Recovery set has no bounded complete component list")
        for relative, metadata in files.items():
            component_name(relative)
            if (
                not isinstance(metadata, dict) or set(metadata) != {"size", "sha256"}
                or type(metadata["size"]) is not int or metadata["size"] < 0
                or not isinstance(metadata["sha256"], str)
                or re.fullmatch(r"[0-9a-f]{64}", metadata["sha256"]) is None
            ):
                raise LifecycleBlocked("Recovery component checksum/size is invalid")
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise LifecycleBlocked("Recovery manifest is malformed") from None
    return document


class VerifiedRecoverySets:
    """Caller supplies a complete consistent snapshot, not running database files."""

    def __init__(self, storage: RecoveryStorage, check: Callable[[], None] = lambda: None):
        self.storage, self.check = storage, check

    def commit(
        self, files: dict[str, Path], identity: Identity, created_at: datetime,
    ) -> str:
        with self.storage.exclusive():
            return self._commit(files, identity, created_at)

    def checkpoint(self, files: dict[str, Path], identity: Identity, created_at: datetime) -> str:
        """Provisional bot checkpoint cannot be adopted or pruned as a final recovery set."""
        with self.storage.exclusive():
            return self._commit(files, identity, created_at, checkpoint=True)

    def _commit(
        self, files: dict[str, Path], identity: Identity, created_at: datetime, *, checkpoint: bool = False,
    ) -> str:
        if not 1 <= len(files) <= MAX_COMPONENTS:
            raise LifecycleBlocked("A bounded complete recovery snapshot is required")
        timestamp = aware(created_at)
        prefix = f"{'checkpoints' if checkpoint else 'sets'}/{identity.session}/{uuid.uuid4().hex}/"
        metadata = {}
        # Validate all selected sources before the first upload.
        for relative, path in files.items():
            self.check()
            component_name(relative)
            if path.is_symlink() or not path.is_file() or path.resolve() != path.absolute():
                raise LifecycleBlocked("Recovery snapshot must contain regular nonsymlink files")
            def progress():
                self.check()
                self.storage.maintain_lease()

            size, checksum = file_digest(path, progress)
            metadata[relative] = {"size": size, "sha256": checksum}
        document = {
            "schema": 1, "identity": asdict(identity),
            "created_at": timestamp.isoformat(), "files": metadata,
        }
        body = json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        name = f"{prefix}manifest.json"
        parse_manifest(body, name, checkpoint=checkpoint)
        for relative, path in files.items():
            self.check()
            self.storage.create(prefix + relative, path)
            file_metadata = metadata[relative]
            if self.storage.verify(prefix + relative, **file_metadata) is not True:
                raise LifecycleBlocked("Uploaded recovery component failed complete readback")
            self.check()
        # Only a complete readback-verified set acquires a discoverable manifest.
        with tempfile.TemporaryDirectory(prefix="strategy-lab-recovery-") as staging:
            manifest = Path(staging) / "manifest.json"
            manifest.write_bytes(body)
            self.check()
            self.storage.create(name, manifest)
        if self.storage.read(name, MAX_MANIFEST_BYTES) != body:
            raise LifecycleBlocked("Uploaded recovery manifest failed exact readback")
        self.check()
        return name

    def verify(self, name: str) -> dict:
        self.check()
        document = parse_manifest(self.storage.read(name, MAX_MANIFEST_BYTES), name)
        prefix = name.removesuffix("manifest.json")
        for relative, metadata in document["files"].items():
            self.check()
            if self.storage.verify(prefix + relative, **metadata) is not True:
                raise LifecycleBlocked("Recovery manifest does not reference a complete verified set")
        self.check()
        return document

    def prune(self, successor: str) -> list[str]:
        """Prune only verified superseded sets after verifying the newest successor."""
        with self.storage.exclusive():
            return self._prune(successor)

    def _prune(self, successor: str) -> list[str]:
        newest = self.verify(successor)
        names = self.storage.list_names("sets/")
        if len(names) > 100000 or len(names) != len(set(names)):
            raise LifecycleBlocked("Recovery listing is unbounded or inconsistent")
        manifest_names = [name for name in names if name.endswith("/manifest.json")]
        if successor not in manifest_names:
            raise LifecycleBlocked("Verified successor is missing from fresh recovery inventory")
        documents = {name: self.verify(name) for name in manifest_names}
        ordered = sorted(
            documents,
            key=lambda name: (
                documents[name]["identity"]["session"],
                aware(datetime.fromisoformat(documents[name]["created_at"])),
                name,
            ),
            reverse=True,
        )
        if ordered[0] != successor or documents[successor] != newest:
            raise LifecycleBlocked("Only the complete newest recovery successor authorizes pruning")
        retained = set()
        sessions = set()
        for name in ordered:
            day = documents[name]["identity"]["session"]
            if day not in sessions and len(sessions) < RETAINED_SESSIONS:
                sessions.add(day)
                retained.add(name)
        removed = []
        for name in ordered:
            if name in retained:
                continue
            # A failed deletion can leave orphan components, never an apparently
            # complete manifest pointing at deleted data. Unknown objects are kept.
            body = self.storage.read(name, MAX_MANIFEST_BYTES)
            if parse_manifest(body, name) != documents[name]:
                raise LifecycleBlocked("Recovery inventory changed during verified pruning")
            self.storage.delete(name, len(body), hashlib.sha256(body).hexdigest())
            removed.append(name)
            prefix = name.removesuffix("manifest.json")
            for relative in documents[name]["files"]:
                target = prefix + relative
                self.storage.delete(target, **documents[name]["files"][relative])
                removed.append(target)
        return removed
