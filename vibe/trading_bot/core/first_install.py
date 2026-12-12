"""Explicit one-use genesis authority, distinct from authenticated recovery."""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, digest, verify_owner
from vibe.trading_bot.core.durable_files import _require_directory, read_regular_file

INTENT = "first-install-intent.json"
STARTED = "genesis-started.json"
COMMITTED = "genesis-committed.json"


def validate_first_install(authorization: dict, policy: dict, owner: dict, identity: Identity, now) -> None:
    verify_owner(owner, identity, now)
    if (
        not isinstance(authorization, dict)
        or set(authorization) != {
            "schema", "history_boundary", "lineage_id", "data_root", "account_id",
            "dashboard_account_id", "client_id", "policy_sha", "owner_generation",
            "session", "grant_id",
        }
        or type(authorization["schema"]) is not int or authorization["schema"] != 1
        or authorization["history_boundary"] != "new_history_no_oracle_import"
        or not isinstance(authorization["lineage_id"], str)
        or re.fullmatch("[0-9a-f]{32}", authorization["lineage_id"]) is None
        or not isinstance(authorization["data_root"], str)
        or not PurePosixPath(authorization["data_root"]).is_absolute()
        or authorization["data_root"] == "/"
        or str(PurePosixPath(authorization["data_root"])) != authorization["data_root"]
        or ".." in PurePosixPath(authorization["data_root"]).parts
        or any(
            not isinstance(authorization[key], str) or not authorization[key]
            or any(character in authorization[key] for character in "\r\n\x00")
            for key in ("account_id", "dashboard_account_id")
        )
        or type(authorization["client_id"]) is not int or authorization["client_id"] != 201
        or authorization["policy_sha"] != digest(policy)
        or type(authorization["owner_generation"]) is not int
        or authorization["owner_generation"] != identity.owner_generation
        or authorization["session"] != identity.session
        or authorization["grant_id"] != owner["admission"]["grant_id"]
        or owner["admission"]["mode"] != "operator_session" or owner["armed"] is not False
        or owner.get("first_install") != authorization
        or owner.get("recovery") is not None or owner.get("gateway_sha") != digest({})
    ):
        raise LifecycleBlocked("Explicit reviewed new-history first-install authority is missing or conflicting")


def create_once(path: Path, raw: bytes, *, parent_descriptor: int | None = None) -> None:
    """Durably claim a name before any initialization; never replace even a partial write."""
    if path.resolve() != path.absolute():
        raise LifecycleBlocked("Genesis requires an unaliased persistent path")
    directory = (
        os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        if parent_descriptor is None else parent_descriptor
    )
    try:
        parent = os.fstat(directory)
        identity = parent.st_dev, parent.st_ino
        _require_directory(path.parent, directory, identity)
        descriptor = os.open(
            path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600, dir_fd=directory,
        )
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(directory)
        _require_directory(path.parent, directory, identity)
        if read_regular_file(path, max(1, len(raw)), expected_uid=os.getuid(), forbidden_write_bits=0o077) != raw:
            raise LifecycleBlocked("Genesis exclusive creation failed durable readback")
    finally:
        if parent_descriptor is None:
            os.close(directory)
