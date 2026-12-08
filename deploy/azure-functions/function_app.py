"""Timer hosting only; accepted controller owns every lifecycle decision."""

import hashlib
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import azure.functions as func

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "source"), str(ROOT / "source" / "deploy" / "ibkr-docker")]
from azure_controller import FunctionsIdentity, run_policy, validate_policy
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked
from vibe.trading_bot.core.shutdown_receipt import strict_document

app = func.FunctionApp()


@app.function_name(name="PaperLifecycle")
@app.timer_trigger(schedule="0 15,30 * * * *", arg_name="timer",
                   run_on_startup=False, use_monitor=True)
def paper_lifecycle(timer: func.TimerRequest) -> None:
    mode = os.environ.get("SL_CONTROLLER_MODE", "heartbeat-only")
    try:
        if mode == "heartbeat-only":
            logging.info("SL_HEARTBEAT %s", json.dumps({
                "schema": 1, "at": datetime.now(timezone.utc).isoformat(),
                "outcome": "heartbeat-only", "past_due": timer.past_due,
            }))
            return
        if mode != "controller":
            raise LifecycleBlocked("Unknown controller hosting mode")
        manifest = strict_document((ROOT / "manifest.json").read_bytes())
        raw = (ROOT / "policy.json").read_bytes()
        policy = strict_document(raw)
        validate_policy(policy)
        if (
            manifest.get("candidate_only") is not False
            or manifest.get("release_sha") != policy["runtime_policy"]["release_sha"]
            or manifest.get("policy_sha") != hashlib.sha256(raw).hexdigest()
            or policy["job_seconds"] > 570
        ):
            raise LifecycleBlocked("Reviewed-main package/policy and bounded Functions deadline required")
        if run_policy(policy, FunctionsIdentity(), emit=logging.info) != 0:
            raise LifecycleBlocked("Controller failed; preserve history and reconcile")
    except Exception as error:
        logging.error("SL_FAILURE %s", json.dumps({
            "schema": 1, "error_type": type(error).__name__,
            "action": "preserve_history_no_automatic_resume",
        }))
        raise LifecycleBlocked("Function controller failed; no automatic resumption authorized") from None
