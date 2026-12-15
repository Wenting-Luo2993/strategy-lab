"""File-only bounded commissioning evidence and deterministic offline replay."""

import asyncio
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from vibe.common.models.account_evidence import money
from vibe.common.risk.capital_policy import CapitalPolicy
from vibe.common.risk.valuation import FxQuote
from vibe.trading_bot.brokers.account_updates import OwnedAccountUpdates

MAX_CAPTURE_BYTES = 2 * 1024 * 1024
CAPTURE_DIRECTORY = Path("/commission/private")


def private_directory(path: Path) -> None:
    row = path.lstat()
    if (
        path.resolve() != path or not stat.S_ISDIR(row.st_mode)
        or stat.S_IMODE(row.st_mode) != 0o700
        or row.st_uid != os.getuid()
    ):
        raise ValueError("Original owner-only capture directory required")


def write_capture(directory: Path, capture: dict) -> None:
    private_directory(directory)
    body = json.dumps(capture, sort_keys=True, allow_nan=False).encode()
    if len(body) > MAX_CAPTURE_BYTES:
        raise ValueError("Bounded capture size exceeded")
    descriptor = os.open(
        directory / "account-capture.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
    )
    with os.fdopen(descriptor, "wb") as stream:
        row = os.fstat(stream.fileno())
        if not stat.S_ISREG(row.st_mode) or row.st_nlink != 1 or row.st_uid != os.getuid():
            raise ValueError("Original unaliased owner-only capture file required")
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


class CaptureOwner:
    """Attach before the owning connectAsync initial download, without resubscribing."""

    def __init__(self, ib, account_id: str, currency: str):
        self.ib = ib
        self.updates = OwnedAccountUpdates(account_id, currency, 0)
        self.rows = []
        self.generation = 0
        self.original_value = ib.wrapper.updateAccountValue
        self.original_end = ib.wrapper.accountDownloadEnd

    def install(self):
        def value(key, amount, currency, account):
            self.original_value(key, amount, currency, account)
            if len(self.rows) >= 4096:
                self.updates.error = "Bounded account callback limit exceeded"
                return
            now = datetime.now(timezone.utc)
            self.rows.append({
                "key": key, "value": amount, "currency": currency, "account": account,
                "received_at": now.isoformat(),
            })
            self.updates.value(key, amount, currency, account, received_at=now)

        def end(account):
            self.original_end(account)
            self.updates.end(account)

        self.ib.wrapper.updateAccountValue = value
        self.ib.wrapper.accountDownloadEnd = end
        self.ib.disconnectedEvent += self.disconnect

    def disconnect(self):
        self.generation += 1

    def close(self):
        self.ib.wrapper.updateAccountValue = self.original_value
        self.ib.wrapper.accountDownloadEnd = self.original_end
        self.ib.disconnectedEvent -= self.disconnect


async def completed_summary(ib, account_id: str, timeout: float, tags: str) -> list:
    """One owned completed request, cancelled on every exit including timeout."""
    req_id = ib.client.getReqId()
    future = ib.wrapper.startReq(req_id)
    original = ib.wrapper.accountSummary
    rows = []

    def capture(request_id, account, tag, value, currency):
        original(request_id, account, tag, value, currency)
        if request_id == req_id and account == account_id:
            if len(rows) >= 4096:
                if not future.done():
                    future.set_exception(ValueError("Bounded summary callback limit exceeded"))
                return
            rows.append(SimpleNamespace(account=account, tag=tag, value=value, currency=currency))

    ib.wrapper.accountSummary = capture
    try:
        ib.client.reqAccountSummary(req_id, "All", tags)
        await asyncio.wait_for(future, timeout)
        return rows
    finally:
        ib.wrapper.accountSummary = original
        ib.client.cancelAccountSummary(req_id)


async def capture_fx(ib) -> tuple[dict | None, str | None]:
    from ib_insync import Forex

    contracts = await asyncio.wait_for(ib.qualifyContractsAsync(Forex("USDCAD")), 5)
    if len(contracts) != 1 or contracts[0].conId <= 0:
        return None, "fx_contract_unavailable"
    contract = contracts[0]
    changed = asyncio.Event()
    ib.reqMarketDataType(1)
    ticker = ib.reqTickByTickData(contract, "BidAsk")

    def update(_):
        changed.set()

    ticker.updateEvent += update
    try:
        await asyncio.wait_for(changed.wait(), 5)
        tick = ticker.tickByTicks[-1]
        now = datetime.now(timezone.utc)
        quote = FxQuote(
            "USD", "CAD", tick.bidPrice, tick.askPrice, tick.time, now, contract.conId,
            market_data_type=ticker.marketDataType,
        )
        quote.validate(now)
        return quote.to_dict(), None
    finally:
        ticker.updateEvent -= update
        ib.cancelTickByTickData(contract, "BidAsk")


def replay(capture: dict) -> dict:
    """Private result with amounts; callers must never print or publish this object."""
    from vibe.common.models.account_evidence import AccountEvidence

    if (
        capture.get("schema") != 1 or capture.get("generation") != 0
        or capture.get("summary_completed") is not True
        or capture.get("positions") != [] or capture.get("open_orders") != []
    ):
        raise ValueError("Complete original-generation capture required")
    evidence = AccountEvidence.model_validate(capture["account_evidence"])
    owner = OwnedAccountUpdates(
        evidence.account_id, evidence.base_currency, evidence.generation,
        started_at=evidence.download_started_at,
    )
    rows = capture["account_updates"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 4096:
        raise ValueError("Bounded original account callback inventory required")
    for row in rows:
        received_at = datetime.fromisoformat(row["received_at"])
        if received_at > evidence.download_completed_at:
            owner.end(evidence.account_id, completed_at=evidence.download_completed_at)
        owner.value(
            row["key"], row["value"], row["currency"], row["account"],
            received_at=received_at,
        )
    owner.end(evidence.account_id, completed_at=evidence.download_completed_at)
    if owner.snapshot() != evidence:
        raise ValueError("Raw callbacks differ from normalized captured evidence")
    now = datetime.fromisoformat(capture["decision_at"])
    evidence.require_current(capture["account_id"], 0, now)
    fx = FxQuote.from_dict(capture["fx"]) if capture["fx"] else None
    total_rows = [
        row for row in capture["summary"] if row["tag"] == "NetLiquidation"
        and row["account"] == evidence.account_id and row["currency"] in {"BASE", evidence.base_currency}
    ]
    totals = {money(row["value"]) for row in total_rows}
    if len(totals) != 1:
        raise ValueError("Unambiguous scoped native NLV required")
    total = totals.pop()
    if evidence.base_currency == "CAD":
        if fx is None:
            raise ValueError("Causal broker FX required to normalize native CAD total")
        total *= money(fx.rate("CAD", "USD", now))
    result = {}
    for profile in ("account_total", "usd_equity", "cad_equity"):
        try:
            selected = CapitalPolicy(enabled=True, profile=profile).select(
                whole_usd=total, evidence=evidence, account_id=evidence.account_id,
                generation=0, now=now, fx=fx,
            )
            result[profile] = {"selected_usd": str(selected)}
        except ValueError:
            result[profile] = {"refused": True}
    return result


def read_private(path: Path) -> dict:
    if path.resolve() != path:
        raise ValueError("Original absolute private evidence path required")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        before = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or before.st_uid != os.getuid() or stat.S_IMODE(before.st_mode) != 0o600
            or before.st_size > MAX_CAPTURE_BYTES
        ):
            raise ValueError("Bounded unaliased owner-only evidence required")
        raw = stream.read(MAX_CAPTURE_BYTES + 1)
        def signature(row):
            return (row.st_dev, row.st_ino, row.st_mode, row.st_uid, row.st_size, row.st_mtime_ns, row.st_ctime_ns)

        if (
            signature(os.fstat(stream.fileno())) != signature(before)
            or signature(path.lstat()) != signature(before) or len(raw) > MAX_CAPTURE_BYTES
        ):
            raise ValueError("Private evidence changed during read")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate private evidence field")
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError("Nonfinite private evidence value")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)


def capabilities(capture: dict) -> dict:
    """A fixed boolean schema, never keys/values copied from private input."""
    from vibe.common.models.account_evidence import AccountEvidence

    evidence = None
    try:
        evidence = AccountEvidence.model_validate(capture["account_evidence"])
        evidence.require_current(
            capture["account_id"], capture["generation"], datetime.fromisoformat(capture["decision_at"]),
        )
    except ValueError:
        return {"schema": 1, "ready_completed_account_evidence": False}
    tags = {(metric.tag, metric.currency) for metric in evidence.metrics}
    return {
        "schema": 1, "ready_completed_account_evidence": True,
        "usd_currency_equity": ("NetLiquidationByCurrency", "USD") in tags,
        "cad_currency_equity": ("NetLiquidationByCurrency", "CAD") in tags,
        "usd_cash": ("CashBalance", "USD") in tags,
        "cad_cash": ("CashBalance", "CAD") in tags,
        "usd_settlement_schedule": ("SettledCashByDate", "USD") in tags,
        "timestamped_fx_captured": capture["fx"] is not None,
        "current_entry_debit_bounded": False,
    }


def main() -> int:
    import argparse
    import logging

    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description="Offline private account replay; never connects to IB")
    parser.add_argument("--capture", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--expected", type=Path)
    modes.add_argument("--capabilities-only", action="store_true")
    args = parser.parse_args()
    try:
        capture = read_private(args.capture)
        if args.capabilities_only:
            print(json.dumps(capabilities(capture), sort_keys=True))
            return 0
        actual = replay(capture)
        expected = read_private(args.expected)
        if actual != expected:
            raise ValueError("Replay differs from independently reviewed expectations")
        print(json.dumps({"schema": 1, "replay_matches_expected": True, "profiles_checked": 3}))
        return 0
    except Exception:
        print('{"schema":1,"replay_matches_expected":false,"action":"private_evidence_review_required"}')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
