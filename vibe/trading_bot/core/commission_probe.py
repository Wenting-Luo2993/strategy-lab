"""Read-only commissioning process. Never import or run the trading application."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import sys
from datetime import date, datetime, time, timedelta
from importlib.metadata import version
from pathlib import Path
from zoneinfo import ZoneInfo

from vibe.common.ruleset.loader import RuleSetLoader
from vibe.trading_bot.config.settings import AppSettings
from vibe.trading_bot.core.azure_session import _check_settings, _settings_sha
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, SessionManifest, digest
from vibe.trading_bot.core.release_identity import require_image_release


def calendar(first: str, last: str) -> dict:
    import pandas_market_calendars as mcal

    start, end = date.fromisoformat(first), date.fromisoformat(last)
    if not 0 <= (end - start).days <= 400:
        raise LifecycleBlocked("Bounded calendar coverage required")
    schedule = mcal.get_calendar("NYSE").schedule(start_date=start, end_date=end)
    sessions = {}
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        if day.isoformat() not in schedule.index.strftime("%Y-%m-%d"):
            sessions[day.isoformat()] = None
            continue
        row = schedule.loc[day.isoformat()]
        opens, closes = row["market_open"].to_pydatetime(), row["market_close"].to_pydatetime()
        sessions[day.isoformat()] = {
            "open": opens.isoformat(), "close": closes.isoformat(),
            "early_close": closes.astimezone(ZoneInfo("America/New_York")).time() != time(16),
        }
    result = {
        "schema": 1, "calendar": "XNYS", "version": "pandas_market_calendars-" + version("pandas_market_calendars"),
        "first_day": first, "last_day": last, "sessions": sessions,
    }
    SessionManifest(result, digest(result))
    return result


def configuration(request: dict, settings: AppSettings) -> dict:
    require_image_release(request["release_sha"])
    ruleset = RuleSetLoader.from_name(settings.active_ruleset)
    runtime = {
        "schema": 1, "storage": request["storage"], "vm_id": request["vm_id"],
        "data_uuid": request["data_uuid"], "release_sha": request["release_sha"],
        "image_sha": request["bot_image_sha"], "settings_sha": _settings_sha(settings),
        "ruleset_sha": digest(ruleset.model_dump(mode="json")),
        "calendar": calendar(request["calendar_first"], request["calendar_last"]),
    }
    _check_settings(settings, runtime)
    if not settings.broker.ib_account_id.startswith("DU"):
        raise LifecycleBlocked("Explicit paper account required")
    return runtime


async def observe(ib, settings: AppSettings, capture_directory: Path | None = None) -> dict:
    broker = settings.broker
    capture_owner = None
    try:
        if capture_directory is not None:
            from vibe.trading_bot.core.account_capture import CaptureOwner, private_directory

            private_directory(capture_directory)
            capture_owner = CaptureOwner(ib, broker.ib_account_id, broker.ib_account_base_currency)
            capture_owner.install()
        await ib.connectAsync(broker.ib_host, broker.ib_port, clientId=299, timeout=30, readonly=True)
        if ib.managedAccounts() != [broker.ib_account_id]:
            raise LifecycleBlocked("Exact single reviewed paper account required")
        if capture_owner is None:
            summary = await asyncio.wait_for(ib.accountSummaryAsync(broker.ib_account_id), 10)
        else:
            from vibe.trading_bot.core.account_capture import completed_summary

            summary = await completed_summary(
                ib, broker.ib_account_id, 10,
                "AccountType,NetLiquidation,AvailableFunds,BuyingPower,TotalCashValue,$LEDGER:ALL",
            )
        totals = [
            row for row in summary if row.account == broker.ib_account_id and row.tag == "NetLiquidation"
            and row.currency in {"BASE", broker.ib_account_base_currency}
        ]
        if not totals or any(not math.isfinite(float(row.value)) for row in totals):
            raise LifecycleBlocked("Fresh finite account-total response required")
        # BASE is interpreted only using the independently reviewed manifest currency.
        # This observation is neither base-currency discovery nor a session E0 snapshot.
        positions = await asyncio.wait_for(ib.reqPositionsAsync(), 10)
        orders = await asyncio.wait_for(ib.reqAllOpenOrdersAsync(), 10)
        if positions or orders:
            raise LifecycleBlocked("Commissioning requires an actually flat account with no working orders")
        if capture_owner is not None:
            from vibe.trading_bot.core.account_capture import capture_fx, write_capture

            quote, quote_error = None, None
            try:
                quote, quote_error = await capture_fx(ib)
            except (TimeoutError, ValueError, IndexError, AttributeError):
                quote_error = "timestamped_fx_unavailable"
            if capture_owner.generation != 0:
                raise LifecycleBlocked("Original read-only account connection was lost")
            account_evidence, evidence_error = None, None
            try:
                account_evidence = capture_owner.updates.snapshot().model_dump(mode="json")
            except ValueError:
                evidence_error = "completed_ready_currency_evidence_unavailable"
            write_capture(capture_directory, {
                "schema": 1, "account_id": broker.ib_account_id,
                "generation": capture_owner.generation, "account_evidence": account_evidence,
                "account_evidence_error": evidence_error,
                "account_updates": capture_owner.rows,
                "summary": [vars(row) for row in summary],
                "summary_completed": True, "positions": [], "open_orders": [],
                "fx": quote, "fx_error": quote_error,
                "decision_at": datetime.now(ZoneInfo("UTC")).isoformat(),
            })
        return {
            "account_sha": digest({"account": broker.ib_account_id, "currency": broker.ib_account_base_currency}),
            "single_paper_account": True, "flat": True, "working_orders": 0,
            "server_version": ib.client.serverVersion(),
        }
    finally:
        ib.disconnect()
        if capture_owner is not None:
            capture_owner.close()


def main() -> int:
    logging.disable(logging.CRITICAL)
    try:
        from ib_insync import IB

        request = json.loads(Path("/commission/request.json").read_bytes())
        settings = AppSettings()
        runtime = configuration(request, settings)
        from vibe.trading_bot.core.account_capture import CAPTURE_DIRECTORY

        broker = asyncio.run(asyncio.wait_for(observe(IB(), settings, CAPTURE_DIRECTORY), 75))
        print(json.dumps({"schema": 1, "runtime_policy": runtime, "broker": broker}, sort_keys=True))
        return 0
    except Exception as error:
        print(f"Read-only commissioning probe failed ({type(error).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
