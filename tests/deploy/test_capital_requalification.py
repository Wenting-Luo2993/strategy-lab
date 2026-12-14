"""Root transition selection and preserved-history policy contracts, all synthetic."""

import copy
import importlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

DIRECTORY = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"
sys.path.insert(0, str(DIRECTORY))
try:
    import capital_requalification as transition
    import azure_resume as resume
    import azure_commission as commission
finally:
    sys.path.remove(str(DIRECTORY))

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, digest

NOW = datetime(2026, 12, 14, 22, tzinfo=timezone.utc)
NATIVE = pytest.mark.skipif(sys.platform != "linux" or getattr(os, "getuid", lambda: -1)() != 0,
                           reason="Native root no-argument dispatch and stopped-history contracts")


def fixture():
    settings = {"broker": {
        "capital_policy_v2_enabled": False, "capital_profile": "account_total",
        "capital_fraction": "1", "funding_policy": "broker_available_funds",
        "ib_account_id": "DU-SYNTHETIC", "observed_cad_acceptance": None,
    }, "unrelated": "unchanged"}
    calendar = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic",
        "first_day": "2026-12-14", "last_day": "2026-12-15",
        "sessions": {day: {
            "open": day + "T14:30:00+00:00", "close": day + "T21:00:00+00:00", "early_close": False,
        } for day in ("2026-12-14", "2026-12-15")},
    }
    source = {
        "schema": 1, "storage": "syntheticstorage", "vm_id": "/subscriptions/synthetic/vm",
        "data_uuid": "synthetic", "release_sha": "a" * 40, "image_sha": "b" * 64,
        "settings_sha": digest(settings), "ruleset_sha": "c" * 64, "calendar": calendar,
    }
    selected = copy.deepcopy(settings)
    selected["broker"].update(capital_policy_v2_enabled=True, capital_profile="cad_equity")
    target = {**source, "settings_sha": digest(selected), "release_sha": "d" * 40, "image_sha": "e" * 64}
    recovery = {"manifest": "sets/2026-12-14/" + "f" * 32 + "/manifest.json", "sha256": "1" * 64}
    owner = {
        "schema": 1, "paused": True, "armed": False, "owner_vm": source["vm_id"],
        "release_sha": source["release_sha"], "config_sha": digest(source),
        "image_sha": source["image_sha"], "calendar_sha": digest(calendar),
        "recovery": recovery, "admission": {"session": "2026-12-14"},
    }
    commission_policy = {
        "attempt_id": "2" * 32, "expires_at": (NOW + timedelta(minutes=14)).isoformat(),
        "release_sha": target["release_sha"], "bot_image_sha": target["image_sha"],
        "storage": target["storage"], "vm_id": target["vm_id"], "data_uuid": target["data_uuid"],
    }
    document = {
        "schema": 1, "attempt_id": commission_policy["attempt_id"], "expires_at": commission_policy["expires_at"],
        "source_runtime": source, "target_runtime": target, "source_settings": settings, "target_settings": selected,
        "source_owner": owner, "recovery": recovery, "target_session": "2026-12-15",
        "history_sha": "3" * 64, "stopped_history_reviewed": True,
    }
    return document, commission_policy, copy.deepcopy(owner)


@pytest.mark.parametrize("fault", [
    None, "expired", "armed", "unpaused", "owner", "history-review", "settings-hash", "unrelated",
    "account", "ruleset", "runtime", "same-session", "partial-source", "target-proof",
])
def test_exact_transition_authority_has_no_settings_exclusions_or_history_reset(fault):
    document, policy, owner = fixture()
    if fault == "expired":
        document["expires_at"] = policy["expires_at"] = (NOW - timedelta(seconds=1)).isoformat()
    elif fault == "armed":
        document["source_owner"]["armed"] = owner["armed"] = True
    elif fault == "unpaused":
        document["source_owner"]["paused"] = owner["paused"] = False
    elif fault == "owner":
        owner["image_sha"] = "9" * 64
    elif fault == "history-review":
        document["stopped_history_reviewed"] = False
    elif fault == "settings-hash":
        document["target_runtime"]["settings_sha"] = "0" * 64
    elif fault == "unrelated":
        document["target_settings"]["unrelated"] = "changed"
        document["target_runtime"]["settings_sha"] = digest(document["target_settings"])
    elif fault == "account":
        document["target_settings"]["broker"]["ib_account_id"] = "DU-OTHER"
        document["target_runtime"]["settings_sha"] = digest(document["target_settings"])
    elif fault == "ruleset":
        document["target_runtime"]["ruleset_sha"] = "9" * 64
    elif fault == "runtime":
        document["target_runtime"]["image_sha"] = "9" * 64
    elif fault == "same-session":
        document["target_session"] = "2026-12-14"
    elif fault == "partial-source":
        del document["source_runtime"]["calendar"]
    elif fault == "target-proof":
        document["target_runtime"]["data_uuid"] = "other"
    if fault is None:
        transition.validate_transition(document, policy, {**owner, "observed_at": NOW.isoformat()}, NOW)
    else:
        with pytest.raises(LifecycleBlocked):
            transition.validate_transition(document, policy, owner, NOW)


@NATIVE
@pytest.mark.parametrize("selection", ["first", "transition", "both", "abort-both"])
def test_native_fixed_wrapper_refuses_ambiguous_selection_and_preserves_abort(tmp_path, monkeypatch, capsys, selection):
    first, capital = tmp_path / "first.json", tmp_path / "transition.json"
    if selection in {"first", "both", "abort-both"}:
        first.write_text("{}")
    if selection in {"transition", "both", "abort-both"}:
        capital.write_text("{}")
    monkeypatch.setattr(commission, "POLICY", first)
    monkeypatch.setattr(transition, "POLICY", capital)
    calls = []
    monkeypatch.setattr(commission, "main", lambda: calls.append("first-or-abort") or 0)
    monkeypatch.setattr(transition, "main", lambda: calls.append("transition"))
    monkeypatch.setattr(sys, "argv", ["wrapper"] + (["--commission-abort"] if selection == "abort-both" else []))
    result = resume.main()
    if selection == "both":
        assert result == 1 and calls == []
        assert "Conflicting" in capsys.readouterr().err
    else:
        assert result == 0
        assert calls == (["transition"] if selection == "transition" else ["first-or-abort"])
    assert first.exists() == (selection in {"first", "both", "abort-both"})
    assert capital.exists() == (selection in {"transition", "both", "abort-both"})


@NATIVE
@pytest.mark.parametrize("fault", [None, "history", "running", "owner", "target"])
def test_native_transition_fresh_stopped_writer_checks_and_target_proof_do_not_activate(
    tmp_path, monkeypatch, fault,
):
    document, policy, owner = fixture()
    original = {
        "id": "4" * 64, "image": "sha256:" + "5" * 64, "restart": "no", "mounts": [],
        "state": {"Running": False, "Restarting": False, "Dead": False, "OOMKilled": False,
                  "ExitCode": 143, "StartedAt": "synthetic", "RestartCount": 0},
    }
    from azure_stop import BOT, GATEWAY

    states = {name: copy.deepcopy(original) for name in (BOT, GATEWAY)}
    for path in resume.roots(tmp_path).values():
        path.mkdir(parents=True, exist_ok=True)
    retained = tmp_path / "data" / "trading-bot" / "history.db"
    retained.write_bytes(b"synthetic immutable journal")
    instance = transition.Transition(
        document, policy, tmp_path, SimpleNamespace(inspect=lambda name: states[name]),
        SimpleNamespace(_read=lambda: owner), None,
    )
    instance.original_containers = {name: copy.deepcopy(row) for name, row in states.items()}
    document["history_sha"] = instance.history()

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(transition, "datetime", Clock)
    if fault == "history":
        retained.write_bytes(b"unexplained later write")
    elif fault == "running":
        states[BOT]["state"]["Running"] = True
    elif fault == "owner":
        owner["paused"] = False
    proof = {"runtime_policy": copy.deepcopy(document["target_runtime"])}
    if fault == "target":
        proof["runtime_policy"]["settings_sha"] = "9" * 64
    if fault is None:
        instance.require_target(proof)
    else:
        with pytest.raises(LifecycleBlocked):
            instance.require_target(proof)
    assert retained.exists() and not (tmp_path / "bootstrap.json").exists()
