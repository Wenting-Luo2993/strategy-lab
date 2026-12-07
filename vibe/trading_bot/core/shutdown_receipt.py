"""An expiring recorded safe-stop chain, never a fresh post-disconnect observation."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Callable
from dataclasses import asdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, aware, verify_owner
from vibe.trading_bot.core.recovery_sets import SET_NAME

MAX_RECEIPT_BYTES = 1048576


def strict_document(raw: bytes) -> dict:
    def unique(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise LifecycleBlocked("Duplicate shutdown evidence key")
            result[name] = value
        return result

    def invalid(value):
        raise LifecycleBlocked("Nonfinite shutdown evidence")

    try:
        if len(raw) > MAX_RECEIPT_BYTES:
            raise LifecycleBlocked("Shutdown evidence exceeds its bound")
        document = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
        if not isinstance(document, dict):
            raise LifecycleBlocked("Shutdown evidence must be an object")
        return document
    except (ValueError, TypeError, UnicodeError):
        raise LifecycleBlocked("Malformed shutdown evidence") from None


def verify_application_stop(document: dict, identity: Identity, started: datetime, finished: datetime) -> None:
    from vibe.trading_bot.core.recovery_sets import CHECKPOINT_NAME

    try:
        if (
            set(document) != {
                "schema", "identity", "checkpoint", "recorded_at", "broker", "fence",
                "databases", "publication", "sources",
            }
            or type(document["schema"]) is not int or document["schema"] != 1
            or Identity(**document["identity"]) != identity or document["fence"] != "closed"
            or not isinstance(document["databases"], dict) or len(document["databases"]) != 7
            or set(document["sources"]) != {
                "reports", "runtime", "health", "orders", "providers", "cache", "bars",
                "indicators", "logging", "risk", "sdk", "publisher",
            }
            or any(
                status != "joined" and not (name == "health" and status == "not_started")
                for name, status in document["sources"].items()
            )
            or CHECKPOINT_NAME.fullmatch(document["checkpoint"]["manifest"]) is None
            or not re.fullmatch("[0-9a-f]{64}", document["checkpoint"]["sha256"])
            or document["broker"]["flat_and_settled"] is not True
        ):
            raise LifecycleBlocked("Application stop evidence is incomplete or conflicts with identity")
        broker = document["broker"]
        observed = aware(datetime.fromisoformat(broker["observed_at"]))
        closed = aware(datetime.fromisoformat(broker["closed_at"]))
        recorded = aware(datetime.fromisoformat(document["recorded_at"]))
        if (
            not aware(started) <= observed <= closed <= recorded <= aware(finished)
            or not 0 <= (closed - observed).total_seconds() <= 5
            or not re.fullmatch("[0-9a-f]{64}", broker["journal_sha"])
            or any(type(broker[key]) is not int or broker[key] < 0 for key in ("connection_generation", "event_sequence"))
        ):
            raise LifecycleBlocked("Recorded pre-disconnect broker boundary is stale or invalid")
        for group in (
            document["publication"]["classifications"],
            document["publication"]["supplied_sources"]["classifications"],
        ):
            if any(type(count) is not int or count < 0 for count in group.values()):
                raise LifecycleBlocked("Publication evidence counts are invalid")
        if any(document["publication"]["classifications"].get(key, 0) for key in (
            "publishing", "dead_letter", "published_unverified", "superseded_unverified",
        )) or any(
            count and key not in {"applied_upsert", "applied_delete", "applied_noop", "pending", "failed"}
            for key, count in document["publication"]["supplied_sources"]["classifications"].items()
        ):
            raise LifecycleBlocked("Publication history is unresolved, not delivered or replayable")
    except (KeyError, TypeError, ValueError, AttributeError):
        raise LifecycleBlocked("Malformed application stop evidence") from None


def verify_receipt(document: dict, identity: Identity, owner: dict, now: datetime) -> None:
    try:
        verify_owner(owner, identity, now)
        if (
            set(document) != {
                "schema", "identity", "nonce", "issued_at", "expires_at", "application_sha",
                "backup", "bot_stopped_at", "gateway_stopped_at", "fence", "completed_by",
            }
            or type(document["schema"]) is not int or document["schema"] != 1
            or Identity(**document["identity"]) != identity or document["fence"] != "closed"
            or not re.fullmatch("[0-9a-f]{32}", document["nonce"])
            or not re.fullmatch("[0-9a-f]{64}", document["application_sha"])
            or set(document["backup"]) != {"manifest", "sha256"}
            or SET_NAME.fullmatch(document["backup"]["manifest"]) is None
            or document["backup"]["manifest"].split("/")[1] != identity.session
            or not re.fullmatch("[0-9a-f]{64}", document["backup"]["sha256"])
        ):
            raise LifecycleBlocked("Receipt does not attest this exact stopped session")
        bot = aware(datetime.fromisoformat(document["bot_stopped_at"]))
        gateway = aware(datetime.fromisoformat(document["gateway_stopped_at"]))
        issued = aware(datetime.fromisoformat(document["issued_at"]))
        expires = aware(datetime.fromisoformat(document["expires_at"]))
        deadline = aware(datetime.fromisoformat(document["completed_by"]))
        if (
            not bot <= gateway <= issued <= aware(now) < min(expires, deadline)
            or expires - issued != timedelta(minutes=5)
        ):
            raise LifecycleBlocked("Receipt expired or stop/issue clock order is invalid")
    except (KeyError, TypeError, ValueError, AttributeError):
        raise LifecycleBlocked("Malformed shutdown receipt") from None


class AzureStopReceipts:
    """VM writes receipts; controller consumes once in control under its owner lease."""

    def __init__(self, storage_name: str):
        from azure.storage.blob import ContainerClient
        from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity

        if not re.fullmatch("[a-z0-9]{3,24}", storage_name):
            raise LifecycleBlocked("Reviewed receipt storage required")
        self.receipts = ContainerClient(
            account_url=f"https://{storage_name}.blob.core.windows.net", container_name="receipts",
            credential=StorageManagedIdentity(), retry_total=0, connection_timeout=5, read_timeout=10,
            logging_enable=False, use_env_settings=False,
        )

    def publish(self, document: dict) -> str:
        from azure.core.exceptions import AzureError

        name = f"{document['identity']['session']}/{document['nonce']}.json"
        body = json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        try:
            blob = self.receipts.get_blob_client(name)
            blob.upload_blob(body, overwrite=False, timeout=10)
            if blob.download_blob(offset=0, length=MAX_RECEIPT_BYTES + 1, timeout=10).readall() != body:
                raise LifecycleBlocked("Receipt failed exact authenticated readback")
        except AzureError:
            raise LifecycleBlocked("Authenticated receipt publication failed") from None
        return name

    def close(self):
        self.receipts.close()

    def read(self, name: str) -> dict:
        from azure.core.exceptions import AzureError

        if re.fullmatch(r"\d{4}-\d{2}-\d{2}/[0-9a-f]{32}\.json", name) is None:
            raise LifecycleBlocked("Exact receipt object name required")
        try:
            document = strict_document(self.receipts.get_blob_client(name).download_blob(
                offset=0, length=MAX_RECEIPT_BYTES + 1, timeout=10,
            ).readall())
        except AzureError:
            raise LifecycleBlocked("Authenticated receipt read failed") from None
        if name != f"{document['identity']['session']}/{document['nonce']}.json":
            raise LifecycleBlocked("Receipt object and identity conflict")
        return document


@contextmanager
def claim_receipt(
    control, receipts, name: str, identity: Identity, now: datetime,
    confirm_stopped: Callable[[dict], bool],
    *, lease_acquired: Callable[[Callable], None] | None = None,
):
    """Persist a single-use claim while holding the actual owner lease.

    The caller must still reconcile ARM, maintain ownership through deallocation
    and record its outcome. This helper does not request deallocation.
    """
    from azure.core.exceptions import AzureError, ResourceExistsError

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}/[0-9a-f]{32}\.json", name) is None:
        raise LifecycleBlocked("Exact receipt object name required")
    try:
        owner_blob = control.get_blob_client("owner.json")
        with owner_blob.acquire_lease(lease_duration=60, timeout=10) as lease:
            owner = strict_document(owner_blob.download_blob(lease=lease, timeout=10).readall())
            owner["observed_at"] = datetime.now(timezone.utc).isoformat()
            document = strict_document(receipts.get_blob_client(name).download_blob(timeout=10).readall())
            checked_at = datetime.now(timezone.utc)
            if checked_at < aware(now):
                raise LifecycleBlocked("Receipt claim clock retreated")
            verify_receipt(document, identity, owner, checked_at)
            if name != f"{identity.session}/{document['nonce']}.json":
                raise LifecycleBlocked("Receipt object and embedded nonce conflict")
            claim = {
                "identity": asdict(identity), "receipt_sha": hashlib.sha256(
                    json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest(),
                "claimed_at": checked_at.isoformat(),
            }
            control.get_blob_client(f"claims/{document['nonce']}.json").upload_blob(
                json.dumps(claim, sort_keys=True).encode(), overwrite=False, timeout=10,
            )
            def keepalive(*, in_flight=False):
                """Maintain the original lease without recursively contacting the guest."""
                lease.renew(timeout=10)
                current = strict_document(owner_blob.download_blob(lease=lease, timeout=10).readall())
                current["observed_at"] = datetime.now(timezone.utc).isoformat()
                if in_flight:
                    verify_owner(current, identity, datetime.now(timezone.utc))
                else:
                    verify_receipt(document, identity, current, datetime.now(timezone.utc))

            if lease_acquired is not None:
                lease_acquired(keepalive)

            def renew(*, in_flight=False):
                """After transmission this renews tracking ownership, not new ARM authority."""
                keepalive(in_flight=in_flight)
                if not in_flight:
                    if confirm_stopped(document) is not True:
                        raise LifecycleBlocked("Fresh actual guest stop confirmation is required before ARM")
                    keepalive()

            renew()
            # A deallocating guest cannot answer a new Run Command. Tracking
            # renewals after the sole transmission cannot authorize another one.
            yield document, renew
    except ResourceExistsError:
        raise LifecycleBlocked("Shutdown receipt was already claimed; reconcile the existing ARM attempt") from None
    except AzureError:
        raise LifecycleBlocked("Authenticated receipt claim failed; no deallocation authority") from None
