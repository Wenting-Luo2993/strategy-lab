"""Synthetic runtime wiring; no Azure, private source or broker operations."""

import asyncio
import copy
import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from vibe.common.ruleset import RuleSetLoader
from vibe.tests.trading_bot.test_daily_lifecycle import calendar, fixture, ready_warmup
from vibe.trading_bot.config.settings import AppSettings
from vibe.trading_bot.core import azure_session as module
from vibe.trading_bot.core.azure_coordination import AzureOwnerReader
from vibe.trading_bot.core.daily_lifecycle import EntryGuard, LifecycleBlocked, digest


def settings_for(root):
    settings = AppSettings(_env_file=None)
    symbols = ["QQQ", "AMZN", "GOOGL", "MSFT", "TSLA"]
    settings.active_ruleset = "orb_resting_stop_paper_5sym"
    settings.trading.symbols = symbols
    settings.data.primary_provider = "interactive_brokers"
    settings.data.secondary_provider = None
    settings.broker.broker_type = "interactive_brokers"
    settings.broker.mode = "paper"
    settings.broker.ib_host = "ib-gateway"
    settings.broker.ib_port = 4004
    settings.broker.ib_client_id = 201
    settings.broker.ib_account_id = "DU-SYNTHETIC"
    settings.broker.ib_account_base_currency = "CAD"
    settings.database_path = str(root / "trades.db")
    settings.broker.ib_execution_db_path = str(root / "local" / "ib_executions.db")
    settings.operational_metrics.local_database_path = str(root / "local" / "metrics.db")
    settings.operational_metrics.remote_enabled = True
    settings.operational_metrics.supabase_url = "https://synthetic.supabase.example"
    settings.operational_metrics.supabase_anon_key = "synthetic-key"
    settings.dashboard.enabled = True
    settings.dashboard.account_id = "dashboard-synthetic"
    settings.dashboard.symbols = symbols
    settings.dashboard.supabase_url = settings.operational_metrics.supabase_url
    settings.dashboard.supabase_service_key = "synthetic-service"
    settings.dashboard.local_price_db_path = str(root / "prices.db")
    settings.dashboard.local_dashboard_db_path = str(root / "dashboard.db")
    settings.dashboard.local_outbox_db_path = str(root / "local" / "outbox.db")
    return settings


@pytest.fixture
def bootstrap(tmp_path, calendar, monkeypatch):
    roots = {
        "data/trading-bot": tmp_path / "data",
        "logs/trading-bot": tmp_path / "logs",
        "deployment": tmp_path / "deployment",
    }
    for path in roots.values():
        path.mkdir()
    (roots["data/trading-bot"] / "local").mkdir()
    settings = settings_for(roots["data/trading-bot"])
    for path in module._required_stores(settings):
        with sqlite3.connect(path) as connection:
            connection.execute("CREATE TABLE inherited(value TEXT)")
            connection.execute("INSERT INTO inherited VALUES ('synthetic-history')")
    (roots["logs/trading-bot"] / "prior.log").write_bytes(b"synthetic history\n")
    (roots["deployment"] / "source.json").write_bytes(b'{"synthetic":true}')
    policy = {
        "schema": 1, "storage": "stsynthetic",
        "vm_id": "/subscriptions/synthetic/resourceGroups/paper/providers/Microsoft.Compute/virtualMachines/paper",
        "data_uuid": "synthetic-uuid", "release_sha": "a" * 40, "image_sha": "b" * 64,
        "settings_sha": module._settings_sha(settings),
        "ruleset_sha": digest(RuleSetLoader.from_name(settings.active_ruleset).model_dump(mode="json")),
        "calendar": {
            "schema": 1, "calendar": "XNYS", "version": "synthetic-v1",
            "first_day": "2026-12-04", "last_day": "2026-12-06",
            "sessions": {
                "2026-12-04": {"open": "2026-12-04T14:30:00+00:00",
                               "close": "2026-12-04T21:00:00+00:00", "early_close": False},
                "2026-12-05": None, "2026-12-06": None,
            },
        },
    }
    now = calendar.sessions["2026-12-04"].opens - timedelta(minutes=45)
    identity = {
        "session": "2026-12-03", "vm_id": policy["vm_id"], "boot_id": "prior-boot",
        "release_sha": policy["release_sha"], "config_sha": digest(policy),
        "calendar_sha": calendar.hash, "image_sha": policy["image_sha"], "owner_generation": 1,
    }
    files = {}
    for relative, root in roots.items():
        for path in root.rglob("*"):
            if path.is_file():
                raw = path.read_bytes()
                files[relative + "/" + path.relative_to(root).as_posix()] = {
                    "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                }
    recovery_name = "sets/2026-12-03/" + "c" * 32 + "/manifest.json"
    recovery_document = {
        "schema": 1, "identity": identity, "created_at": "2026-12-03T22:00:00+00:00", "files": files,
    }
    body = json.dumps(recovery_document).encode()
    binding = {
        "schema": 1, "policy": policy, "session": "2026-12-04", "boot_id": "current-boot",
        "grant_id": "d" * 32, "data_device": [8, 16], "gateway_sha": "e" * 64,
        "recovery": {"manifest": recovery_name, "sha256": hashlib.sha256(body).hexdigest()},
    }
    owner = {
        "schema": 1, "armed": False, "paused": False, "owner_vm": policy["vm_id"],
        "generation": 2, "release_sha": policy["release_sha"], "config_sha": digest(policy),
        "calendar_sha": calendar.hash, "image_sha": policy["image_sha"],
        "admission": {"session": binding["session"], "mode": "operator_session", "grant_id": binding["grant_id"]},
        "recovery": binding["recovery"], "gateway_sha": binding["gateway_sha"],
    }
    requests = []

    def request(url, headers):
        requests.append(url)
        if "/identity/" in url:
            return {"access_token": "synthetic"}
        if "metadata/instance/" in url:
            return {"resourceId": policy["vm_id"]}
        return copy.deepcopy(owner)

    class Storage:
        def read(self, name, limit):
            assert name == recovery_name and limit == module.MAX_MANIFEST_BYTES
            return body

        def verify(self, name, size, sha256):
            relative = name.removeprefix(recovery_name.removesuffix("manifest.json"))
            return files.get(relative) == {"size": size, "sha256": sha256}

    def mounts(runtime, selected):
        for root in roots.values():
            descriptor = os.open(root, os.O_RDONLY)
            runtime._handles.callback(os.close, descriptor)
            row = os.fstat(descriptor)
            runtime._roots[root] = descriptor, row.st_dev, row.st_ino

    clock = Mock(wraps=datetime)
    clock.now.return_value = now
    monkeypatch.setattr(module, "datetime", clock)
    monkeypatch.setattr(module, "ROOTS", roots)
    monkeypatch.setattr(module, "_read_binding", lambda path: copy.deepcopy(binding))
    monkeypatch.setattr(module, "require_image_release", Mock())
    monkeypatch.setattr(module, "read_json_url", request)
    monkeypatch.setattr(module, "AzureOwnerReader", lambda storage: AzureOwnerReader(storage, request=request, clock=lambda: now))
    monkeypatch.setattr(module, "AzureRecoveryStorage", lambda storage: Storage())
    monkeypatch.setattr(module.AzureSessionRuntime, "_probe_mounts", mounts)
    monkeypatch.setattr(module.AzureSessionRuntime, "_lock_host", lambda runtime: None)
    return SimpleNamespace(
        settings=settings, roots=roots, binding=binding, owner=owner, requests=requests,
        now=now, path=tmp_path / "binding.json",
    )


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native descriptor/recovery verification")
async def test_explicit_bootstrap_verifies_adoption_before_actual_store_construction(bootstrap, monkeypatch):
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as broker_module
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator
    from vibe.trading_bot.core import orchestrator as orchestrator_module

    monkeypatch.setattr(broker_module, "IB", AccountBoundIB)
    blocker = Mock()
    monkeypatch.setattr(orchestrator_module, "set_readiness_blocker", blocker)
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    try:
        with pytest.raises(LifecycleBlocked, match="not completed"):
            runtime.require_admission()
        orchestrator = TradingOrchestrator(config=bootstrap.settings, azure_runtime=runtime)
        assert orchestrator._shared_ib_broker.entry_guard is runtime.entry_guard
        blocker.assert_called_once_with("azure_admission", "Azure daily entry admission is pending")
        assert orchestrator.config.dashboard.account_id != orchestrator.config.broker.ib_account_id
        assert bootstrap.requests.count("https://stsynthetic.blob.core.windows.net/control/owner.json") == 2
        orchestrator._shared_ib_broker.execution_store.close()
        orchestrator.trade_store.close()
        for store in (
            orchestrator.operational_metrics_store, orchestrator.dashboard_price_store,
            orchestrator.dashboard_store, orchestrator.dashboard_outbox_store,
        ):
            store.close()
    finally:
        await runtime.close()
        runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovery verification")
@pytest.mark.parametrize("fault", ["missing", "changed", "extra", "alias", "grant", "recovery", "gateway"])
async def test_bootstrap_refuses_incomplete_or_conflicting_adoption(bootstrap, fault):
    path = module._required_stores(bootstrap.settings)[1]
    if fault == "missing":
        path.unlink()
    elif fault == "changed":
        path.write_bytes(b"changed synthetic database")
    elif fault == "extra":
        (bootstrap.roots["data/trading-bot"] / "unadopted.db").write_bytes(b"unknown")
    elif fault == "alias":
        path.rename(path.with_suffix(".old"))
        path.symlink_to(path.with_suffix(".old"))
    elif fault == "grant":
        bootstrap.owner["admission"]["grant_id"] = "f" * 32
    elif fault == "recovery":
        bootstrap.owner["recovery"] = {"manifest": "other", "sha256": "f" * 64}
    else:
        bootstrap.owner["gateway_sha"] = "f" * 64
    with pytest.raises(LifecycleBlocked):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert not (bootstrap.roots["data/trading-bot"] / "local" / "daily_lifecycle.db").exists()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native store identity verification")
async def test_replaced_journal_is_refused_before_any_orchestrator_store_opens(bootstrap):
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    try:
        path = module._required_stores(bootstrap.settings)[1]
        replacement = path.with_suffix(".replacement")
        replacement.write_bytes(path.read_bytes())
        replacement.replace(path)
        with pytest.raises(LifecycleBlocked, match="changed after recovery"):
            runtime.assert_pre_store_current(bootstrap.settings)
    finally:
        await runtime.close()
        runtime._handles.close()


def runtime_for(fixture, monkeypatch):
    runtime = module.AzureSessionRuntime()
    runtime.identity, runtime.session, runtime.manifest = fixture.identity, fixture.session, fixture.calendar
    runtime.fence = fixture.fence
    runtime.reader = AsyncMock(return_value=fixture.owner)
    runtime._binding = {
        "grant_id": fixture.owner["admission"]["grant_id"],
        "recovery": {"manifest": "synthetic", "sha256": "e" * 64}, "gateway_sha": "f" * 64,
    }
    fixture.owner["recovery"] = runtime._binding["recovery"]
    fixture.owner["gateway_sha"] = runtime._binding["gateway_sha"]
    now = fixture.session.opens - timedelta(minutes=2)
    fixture.owner["observed_at"] = now.isoformat()
    clock = Mock(wraps=datetime)
    clock.now.return_value = now
    monkeypatch.setattr(module, "datetime", clock)
    runtime.entry_guard = EntryGuard(
        runtime.fence, runtime.identity, runtime.manifest, runtime.read_owner, lambda: now,
        admission_check=runtime.require_admission,
    )
    return runtime, now


@pytest.mark.asyncio
async def test_actual_runtime_admission_uses_durable_e0_and_owning_broker(fixture, monkeypatch):
    runtime, now = runtime_for(fixture, monkeypatch)
    await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    runtime.require_admission()
    await runtime.close()
    with pytest.raises(LifecycleBlocked, match="not completed"):
        runtime.require_admission()


@pytest.mark.asyncio
async def test_queued_broker_event_invalidates_off_loop_admission(fixture, monkeypatch):
    runtime, now = runtime_for(fixture, monkeypatch)
    original, loop = runtime.fence.admit, asyncio.get_running_loop()

    def changed(*args, **kwargs):
        original(*args, **kwargs)
        loop.call_soon_threadsafe(
            setattr, fixture.broker, "_broker_event_sequence", fixture.observation.event_sequence + 1,
        )

    monkeypatch.setattr(runtime.fence, "admit", changed)
    with pytest.raises(LifecycleBlocked, match="admission failed"):
        await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    with pytest.raises(LifecycleBlocked, match="not completed"):
        runtime.require_admission()
    assert runtime.entry_guard._closed
    await runtime.close()


@pytest.mark.asyncio
async def test_cancelled_admission_worker_never_publishes_late_readiness(fixture, monkeypatch):
    runtime, now = runtime_for(fixture, monkeypatch)
    original = runtime.fence.admit
    entered, release = threading.Event(), threading.Event()

    def delayed(*args, **kwargs):
        entered.set()
        assert release.wait(2)
        return original(*args, **kwargs)

    monkeypatch.setattr(runtime.fence, "admit", delayed)
    caller = asyncio.create_task(runtime.admit(fixture.broker, fixture.risk, ready_warmup(now)))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
    finally:
        release.set()
    await runtime.drain()
    with pytest.raises(LifecycleBlocked, match="not completed"):
        runtime.require_admission()
    await runtime.close()


@pytest.mark.asyncio
async def test_uncommissioned_outcome_never_requests_admission_or_treats_good_e0_as_ready(fixture, monkeypatch):
    from dataclasses import replace
    from vibe.common.risk.valuation import OBSERVED_USD_ADMISSION_UNCOMMISSIONED

    runtime, now = runtime_for(fixture, monkeypatch)
    outcome = replace(
        ready_warmup(now), entry_ready=False,
        entry_blocked_reason=OBSERVED_USD_ADMISSION_UNCOMMISSIONED,
    )
    get_observation = AsyncMock()
    monkeypatch.setattr(fixture.broker, "get_fresh_shutdown_observation", get_observation)
    with pytest.raises(LifecycleBlocked, match="uncommissioned"):
        await runtime.admit(fixture.broker, fixture.risk, outcome)
    get_observation.assert_not_awaited()
    await runtime.close()


@pytest.mark.asyncio
async def test_inherited_working_entry_is_not_cancelled_or_flattened_at_startup(fixture, monkeypatch):
    runtime, now = runtime_for(fixture, monkeypatch)
    fixture.broker.ib.reqAllOpenOrdersAsync.return_value = [SimpleNamespace(
        order=SimpleNamespace(
            orderId=1, account="DU-SYNTHETIC", permId=12, orderRef="", action="BUY",
            totalQuantity=1, orderType="STP", auxPrice=101, lmtPrice=0, parentId=0,
            ocaGroup="", ocaType=0,
        ),
        contract=SimpleNamespace(symbol="QQQ", currency="USD"),
    )]
    with pytest.raises(LifecycleBlocked, match="operator reconciliation"):
        await runtime.verify_startup_broker(fixture.broker)
    fixture.broker.ib.placeOrder.assert_not_called()
    fixture.broker.ib.cancelOrder.assert_not_called()
    await runtime.close()


@pytest.mark.asyncio
async def test_cli_rejects_bootstrap_before_logging_or_store_constructor(monkeypatch, tmp_path, caplog):
    from vibe.trading_bot import main

    settings = settings_for(tmp_path)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    logging = Mock()
    constructor = Mock()
    monkeypatch.setattr(main, "setup_logging", logging)
    monkeypatch.setattr(main, "TradingOrchestrator", constructor)
    monkeypatch.setattr(module.AzureSessionRuntime, "prepare", AsyncMock(side_effect=LifecycleBlocked("synthetic")))
    assert await main.TradingBotCLI().run(azure_bootstrap=tmp_path / "binding.json") == 1
    logging.assert_not_called()
    constructor.assert_not_called()
    assert "pre-store bootstrap rejected" in caplog.text


@pytest.mark.asyncio
async def test_generic_cloud_setting_does_not_select_azure_bootstrap(monkeypatch, tmp_path):
    from vibe.trading_bot import main

    settings = settings_for(tmp_path)
    settings.cloud.cloud_provider = "azure"
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "setup_logging", Mock())
    prepare = AsyncMock()
    monkeypatch.setattr(module.AzureSessionRuntime, "prepare", prepare)
    orchestrator = SimpleNamespace(run=AsyncMock())
    constructor = Mock(return_value=orchestrator)
    monkeypatch.setattr(main, "TradingOrchestrator", constructor)
    app = main.TradingBotCLI()
    monkeypatch.setattr(app, "_setup_signal_handlers", Mock())
    assert await app.run() == 0
    prepare.assert_not_awaited()
    constructor.assert_called_once_with(config=settings)


@pytest.mark.asyncio
async def test_logging_failure_terminally_closes_bootstrap_before_orchestrator(monkeypatch, tmp_path):
    from vibe.trading_bot import main

    settings = settings_for(tmp_path)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    runtime = SimpleNamespace(close=AsyncMock())
    monkeypatch.setattr(module.AzureSessionRuntime, "prepare", AsyncMock(return_value=runtime))
    monkeypatch.setattr(main, "setup_logging", Mock(side_effect=OSError("synthetic")))
    constructor = Mock()
    monkeypatch.setattr(main, "TradingOrchestrator", constructor)
    assert await main.TradingBotCLI().run(azure_bootstrap=tmp_path / "binding.json") == 1
    runtime.close.assert_awaited_once()
    constructor.assert_not_called()


def test_root_binding_rejects_missing_gateway_provenance_without_treating_null_as_evidence(tmp_path, monkeypatch):
    binding = {
        "schema": 1, "policy": {}, "session": "2026-12-04", "boot_id": "synthetic",
        "grant_id": "a" * 32, "data_device": [8, 16], "recovery": {}, "gateway_sha": None,
    }
    monkeypatch.setattr(module, "read_regular_file", lambda *args, **kwargs: json.dumps(binding).encode())
    with pytest.raises(LifecycleBlocked, match="root-reviewed"):
        module._read_binding(tmp_path / "binding.json")


@pytest.mark.skipif(os.name != "posix", reason="Native kernel mount flags")
def test_unexpected_nested_code_mount_is_not_credited_as_a_read_only_image(monkeypatch):
    monkeypatch.setattr(module.os, "getuid", lambda: 1000)
    monkeypatch.setattr(module.os, "statvfs", lambda path: SimpleNamespace(f_flag=os.ST_RDONLY))
    monkeypatch.setattr(
        module.Path, "read_text",
        lambda path: "synthetic-boot" if "boot_id" in str(path) else
        "20 1 0:42 /foreign /app/vibe rw - ext4 /dev/synthetic rw",
    )
    runtime = module.AzureSessionRuntime()
    with pytest.raises(LifecycleBlocked, match="nested application mount"):
        runtime._probe_mounts({"boot_id": "synthetic-boot", "data_device": [8, 16]})


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native strict directory traversal")
async def test_recovery_permission_failure_is_not_silently_skipped(bootstrap, monkeypatch):
    original = module.os.scandir

    def unreadable(path):
        if Path(path) == bootstrap.roots["logs/trading-bot"]:
            raise PermissionError("synthetic inaccessible subtree")
        return original(path)

    monkeypatch.setattr(module.os, "scandir", unreadable)
    with pytest.raises(PermissionError):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert not (bootstrap.roots["data/trading-bot"] / "local" / "daily_lifecycle.db").exists()
