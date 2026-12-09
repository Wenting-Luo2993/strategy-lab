"""Synthetic runtime wiring; no Azure, private source or broker operations."""

import asyncio
import copy
import errno
import hashlib
import json
import os
import pickle
import shutil
import sqlite3
import subprocess
import threading
from contextlib import ExitStack, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from urllib.parse import unquote, urlsplit

import pytest

from vibe.common.ruleset import RuleSetLoader
from vibe.tests.trading_bot.test_daily_lifecycle import calendar, fixture, ready_warmup
from vibe.tests.trading_bot.test_remote_data_publisher import supabase_http
from vibe.tests.trading_bot.test_config import restored_logging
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


def actual_store_classes():
    from vibe.trading_bot.storage.dashboard_store import DashboardStore, PriceBarStore, PublishOutboxStore
    from vibe.trading_bot.storage.ib_execution_store import IBExecutionStore
    from vibe.trading_bot.storage.metrics_store import MetricsStore
    from vibe.trading_bot.storage.trade_store import TradeStore

    return [TradeStore, IBExecutionStore, MetricsStore, PriceBarStore, DashboardStore, PublishOutboxStore]


@pytest.fixture(scope="session")
def file_authority_extension(tmp_path_factory):
    if os.name != "posix":
        return None
    source = Path(module.__file__).parents[1] / "storage" / "sqlite_file_authority.c"
    output = tmp_path_factory.mktemp("sqlite-authority") / "sqlite_file_authority.so"
    subprocess.run([
        "cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-fPIC", "-shared",
        str(source), "-o", str(output),
    ], check=True)
    return output


@pytest.fixture
def bootstrap(tmp_path, calendar, monkeypatch, file_authority_extension):
    from vibe.trading_bot.storage import sqlite_store

    if file_authority_extension is not None:
        monkeypatch.setattr(sqlite_store, "FILE_AUTHORITY_EXTENSION", file_authority_extension)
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
        connection.close()
    for store_class, path in zip(actual_store_classes(), module._required_stores(settings)):
        store = store_class(str(path))
        store.close()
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

    def adopt_current_files():
        nonlocal body
        files.clear()
        for relative, root in roots.items():
            for path in root.rglob("*"):
                if path.is_file():
                    raw = path.read_bytes()
                    files[relative + "/" + path.relative_to(root).as_posix()] = {
                        "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                    }
        body = json.dumps(recovery_document).encode()
        binding["recovery"]["sha256"] = hashlib.sha256(body).hexdigest()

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
        adopt_current_files=adopt_current_files,
    )


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native descriptor/recovery verification")
@pytest.mark.parametrize("change", ["intact", "absent", "foreign_directory", "missing_file", "unknown", "nested"])
async def test_prepared_recovery_binds_original_indicator_directory_and_first_file_signatures(
    bootstrap, monkeypatch, change, tmp_path,
):
    from vibe.trading_bot.core import durable_files
    from vibe.trading_bot.core.owned_indicator_state import IndicatorState, OwnedIndicatorStateStore

    root = bootstrap.roots["data/trading-bot"]
    directory, risk = root / "local" / "indicator_state", root / "local" / "session_risk_state.json"
    durable_files.atomic_write_durable(risk, b"{}")
    state = IndicatorState("ema", {"length": 2}, "QQQ", "5m")
    path = directory / "retained.pkl"
    if change != "absent":
        directory.mkdir()
        durable_files.atomic_write_durable(path, pickle.dumps(state))
        if change == "nested":
            (directory / "unsupported").mkdir()
    bootstrap.adopt_current_files()
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    native_binding = module.DurableFileBinding

    def bound(*args):
        assert args[-1] == 1000
        return native_binding(*args[:-1], os.getuid())

    monkeypatch.setattr(module, "DurableFileBinding", bound)
    source = None
    try:
        if change == "foreign_directory":
            clone = tmp_path / "foreign-indicators"
            shutil.copytree(directory, clone)
            directory.rename(tmp_path / "original-indicators")
            clone.rename(directory)
        elif change == "missing_file":
            path.rename(tmp_path / "original-indicator.pkl")
        elif change == "unknown":
            durable_files.atomic_write_durable(directory / "foreign.pkl", pickle.dumps(state))
        if change not in {"intact", "absent"}:
            history = {item: item.read_bytes() for item in tmp_path.rglob("*") if item.is_file()}
            with pytest.raises(LifecycleBlocked, match="authority|history"):
                runtime.bind_indicator_state(directory)
            assert {item: item.read_bytes() for item in tmp_path.rglob("*") if item.is_file()} == history
            assert directory not in runtime._indicator_bindings
        else:
            binding = runtime.bind_indicator_state(directory)
            assert runtime.bind_indicator_state(directory) is binding
            assert binding.parent is runtime._state_bindings[risk]
            if change == "intact":
                assert binding.directory_identity == runtime._directories[directory]
                assert binding.signature("retained") == runtime._files[path]
            else:
                assert binding.directory_identity is None and not directory.exists()
            source = OwnedIndicatorStateStore(directory, expected_uid=os.getuid(), recovery=binding)
            assert source.load("retained") == (state if change == "intact" else None)
            source.save("new_seed", state)
            assert source.load("new_seed") == state
            await source.close(1)
            source.assert_closed()
            assert os.fstat(binding.parent.parent_descriptor)
    finally:
        if source is not None:
            source._handles_owner.close()
        await runtime.close()
        runtime._handles.close()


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
@pytest.mark.parametrize("relative", ["logs/trading-bot", "deployment"])
async def test_recovery_readback_cannot_credit_restored_foreign_nonstore_root(
    bootstrap, monkeypatch, tmp_path, relative,
):
    root = bootstrap.roots[relative]
    retained = root.parent / "retained-root"
    foreign = root.parent / "foreign-root"
    shutil.copytree(root, foreign)
    original = root.stat()
    real_scan, real_fingerprint = module.os.scandir, module._file_fingerprint
    swapped = False
    injected = False
    runtime = None

    def restore():
        nonlocal swapped
        if swapped:
            root.rename(foreign)
            retained.rename(root)
            swapped = False

    def scan(path):
        nonlocal swapped, injected
        selected = path == root or (
            isinstance(path, int)
            and (os.fstat(path).st_dev, os.fstat(path).st_ino) == (original.st_dev, original.st_ino)
        )
        if selected and not injected:
            root.rename(retained)
            foreign.rename(root)
            swapped = True
            injected = True
        return real_scan(path)

    def fingerprint(path, *args, **kwargs):
        result = real_fingerprint(path, *args, **kwargs)
        if root in path.parents:
            restore()
        return result

    monkeypatch.setattr(module.os, "scandir", scan)
    monkeypatch.setattr(module, "_file_fingerprint", fingerprint)
    try:
        with pytest.raises(LifecycleBlocked, match="directory|root|authority"):
            runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    finally:
        restore()
        if runtime is not None:
            await runtime.close()
            runtime._handles.close()
    for path in root.rglob("*"):
        if path.is_file():
            assert path.read_bytes() == (foreign / path.relative_to(root)).read_bytes()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovery verification")
@pytest.mark.parametrize("change", ["file", "membership"])
async def test_recovery_refuses_changes_after_earlier_source_readback(bootstrap, monkeypatch, change):
    directory = bootstrap.roots["data/trading-bot"] / "empty-history"
    directory.mkdir()
    prior = bootstrap.roots["logs/trading-bot"] / "prior.log"
    real_fingerprint, real_probe = module._file_fingerprint, module.AzureSessionRuntime._probe_mounts
    captured = []

    def probe(runtime, binding):
        captured.append(runtime)
        real_probe(runtime, binding)

    def fingerprint(path, *args, **kwargs):
        result = real_fingerprint(path, *args, **kwargs)
        if path.parent == bootstrap.roots["deployment"]:
            if change == "file":
                prior.write_bytes(b"new preserved history")
            else:
                (directory / "new-history.json").write_bytes(b"unadopted history")
        return result

    monkeypatch.setattr(module.AzureSessionRuntime, "_probe_mounts", probe)
    monkeypatch.setattr(module, "_file_fingerprint", fingerprint)
    with pytest.raises(LifecycleBlocked, match="changed"):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert captured[0]._files == {}
    if change == "file":
        assert prior.read_bytes() == b"new preserved history"
    else:
        assert (directory / "new-history.json").read_bytes() == b"unadopted history"


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovery directory candidate")
@pytest.mark.parametrize("identical", [False, True])
async def test_recovery_refuses_actual_foreign_file_candidate_before_checksum_credit(
    bootstrap, monkeypatch, tmp_path, identical,
):
    path = bootstrap.roots["logs/trading-bot"] / "prior.log"
    original = path.read_bytes()
    foreign = tmp_path / "foreign-source"
    foreign_bytes = original if identical else b"different preserved history"
    foreign.write_bytes(foreign_bytes)
    real_open = module.os.open
    candidates = []

    def opened(selected, flags, *args, **kwargs):
        if selected == path.name and "dir_fd" in kwargs:
            descriptor = real_open(foreign, flags)
            candidates.append(descriptor)
            return descriptor
        return real_open(selected, flags, *args, **kwargs)

    monkeypatch.setattr(module.os, "open", opened)
    with pytest.raises(LifecycleBlocked, match="unaliased file"):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert len(candidates) == 1
    with pytest.raises(OSError):
        os.fstat(candidates[0])
    assert path.read_bytes() == original and foreign.read_bytes() == foreign_bytes


@pytest.mark.skipif(os.name != "posix", reason="Actual native recovery wrapper acquisition")
@pytest.mark.parametrize("fault", ["directory", "wrapper"])
def test_recovery_fingerprint_owns_candidate_before_wrapper_construction(tmp_path, monkeypatch, fault):
    parent, foreign = tmp_path / "parent", tmp_path / "foreign-directory"
    parent.mkdir()
    foreign.mkdir()
    path = parent / "retained"
    raw = b"original retained readback"
    path.write_bytes(raw)
    parent_descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
    real_open, real_close, real_fdopen = module.os.open, module.os.close, module.os.fdopen
    acquired, disposed = [], []

    def opened(name, flags, *args, **kwargs):
        descriptor = real_open(foreign if fault == "directory" else path, flags)
        acquired.append(descriptor)
        return descriptor

    def wrapped(descriptor, *args, **kwargs):
        if fault == "wrapper":
            raise OSError("synthetic wrapper construction failure")
        return real_fdopen(descriptor, *args, **kwargs)

    def closed(descriptor):
        if descriptor in acquired:
            disposed.append(descriptor)
        real_close(descriptor)

    try:
        with monkeypatch.context() as context:
            context.setattr(module.os, "open", opened)
            context.setattr(module.os, "fdopen", wrapped)
            context.setattr(module.os, "close", closed)
            with pytest.raises((LifecycleBlocked, OSError)):
                module._file_fingerprint(path, parent_descriptor, lambda: None)
            assert len(acquired) == 1
            with pytest.raises(OSError):
                os.fstat(acquired[0])
            assert disposed == acquired
        signature, size, checksum = module._file_fingerprint(path, parent_descriptor, lambda: None)
        assert signature == module.file_signature(path.stat())
        assert size == len(raw) and checksum == hashlib.sha256(raw).hexdigest()
        assert path.read_bytes() == raw and list(foreign.iterdir()) == []
    finally:
        for descriptor in acquired:
            try:
                real_close(descriptor)
            except OSError:
                pass
        real_close(parent_descriptor)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovery directory candidate")
async def test_recovery_refuses_and_closes_actual_foreign_directory_candidate(bootstrap, monkeypatch, tmp_path):
    directory = bootstrap.roots["data/trading-bot"] / "state-history"
    directory.mkdir()
    foreign = tmp_path / "foreign-directory"
    foreign.mkdir()
    real_open = module.os.open
    candidates = []

    def opened(path, flags, *args, **kwargs):
        if path == directory.name and flags & os.O_DIRECTORY:
            descriptor = real_open(foreign, flags)
            candidates.append(descriptor)
            return descriptor
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(module.os, "open", opened)
    with pytest.raises(LifecycleBlocked, match="authority"):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert len(candidates) == 1
    with pytest.raises(OSError):
        os.fstat(candidates[0])
    assert directory.is_dir() and foreign.is_dir()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native bounded recovery directory inventory")
async def test_recovery_bounds_empty_directories_without_deleting_unadopted_history(bootstrap, monkeypatch):
    root = bootstrap.roots["data/trading-bot"]
    for index in range(20):
        (root / f"empty-{index}").mkdir()
    monkeypatch.setattr(module, "MAX_COMPONENTS", 16)
    with pytest.raises(LifecycleBlocked, match="directory.*bound"):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert all((root / f"empty-{index}").is_dir() for index in range(20))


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


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered database connection races")
@pytest.mark.parametrize("store_index", range(6))
@pytest.mark.parametrize("fault", ["missing", "replacement"])
async def test_actual_store_connect_window_cannot_replace_verified_recovery(
    bootstrap, monkeypatch, store_index, fault,
):
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as broker_module
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator

    monkeypatch.setattr(broker_module, "IB", AccountBoundIB)
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    path = module._required_stores(bootstrap.settings)[store_index]
    with sqlite3.connect(path) as connection:
        expected_schema = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    connection.close()
    connect, connections = sqlite3.connect, []
    injected = False

    def replace_before_connect(database, *args, **kwargs):
        nonlocal injected
        if Path(unquote(urlsplit(str(database)).path)) == path and not injected:
            injected = True
            if fault == "missing":
                path.unlink()
            else:
                clone = path.with_suffix(".clone")
                shutil.copy2(path, clone)
                clone.replace(path)
        connection = connect(database, *args, **kwargs)
        connections.append(connection)
        return connection

    monkeypatch.setattr(sqlite3, "connect", replace_before_connect)
    try:
        with pytest.raises((LifecycleBlocked, RuntimeError, OSError, sqlite3.Error)):
            TradingOrchestrator(config=bootstrap.settings, azure_runtime=runtime)
        assert injected
        if fault == "missing":
            assert not path.exists(), "A missing adopted database must never be recreated"
        else:
            with connect(path) as connection:
                assert connection.execute("SELECT value FROM inherited").fetchone()[0] == "synthetic-history"
                assert connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                ).fetchall() == expected_schema, "Replacement cannot acquire additional schema"
    finally:
        for connection in connections:
            connection.close()
        await runtime.close()
        runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native pre-construction recovery state binding")
@pytest.mark.parametrize("store_index", range(6))
async def test_actual_store_constructor_rechecks_original_verified_file_state(
    bootstrap, monkeypatch, store_index,
):
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as broker_module
    from vibe.trading_bot.core import orchestrator as orchestrator_module

    monkeypatch.setattr(broker_module, "IB", AccountBoundIB)
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    path = module._required_stores(bootstrap.settings)[store_index]
    original_trade_store = orchestrator_module.TradeStore
    connect, connections = sqlite3.connect, []

    def record_connection(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connections.append(connection)
        return connection

    def change_after_global_preflight(*args, **kwargs):
        # A valid in-place SQLite update preserves the inode but invalidates
        # the independently verified recovery state.
        with connect(path) as connection:
            connection.execute("UPDATE inherited SET value='changed-synthetic-history'")
        return original_trade_store(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", record_connection)
    monkeypatch.setattr(orchestrator_module, "TradeStore", change_after_global_preflight)
    try:
        with pytest.raises((LifecycleBlocked, RuntimeError), match="(verified|adopted|recovery|Recovery)"):
            orchestrator_module.TradingOrchestrator(config=bootstrap.settings, azure_runtime=runtime)
    finally:
        for connection in connections:
            connection.close()
        await runtime.close()
        runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native thread-local adopted database replacement")
@pytest.mark.parametrize("store_index", range(6))
async def test_adopted_thread_connection_cannot_rebind_valid_checkpointed_clone(
    bootstrap, monkeypatch, store_index,
):
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as broker_module
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator

    monkeypatch.setattr(broker_module, "IB", AccountBoundIB)
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    orchestrator = TradingOrchestrator(config=bootstrap.settings, azure_runtime=runtime)
    stores = [
        orchestrator.trade_store, orchestrator._shared_ib_broker.execution_store,
        orchestrator.operational_metrics_store, orchestrator.dashboard_price_store,
        orchestrator.dashboard_store, orchestrator.dashboard_outbox_store,
    ]
    store = stores[store_index]
    get_connection = store._connection if store_index == 1 else store._get_connection
    path, clone = store.db_path.absolute(), store.db_path.with_suffix(".clone")
    connect = sqlite3.connect
    with connect(clone) as target:
        get_connection().backup(target)
    candidates, results = [], []

    def replace_in_second_thread(database, *args, **kwargs):
        if Path(unquote(urlsplit(str(database)).path)) == path:
            clone.replace(path)
        candidate = connect(database, *args, **kwargs)
        candidates.append(candidate)
        return candidate

    def worker():
        try:
            get_connection()
        except RuntimeError as error:
            results.append(str(error))
        else:
            results.append("unexpected-success")
        results.append(getattr(store._local, "connection", None))
        if candidates:
            try:
                candidates[-1].execute("SELECT 1")
            except sqlite3.ProgrammingError:
                results.append("candidate-closed")
            else:
                results.append("candidate-open")

    monkeypatch.setattr(sqlite3, "connect", replace_in_second_thread)
    try:
        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert results == ["Adopted SQLite file was replaced or aliased", None, "candidate-closed"]
        assert len(candidates) == 1
        binding = store.file_binding
        assert (os.fstat(binding.descriptor).st_dev, os.fstat(binding.descriptor).st_ino) == binding.signature[:2]
        with pytest.raises(RuntimeError, match="replaced"):
            get_connection()  # The already-open main-thread connection also fails closed.
    finally:
        for selected in stores:
            selected.close()
        await runtime.close()
        runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native persistent-root connection-window replacement")
@pytest.mark.parametrize("store_index", [0, 1])
async def test_actual_store_connect_window_rejects_replaced_persistent_root(
    bootstrap, monkeypatch, store_index,
):
    from vibe.tests.trading_bot.test_interactive_brokers_api import AccountBoundIB
    from vibe.trading_bot.brokers import interactive_brokers as broker_module
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator

    monkeypatch.setattr(broker_module, "IB", AccountBoundIB)
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    path = module._required_stores(bootstrap.settings)[store_index]
    root = bootstrap.roots["data/trading-bot"]
    connect, connections = sqlite3.connect, []
    injected = False

    def replace_root_before_connect(database, *args, **kwargs):
        nonlocal injected
        if Path(unquote(urlsplit(str(database)).path)) == path and not injected:
            injected = True
            displaced = root.with_name("displaced-data")
            root.rename(displaced)
            shutil.copytree(displaced, root)
        candidate = connect(database, *args, **kwargs)
        connections.append(candidate)
        return candidate

    monkeypatch.setattr(sqlite3, "connect", replace_root_before_connect)
    try:
        with pytest.raises(RuntimeError, match="Verified recovery root was replaced"):
            TradingOrchestrator(config=bootstrap.settings, azure_runtime=runtime)
        assert injected
    finally:
        for connection in connections:
            connection.close()
        try:
            with pytest.raises(LifecycleBlocked, match="terminal reconciliation"):
                await runtime.close()  # The old daily fence cannot follow the replacement root.
        finally:
            runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native inherited fence candidate authority")
@pytest.mark.parametrize("boundary", ["schema", "transaction"])
async def test_actual_inherited_fence_rejects_restored_root_foreign_candidate(
    bootstrap, monkeypatch, boundary,
):
    from vibe.trading_bot.core.daily_lifecycle import DailyFence
    from vibe.trading_bot.storage.sqlite_store import ManagedSQLiteConnection

    root = bootstrap.roots["data/trading-bot"]
    path = root / "local" / "daily_lifecycle.db"
    original_fence = DailyFence(path)
    with original_fence.transaction() as connection:
        connection.execute("CREATE TABLE probe(value TEXT)")
        connection.execute("INSERT INTO probe VALUES ('original')")
    bootstrap.adopt_current_files()
    runtime = None
    if boundary == "transaction":
        runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    foreign_root, displaced_root = root.with_name("foreign-fence"), root.with_name("displaced-fence")
    shutil.copytree(root, foreign_root)
    foreign_path = foreign_root / "local" / path.name
    with closing(sqlite3.connect(foreign_path)) as connection:
        connection.execute("UPDATE probe SET value='foreign'")
        connection.commit()
    original_bytes, foreign_bytes = path.read_bytes(), foreign_path.read_bytes()
    connect, candidates, disposed = sqlite3.connect, [], []
    closing_candidate = ManagedSQLiteConnection.close

    def substitute_then_restore(database, *args, **kwargs):
        if Path(unquote(urlsplit(str(database)).path)) != path:
            return connect(database, *args, **kwargs)
        root.rename(displaced_root)
        foreign_root.rename(root)
        try:
            candidate = connect(database, *args, **kwargs)
            candidates.append(candidate)
            return candidate
        finally:
            root.rename(foreign_root)
            displaced_root.rename(root)

    def verify_native_disposal(candidate):
        closing_candidate(candidate)
        if candidate in candidates:
            with pytest.raises(sqlite3.ProgrammingError, match="closed"):
                candidate.execute("SELECT 1")
            disposed.append(candidate)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", substitute_then_restore)
            patch.setattr(ManagedSQLiteConnection, "close", verify_native_disposal)
            with pytest.raises(sqlite3.OperationalError, match="connection file changed"):
                if boundary == "schema":
                    await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
                else:
                    with runtime.fence.transaction():
                        pytest.fail("A foreign candidate cannot supply fence history")
        assert len(candidates) == 1 and candidates[0]._owner_closed
        assert disposed == candidates
        assert path.read_bytes() == original_bytes
        assert foreign_path.read_bytes() == foreign_bytes
        for selected, expected in ((path, "original"), (foreign_path, "foreign")):
            with closing(connect(selected.absolute().as_uri() + "?mode=ro", uri=True)) as connection:
                assert connection.execute("SELECT value FROM probe").fetchone()[0] == expected
    finally:
        if runtime is not None:
            await runtime.close()
            runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native unadopted fence creation race")
async def test_first_fence_creation_refuses_new_unadopted_file_without_schema_writes(bootstrap, monkeypatch):
    path = bootstrap.roots["data/trading-bot"] / "local" / "daily_lifecycle.db"
    preparing = module.AzureSessionRuntime._prepare_fence
    original = b"synthetic unadopted fence"

    def inject_before_creation(runtime, selected):
        path.write_bytes(original)
        return preparing(runtime, selected)

    monkeypatch.setattr(module.AzureSessionRuntime, "_prepare_fence", inject_before_creation)
    with pytest.raises(LifecycleBlocked, match="unadopted existing daily fence"):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert path.read_bytes() == original


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native first fence parent authority")
async def test_first_fence_refuses_restored_parent_candidate_before_file_creation(bootstrap, monkeypatch):
    root = bootstrap.roots["data/trading-bot"]
    parent = root / "local"
    foreign, displaced = root / "foreign-local", root / "displaced-local"
    opening = os.open
    preparing = module.AzureSessionRuntime._prepare_fence
    creating = False

    def prepare_fence(runtime, selected):
        nonlocal creating
        creating = True
        return preparing(runtime, selected)

    def substitute_parent(selected, flags, *args, **kwargs):
        if not creating or selected != "local" or "dir_fd" not in kwargs:
            return opening(selected, flags, *args, **kwargs)
        foreign.mkdir()
        parent.rename(displaced)
        foreign.rename(parent)
        try:
            return opening(selected, flags, *args, **kwargs)
        finally:
            parent.rename(foreign)
            displaced.rename(parent)

    monkeypatch.setattr(os, "open", substitute_parent)
    monkeypatch.setattr(module.AzureSessionRuntime, "_prepare_fence", prepare_fence)
    with pytest.raises(LifecycleBlocked, match="restricted persistent directory"):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert not (parent / "daily_lifecycle.db").exists()
    assert not (foreign / "daily_lifecycle.db").exists()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native first fence openat authority")
async def test_actual_first_fence_creation_uses_retained_parent_during_restored_root_swap(bootstrap, monkeypatch):
    root = bootstrap.roots["data/trading-bot"]
    path = root / "local" / "daily_lifecycle.db"
    foreign_root, displaced_root = root.with_name("foreign-create"), root.with_name("displaced-create")
    shutil.copytree(root, foreign_root)
    opening, created = os.open, []

    def substitute_during_creation(selected, flags, *args, **kwargs):
        if selected != path.name or "dir_fd" not in kwargs:
            return opening(selected, flags, *args, **kwargs)
        root.rename(displaced_root)
        foreign_root.rename(root)
        try:
            descriptor = opening(selected, flags, *args, **kwargs)
            created.append(os.fstat(descriptor))
            return descriptor
        finally:
            root.rename(foreign_root)
            displaced_root.rename(root)

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", substitute_during_creation)
        runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    try:
        assert len(created) == 1 and not (foreign_root / "local" / path.name).exists()
        assert (path.stat().st_dev, path.stat().st_ino) == (created[0].st_dev, created[0].st_ino)
        assert path.stat().st_mode & 0o777 == 0o600
        assert runtime.fence.file_binding is runtime._store_bindings[path]
        assert runtime.fence.file_binding.descriptor >= 0
        await runtime.close()
        runtime.fence.assert_connections_closed()
        assert runtime.fence.retained_inventory()["tables"]["daily_lifecycle"]["row_count"] == 1
        with pytest.raises(RuntimeError, match="terminally sealed"):
            with runtime.fence.transaction():
                pytest.fail("A sealed first fence cannot reopen a writer")
    finally:
        await runtime.close()
        runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native actual SQLite restored-root authority")
@pytest.mark.parametrize("store_index", range(6))
async def test_adopted_store_rejects_foreign_candidate_after_original_root_is_restored(
    bootstrap, monkeypatch, store_index,
):
    root = bootstrap.roots["data/trading-bot"]
    path = module._required_stores(bootstrap.settings)[store_index]
    foreign_root, displaced_root = root.with_name("foreign-data"), root.with_name("displaced-data")
    shutil.copytree(root, foreign_root)
    foreign_path = foreign_root / path.relative_to(root)
    with sqlite3.connect(foreign_path) as connection:
        connection.execute("UPDATE inherited SET value='foreign-clone'")
    connection.close()
    original_bytes, foreign_bytes = path.read_bytes(), foreign_path.read_bytes()
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    binding = runtime.bind_store(str(path))
    connect, candidates = sqlite3.connect, []

    def substitute_then_restore(database, *args, **kwargs):
        if Path(unquote(urlsplit(str(database)).path)) != path:
            return connect(database, *args, **kwargs)
        root.rename(displaced_root)
        foreign_root.rename(root)
        try:
            candidate = connect(database, *args, **kwargs)
            candidates.append(candidate)
            return candidate
        finally:
            root.rename(foreign_root)
            displaced_root.rename(root)

    monkeypatch.setattr(sqlite3, "connect", substitute_then_restore)
    store_class = actual_store_classes()[store_index]
    store = store_class.__new__(store_class)
    try:
        with pytest.raises(sqlite3.OperationalError, match="connection file changed"):
            store_class.__init__(store, str(path), file_binding=binding)
        assert getattr(store._local, "connection", None) is None
        assert len(candidates) == 1
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            candidates[0].execute("SELECT 1")
        binding.require_current(path, initial=True)
        assert path.read_bytes() == original_bytes
        assert foreign_path.read_bytes() == foreign_bytes, "No shadow schema/data writes are permitted"
    finally:
        for candidate in candidates:
            candidate.close()
        await runtime.close()
        runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native later-thread restored SQLite file authority")
@pytest.mark.parametrize("store_index", range(6))
async def test_adopted_thread_rejects_foreign_candidate_after_original_file_is_restored(
    bootstrap, monkeypatch, store_index,
):
    path = module._required_stores(bootstrap.settings)[store_index]
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    binding = runtime.bind_store(str(path))
    store = actual_store_classes()[store_index](str(path), file_binding=binding)
    get_connection = store._connection if store_index == 1 else store._get_connection
    clone, displaced = path.with_suffix(".clone"), path.with_suffix(".displaced")
    connect = sqlite3.connect
    with connect(clone) as target:
        get_connection().backup(target)
        target.execute("PRAGMA journal_mode=WAL")
        target.execute("UPDATE inherited SET value='foreign-clone'")
    target.close()
    original_bytes, foreign_bytes = path.read_bytes(), clone.read_bytes()
    results = []

    def substitute_then_restore(database, *args, **kwargs):
        if Path(unquote(urlsplit(str(database)).path)) != path:
            return connect(database, *args, **kwargs)
        path.rename(displaced)
        clone.rename(path)
        try:
            candidate = connect(database, *args, **kwargs)
            results.append(candidate)
            return candidate
        finally:
            path.rename(clone)
            displaced.rename(path)

    def worker():
        try:
            get_connection()
        except sqlite3.OperationalError as error:
            results.append(str(error))
        else:
            results.append("unexpected-success")
        results.append(getattr(store._local, "connection", None))
        try:
            results[0].execute("SELECT 1")
        except sqlite3.ProgrammingError:
            results.append("candidate-closed")
        else:
            results.append("candidate-open")

    monkeypatch.setattr(sqlite3, "connect", substitute_then_restore)
    try:
        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert "connection file changed" in results[1]
        assert results[2:] == [None, "candidate-closed"]
        binding.require_current(path, initial=False)
        assert get_connection().execute("SELECT value FROM inherited").fetchone()[0] == "synthetic-history"
        assert path.read_bytes() == original_bytes
        assert clone.read_bytes() == foreign_bytes, "No shadow schema/data writes are permitted"
    finally:
        store.close()
        await runtime.close()
        runtime._handles.close()


@pytest.mark.skipif(os.name != "posix", reason="Native unavailable VFS authority must fail closed")
def test_native_connection_authority_refuses_unsupported_vfs_and_disables_loading(file_authority_extension, monkeypatch):
    from vibe.trading_bot.storage import sqlite_store

    monkeypatch.setattr(sqlite_store, "FILE_AUTHORITY_EXTENSION", file_authority_extension)
    with sqlite3.connect(":memory:") as connection:
        with pytest.raises(sqlite3.OperationalError, match="unverifiable"):
            sqlite_store.install_connection_authority(connection)
        with pytest.raises(sqlite3.OperationalError, match="not authorized"):
            connection.load_extension(str(file_authority_extension))
    connection.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native owned journal readback candidate authority")
@pytest.mark.parametrize("replacement", ["root", "file"])
async def test_adopted_journal_readback_rejects_foreign_candidate_after_path_restoration(
    bootstrap, monkeypatch, replacement,
):
    from vibe.trading_bot.storage.ib_execution_store import IBExecutionStore

    root = bootstrap.roots["data/trading-bot"]
    path = module._required_stores(bootstrap.settings)[1]
    foreign_root, displaced_root = root.with_name("foreign-readback"), root.with_name("displaced-readback")
    shutil.copytree(root, foreign_root)
    foreign_path = foreign_root / path.relative_to(root)
    with sqlite3.connect(foreign_path) as connection:
        connection.execute(
            """INSERT INTO ib_executions (
               execution_id, broker_order_id, account_id, symbol, side, quantity,
               price, filled_at, created_at, updated_at)
               VALUES ('foreign-fill', 'foreign-order', 'DU-SYNTHETIC', 'QQQ', 'buy',
               1, 100, '2026-12-04T14:35:00+00:00',
               '2026-12-04T14:35:00+00:00', '2026-12-04T14:35:00+00:00')"""
        )
    connection.close()
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    binding = runtime.bind_store(str(path))
    store = IBExecutionStore(str(path), file_binding=binding)
    expected = store.durable_fingerprint()
    original_bytes, foreign_bytes = path.read_bytes(), foreign_path.read_bytes()
    displaced_file = path.with_suffix(".displaced")
    connect, candidates = sqlite3.connect, []

    def substitute_readback_then_restore(database, *args, **kwargs):
        url = urlsplit(str(database))
        if Path(unquote(url.path)) != path or url.query != "mode=ro":
            return connect(database, *args, **kwargs)
        if replacement == "root":
            root.rename(displaced_root)
            foreign_root.rename(root)
        else:
            path.rename(displaced_file)
            foreign_path.rename(path)
        try:
            candidate = connect(database, *args, **kwargs)
            candidates.append(candidate)
            return candidate
        finally:
            if replacement == "root":
                root.rename(foreign_root)
                displaced_root.rename(root)
            else:
                path.rename(foreign_path)
                displaced_file.rename(path)

    monkeypatch.setattr(sqlite3, "connect", substitute_readback_then_restore)
    try:
        with pytest.raises(sqlite3.OperationalError, match="connection file changed"):
            store.durable_fingerprint()
        assert len(candidates) == 1
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            candidates[0].execute("SELECT 1")
        binding.require_current(path, initial=False)
        assert path.read_bytes() == original_bytes
        assert foreign_path.read_bytes() == foreign_bytes
        monkeypatch.setattr(sqlite3, "connect", connect)
        assert store.durable_fingerprint() == expected
        assert store.list_executions() == []
    finally:
        for candidate in candidates:
            candidate.close()
        store.close()
        await runtime.close()
        runtime._handles.close()


def runtime_for(fixture, monkeypatch):
    from vibe.trading_bot.api import health

    monkeypatch.setattr(health, "_health_state", health.HealthState(
        websocket_connected=True, recent_heartbeat=True,
    ))
    runtime = module.AzureSessionRuntime()
    runtime.identity, runtime.session, runtime.manifest = fixture.identity, fixture.session, fixture.calendar
    runtime.fence = fixture.fence
    runtime.reader = AsyncMock(spec=AzureOwnerReader, return_value=fixture.owner)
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
        admission_invalidator=runtime.invalidate_admission,
    )
    fixture.broker.entry_guard = runtime.entry_guard
    fixture.broker.account_base_currency = "USD"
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
async def test_application_shutdown_request_immediately_blocks_actual_runtime_readmission_and_sdk_entry(
    fixture, monkeypatch, tmp_path,
):
    from vibe.trading_bot.brokers.base import BrokerOrder
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator
    from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine

    runtime, now = runtime_for(fixture, monkeypatch)
    driver = TradingOrchestrator(config=settings_for(tmp_path), testing_mode=True)
    unused_broker = driver._shared_ib_broker
    driver._shared_ib_broker = fixture.broker
    driver.exchange = InteractiveBrokersExecutionEngine(fixture.broker)
    driver.config.broker.ib_account_id = fixture.broker.account_id
    driver.config.broker.ib_client_id = fixture.broker.client_id
    driver.azure_runtime = runtime
    try:
        await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
        runtime.require_admission()
        original_risk = fixture.risk.state_path.read_bytes()
        driver.request_shutdown()
        assert runtime._entry_close_requested and not runtime._stopping
        assert driver._shutdown_event.is_set()
        runtime.reader.begin_close.assert_not_called()
        with pytest.raises(LifecycleBlocked):
            runtime.require_admission()
        with pytest.raises(LifecycleBlocked, match="opening authority"):
            await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
        with pytest.raises(LifecycleBlocked):
            await fixture.broker.submit_order(
                BrokerOrder("QQQ", "buy", 1, order_role="entry"), qualified_contract=object(),
            )
        fixture.broker.ib.placeOrder.assert_not_called()
        fixture.broker.ib.cancelOrder.assert_not_called()
        assert fixture.risk.state_path.read_bytes() == original_risk
    finally:
        await runtime.close()
        for store in (
            driver.trade_store, driver.operational_metrics_store, driver.dashboard_store,
            driver.dashboard_price_store, driver.dashboard_outbox_store,
        ):
            if store is not None:
                store.close()
        if unused_broker is not None:
            unused_broker.execution_store.close()


def actual_stop_driver(fixture, monkeypatch, tmp_path):
    from ib_insync import IB
    from ib_insync.client import Client
    from vibe.tests.trading_bot.test_interactive_brokers_api import ControlledTransport
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import (
        _shutdown_driver, _synthetic_publication_ack,
    )
    from vibe.trading_bot.brokers import interactive_brokers as broker_module
    from vibe.trading_bot.core import orchestrator as orchestrator_module
    from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine
    from vibe.trading_bot.publishing.remote_data_publisher import RemoteDataPublisher

    with monkeypatch.context() as context:
        context.setattr(broker_module, "IB", IB)
        broker = broker_module.InteractiveBrokersAPI(
            account_id=fixture.broker.account_id, client_id=201,
            execution_db_path=str(tmp_path / "native-stop.db"),
        )
    client = broker.ib.client
    client.connState, client._apiReady = Client.CONNECTED, True
    broker.ib.wrapper.accounts = [broker.account_id]
    transport = ControlledTransport(client.conn)
    client.conn.transport = transport
    for request in ("reqPositionsAsync", "reqAllOpenOrdersAsync", "reqExecutionsAsync"):
        monkeypatch.setattr(broker.ib, request, AsyncMock(return_value=[]))
    monkeypatch.setattr(broker.ib, "cancelOrder", Mock(side_effect=AssertionError("Venue cancellation")))
    scoped = SimpleNamespace(**{**vars(fixture), "broker": broker})
    runtime, now = runtime_for(scoped, monkeypatch)
    driver = _shutdown_driver(tmp_path, actual_ib_owner=True)
    driver.azure_runtime, driver._shared_ib_broker = runtime, broker
    driver.exchange = InteractiveBrokersExecutionEngine(broker)
    driver.config.broker.ib_account_id, driver.config.broker.ib_client_id = broker.account_id, broker.client_id
    driver.portfolio_risk_manager = fixture.risk
    driver.remote_data_publisher = RemoteDataPublisher(
        driver.dashboard_outbox_store, SimpleNamespace(publish=AsyncMock(side_effect=_synthetic_publication_ack)),
    )
    clock = Mock(wraps=datetime)
    clock.now.return_value = now
    monkeypatch.setattr(orchestrator_module, "datetime", clock)
    return driver, runtime, broker, transport, now


def retained_fence_phase(fixture):
    with closing(sqlite3.connect(fixture.fence.path.absolute().as_uri() + "?mode=ro", uri=True)) as connection:
        return connection.execute(
            "SELECT phase FROM daily_lifecycle WHERE session=?", (fixture.identity.session,),
        ).fetchone()[0]


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native configured checkpoint and actual SDK closure")
@pytest.mark.parametrize("fault", [None, "checkpoint", "late_order"])
async def test_integrated_bot_checkpoint_precedes_actual_sdk_stop(
    fixture, monkeypatch, tmp_path, restored_logging, fault,
):
    import runpy
    MemoryStorage = runpy.run_path(
        str(Path(__file__).resolve().parents[3] / "tests" / "deploy" / "test_azure_recovery_sets.py")
    )["MemoryStorage"]
    from vibe.common.indicators.engine import IncrementalIndicatorEngine
    from vibe.common.risk import PositionSizer
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.tests.trading_bot.test_source_closure import _source, _history
    from vibe.trading_bot.config import logging_config
    from vibe.trading_bot.core.owned_indicator_state import OwnedIndicatorStateStore
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager
    from vibe.trading_bot.execution.order_manager import OrderManager
    from vibe.trading_bot.execution.trade_executor import TradeExecutor
    from vibe.trading_bot.brokers import interactive_brokers
    from vibe.trading_bot.core import orchestrator
    from vibe.trading_bot.core.daily_lifecycle import DailyFence
    from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager

    bot_root = tmp_path / "configured-bot"
    bot_root.mkdir()
    fence_path = bot_root / "lifecycle.db"
    with closing(sqlite3.connect(fixture.fence.path)) as source, closing(sqlite3.connect(fence_path)) as target:
        source.backup(target)
    risk_path = bot_root / "risk.json"
    risk_path.write_bytes(fixture.risk.state_path.read_bytes())
    risk = PortfolioRiskManager(
        fixture.risk.config, fixture.risk.position_sizer, state_path=risk_path,
        require_durable_state=True, account_base_currency="USD", expected_account_id=fixture.broker.account_id,
    )
    risk.begin_session(fixture.risk.session_date)
    scoped = SimpleNamespace(**{**vars(fixture), "fence": DailyFence(fence_path), "risk": risk})
    driver, runtime, broker, transport, _ = actual_stop_driver(scoped, monkeypatch, bot_root)
    now = fixture.session.closes + timedelta(minutes=30)
    clock = Mock(wraps=datetime)
    clock.now.return_value = now
    for consumer in (module, orchestrator, interactive_brokers):
        monkeypatch.setattr(consumer, "datetime", clock)
    fixture.owner["observed_at"] = now.isoformat()
    runtime._startup_broker = broker
    runtime._prepared_settings = driver.config
    driver.config.dashboard.supabase_service_key = "synthetic-excluded-service-key"
    driver.config.broker.ib_execution_db_path = str(broker.execution_store.db_path)
    runtime._binding["policy"] = {"storage": "syntheticstorage"}
    roots = {"data/trading-bot": bot_root, "logs/trading-bot": tmp_path / "logs", "deployment": tmp_path / "deployment"}
    for prefix, root in roots.items():
        root.mkdir(exist_ok=True)
        monkeypatch.setitem(module.ROOTS, prefix, root)
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        runtime._handles.callback(os.close, descriptor)
        row = os.fstat(descriptor)
        runtime._roots[root] = descriptor, row.st_dev, row.st_ino
    monkeypatch.setattr(logging_config, "get_log_directory", lambda environment: roots["logs/trading-bot"])
    driver.logging_source = logging_config.setup_owned_logging(environment="production")
    state_dir = bot_root / "indicator-state"
    store = OwnedIndicatorStateStore(state_dir, expected_uid=os.getuid())
    driver.indicator_engine = IncrementalIndicatorEngine(state_dir=state_dir, state_store=store)
    _, driver.data_manager = _source(bot_root, monkeypatch, lambda *args: _history())
    driver.trade_executor = TradeExecutor(driver.exchange, OrderManager(driver.exchange), PositionSizer(risk_pct=.01))
    manager = driver.cooldown_manager = CooldownPhaseManager(driver)
    monkeypatch.setattr(manager, "_run_parity_report", AsyncMock(return_value=None))
    storage = MemoryStorage()
    storage.close = lambda: None
    monkeypatch.setattr(module, "AzureRecoveryStorage", lambda name, **kwargs: storage)
    if fault == "checkpoint":
        storage.corrupt_readback = True
    elif fault == "late_order":
        original = storage.create

        def uploaded(name, source):
            original(name, source)
            broker.ib.reqAllOpenOrdersAsync.return_value = [SimpleNamespace(order=SimpleNamespace(account=broker.account_id))]

        monkeypatch.setattr(storage, "create", uploaded)
    stopping = asyncio.create_task(driver.shutdown())
    try:
        if fault is None:
            await asyncio.wait_for(transport.close_started.wait(), 5)
            assert any(name.startswith("checkpoints/") and name.endswith("manifest.json") for name in storage.objects)
            assert not any(name.startswith("sets/") for name in storage.objects)
            assert runtime._checkpoint_evidence and driver._application_stop_evidence is None
            transport.finish()
            await asyncio.wait_for(stopping, 5)
            assert driver._application_stop_evidence["broker"]["flat_and_settled"] is True
            assert driver._application_stop_evidence["fence"] == "closed"
            assert len(driver._application_stop_evidence["databases"]) == 7
            path = roots["deployment"] / f"stop-{runtime.identity.sha}.json"
            assert json.loads(path.read_bytes()) == driver._application_stop_evidence
            assert driver._registered_stores_closed
        else:
            with pytest.raises((LifecycleBlocked, RuntimeError), match="readback|unsafe"):
                await asyncio.wait_for(stopping, 5)
            assert broker.ib.isConnected() and not transport.close_started.is_set()
            assert driver._application_stop_evidence is None
            assert not (roots["deployment"] / f"stop-{runtime.identity.sha}.json").exists()
        broker.ib.cancelOrder.assert_not_called()
    finally:
        transport.finish()
        await asyncio.gather(stopping, return_exceptions=True)
        await runtime.close()
        if not store._handles_closed:
            await store.close(2)
        if not driver.logging_source.handler._disposed:
            await driver.logging_source.close(2)
        await driver.remote_data_publisher.close(2)
        await risk.close_state_source(2)
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)
        runtime._handles.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native actual risk parent/root descriptors")
@pytest.mark.parametrize("namespace", ["original", "foreign_root"])
async def test_actual_sdk_cleanup_retains_native_risk_file_inventory_without_projection_credit(
    fixture, monkeypatch, tmp_path, namespace,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core import durable_files
    from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    old_risk = fixture.risk
    await old_risk.close_state_source(1)
    path = tmp_path / "risk-data" / "local" / "session_risk_state.json"
    path.parent.mkdir(parents=True)
    durable_files.atomic_write_durable(path, old_risk.state_path.read_bytes())
    with ExitStack() as handles:
        root_descriptor = os.open(path.parent.parent, os.O_RDONLY | os.O_DIRECTORY)
        handles.callback(os.close, root_descriptor)
        parent_descriptor = os.open(path.parent.name, os.O_RDONLY | os.O_DIRECTORY, dir_fd=root_descriptor)
        handles.callback(os.close, parent_descriptor)
        root_row, parent_row = os.fstat(root_descriptor), os.fstat(parent_descriptor)
        binding = durable_files.DurableFileBinding(
            path, path.parent.parent, root_descriptor, (root_row.st_dev, root_row.st_ino),
            parent_descriptor, (parent_row.st_dev, parent_row.st_ino),
            durable_files._signature(path.stat()), os.getuid(),
        )
        risk = PortfolioRiskManager(
            old_risk.config, old_risk.position_sizer, state_path=path,
            require_durable_state=True, account_base_currency="USD", file_binding=binding,
        )
        risk.begin_session(old_risk.session_date)
        driver.portfolio_risk_manager = risk
        raw = path.read_bytes()
        clone, displaced = tmp_path / "foreign-risk-data", tmp_path / "displaced-risk-data"
        if namespace == "foreign_root":
            shutil.copytree(binding.root, clone)
            binding.root.rename(displaced)
            clone.rename(binding.root)
        stopping = asyncio.create_task(driver.shutdown())
        try:
            if namespace == "foreign_root":
                with pytest.raises(durable_files.DurableFileError):
                    await asyncio.wait_for(stopping, 2)
                assert not transport.close_started.is_set() and broker.ib.isConnected()
                assert driver._risk_source_inventory is None and driver._retained_source_inventory is None
                assert not runtime._stopping and not risk._state_source_owner._closing
                retained = driver._shutdown_task
                binding.root.rename(clone)
                displaced.rename(binding.root)
                with pytest.raises(durable_files.DurableFileError):
                    await driver.shutdown()
                assert driver._shutdown_task is retained and retained.done()
                assert path.read_bytes() == (clone / "local" / path.name).read_bytes() == raw
                driver.remote_data_publisher.destination.publish.assert_not_awaited()
                return
            await asyncio.wait_for(transport.close_started.wait(), 2)
            transport.finish()
            await asyncio.wait_for(stopping, 2)
            inventory = driver._retained_source_inventory["risk_state"]["file_inventory"]
            assert inventory == {
                "provenance": "native_bound", "size_bytes": len(raw),
                "content_sha256": hashlib.sha256(raw).hexdigest(),
                "publication_role": "local_only", "projection": "unverified",
            }
            assert driver._shutdown_owner.risk_file_binding is binding
            assert driver._retained_source_inventory["publication_coverage"] == "unverified"
            assert risk.retained_state_file_inventory() == inventory
            assert os.fstat(root_descriptor).st_ino == binding.root_identity[1]
            assert os.fstat(parent_descriptor).st_ino == binding.parent_identity[1]
            assert path.read_bytes() == raw
            driver.remote_data_publisher.destination.publish.assert_not_awaited()
        finally:
            if displaced.exists():
                binding.root.rename(clone)
                displaced.rename(binding.root)
            transport.finish()
            await asyncio.gather(stopping, return_exceptions=True)
            await runtime.close()
            broker.ib.disconnect()
            transport.finish()
            broker.execution_store.close()
            _close_driver_stores(driver)


@pytest.mark.skipif(os.name != "posix", reason="Native actual runtime file candidate/parent authority")
@pytest.mark.parametrize("candidate", ["original", "foreign_parent", "foreign_file"])
def test_runtime_risk_binding_uses_actual_original_parent_and_recovery_signature(
    tmp_path, monkeypatch, candidate,
):
    from vibe.tests.trading_bot.test_portfolio_risk import _config, _snapshot
    from vibe.common.risk import PositionSizer
    from vibe.trading_bot.core import durable_files
    from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager

    root, clone = tmp_path / "data", tmp_path / "foreign-data"
    (root / "local").mkdir(parents=True)
    path = root / "local" / "session_risk_state.json"
    seed = PortfolioRiskManager(
        _config(), PositionSizer(risk_pct=.01), state_path=path,
        require_durable_state=True, account_base_currency="USD",
    )
    seed.record_snapshot(_snapshot())
    shutil.copytree(root, clone)
    raw = path.read_bytes()
    runtime = module.AzureSessionRuntime()
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    runtime._handles.callback(os.close, descriptor)
    metadata = os.fstat(descriptor)
    runtime._roots[root] = (descriptor, metadata.st_dev, metadata.st_ino)
    runtime._files[path] = durable_files._signature(path.stat())
    runtime._binding = {"synthetic": True}
    monkeypatch.setitem(module.ROOTS, "data/trading-bot", root)
    native_binding = module.DurableFileBinding

    def bound(*args):
        # Commissioning UID1000 is separate; all file/descriptor operations are native.
        assert args[-1] == 1000
        return native_binding(*args[:-1], os.getuid())

    monkeypatch.setattr(module, "DurableFileBinding", bound)
    opening, candidates = os.open, []

    def opened(name, flags, *args, **kwargs):
        if candidate == "foreign_parent" and name == "local" and kwargs.get("dir_fd") == descriptor:
            selected = opening(clone / "local", flags)
        elif candidate == "foreign_file" and name == path.name and "dir_fd" in kwargs:
            selected = opening(clone / "local" / path.name, flags)
        else:
            return opening(name, flags, *args, **kwargs)
        candidates.append(selected)
        return selected

    monkeypatch.setattr(module.os, "open", opened)
    try:
        if candidate == "original":
            binding = runtime.bind_risk_state(path)
            assert runtime.bind_risk_state(path) is binding
            assert durable_files.read_regular_file(path, file_binding=binding, initial=True) == raw
            assert binding.root_descriptor == descriptor
        else:
            with pytest.raises(durable_files.DurableFileError):
                runtime.bind_risk_state(path)
            assert runtime._state_bindings == {}
            assert candidates
            for selected in candidates:
                with pytest.raises(OSError):
                    os.fstat(selected)
        assert path.read_bytes() == (clone / "local" / path.name).read_bytes() == raw
    finally:
        runtime._handles.close()


@pytest.mark.asyncio
async def test_actual_sdk_cleanup_joins_original_risk_writer_without_file_snapshot_credit(
    fixture, monkeypatch, tmp_path,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.execution.portfolio_risk import DAILY_LOSS_LIMIT

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    risk = driver.portfolio_risk_manager
    stopping = asyncio.create_task(driver.shutdown())
    try:
        await asyncio.wait_for(transport.close_started.wait(), 2)
        assert not risk._source_work._closing
        risk.halt(DAILY_LOSS_LIMIT)
        raw = risk.state_path.read_bytes()
        transport.finish()
        await asyncio.wait_for(stopping, 2)
        risk.assert_state_source_closed()
        assert driver._retained_source_inventory["risk_state"] == {
            "status": "joined_state_writer", "file_inventory": "unverified",
            "final_projection": "unverified", "source_coverage": "unverified",
        }
        assert driver._shutdown_owner.risk_work is risk._source_work
        assert risk.state_path.read_bytes() == raw
        with pytest.raises(RuntimeError, match="terminally sealed"):
            risk.halt("synthetic late halt")
        assert risk.state_path.read_bytes() == raw
        assert driver._retained_source_inventory["publication_coverage"] == "unverified"
        driver.remote_data_publisher.destination.publish.assert_not_awaited()
    finally:
        transport.finish()
        await asyncio.gather(stopping, return_exceptions=True)
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("attribute", [
    "_source_work", "require_durable_state", "_state_calls", "_state_count_lock", "file_binding",
])
async def test_first_stop_retains_risk_source_owner_before_actual_sdk_cleanup(
    fixture, monkeypatch, tmp_path, attribute,
):
    import threading
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.data.owned_work import OwnedSourceWork

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    risk = driver.portfolio_risk_manager
    original, raw = getattr(risk, attribute), risk.state_path.read_bytes()
    driver.request_shutdown()
    replacement = {
        "_source_work": OwnedSourceWork(), "require_durable_state": False,
        "_state_calls": threading.local(), "_state_count_lock": threading.Lock(), "file_binding": object(),
    }
    setattr(risk, attribute, replacement[attribute])
    try:
        with pytest.raises(RuntimeError, match="management/E0 stop ownership"):
            await driver.shutdown()
        assert driver._shutdown_task is None
        assert broker.ib.isConnected() and not transport.close_started.is_set()
        assert driver._azure_broker_closure is None and driver._retained_source_inventory is None
        assert not driver._registered_stores_closed and not risk._state_source_owner._closing
        assert risk.state_path.read_bytes() == raw
        setattr(risk, attribute, original)
        with pytest.raises(RuntimeError, match="Risk state source failed"):
            await driver.shutdown()
        retained = driver._shutdown_task
        assert broker.ib.isConnected() and not transport.close_started.is_set()
        with pytest.raises(RuntimeError, match="Risk state source failed"):
            await driver.shutdown()
        assert driver._shutdown_task is retained
    finally:
        setattr(risk, attribute, original)
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_actual_risk_read_failure_blocks_sdk_closure_and_preserves_failed_history(
    fixture, monkeypatch, tmp_path,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.durable_files import DurableFileError

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    risk = driver.portfolio_risk_manager
    raw = b'{"synthetic_retained_unknown_history":'
    risk.state_path.write_bytes(raw)
    with pytest.raises(DurableFileError, match="Verified session-risk readback"):
        risk.verify_durable_state()
    try:
        with pytest.raises(RuntimeError, match="Risk state source failed"):
            await driver.shutdown()
        assert broker.ib.isConnected() and not transport.close_started.is_set()
        assert risk.state_path.read_bytes() == raw
        assert driver._azure_broker_closure is None and driver._risk_source_inventory is None
        assert not driver._registered_stores_closed
        assert not runtime._stopping and not driver.trade_store._connections._sealed.is_set()
        driver.remote_data_publisher.destination.publish.assert_not_awaited()
    finally:
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", ["removed", "same_session"])
async def test_actual_sdk_terminal_report_context_change_cannot_publish_and_restore_in_ack(
    fixture, monkeypatch, tmp_path, supabase_http, replacement,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager
    from vibe.trading_bot.publishing.remote_data_publisher import SupabaseRestDestination

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    driver.ruleset = RuleSetLoader.from_name("orb_resting_stop_paper_5sym")
    driver.cooldown_manager = CooldownPhaseManager(driver)
    driver.remote_data_publisher.destination = SupabaseRestDestination("https://example.supabase.co", "synthetic")
    stamp = fixture.identity.session + "T13:30:00+00:00"
    connection = driver.trade_store._get_connection()
    connection.execute(
        """INSERT INTO trades(trade_id,account_id,symbol,side,quantity,entry_price,
           entry_time,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        ("known", broker.account_id, "QQQ", "buy", 1, 100, stamp, stamp, stamp),
    )
    connection.commit()
    outbox = driver.dashboard_outbox_store
    event = list(driver.trade_store.iter_strict_publish_events(fixture.identity.session))[0]
    outbox.enqueue_event(event)
    claim = outbox.claim_pending(1, "synthetic")[0]
    outbox.mark_dead_letter(event.event_id, "retained failure", expected_payload_version=claim["payload_version"])
    original, failures = outbox.get_event(event.event_id), outbox.get_failures()
    substitute = module.AzureSessionRuntime()
    substitute.identity = runtime.identity

    async def change_during_history(*args):
        await asyncio.sleep(0)
        driver.azure_runtime = None if replacement == "removed" else substitute
        return None

    def restore_in_ack(**kwargs):
        driver.azure_runtime = runtime
        return [supabase_http[0].post.call_args.kwargs["json"]]

    monkeypatch.setattr(driver.exchange, "fetch_session_minute_bars", change_during_history)
    supabase_http[1].json.side_effect = restore_in_ack
    try:
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await driver.shutdown()
        retained = driver.cooldown_manager._finalize_task
        assert outbox.get_event(event.event_id) == original and outbox.get_failures() == failures
        assert len(outbox.get_event_successors(event.event_id)) == 1
        supabase_http[0].post.assert_not_called()
        assert not (tmp_path / "parity_reports" / f"{fixture.identity.session}.json").exists()
        assert broker.ib.isConnected() and not transport.close_started.is_set()
        assert driver._azure_broker_closure is None and not driver._registered_stores_closed
        driver.azure_runtime = runtime
        with pytest.raises(RuntimeError, match="Retained data source failed"):
            await driver.cooldown_manager.finalize_reports_for_stop(2)
        assert driver.cooldown_manager._finalize_task is retained
        with pytest.raises(RuntimeError, match="unverified"):
            driver.cooldown_manager._source_work.assert_closed()
    finally:
        driver.azure_runtime = runtime
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)
        await substitute.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("binding_mode", [
    "unbound",
    pytest.param("native_bound", marks=pytest.mark.skipif(
        os.name != "posix", reason="Native retained descriptor/SQLite authority",
    )),
])
async def test_actual_sdk_cleanup_inventories_closed_fence_without_crediting_unknown_history(
    fixture, monkeypatch, tmp_path, file_authority_extension, binding_mode,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.daily_lifecycle import DailyFence
    from vibe.trading_bot.storage import sqlite_store

    handles = ExitStack()
    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    stopping = None
    try:
        if binding_mode == "native_bound":
            monkeypatch.setattr(sqlite_store, "FILE_AUTHORITY_EXTENSION", file_authority_extension)
            path = runtime.fence.path.absolute()
            runtime.fence.seal_and_close(1)
            descriptor = os.open(path, os.O_RDONLY)
            handles.callback(os.close, descriptor)
            root_descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            handles.callback(os.close, root_descriptor)
            root = os.fstat(root_descriptor)
            binding = sqlite_store.SQLiteFileBinding(
                path, sqlite_store.file_signature(os.fstat(descriptor)), descriptor,
                path.parent, root_descriptor, (root.st_dev, root.st_ino),
            )
            runtime.fence = runtime.entry_guard.fence = DailyFence(path, file_binding=binding)
        with runtime.fence.transaction() as connection:
            connection.execute("CREATE TABLE unknown_history(value REAL)")
            connection.executemany("INSERT INTO unknown_history VALUES (?)", [(float("inf"),), (float("-inf"),)])
        stopping = asyncio.create_task(driver.shutdown())
        await asyncio.wait_for(transport.close_started.wait(), 2)
        transport.finish()
        await asyncio.wait_for(stopping, 2)
        inventory = driver._retained_source_inventory["daily_fence"]
        assert inventory["status"] == "joined_registered"
        assert inventory["provenance"] == ("native_bound" if binding_mode == "native_bound" else "unverified")
        assert inventory["tables"]["daily_lifecycle"]["publication_role"] == "local_only"
        assert inventory["tables"]["unknown_history"]["publication_role"] == "unsupported_unverified"
        assert inventory["tables"]["unknown_history"]["row_count"] == 2
        assert inventory["tables"]["unknown_history"]["rows_sha"] == (
            runtime.fence.retained_inventory()["tables"]["unknown_history"]["rows_sha"]
        )
        assert driver._retained_source_inventory["publication_coverage"] == "unverified"
        driver.remote_data_publisher.destination.publish.assert_not_awaited()
        with closing(sqlite3.connect(fixture.fence.path.absolute().as_uri() + "?mode=ro", uri=True)) as connection:
            assert connection.execute("SELECT value FROM unknown_history").fetchall() == [
                (float("inf"),), (float("-inf"),),
            ]
        with pytest.raises(RuntimeError, match="terminally sealed"):
            with runtime.fence.transaction():
                pytest.fail("Application inventory cannot reopen a fence writer")
    finally:
        transport.finish()
        if stopping is not None:
            await asyncio.gather(stopping, return_exceptions=True)
        try:
            await runtime.close()
            broker.ib.disconnect()
            transport.finish()
            broker.execution_store.close()
            _close_driver_stores(driver)
        finally:
            handles.close()


@pytest.mark.asyncio
async def test_actual_sdk_fence_inventory_refuses_unsupported_owner_before_store_disposal(
    fixture, monkeypatch, tmp_path,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.daily_lifecycle import DailyFence

    class UnsupportedFence(DailyFence):
        pass

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    runtime.fence.seal_and_close(1)
    runtime.fence = runtime.entry_guard.fence = UnsupportedFence(runtime.fence.path)
    connection = driver.trade_store._get_connection()
    stopping = asyncio.create_task(driver.shutdown())
    try:
        await asyncio.wait_for(transport.close_started.wait(), 2)
        transport.finish()
        with pytest.raises(RuntimeError, match="Fence inventory requires the reviewed actual source owner"):
            await asyncio.wait_for(stopping, 2)
        assert connection.execute("SELECT 1").fetchone()[0] == 1
        assert not driver.trade_store._connections._sealed.is_set()
        assert driver._retained_source_inventory is None and not driver._registered_stores_closed
    finally:
        transport.finish()
        await asyncio.gather(stopping, return_exceptions=True)
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", ["runtime", "guard", "registry", "path", "binding"])
async def test_first_stop_retains_original_fence_before_any_sdk_or_publisher_cleanup(
    fixture, monkeypatch, tmp_path, replacement,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.daily_lifecycle import DailyFence
    from vibe.trading_bot.storage.sqlite_store import SQLiteConnectionRegistry

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    original = runtime.fence
    fields = (original._connections, original.path, original.file_binding)
    substitute = DailyFence(tmp_path / "foreign-fence.db")
    try:
        driver.request_shutdown()
        if replacement == "runtime":
            runtime.fence = substitute
        elif replacement == "guard":
            runtime.entry_guard.fence = substitute
        elif replacement == "registry":
            original._connections = SQLiteConnectionRegistry()
        elif replacement == "path":
            original.path = substitute.path
        else:
            original.file_binding = object()
        with pytest.raises(RuntimeError, match="daily fence stop ownership changed"):
            await driver.shutdown()
        assert broker.ib.isConnected() and not transport.close_started.is_set()
        assert not driver.remote_data_publisher._closing
        assert driver._azure_broker_closure is None and not driver._registered_stores_closed
        assert runtime._entry_close_requested and runtime.entry_guard._closed
        with pytest.raises(RuntimeError, match="unverified"):
            substitute.assert_connections_closed()
    finally:
        runtime.fence = runtime.entry_guard.fence = original
        original._connections, original.path, original.file_binding = fields
        await runtime.close()
        await driver.remote_data_publisher.close(1)
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)
        substitute.seal_and_close(1)


@pytest.mark.asyncio
async def test_retained_runtime_close_does_not_seal_replacement_fence_after_join(fixture, monkeypatch, tmp_path):
    from vibe.trading_bot.core.daily_lifecycle import DailyFence

    runtime, now = runtime_for(fixture, monkeypatch)
    original = runtime.fence
    substitute = DailyFence(tmp_path / "foreign-fence.db")
    entered, release = asyncio.Event(), asyncio.Event()

    async def close_reader():
        entered.set()
        await release.wait()

    runtime.reader.close = close_reader
    closing_runtime = asyncio.create_task(runtime.close())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        runtime.fence = runtime.entry_guard.fence = substitute
        release.set()
        with pytest.raises(LifecycleBlocked, match="closure ownership changed"):
            await closing_runtime
        retained = runtime._close_task
        runtime.fence = runtime.entry_guard.fence = original
        with pytest.raises(LifecycleBlocked, match="closure ownership changed"):
            await runtime.close()
        assert runtime._close_task is retained
        with pytest.raises(RuntimeError, match="unverified"):
            substitute.assert_connections_closed()
    finally:
        release.set()
        await asyncio.gather(closing_runtime, return_exceptions=True)
        runtime.fence = runtime.entry_guard.fence = original
        original.seal_and_close(1)
        substitute.seal_and_close(1)


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["exit", "protective_stop"])
async def test_entry_only_stop_retains_actual_sdk_exposure_transmissions(
    fixture, monkeypatch, tmp_path, role,
):
    from ib_insync import Stock
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.brokers.base import BrokerOrder

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    try:
        await runtime.admit(broker, fixture.risk, ready_warmup(now))
        original_risk = fixture.risk.state_path.read_bytes()
        driver.request_shutdown()
        await runtime.fence_entries_for_stop()
        assert retained_fence_phase(fixture) == "fenced"
        with pytest.raises(LifecycleBlocked):
            await broker.submit_order(
                BrokerOrder("QQQ", "buy", 1, order_role="entry"), qualified_contract=Stock("QQQ"),
            )
        assert transport.writes == 0
        order = BrokerOrder(
            "QQQ", "sell", 1, order_type="stop" if role == "protective_stop" else "market",
            stop_price=99 if role == "protective_stop" else None,
            order_role=role, exit_reason="protective_stop" if role == "protective_stop" else "stop_loss",
        )
        assert await broker.submit_order(order, qualified_contract=Stock("QQQ")) is not None
        assert transport.writes > 0
        assert broker.execution_store.list_submitted_orders()[0]["order_role"] == role
        broker.ib.cancelOrder.assert_not_called()
        assert broker.ib.isConnected() and not runtime._stopping
        runtime.reader.begin_close.assert_not_called()
        assert fixture.risk.state_path.read_bytes() == original_risk
    finally:
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["position", "pending_cancel"])
async def test_actual_run_keeps_original_management_alive_until_fresh_broker_flatness(
    fixture, monkeypatch, tmp_path, state,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    await runtime.admit(broker, fixture.risk, ready_warmup(now))
    original_risk = fixture.risk.state_path.read_bytes()
    entered, release, managed = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def cycle(*, management_only=False):
        if not management_only:
            entered.set()
            await release.wait()
        else:
            managed.set()
            await release.wait()
        return True

    driver._trading_cycle = cycle
    monkeypatch.setattr(
        "vibe.trading_bot.core.orchestrator.start_health_server_task", AsyncMock(return_value=None),
    )
    running = asyncio.create_task(driver.run())
    stopping = None
    try:
        await asyncio.wait_for(entered.wait(), 2)
        if state == "position":
            broker.ib.reqPositionsAsync.return_value = [SimpleNamespace(account=broker.account_id, position=1)]
        else:
            broker.ib.reqAllOpenOrdersAsync.return_value = [SimpleNamespace(
                order=SimpleNamespace(account=broker.account_id, clientId=202),
                orderStatus=SimpleNamespace(status="PendingCancel"),
            )]
        driver.request_shutdown()
        assert driver._running and driver._stop_requested.is_set() and not driver._shutdown_event.is_set()
        stopping = asyncio.create_task(driver.shutdown())
        release.set()
        await asyncio.wait_for(managed.wait(), 2)
        release.clear()
        assert driver._shutdown_owner.runtime is runtime
        assert not runtime._stopping and broker.ib.isConnected()
        runtime.reader.begin_close.assert_not_called()
        assert not driver.remote_data_publisher._closing and not transport.close_started.is_set()
        assert not stopping.done() and fixture.risk.state_path.read_bytes() == original_risk
        broker.ib.reqPositionsAsync.return_value = []
        broker.ib.reqAllOpenOrdersAsync.return_value = []
        release.set()
        await asyncio.wait_for(transport.close_started.wait(), 3)
        transport.finish()
        await asyncio.wait_for(asyncio.gather(running, stopping), 3)
        assert driver._azure_broker_closure is not None and driver._registered_stores_closed
        assert runtime._entry_close_task.done() and runtime._close_task.done()
        assert retained_fence_phase(fixture) == "fenced"
        assert fixture.risk.state_path.read_bytes() == original_risk
        broker.ib.cancelOrder.assert_not_called()
        assert transport.writes == 0
    finally:
        release.set()
        driver._shutdown_event.set()
        transport.finish()
        await asyncio.gather(running, *([stopping] if stopping is not None else []), return_exceptions=True)
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", [
    "warmup", "market_idle", "cooldown_idle", "cooldown_processing", "cycle_error",
])
@pytest.mark.parametrize("nonflat", [False, True])
async def test_active_main_real_wait_wakes_for_entry_stop_without_sealing_management(
    fixture, monkeypatch, tmp_path, phase, nonflat,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager
    from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    await runtime.admit(broker, fixture.risk, ready_warmup(now))
    original_risk = fixture.risk.state_path.read_bytes()
    driver._testing_mode = False
    driver._base_cycle_interval = .02
    driver.market_scheduler = SimpleNamespace(
        now=lambda: now, timezone=timezone.utc,
        should_bot_be_active=lambda: phase in {"warmup", "cycle_error"},
        is_warmup_phase=lambda: phase == "warmup", is_market_open=lambda: phase == "cycle_error",
        get_open_time=lambda: now + timedelta(hours=1),
        get_warmup_time=lambda: now + timedelta(days=1) - timedelta(minutes=5),
        next_market_open=lambda: now + timedelta(days=1),
    )
    driver.warmup_manager = SimpleNamespace(execute=AsyncMock(return_value=True))
    driver.cooldown_manager = CooldownPhaseManager(driver)
    if phase != "warmup":
        driver.active_provider = InteractiveBrokersDataProvider(broker, owns_broker_lifecycle=False)
        driver.active_provider._connected = phase != "market_idle"
    if phase == "cooldown_idle":
        driver.cooldown_manager._cooldown_start_time = now - timedelta(minutes=6)
        driver.cooldown_manager._cooldown_started = True
        driver.cooldown_manager._market_closed_logged = True
    waiting, managed = asyncio.Event(), asyncio.Event()
    sleep = driver._sleep_until_shutdown
    observed_waits = []

    async def actual_sleep(seconds, *, wake_for_stop=True):
        if wake_for_stop:
            observed_waits.append(seconds)
            waiting.set()
        await sleep(seconds, wake_for_stop=wake_for_stop)

    async def management_cycle(*, management_only=False):
        if phase == "cycle_error" and not management_only:
            driver.request_shutdown()
            raise RuntimeError("Synthetic normal-cycle failure after entry stop")
        assert management_only
        managed.set()
        return True

    driver._sleep_until_shutdown = actual_sleep
    driver._trading_cycle = management_cycle
    monkeypatch.setattr(
        "vibe.trading_bot.core.orchestrator.start_health_server_task", AsyncMock(return_value=None),
    )
    if nonflat:
        broker.ib.reqPositionsAsync.return_value = [SimpleNamespace(account=broker.account_id, position=1)]
    running, stopping = asyncio.create_task(driver.run()), None
    try:
        await asyncio.wait_for(waiting.wait(), 2)
        assert observed_waits[0] >= (10 if phase == "cycle_error" else 30)
        driver.request_shutdown()
        assert not driver._shutdown_event.is_set() and not runtime._stopping
        runtime.reader.begin_close.assert_not_called()
        stopping = asyncio.create_task(driver.shutdown())
        if nonflat:
            await asyncio.wait_for(managed.wait(), 1)
            assert broker.ib.isConnected() and not transport.close_started.is_set()
            assert driver._running and not driver._shutdown_event.is_set()
            runtime.reader.begin_close.assert_not_called()
            assert not driver.remote_data_publisher._closing
            broker.ib.reqPositionsAsync.return_value = []
        await asyncio.wait_for(transport.close_started.wait(), 2)
        assert broker.ib.reqPositionsAsync.await_count >= 2
        transport.finish()
        await asyncio.wait_for(asyncio.gather(running, stopping), 2)
        assert driver._azure_broker_closure is not None and driver._registered_stores_closed
        assert fixture.risk.state_path.read_bytes() == original_risk
        broker.ib.cancelOrder.assert_not_called()
    finally:
        driver._shutdown_event.set()
        transport.finish()
        await asyncio.gather(running, *([stopping] if stopping is not None else []), return_exceptions=True)
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["entry_stop", "terminal", "caller_cancel", "timeout"])
async def test_main_wait_disposes_both_owned_event_waiters(tmp_path, monkeypatch, outcome):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import (
        _shutdown_driver, _close_driver_stores,
    )

    driver = _shutdown_driver(tmp_path)
    children = []
    entered = asyncio.Event()
    for event in (driver._shutdown_event, driver._stop_requested):
        original = event.wait

        async def retain_wait(wait=original):
            children.append(asyncio.current_task())
            if len(children) == 2:
                entered.set()
            return await wait()

        monkeypatch.setattr(event, "wait", retain_wait)
    waiting = asyncio.create_task(driver._sleep_until_shutdown(0 if outcome == "timeout" else 60))
    try:
        if outcome != "timeout":
            await asyncio.wait_for(entered.wait(), .5)
            if outcome == "entry_stop":
                driver._stop_requested.set()
            elif outcome == "terminal":
                driver._shutdown_event.set()
            else:
                waiting.cancel()
        if outcome == "caller_cancel":
            with pytest.raises(asyncio.CancelledError):
                await waiting
        else:
            await asyncio.wait_for(waiting, .5)
        assert len(children) == 2 and all(child.done() for child in children)
        if outcome == "entry_stop":
            assert not driver._shutdown_event.is_set()
    finally:
        driver._shutdown_event.set()
        await asyncio.gather(waiting, return_exceptions=True)
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_management_and_polling_cadence_wait_does_not_spin_on_latched_entry_stop(tmp_path):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import (
        _shutdown_driver, _close_driver_stores,
    )

    driver = _shutdown_driver(tmp_path)
    driver._stop_requested.set()
    waiting = asyncio.create_task(driver._sleep_until_shutdown(60, wake_for_stop=False))
    try:
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not waiting.done() and not driver._shutdown_event.is_set()
        driver._shutdown_event.set()
        await asyncio.wait_for(waiting, .5)
    finally:
        driver._shutdown_event.set()
        await waiting
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["joined", "late_position", "report_failed"])
async def test_actual_application_joins_report_and_rechecks_broker_before_irreversible_cleanup(
    fixture, monkeypatch, tmp_path, outcome,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    await runtime.admit(broker, fixture.risk, ready_warmup(now))
    manager = driver.cooldown_manager = CooldownPhaseManager(driver)
    entered, release = asyncio.Event(), asyncio.Event()

    async def report():
        entered.set()
        await release.wait()
        if outcome == "report_failed":
            raise OSError("Synthetic report persistence failure")
        return None

    monkeypatch.setattr(manager, "_run_parity_report", report)
    stopping = asyncio.create_task(driver.shutdown())
    try:
        await asyncio.wait_for(entered.wait(), 2)
        assert driver._shutdown_owner.cooldown is manager
        assert not runtime._stopping and broker.ib.isConnected() and not transport.close_started.is_set()
        assert not driver.remote_data_publisher._closing and not driver._registered_stores_closed
        runtime.reader.begin_close.assert_not_called()
        if outcome == "late_position":
            broker.ib.reqPositionsAsync.return_value = [SimpleNamespace(account=broker.account_id, position=1)]
        release.set()
        if outcome == "joined":
            await asyncio.wait_for(transport.close_started.wait(), 2)
            manager._source_work.assert_closed()
            transport.finish()
            await stopping
            assert driver._reporting_source_inventory == {
                "status": "joined", "parity": "unavailable_unverified",
                "source_coverage": "unverified", "delivery": "unverified",
            }
            assert driver._registered_stores_closed
        else:
            with pytest.raises(RuntimeError, match="unsafe|Retained data source failed"):
                await stopping
            assert not runtime._stopping and broker.ib.isConnected() and not transport.close_started.is_set()
            assert not driver.remote_data_publisher._closing and not driver._registered_stores_closed
            runtime.reader.begin_close.assert_not_called()
        assert broker.ib.reqPositionsAsync.await_count >= (2 if outcome != "report_failed" else 1)
    finally:
        release.set()
        await asyncio.gather(stopping, return_exceptions=True)
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_original_main_resumes_management_for_exposure_seen_after_retained_report(
    fixture, monkeypatch, tmp_path,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    await runtime.admit(broker, fixture.risk, ready_warmup(now))
    manager = driver.cooldown_manager = CooldownPhaseManager(driver)
    entered, managed = asyncio.Event(), asyncio.Event()
    calls = []
    driver._base_cycle_interval = .02
    driver._calculate_sleep_interval = lambda: 60

    async def cycle(*, management_only=False):
        (managed if management_only else entered).set()
        return True

    async def report():
        calls.append(True)
        broker.ib.reqPositionsAsync.return_value = [SimpleNamespace(account=broker.account_id, position=1)]
        return None

    driver._trading_cycle = cycle
    monkeypatch.setattr(manager, "_run_parity_report", report)
    monkeypatch.setattr(
        "vibe.trading_bot.core.orchestrator.start_health_server_task", AsyncMock(return_value=None),
    )
    running, stopping = asyncio.create_task(driver.run()), None
    try:
        await asyncio.wait_for(entered.wait(), 2)
        driver.request_shutdown()
        stopping = asyncio.create_task(driver.shutdown())
        await asyncio.wait_for(managed.wait(), 2)
        retained = manager._finalize_task
        manager._source_work.assert_closed()
        assert driver._running and not driver._shutdown_event.is_set()
        assert not runtime._stopping and broker.ib.isConnected() and not transport.close_started.is_set()
        runtime.reader.begin_close.assert_not_called()
        assert not driver.remote_data_publisher._closing
        broker.ib.reqPositionsAsync.return_value = []
        await asyncio.wait_for(transport.close_started.wait(), 2)
        transport.finish()
        await asyncio.wait_for(asyncio.gather(running, stopping), 2)
        assert manager._finalize_task is retained and calls == [True]
        assert driver._registered_stores_closed and driver._azure_broker_closure is not None
    finally:
        driver._shutdown_event.set()
        transport.finish()
        await asyncio.gather(running, *([stopping] if stopping is not None else []), return_exceptions=True)
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", ["manager", "work", "orchestrator"])
async def test_first_stop_retains_original_reporting_manager_and_work(
    fixture, monkeypatch, tmp_path, replacement,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.trading_bot.core.phases.cooldown import CooldownPhaseManager
    from vibe.trading_bot.data.owned_work import OwnedSourceWork

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    await runtime.admit(broker, fixture.risk, ready_warmup(now))
    original = driver.cooldown_manager = CooldownPhaseManager(driver)
    driver.request_shutdown()
    try:
        if replacement == "manager":
            driver.cooldown_manager = CooldownPhaseManager(driver)
        elif replacement == "work":
            original._source_work = OwnedSourceWork()
        else:
            original.orchestrator = SimpleNamespace()
        with pytest.raises(RuntimeError, match="daily reporting stop ownership changed"):
            await driver.shutdown()
        assert driver._shutdown_owner.cooldown is original and driver._shutdown_task is None
        assert not runtime._stopping and broker.ib.isConnected() and not transport.close_started.is_set()
        assert not driver.remote_data_publisher._closing
        runtime.reader.begin_close.assert_not_called()
    finally:
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["position", "pending_cancel", "missing_visibility", "unresolved_commission"])
async def test_actual_cleanup_refuses_unsafe_preflight_before_sealing_management_sources(
    fixture, monkeypatch, tmp_path, state,
):
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import (
        _close_driver_stores, _synthetic_ib_execution,
    )

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    try:
        await runtime.admit(broker, fixture.risk, ready_warmup(now))
        if state == "position":
            broker.ib.reqPositionsAsync.return_value = [SimpleNamespace(account=broker.account_id, position=1)]
        elif state == "pending_cancel":
            broker.ib.reqAllOpenOrdersAsync.return_value = [
                SimpleNamespace(order=SimpleNamespace(account=broker.account_id)),
            ]
        elif state == "unresolved_commission":
            broker.execution_store.upsert_execution({**_synthetic_ib_execution(), "commission": None})
        else:
            broker.ib.reqPositionsAsync.return_value = None
        with pytest.raises(RuntimeError, match="unsafe|visibility is unavailable"):
            await driver.shutdown()
        retained = driver._shutdown_task
        with pytest.raises(RuntimeError, match="unsafe|visibility is unavailable"):
            await driver.shutdown()
        assert driver._shutdown_task is retained and not runtime._stopping
        runtime.reader.begin_close.assert_not_called()
        assert broker.ib.isConnected() and not transport.close_started.is_set()
        assert not driver.remote_data_publisher._closing and not driver._registered_stores_closed
        assert driver._azure_broker_closure is None
        driver.trade_executor.order_manager.stop_local_producers.assert_not_awaited()
        broker.ib.cancelOrder.assert_not_called()
    finally:
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    "risk", "same_snapshot", "snapshot_value", "risk_path", "executor", "order_manager", "strategy",
])
async def test_first_stop_preserves_original_management_and_e0_objects(
    fixture, monkeypatch, tmp_path, change,
):
    from dataclasses import replace
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    try:
        await runtime.admit(broker, fixture.risk, ready_warmup(now))
        driver.request_shutdown()
        original = driver._shutdown_owner
        if change == "risk":
            driver.portfolio_risk_manager = None
        elif change == "same_snapshot":
            fixture.risk.snapshot = replace(fixture.risk.snapshot)
        elif change == "snapshot_value":
            fixture.risk.snapshot.__dict__["equity"] += 1
        elif change == "risk_path":
            fixture.risk.state_path = tmp_path / "different-risk.json"
        elif change == "executor":
            driver.trade_executor = SimpleNamespace(**vars(driver.trade_executor))
        elif change == "order_manager":
            driver.trade_executor.order_manager = None
        else:
            driver.strategy = object()
        with pytest.raises(RuntimeError, match="management/E0 stop ownership"):
            await driver.shutdown()
        assert driver._shutdown_owner is original and driver._shutdown_task is None
        assert not runtime._stopping and broker.ib.isConnected() and not transport.close_started.is_set()
        assert not driver.remote_data_publisher._closing
        runtime.reader.begin_close.assert_not_called()
    finally:
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_management_only_cycle_updates_real_sources_and_monitors_without_opening_signals(
    fixture, monkeypatch, tmp_path,
):
    from ib_insync import Position, Stock
    import pandas as pd
    from vibe.common.indicators.engine import IncrementalIndicatorEngine
    from vibe.common.risk import PositionSizer
    from vibe.common.strategies.orb import ORBStrategy, ORBStrategyConfig
    from vibe.tests.trading_bot.test_dashboard_orchestrator_integration import _close_driver_stores
    from vibe.tests.trading_bot.test_source_closure import _source
    from vibe.trading_bot.brokers.base import BrokerAccount
    from vibe.trading_bot.execution.order_manager import OrderManager
    from vibe.trading_bot.execution.trade_executor import TradeExecutor

    driver, runtime, broker, transport, now = actual_stop_driver(fixture, monkeypatch, tmp_path)
    history = pd.DataFrame({
        "Open": [100.0], "High": [101.0], "Low": [99.0], "Close": [100.5], "Volume": [10],
    }, index=pd.DatetimeIndex([now - timedelta(minutes=5)], name="Date"))
    provider, manager = _source(tmp_path, monkeypatch, lambda *args: history)
    driver.data_manager = manager
    driver.ruleset = RuleSetLoader.from_name("orb_resting_stop_paper_5sym")
    driver.indicator_engine = IncrementalIndicatorEngine()
    driver.strategy = ORBStrategy(ORBStrategyConfig(name="synthetic-management"))
    driver.strategy.track_position(
        "QQQ", "buy", 100, 150, 90, now, quantity=1,
    )
    signal = Mock(side_effect=AssertionError("Opening signal evaluation"))
    monkeypatch.setattr(driver.strategy, "generate_signal_incremental", signal)
    monitor = AsyncMock(wraps=driver._monitor_open_positions)
    monkeypatch.setattr(driver, "_monitor_open_positions", monitor)
    driver._place_due_resting_entries = AsyncMock(side_effect=AssertionError("Opening resting orders"))
    driver._resting_entries_due = Mock(return_value=True)
    driver.trade_executor = TradeExecutor(
        driver.exchange, OrderManager(driver.exchange), PositionSizer(risk_pct=.01),
    )
    # This case covers source/exit-loop continuity, not account quote commissioning.
    driver.portfolio_risk_manager = None
    monkeypatch.setattr(broker, "get_account_info", AsyncMock(return_value=BrokerAccount(
        broker.account_id, 10000, 10000, 10000, currency="USD",
        net_liquidation_currency="USD", available_funds=10000, available_funds_currency="USD",
    )))
    try:
        await runtime.verify_startup_broker(broker)
        broker.ib.reqPositionsAsync.return_value = [Position(broker.account_id, Stock("QQQ"), 1, 100)]
        driver.request_shutdown()
        await runtime.fence_entries_for_stop()
        assert await driver._trading_cycle(management_only=True)
        assert driver._latest_bar_prices["QQQ"] == 100.5
        assert (tmp_path / "cache" / "QQQ_5m.parquet").exists()
        monitor.assert_awaited_once()
        assert driver.strategy.get_position("QQQ") is not None
        signal.assert_not_called()
        driver._place_due_resting_entries.assert_not_awaited()
        assert broker.ib.isConnected() and transport.writes == 0
        runtime.reader.begin_close.assert_not_called()
    finally:
        await driver.trade_executor.order_manager.stop_local_producers()
        await manager.close(2)
        await provider.close(2)
        manager.cache.close(2)
        await runtime.close()
        broker.ib.disconnect()
        transport.finish()
        broker.execution_store.close()
        _close_driver_stores(driver)


@pytest.mark.asyncio
async def test_cancelled_entry_fence_wait_retains_original_durable_work_and_live_management(
    fixture, monkeypatch,
):
    runtime, now = runtime_for(fixture, monkeypatch)
    await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    entered, release = asyncio.Event(), threading.Event()
    loop = asyncio.get_running_loop()
    original = fixture.fence.close_entries
    calls = 0

    def fence(*args):
        nonlocal calls
        calls += 1
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(2)
        return original(*args)

    monkeypatch.setattr(fixture.fence, "close_entries", fence)
    caller = asyncio.create_task(runtime.fence_entries_for_stop())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        retained = runtime._entry_close_task
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
        assert not retained.done() and not runtime._stopping
        runtime.reader.begin_close.assert_not_called()
        with pytest.raises(LifecycleBlocked):
            runtime.require_admission()
        release.set()
        await runtime.fence_entries_for_stop()
        assert runtime._entry_close_task is retained and calls == 1
        assert retained_fence_phase(fixture) == "fenced"
    finally:
        release.set()
        await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("handoff", ["owner_read", "admission_commit"])
async def test_entry_only_stop_blocks_inflight_admission_and_preserves_durable_fence(
    fixture, monkeypatch, handoff,
):
    runtime, now = runtime_for(fixture, monkeypatch)
    entered, release = asyncio.Event(), threading.Event()
    loop = asyncio.get_running_loop()
    original_risk = fixture.risk.state_path.read_bytes()
    if handoff == "owner_read":
        async_release = asyncio.Event()

        async def owner():
            entered.set()
            await async_release.wait()
            return fixture.owner

        runtime.reader.side_effect = owner
    else:
        original = runtime.fence.admit

        def commit(*args, **kwargs):
            result = original(*args, **kwargs)
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(2)
            return result

        monkeypatch.setattr(runtime.fence, "admit", commit)
    caller = asyncio.create_task(runtime.admit(fixture.broker, fixture.risk, ready_warmup(now)))
    try:
        await asyncio.wait_for(entered.wait(), 1)
        runtime.begin_entry_close()
        release.set()
        if handoff == "owner_read":
            async_release.set()
        with pytest.raises(LifecycleBlocked, match="admission failed"):
            await caller
        assert retained_fence_phase(fixture) == "fenced"
        assert runtime._admitted_identity is None and runtime._startup_broker is None
        assert fixture.risk.state_path.read_bytes() == original_risk
        runtime.reader.begin_close.assert_not_called()
        fixture.broker.ib.placeOrder.assert_not_called()
        fixture.broker.ib.cancelOrder.assert_not_called()
    finally:
        release.set()
        if handoff == "owner_read":
            async_release.set()
        await asyncio.gather(caller, return_exceptions=True)
        await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["self_join", "cancelled", "failed"])
async def test_entry_fence_worker_failure_is_sticky_and_cannot_be_replaced(fixture, monkeypatch, failure):
    runtime, now = runtime_for(fixture, monkeypatch)
    await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))

    async def close_entries(reason):
        if failure == "self_join":
            await runtime.fence_entries_for_stop()
        elif failure == "cancelled":
            asyncio.current_task().cancel()
            await asyncio.sleep(0)
        else:
            raise OSError("Synthetic durable fence failure")

    monkeypatch.setattr(runtime.entry_guard, "close_entries", close_entries)
    expected = {
        "self_join": LifecycleBlocked, "cancelled": asyncio.CancelledError, "failed": OSError,
    }[failure]
    retained = None
    try:
        for _ in range(2):
            with pytest.raises(expected):
                await runtime.fence_entries_for_stop()
            if retained is None:
                retained = runtime._entry_close_task
            assert runtime._entry_close_task is retained and retained.done()
        assert not runtime._stopping
        runtime.reader.begin_close.assert_not_called()
        with pytest.raises(LifecycleBlocked):
            runtime.require_admission()
        with pytest.raises(LifecycleBlocked, match="retained work failed"):
            await runtime.close()
    finally:
        runtime._handles.close()


@pytest.mark.asyncio
async def test_invalid_recovery_owner_cannot_preserve_previous_admission(fixture, monkeypatch, tmp_path):
    from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI
    from vibe.trading_bot.api import health

    runtime, now = runtime_for(fixture, monkeypatch)
    await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    other = InteractiveBrokersAPI(
        account_id=fixture.broker.account_id, execution_db_path=str(tmp_path / "other.db"),
    )
    try:
        with pytest.raises(LifecycleBlocked, match="owning session broker"):
            runtime.begin_warmup(other)
        with pytest.raises(LifecycleBlocked):
            runtime.require_admission()
        assert "azure_admission" in health.get_health_state().readiness_blockers
    finally:
        other.execution_store.close()
        await runtime.close()

@pytest.mark.asyncio
@pytest.mark.parametrize("loss", ["disconnect", 1100, 2110, 1101])
async def test_connection_loss_revokes_actual_admission_and_api_readiness(fixture, monkeypatch, loss):
    from fastapi import HTTPException
    from vibe.trading_bot.api import health
    from vibe.trading_bot.brokers.base import BrokerOrder

    runtime, now = runtime_for(fixture, monkeypatch)
    await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    ready = next(route.endpoint for route in health.create_health_app().routes if route.path == "/health/ready")
    assert (await ready()).status == "ready"
    original_risk = fixture.risk.state_path.read_bytes()
    if loss == "disconnect":
        fixture.broker._handle_ib_disconnect()
    else:
        fixture.broker._handle_ib_error(-1, loss, "synthetic connectivity event")
    with pytest.raises(HTTPException) as failure:
        await ready()
    assert failure.value.status_code == 503
    with pytest.raises(LifecycleBlocked):
        runtime.require_admission()
    with pytest.raises(LifecycleBlocked):
        await fixture.broker.submit_order(
            BrokerOrder("QQQ", "buy", 1, order_role="entry"), qualified_contract=object(),
        )
    # A healthy socket/returned farm does not authorize readmission.
    fixture.broker._handle_ib_error(-1, 1102, "synthetic connectivity restored")
    with pytest.raises(LifecycleBlocked):
        await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    fixture.broker.ib.placeOrder.assert_not_called()
    fixture.broker.ib.cancelOrder.assert_not_called()
    assert fixture.risk.state_path.read_bytes() == original_risk
    await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("loss", ["disconnect", 1100, "silent_generation"])
async def test_final_sdk_recheck_rejects_connection_change_inside_reservation(fixture, monkeypatch, loss):
    from datetime import timedelta
    from vibe.trading_bot.brokers.base import BrokerOrder

    runtime, now = runtime_for(fixture, monkeypatch)
    await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    now += timedelta(minutes=8)
    fixture.owner["observed_at"] = now.isoformat()
    runtime.entry_guard.clock = lambda: now
    original = fixture.broker._prepare_order_identity

    def invalidate_after_preparation(*args, **kwargs):
        prepared = original(*args, **kwargs)
        if loss == "disconnect":
            fixture.broker._handle_ib_disconnect()
        elif loss == "silent_generation":
            fixture.broker._connection_generation += 1
        else:
            fixture.broker._handle_ib_error(-1, loss, "synthetic upstream loss")
        return prepared

    monkeypatch.setattr(fixture.broker, "_prepare_order_identity", invalidate_after_preparation)
    with pytest.raises(LifecycleBlocked):
        await fixture.broker.submit_order(
            BrokerOrder("QQQ", "buy", 1, order_role="entry"), qualified_contract=object(),
        )
    fixture.broker.ib.placeOrder.assert_not_called()
    assert fixture.broker.execution_store.list_submitted_orders() == []
    await runtime.close()


def management_warmup(fixture, runtime, now, monkeypatch):
    from vibe.trading_bot.brokers.base import BrokerAccount, BrokerQuote
    from vibe.trading_bot.core.phases.warmup import WarmupPhaseManager
    from vibe.trading_bot.data.providers.interactive_brokers import InteractiveBrokersDataProvider
    from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator

    broker = fixture.broker
    currency = broker.account_base_currency
    native_total = 15000 if currency == "CAD" else 10000
    monkeypatch.setattr(broker, "connect", AsyncMock(return_value=True))
    monkeypatch.setattr(broker, "get_account_info", AsyncMock(return_value=BrokerAccount(
        broker.account_id, native_total, native_total, native_total, currency=currency,
        net_liquidation_currency=currency, available_funds=native_total, available_funds_currency=currency,
    )))
    monkeypatch.setattr(broker, "get_market_data", AsyncMock(return_value=BrokerQuote(
        "QQQ", 99.99, 100.01, 100, 100, timestamp=now,
    )))
    monkeypatch.setattr(broker, "get_positions", AsyncMock(return_value=[]))
    exchange = InteractiveBrokersExecutionEngine(broker)
    orchestrator = SimpleNamespace(
        azure_runtime=runtime, _shared_ib_broker=broker, exchange=exchange,
        portfolio_risk_manager=fixture.risk, active_symbols=["QQQ"],
        config=SimpleNamespace(
            broker=SimpleNamespace(
                broker_type="interactive_brokers", health_check_enabled=True,
                health_check_symbol="QQQ", ib_account_id=broker.account_id,
                ib_connect_max_retries=1,
            ),
            strategy=SimpleNamespace(carryover_position_policy="flatten_at_market_open"),
            notifications=SimpleNamespace(discord_webhook_url=None),
        ),
        primary_provider=InteractiveBrokersDataProvider(broker, owns_broker_lifecycle=False),
        secondary_provider=None,
        market_scheduler=SimpleNamespace(
            timezone=now.tzinfo, get_open_time=lambda *args: fixture.session.opens,
        ),
        _ib_upstream_error=None, _dependency_failures={}, _dependency_alerted=set(),
        _warmup_ready=True, _send_operator_alert=AsyncMock(),
    )
    orchestrator._report_dependency_failure = TradingOrchestrator._report_dependency_failure.__get__(orchestrator)
    orchestrator._on_ib_connectivity_error = TradingOrchestrator._on_ib_connectivity_error.__get__(orchestrator)
    manager = WarmupPhaseManager(orchestrator)
    manager._cleanup_stale_data = Mock()
    manager._prefetch_historical_data = AsyncMock(return_value=True)
    manager._verify_bar_aggregators = AsyncMock(return_value=True)
    manager._precalculate_indicators = AsyncMock()
    manager._run_health_checks = AsyncMock(return_value=({}, True))
    manager._apply_carryover_position_policy = AsyncMock()
    manager._take_session_equity_snapshot = AsyncMock(wraps=manager._take_session_equity_snapshot)
    manager._send_discord_notification = AsyncMock()
    monkeypatch.setattr("vibe.trading_bot.core.phases.warmup.get_market_now", lambda scheduler: now)
    return manager, orchestrator


@pytest.mark.asyncio
@pytest.mark.parametrize("currency", ["USD", "CAD"])
async def test_owned_intraday_exposure_recovers_management_without_readmission_or_rebasing(
    fixture, monkeypatch, currency,
):
    from datetime import timedelta
    from vibe.common.risk.valuation import OBSERVED_USD_ADMISSION_UNCOMMISSIONED, FxQuote, SoftwareUSDValuation
    from vibe.trading_bot.execution.portfolio_risk import SessionEquitySnapshot
    from vibe.trading_bot.api import health
    from vibe.trading_bot.brokers import interactive_brokers as broker_module

    runtime, now = runtime_for(fixture, monkeypatch)
    await runtime.verify_startup_broker(fixture.broker)
    if currency == "USD":
        await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    else:
        fixture.risk.account_base_currency = "CAD"
        fixture.broker.account_base_currency = "CAD"
        valuation = SoftwareUSDValuation("CAD", now, FxQuote("USD", "CAD", 1.5, 1.5, now, now, 123))
        fixture.risk.record_snapshot(SessionEquitySnapshot(
            now.date(), 10000, now, fixture.broker.account_id, equity_currency="USD",
            native_equity=15000, native_equity_currency="CAD", risk_valuation=valuation.to_dict(),
            account_available_at=now,
        ))
    original_e0 = fixture.risk.snapshot
    original_risk = fixture.risk.state_path.read_bytes()
    now += timedelta(minutes=8)
    broker_module.datetime.now.return_value = now
    fixture.broker._handle_ib_disconnect()
    fixture.broker.ib.reqPositionsAsync.return_value = [
        SimpleNamespace(account=fixture.broker.account_id, position=1),
    ]
    fixture.broker.ib.reqAllOpenOrdersAsync.return_value = [
        SimpleNamespace(order=SimpleNamespace(account=fixture.broker.account_id)),
    ]
    manager, orchestrator = management_warmup(fixture, runtime, now, monkeypatch)
    orchestrator._on_ib_connectivity_error(-1, 1102, "synthetic restored")
    assert not orchestrator._warmup_ready
    assert await manager.execute(send_notification=False)
    assert orchestrator.primary_provider.connected
    manager._verify_bar_aggregators.assert_awaited_once()
    manager._apply_carryover_position_policy.assert_not_awaited()
    manager._take_session_equity_snapshot.assert_not_awaited()
    outcome = manager.last_outcome
    assert outcome.prepared and outcome.equity_ready and outcome.exit_management_ready
    assert not outcome.entry_ready
    assert outcome.entry_blocked_reason == (
        OBSERVED_USD_ADMISSION_UNCOMMISSIONED if currency == "CAD" else runtime.recovery_entry_blocked_reason()
    )
    assert "azure_admission" in health.get_health_state().readiness_blockers
    assert fixture.risk.snapshot is original_e0
    assert fixture.risk.state_path.read_bytes() == original_risk
    fixture.broker.ib.placeOrder.assert_not_called()
    fixture.broker.ib.cancelOrder.assert_not_called()
    await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("currency", ["USD", "CAD"])
@pytest.mark.parametrize("role", ["exit", "protective_stop"])
async def test_revoked_admission_preserves_actual_exposure_transmissions(fixture, monkeypatch, currency, role):
    from vibe.trading_bot.brokers.base import BrokerOrder

    runtime, now = runtime_for(fixture, monkeypatch)
    fixture.broker.account_base_currency = currency
    if currency == "USD":
        await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    else:
        await runtime.verify_startup_broker(fixture.broker)
    fixture.broker.ib.isConnected.return_value = False
    fixture.broker._handle_ib_disconnect()
    fixture.broker.ib.isConnected.return_value = True
    fixture.broker._handle_ib_error(-1, 1102, "synthetic restored connection")

    def placed(contract, order):
        order.orderId, order.permId = 10, 20
        return SimpleNamespace(order=order)

    fixture.broker.ib.placeOrder.side_effect = placed
    order = BrokerOrder(
        "QQQ", "sell", 1, order_type="stop" if role == "protective_stop" else "market",
        stop_price=99 if role == "protective_stop" else None,
        order_role=role, exit_reason="protective_stop" if role == "protective_stop" else "stop_loss",
    )
    assert await fixture.broker.submit_order(order, qualified_contract=object()) == "10"
    fixture.broker.ib.placeOrder.assert_called_once()
    with pytest.raises(LifecycleBlocked):
        runtime.require_admission()
    await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["visibility", "journal", "missing_e0", "cold_exposure"])
async def test_recovery_faults_never_restore_entry_readiness_or_rebase(fixture, monkeypatch, fault):
    from vibe.trading_bot.api import health

    runtime, now = runtime_for(fixture, monkeypatch)
    if fault != "cold_exposure":
        await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    manager, orchestrator = management_warmup(fixture, runtime, now, monkeypatch)
    if fault == "visibility":
        fixture.broker.ib.reqPositionsAsync.return_value = None
    elif fault == "journal":
        monkeypatch.setattr(fixture.broker, "_verify_journal_off_loop", AsyncMock(side_effect=OSError("synthetic journal loss")))
    elif fault == "missing_e0":
        fixture.risk.snapshot = None
    else:
        fixture.broker.ib.reqPositionsAsync.return_value = [SimpleNamespace(account=fixture.broker.account_id, position=1)]
    if fault == "cold_exposure":
        with pytest.raises(LifecycleBlocked, match="operator reconciliation"):
            await manager.execute(send_notification=False)
    else:
        assert await manager.execute(send_notification=False) is (fault == "missing_e0")
        assert not manager.last_outcome.entry_ready
        assert manager.last_outcome.exit_management_ready is (fault == "missing_e0")
        manager._take_session_equity_snapshot.assert_not_awaited()
    assert "azure_admission" in health.get_health_state().readiness_blockers
    fixture.broker.ib.placeOrder.assert_not_called()
    fixture.broker.ib.cancelOrder.assert_not_called()
    await runtime.close()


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
@pytest.mark.parametrize("cancel_close", [False, True])
async def test_terminal_runtime_close_retains_interrupted_join_and_rejects_new_work(fixture, monkeypatch, cancel_close):
    from vibe.trading_bot.api import health

    runtime, now = runtime_for(fixture, monkeypatch)
    if not cancel_close:
        monkeypatch.setattr(module, "TERMINAL_CLOSE_TIMEOUT_SECONDS", .05)
    await runtime.admit(fixture.broker, fixture.risk, ready_warmup(now))
    entered, release = threading.Event(), threading.Event()

    def work():
        entered.set()
        assert release.wait(2)
        return "must-not-publish"

    caller = asyncio.create_task(runtime._off_loop(work))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        closing = asyncio.create_task(runtime.close())
        await asyncio.sleep(0)
        assert not closing.done()
        if cancel_close:
            closing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closing
        else:
            with pytest.raises(LifecycleBlocked, match="terminal workers did not drain"):
                await closing
        assert runtime._close_task is not None and not runtime._close_task.done()
        with pytest.raises(LifecycleBlocked):
            runtime.require_admission()
        assert "azure_admission" in health.get_health_state().readiness_blockers
        forbidden = Mock()
        with pytest.raises(LifecycleBlocked, match="terminally closed"):
            await runtime._off_loop(forbidden)
        forbidden.assert_not_called()
    finally:
        release.set()
    with pytest.raises(LifecycleBlocked, match="before result publication"):
        await caller
    await runtime.close()
    assert not runtime._work
    runtime.reader.begin_close.assert_called()
    runtime.reader.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_fence_close_still_joins_other_retained_workers(fixture, monkeypatch):
    runtime, _ = runtime_for(fixture, monkeypatch)
    monkeypatch.setattr(
        runtime.entry_guard, "close_entries",
        AsyncMock(side_effect=LifecycleBlocked("synthetic fence write failure")),
    )
    drain_fence = AsyncMock()
    monkeypatch.setattr(runtime.entry_guard, "drain_fence_work", drain_fence)
    entered, release = threading.Event(), threading.Event()

    def work():
        entered.set()
        assert release.wait(2)

    caller = asyncio.create_task(runtime._off_loop(work))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        closing = asyncio.create_task(runtime.close())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not closing.done()
    finally:
        release.set()
    with pytest.raises(LifecycleBlocked, match="before result publication"):
        await caller
    with pytest.raises(LifecycleBlocked, match="retained work failed"):
        await closing
    drain_fence.assert_awaited_once()
    runtime.reader.begin_close.assert_called()
    runtime.reader.close.assert_awaited_once()
    assert not runtime._work
    with pytest.raises(LifecycleBlocked, match="retained work failed"):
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
async def test_initialization_reconciliation_does_not_turn_first_warmup_into_recovery(fixture, monkeypatch):
    runtime, _ = runtime_for(fixture, monkeypatch)
    await runtime.verify_initialization_broker(fixture.broker)
    assert runtime._startup_broker is None
    assert runtime.begin_warmup(fixture.broker) is False
    await runtime.verify_startup_broker(fixture.broker)
    assert runtime._startup_broker is fixture.broker
    with pytest.raises(LifecycleBlocked):
        runtime.require_admission()
    await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("inherited", ["position", "entry", "protective_stop"])
async def test_actual_initialization_rejects_inherited_exposure_before_restore_producers(
    fixture, monkeypatch, tmp_path, inherited,
):
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator

    runtime, _ = runtime_for(fixture, monkeypatch)
    if inherited == "position":
        fixture.broker.ib.reqPositionsAsync.return_value = [
            SimpleNamespace(account=fixture.broker.account_id, position=1),
        ]
    else:
        fixture.broker.ib.reqAllOpenOrdersAsync.return_value = [
            SimpleNamespace(order=SimpleNamespace(account=fixture.broker.account_id, order_role=inherited)),
        ]
    orchestrator = TradingOrchestrator.__new__(TradingOrchestrator)
    orchestrator.config = settings_for(tmp_path)
    monkeypatch.chdir(tmp_path)
    orchestrator.logger = Mock()
    orchestrator._bar_interval = "5m"
    orchestrator.azure_runtime = runtime
    orchestrator._shared_ib_broker = fixture.broker
    orchestrator.exchange = SimpleNamespace(initialize=AsyncMock())
    projections = Mock()
    orchestrator._recover_durable_execution_projections = projections
    with pytest.raises(LifecycleBlocked, match="operator reconciliation"):
        await orchestrator.initialize()
    projections.assert_called_once_with(strict=True)
    fixture.broker.ib.placeOrder.assert_not_called()
    fixture.broker.ib.cancelOrder.assert_not_called()
    assert runtime._startup_broker is None
    await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("protection", ["journaled", "broker_only", "partial"])
async def test_cold_owner_cannot_infer_position_origin_from_matching_journal_net(
    fixture, monkeypatch, tmp_path, protection,
):
    """A missed prior exit/foreign purchase can leave exactly the same visible evidence."""
    from vibe.trading_bot.brokers import interactive_brokers as broker_module
    from vibe.trading_bot.brokers.base import BrokerOrder
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator
    from vibe.trading_bot.exchange.ib_exchange import InteractiveBrokersExecutionEngine

    runtime, now = runtime_for(fixture, monkeypatch)

    class BrokerClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz is not None else now.replace(tzinfo=None)

    monkeypatch.setattr(broker_module, "datetime", BrokerClock)
    broker, store = fixture.broker, fixture.broker.execution_store
    prior = now - timedelta(days=2)
    entry = BrokerOrder(
        "QQQ", "buy", 10, broker_order_id="7", order_identity="sl:" + "1" * 32,
        permanent_order_id="101", account_id=broker.account_id, client_id=broker.client_id,
        submitted_at=prior, strategy_name="ORB", order_role="entry",
    )
    store.upsert_submitted_order(broker._submitted_order_payload(entry))
    stock = SimpleNamespace(symbol="QQQ", secType="STK", currency="USD", conId=123)
    broker._ingest_fill(None, SimpleNamespace(
        contract=stock,
        execution=SimpleNamespace(
            execId="synthetic-entry", orderId=7, permId=101, acctNumber=broker.account_id,
            orderRef=entry.order_identity, side="BOT", shares=10, price=100, time=prior,
        ),
        commissionReport=SimpleNamespace(
            execId="synthetic-entry", commission=1, currency="USD",
        ),
    ))
    stop_identity = "sl:" + "2" * 32
    if protection != "broker_only":
        stop = BrokerOrder(
            "QQQ", "sell", 10, order_type="stop", stop_price=99,
            broker_order_id="8", order_identity=stop_identity, permanent_order_id="102",
            account_id=broker.account_id, client_id=broker.client_id,
            submitted_at=prior, strategy_name="ORB", order_role="protective_stop",
            parent_order_identity=entry.order_identity, exit_reason="protective_stop",
        )
        store.upsert_submitted_order(broker._submitted_order_payload(stop))
    live_stop = SimpleNamespace(
        contract=stock,
        order=SimpleNamespace(
            orderId=8, permId=102, account=broker.account_id, clientId=broker.client_id,
            orderRef="" if protection == "broker_only" else stop_identity,
            action="SELL", totalQuantity=10, orderType="STP", auxPrice=99,
            lmtPrice=0, parentId=0, ocaGroup="",
        ),
        orderStatus=SimpleNamespace(
            status="Submitted", filled=1 if protection == "partial" else 0, avgFillPrice=0,
        ),
    )
    broker.ib.openTrades.return_value = [live_stop]
    broker.ib.reqAllOpenOrdersAsync.return_value = [live_stop]
    broker.ib.reqPositionsAsync.return_value = [
        SimpleNamespace(account=broker.account_id, contract=stock, position=10),
    ]
    exchange = InteractiveBrokersExecutionEngine(broker)
    orchestrator = TradingOrchestrator.__new__(TradingOrchestrator)
    orchestrator.config = settings_for(tmp_path)
    orchestrator.logger = Mock()
    orchestrator._bar_interval = "5m"
    orchestrator.azure_runtime, orchestrator._shared_ib_broker = runtime, broker
    orchestrator.exchange = exchange
    orchestrator._recover_durable_execution_projections = Mock()
    original_e0, original_risk = fixture.risk.snapshot, fixture.risk.state_path.read_bytes()
    monkeypatch.chdir(tmp_path)

    try:
        with pytest.raises(LifecycleBlocked, match="operator reconciliation"):
            await orchestrator.initialize()
        orchestrator._recover_durable_execution_projections.assert_called_once_with(strict=True)
        durable = exchange.list_durable_executions()
        assert len(durable) == 1
        assert durable[0]["order_metadata"]["order_identity"] == entry.order_identity
        restored_stop, = exchange.list_open_orders()
        assert restored_stop.order_role == (
            None if protection == "broker_only" else "protective_stop"
        )
        assert restored_stop.filled_qty == (1 if protection == "partial" else 0)

        # These are hypothetical position histories, not extra evidence available
        # to the runtime. Neither prior-day history is returned by this request.
        histories = (
            [(prior, "bot", 10)],
            [(prior, "bot", 10), (prior + timedelta(hours=1), "bot", -10),
             (prior + timedelta(hours=2), "other", 10)],
        )
        observations = []
        for history in histories:
            assert all(at.date() < now.date() for at, _, _ in history)
            quantity = sum(change for _, _, change in history)
            assert quantity == sum(row["quantity"] for row in durable) == 10
            broker.ib.reqPositionsAsync.return_value = [
                SimpleNamespace(account=broker.account_id, contract=stock, position=quantity),
            ]
            observation = await broker.get_fresh_shutdown_observation()
            observations.append(observation)
            broker.assert_management_observation_current(observation)
            with pytest.raises(RuntimeError, match="unsafe"):
                broker.assert_observation_generation_current(observation)
            for verify in (runtime.verify_initialization_broker, runtime.verify_startup_broker):
                with pytest.raises(LifecycleBlocked, match="operator reconciliation"):
                    await verify(broker)
        assert sum(change for _, who, change in histories[0] if who == "bot") == 10
        assert sum(change for _, who, change in histories[1] if who == "bot") == 0
        assert observations[0] == observations[1]
        assert observations[0].journal_sha == store.durable_fingerprint()
        broker.ib.reqExecutionsAsync.assert_awaited()
        assert broker.ib.reqExecutionsAsync.return_value == []
        assert runtime._startup_broker is None
        with pytest.raises(LifecycleBlocked, match="not completed"):
            await broker.submit_order(
                BrokerOrder("QQQ", "buy", 1, order_role="entry"),
                qualified_contract=stock,
            )
        broker.ib.placeOrder.assert_not_called()
        broker.ib.cancelOrder.assert_not_called()
        assert fixture.risk.snapshot is original_e0
        assert fixture.risk.state_path.read_bytes() == original_risk
    finally:
        await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("recovery", ["bound", "missing"])
async def test_flat_azure_initialization_never_starts_legacy_restore_or_expiry_cancellation(
    fixture, monkeypatch, tmp_path, recovery,
):
    from vibe.trading_bot.core import orchestrator as orchestration
    from vibe.trading_bot.core import durable_files

    runtime, _ = runtime_for(fixture, monkeypatch)
    settings = settings_for(tmp_path)
    parent = tmp_path / "local"
    parent.mkdir(exist_ok=True)
    settings.database_path = str(parent / "trades.db")
    risk_path = parent / "session_risk_state.json"
    if recovery == "bound":
        if os.name == "posix":
            durable_files.atomic_write_durable(risk_path, fixture.risk.state_path.read_bytes())
            descriptor = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
            runtime._handles.callback(os.close, descriptor)
            root = os.fstat(descriptor)
            runtime._roots[tmp_path] = (descriptor, root.st_dev, root.st_ino)
            runtime._files[risk_path] = durable_files._signature(risk_path.stat())
            parent_row = parent.stat()
            runtime._directories[parent] = parent_row.st_dev, parent_row.st_ino
            runtime._binding = {"synthetic": True}
            monkeypatch.setitem(module.ROOTS, "data/trading-bot", tmp_path)
            native_binding = module.DurableFileBinding

            def bound(*args):
                # Native IO with the test UID; production UID commissioning is separate.
                assert args[-1] == 1000
                return native_binding(*args[:-1], os.getuid())

            monkeypatch.setattr(module, "DurableFileBinding", bound)
        else:
            # Preserve the existing semantic initialization control on Windows.
            monkeypatch.setattr(runtime, "bind_risk_state", Mock(return_value=None))
    settings.broker.broker_type = "mock"
    settings.dashboard.enabled = False
    settings.operational_metrics.enabled = False
    orchestrator = orchestration.TradingOrchestrator(config=settings, testing_mode=True)
    monkeypatch.chdir(tmp_path)
    orchestrator.azure_runtime = runtime
    orchestrator._shared_ib_broker = fixture.broker
    listing = Mock(return_value=[SimpleNamespace(order_role="entry")])
    orchestrator.exchange = SimpleNamespace(
        initialize=AsyncMock(), list_open_orders=listing, list_durable_executions=lambda: [],
    )
    provider = SimpleNamespace(
        provider_name="synthetic", provider_type=SimpleNamespace(value="interactive_brokers"),
        is_real_time=True,
    )
    monkeypatch.setattr(
        orchestration.DataProviderFactory, "create_realtime_provider", Mock(return_value=provider),
    )
    monkeypatch.setattr(orchestrator, "_start_dashboard_publisher", AsyncMock())
    monkeypatch.setattr(orchestrator, "_persist_dashboard_account_and_positions", AsyncMock())
    if os.name == "posix":
        native_indicator_store = orchestration.OwnedIndicatorStateStore

        def indicator_store(path, *, expected_uid, recovery):
            assert expected_uid == 1000
            return native_indicator_store(path, expected_uid=os.getuid(), recovery=recovery)

        monkeypatch.setattr(orchestration, "OwnedIndicatorStateStore", indicator_store)
    else:
        # This remains a semantic initialization control, not native persistence evidence.
        monkeypatch.setattr(orchestration, "OwnedIndicatorStateStore", Mock(return_value=None))
        metadata_parent = durable_files.DurableFileBinding(
            risk_path, tmp_path, 0, (0, 0), 0, (0, 0), (0, 0, 0, 0, 0), 1000,
        )
        monkeypatch.setattr(runtime, "bind_indicator_state", Mock(return_value=(
            orchestration.IndicatorRecoveryBinding(
                parent / "indicator_state", metadata_parent, None, (),
            )
        )))
    try:
        if recovery == "missing":
            with pytest.raises(LifecycleBlocked, match="explicitly recovered"):
                await orchestrator.initialize()
            assert orchestrator.trade_executor is None
        else:
            assert await orchestrator.initialize()
            assert not orchestrator.trade_executor.order_manager._monitoring_workers
            if os.name == "posix":
                assert orchestrator.portfolio_risk_manager.file_binding is runtime._state_bindings[risk_path]
            else:
                runtime.bind_risk_state.assert_called_once_with(risk_path)
        listing.assert_not_called()
        assert runtime._startup_broker is None
        fixture.broker.ib.placeOrder.assert_not_called()
        fixture.broker.ib.cancelOrder.assert_not_called()
    finally:
        orchestrator.trade_store.close()
        if orchestrator.portfolio_risk_manager is not None:
            await orchestrator.portfolio_risk_manager.close_state_source(1)
        if orchestrator.indicator_engine is not None and orchestrator.indicator_engine.state_store is not None:
            await orchestrator.indicator_engine.state_store.close(1)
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


@pytest.fixture
async def confirmed_cutover(fixture, monkeypatch, tmp_path):
    """Real adapter/executor, synthetic venue and private root review only."""
    from vibe.common.risk import PositionSizer
    from vibe.trading_bot.brokers import interactive_brokers as broker_module
    from vibe.trading_bot.brokers.base import BrokerOrder, BrokerQuote
    from vibe.trading_bot.core import carryover_recovery as recovery_module
    from vibe.trading_bot.core.orchestrator import TradingOrchestrator
    from vibe.trading_bot.exchange import ib_exchange
    from vibe.trading_bot.execution.order_manager import OrderManager
    from vibe.trading_bot.execution.trade_executor import TradeExecutor

    runtime, now = runtime_for(fixture, monkeypatch)
    runtime._prepared_settings = settings_for(tmp_path)
    state = SimpleNamespace(
        now=now, review=None, proof=None, change=None, fills=[], trades=[], events=[],
        fill_size=10, commission=1, cancel_ack=True, confirmation_reads=0,
        confirmation_options={}, proof_missing=False, acknowledgement=True, ambiguous=False,
    )

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return state.now.astimezone(tz) if tz is not None else state.now.replace(tzinfo=None)

    for selected in (module, broker_module, recovery_module, ib_exchange):
        monkeypatch.setattr(selected, "datetime", Clock)
    runtime.entry_guard.clock = lambda: state.now
    broker = fixture.broker
    broker.commission_report_timeout_seconds = 0
    stock = SimpleNamespace(symbol="QQQ", secType="STK", currency="USD", conId=123)
    position = SimpleNamespace(
        account=broker.account_id, contract=stock, position=10, avgCost=100, marketPrice=100,
    )
    prior = now - timedelta(days=2)
    entry = BrokerOrder(
        "QQQ", "buy", 10, broker_order_id="7", order_identity="sl:" + "1" * 32,
        permanent_order_id="101", account_id=broker.account_id, client_id=broker.client_id,
        submitted_at=prior, strategy_name="ORB", order_role="entry",
    )
    stop = BrokerOrder(
        "QQQ", "sell", 10, order_type="stop", stop_price=99, broker_order_id="8",
        order_identity="sl:" + "2" * 32, permanent_order_id="102",
        account_id=broker.account_id, client_id=broker.client_id,
        submitted_at=prior, strategy_name="ORB", order_role="protective_stop",
        exit_reason="protective_stop",
    )
    for order in (entry, stop):
        broker.execution_store.upsert_submitted_order(broker._submitted_order_payload(order))
    protective = SimpleNamespace(
        contract=stock, fills=[],
        order=SimpleNamespace(
            orderId=8, permId=102, account=broker.account_id, clientId=broker.client_id,
            orderRef=stop.order_identity, action="SELL", totalQuantity=10, orderType="STP",
            auxPrice=99, lmtPrice=0, parentId=0, ocaGroup="", ocaType=0, tif="GTC", outsideRth=False,
        ),
        orderStatus=SimpleNamespace(status="Submitted", filled=0, remaining=10, avgFillPrice=0),
    )
    state.trades.append(protective)
    state.positions = [position]

    def fill(trade, quantity, execution_id, filled_at=None, commission=1):
        raw = SimpleNamespace(
            contract=trade.contract,
            execution=SimpleNamespace(
                execId=execution_id, orderId=trade.order.orderId, permId=trade.order.permId,
                acctNumber=broker.account_id, orderRef=trade.order.orderRef,
                side="BOT" if trade.order.action == "BUY" else "SLD",
                shares=quantity, price=100, time=Clock.fromisoformat((filled_at or state.now).isoformat()),
            ),
            commissionReport=(
                SimpleNamespace(execId=execution_id, commission=commission, currency="USD")
                if commission is not None else None
            ),
        )
        state.fills.append(raw)
        trade.fills.append(raw)
        broker._handle_execution_details(trade, raw)
        return raw

    entry_trade = SimpleNamespace(
        contract=stock, fills=[], order=SimpleNamespace(
            orderId=7, permId=101, account=broker.account_id,
            orderRef=entry.order_identity, action="BUY",
        ),
    )
    fill(entry_trade, 10, "synthetic-entry", prior)

    def working():
        return [trade for trade in state.trades if trade.orderStatus.status not in recovery_module.TERMINAL]

    broker.ib.reqPositionsAsync.side_effect = lambda: [row for row in state.positions if row.position]
    broker.ib.positions.side_effect = lambda: [row for row in state.positions if row.position]
    broker.ib.portfolio.side_effect = lambda: [row for row in state.positions if row.position]
    broker.ib.reqAllOpenOrdersAsync.side_effect = working
    broker.ib.openTrades.side_effect = working
    broker.ib.reqExecutionsAsync.side_effect = lambda: state.fills
    broker.ib.fills.side_effect = lambda: state.fills
    monkeypatch.setattr(broker, "qualify_contract", AsyncMock(return_value=stock))

    async def quote(*args, **kwargs):
        return BrokerQuote("QQQ", 99.99, 100.01, 100, 100, timestamp=state.now)

    monkeypatch.setattr(broker, "get_market_data", quote)

    def cancel(order):
        state.events.append(("cancel", order.orderId))
        trade = next(row for row in state.trades if row.order is order)
        trade.orderStatus.status = "Cancelled" if state.cancel_ack else "PendingCancel"
        broker._handle_order_status(trade)

    def place(contract, order):
        state.events.append(("place", order.orderType))
        order.orderId, order.permId, order.clientId = 20 + len(state.trades), 200 + len(state.trades), broker.client_id
        trade = SimpleNamespace(
            contract=contract, order=order, fills=[],
            orderStatus=SimpleNamespace(
                status="Submitted", filled=0, remaining=order.totalQuantity, avgFillPrice=0,
            ),
        )
        state.trades.append(trade)
        if not state.acknowledgement:
            order.permId = 0
        if order.orderType == "MKT" and state.fill_size:
            trade.orderStatus.filled = state.fill_size
            trade.orderStatus.remaining = order.totalQuantity - state.fill_size
            trade.orderStatus.avgFillPrice = 100
            trade.orderStatus.status = "Filled" if state.fill_size == order.totalQuantity else "Submitted"
            position.position += state.fill_size * (1 if order.action == "BUY" else -1)
            fill(trade, state.fill_size, "synthetic-close", commission=state.commission)
        if state.ambiguous:
            raise TimeoutError("synthetic transport lost the response after transmission")
        return trade

    broker.ib.cancelOrder.side_effect, broker.ib.placeOrder.side_effect = cancel, place
    exchange = ib_exchange.InteractiveBrokersExecutionEngine(broker, fill_timeout_seconds=0.01)
    await exchange.initialize()
    filled = AsyncMock()
    manager = OrderManager(exchange, on_order_filled=filled)
    executor = TradeExecutor(exchange, manager, PositionSizer(risk_pct=0.01), risk_manager=fixture.risk)
    driver = TradingOrchestrator.__new__(TradingOrchestrator)
    driver.azure_runtime, driver.exchange, driver.trade_executor = runtime, exchange, executor
    driver.logger = Mock()
    driver._send_operator_alert = AsyncMock()
    driver._enforce_account_risk_limits = AsyncMock(side_effect=AssertionError("ordinary risk path ran"))
    driver._place_due_resting_entries = AsyncMock(side_effect=AssertionError("entry path ran"))

    def write_review(path, raw):
        state.review = json.loads(raw)
        return hashlib.sha256(raw).hexdigest()

    def private_confirmation(path):
        state.confirmation_reads += 1
        if state.review is None:
            return None
        if state.proof_missing:
            return None
        if state.proof is None:
            state.proof = {
                **{key: state.review[key] for key in
                   ("schema", "identity_sha", "grant_id", "account_id")},
                "intent": "confirm", "review_sha": digest(state.review),
                "bot_positions": [123], "bot_orders": ["102"],
                "unrelated_positions": [], "unrelated_orders": [],
                "prior_session": prior.date().isoformat(),
                **state.confirmation_options,
            }
            if state.change is not None:
                state.change(state)
        return copy.deepcopy(state.proof)

    monkeypatch.setattr(recovery_module, "atomic_write_durable", write_review)
    monkeypatch.setattr(recovery_module, "read_confirmation", private_confirmation)

    def advance(offset=0):
        state.now = fixture.session.opens + timedelta(seconds=offset)
        fixture.owner["observed_at"] = state.now.isoformat()

    state.advance, state.fill = advance, fill
    state.driver, state.runtime, state.broker = driver, runtime, broker
    state.position, state.protective, state.filled = position, protective, filled
    state.original_risk = fixture.risk.state_path.read_bytes()
    state.original_e0 = fixture.risk.snapshot
    try:
        yield state
    finally:
        if state.ambiguous:
            with pytest.raises(RuntimeError, match="producer/callback failed"):
                await manager.stop_local_producers()
        else:
            await manager.stop_local_producers()
        await runtime.close()


@pytest.mark.asyncio
async def test_private_exact_cutover_closes_through_real_executor_without_entry_admission(confirmed_cutover, fixture):
    state = confirmed_cutover
    await state.runtime.verify_initialization_broker(state.broker)
    assert state.runtime._startup_broker is None
    assert state.events == []
    assert state.runtime.begin_warmup(state.broker)
    with pytest.raises(LifecycleBlocked, match="not completed"):
        state.runtime.require_admission()
    state.advance()
    assert await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT")]
    assert state.position.position == 0
    assert await state.driver._trading_cycle()
    assert len(state.events) == 2
    assert state.runtime._carryover.settled
    observation = await state.broker.get_fresh_shutdown_observation()
    state.broker.assert_observation_generation_current(observation)
    with pytest.raises(LifecycleBlocked, match="not completed"):
        state.runtime.require_admission()
    assert fixture.risk.snapshot is state.original_e0
    assert fixture.risk.state_path.read_bytes() == state.original_risk
    state.driver._enforce_account_risk_limits.assert_not_awaited()
    state.driver._place_due_resting_entries.assert_not_awaited()
    state.filled.assert_awaited()
    with state.runtime.fence.transaction() as connection:
        row = connection.execute("SELECT * FROM daily_lifecycle").fetchone()
    assert row["phase"] == "fenced" and row["reason"] == "carryover_exit_only"
    assert len(json.loads(row["evidence_json"])["carryover_confirmations"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [
    "account", "identity", "review", "scope", "quantity", "order_terms", "partial",
    "generation", "foreign_order",
])
async def test_private_cutover_refuses_unconfirmed_or_changed_state_before_actions(confirmed_cutover, fault):
    state = confirmed_cutover

    def change(selected):
        if fault == "account":
            selected.proof["account_id"] = "DU-FOREIGN"
        elif fault == "identity":
            selected.proof["identity_sha"] = "f" * 64
        elif fault == "review":
            selected.proof["review_sha"] = "f" * 64
        elif fault == "scope":
            selected.proof["bot_positions"] = [999]
        elif fault == "quantity":
            selected.position.position = 11
        elif fault == "order_terms":
            selected.protective.order.auxPrice = 98
        elif fault == "partial":
            selected.protective.orderStatus.filled = 1
        elif fault == "generation":
            selected.broker._connection_generation += 1
        else:
            foreign = copy.deepcopy(selected.protective)
            foreign.order.orderId, foreign.order.permId, foreign.order.orderRef = 9, 999, ""
            selected.trades.append(foreign)

    state.change = change
    with pytest.raises(LifecycleBlocked):
        await state.runtime.verify_initialization_broker(state.broker)
    assert state.events == []
    with pytest.raises(LifecycleBlocked):
        state.runtime.require_admission()


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["disconnect", "upstream", "expire", "proof", "owner", "account", "currency", "stop"])
async def test_private_cutover_lost_authority_preserves_protection_and_refuses_actions(confirmed_cutover, fixture, fault):
    state = confirmed_cutover
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    if fault == "disconnect":
        state.broker._handle_ib_disconnect()
    elif fault == "upstream":
        state.broker._handle_ib_error(-1, 1100, "synthetic upstream loss")
        state.broker._handle_ib_error(-1, 1102, "synthetic upstream restoration")
    elif fault == "expire":
        state.advance(601)
    elif fault == "proof":
        state.proof["review_sha"] = "f" * 64
    elif fault == "account":
        state.broker.account_id = "DU-FOREIGN"
    elif fault == "currency":
        state.broker.account_base_currency = "CAD"
    elif fault == "stop":
        state.runtime._entry_close_requested = True
    else:
        fixture.owner["generation"] += 1
    assert not await state.driver._trading_cycle()
    assert state.events == []
    assert state.protective.orderStatus.status == "Submitted"
    state.driver._send_operator_alert.assert_awaited()
    assert fixture.risk.snapshot is state.original_e0


@pytest.mark.asyncio
@pytest.mark.parametrize("filled", [0, 4])
async def test_private_cutover_working_close_never_cancels_or_resubmits_on_retry(confirmed_cutover, filled):
    state = confirmed_cutover
    state.fill_size = filled
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert not await state.driver._trading_cycle()
    assert state.position.position == 10 - filled
    for _ in range(2):
        assert not await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT")]
    close = state.trades[-1]
    assert close.orderStatus.status == "Submitted"
    managed = next(iter(state.driver.trade_executor.order_manager._orders.values()))
    assert managed.persistent and managed.retry_count == 0
    close.orderStatus.filled, close.orderStatus.remaining, close.orderStatus.status = 10, 0, "Filled"
    state.position.position = 0
    state.fill(close, 10 - filled, "synthetic-remainder")
    assert await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT")]


@pytest.mark.asyncio
async def test_private_cutover_terminal_partial_reprotects_once_but_does_not_repeat_close(confirmed_cutover):
    state = confirmed_cutover
    state.fill_size = 4
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert not await state.driver._trading_cycle()
    close = state.trades[-1]
    close.orderStatus.status = "Cancelled"
    state.broker._handle_order_status(close)
    assert not await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT"), ("place", "STP")]
    protection = state.trades[-1]
    assert protection.order.action == "SELL" and protection.order.totalQuantity == 6
    assert protection.order.auxPrice == 99 and protection.orderStatus.status == "Submitted"
    assert not await state.driver._trading_cycle()
    assert len(state.events) == 3
    protection.orderStatus.status = "Inactive"
    state.broker._handle_order_status(protection)
    assert not await state.driver._trading_cycle()
    assert len(state.events) == 3
    state.driver._send_operator_alert.assert_awaited()


@pytest.mark.asyncio
async def test_private_cutover_pending_cancel_retains_stop_without_sending_close(confirmed_cutover, monkeypatch):
    state = confirmed_cutover
    state.cancel_ack = False
    # Synthetic venue holds PendingCancel; shorten only the venue wait.
    original = state.broker.cancel_order

    async def cancel(order_id, **kwargs):
        return await original(order_id, timeout_seconds=0.01)

    monkeypatch.setattr(state.broker, "cancel_order", cancel)
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert not await state.driver._trading_cycle()
    assert state.events == [("cancel", 8)]
    assert state.protective.orderStatus.status == "PendingCancel"
    assert not state.runtime._carryover.settled
    state.driver._send_operator_alert.assert_awaited()


@pytest.mark.asyncio
async def test_private_cutover_stop_fill_wins_cancel_race_without_duplicate_market_exit(confirmed_cutover):
    state = confirmed_cutover
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()

    def filled_before_cancel_ack(order):
        state.events.append(("cancel", order.orderId))
        trade = state.protective
        trade.orderStatus.filled, trade.orderStatus.remaining, trade.orderStatus.status = 10, 0, "Filled"
        state.position.position = 0
        state.fill(trade, 10, "synthetic-stop-won")
        state.broker._handle_order_status(trade)

    state.broker.ib.cancelOrder.side_effect = filled_before_cancel_ack
    assert not await state.driver._trading_cycle()
    assert await state.driver._trading_cycle()
    assert state.events == [("cancel", 8)]
    assert state.position.position == 0


@pytest.mark.asyncio
async def test_private_cutover_late_permanent_ack_does_not_duplicate_close(confirmed_cutover):
    state = confirmed_cutover
    state.acknowledgement, state.fill_size = False, 0
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert not await state.driver._trading_cycle()
    assert not await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT")]
    close = state.trades[-1]
    close.order.permId = 202
    state.broker._handle_order_status(close)
    close.orderStatus.filled, close.orderStatus.remaining, close.orderStatus.status = 10, 0, "Filled"
    state.position.position = 0
    state.fill(close, 10, "synthetic-late-ack-close")
    assert await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT")]


@pytest.mark.asyncio
async def test_private_cutover_ambiguous_transmission_blocks_retries_and_false_settlement(confirmed_cutover):
    state = confirmed_cutover
    state.ambiguous, state.fill_size = True, 0
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert not await state.driver._trading_cycle()
    assert not await state.driver._trading_cycle()
    assert state.runtime._carryover.uncertain_send
    assert state.events == [("cancel", 8), ("place", "MKT")]
    assert not state.runtime._carryover.settled
    assert state.position.position == 10
    state.driver._send_operator_alert.assert_awaited()


@pytest.mark.asyncio
async def test_private_cutover_order_only_cleanup_never_opens_or_closes_stock(confirmed_cutover):
    state = confirmed_cutover
    state.position.position = 0
    state.confirmation_options["bot_positions"] = []
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert await state.driver._trading_cycle()
    assert state.events == [("cancel", 8)]
    assert await state.driver._trading_cycle()
    assert state.events == [("cancel", 8)]


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["entry", "exit", "eod"])
async def test_private_cutover_cancels_specific_original_working_order_before_market_close(confirmed_cutover, role):
    state = confirmed_cutover
    store = state.broker.execution_store
    stored = store.get_submitted_order(account_id=state.broker.account_id, permanent_order_id="102")
    store.upsert_submitted_order({**stored, "order_role": role})
    # Cached exchange metadata is the actual restored role for this synthetic case.
    state.driver.exchange._orders[stored["order_identity"]].order_role = role
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT")]
    assert state.position.position == 0


@pytest.mark.asyncio
async def test_private_cutover_preserves_explicit_unrelated_holdings_and_global_stop_refusal(confirmed_cutover):
    state = confirmed_cutover
    unrelated = SimpleNamespace(
        account=state.broker.account_id, position=5,
        contract=SimpleNamespace(conId=999, symbol="SPY", secType="STK", currency="USD"),
    )
    state.positions.append(unrelated)
    state.confirmation_options["unrelated_positions"] = [999]
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert await state.driver._trading_cycle()
    assert unrelated.position == 5
    assert state.events == [("cancel", 8), ("place", "MKT")]
    observation = await state.broker.get_fresh_shutdown_observation()
    with pytest.raises(RuntimeError, match="unsafe"):
        state.broker.assert_observation_generation_current(observation)
    with pytest.raises(LifecycleBlocked):
        state.runtime.require_admission()


@pytest.mark.asyncio
async def test_private_cutover_unclassified_holding_is_not_implicitly_adopted_or_ignored(confirmed_cutover):
    state = confirmed_cutover
    state.positions.append(SimpleNamespace(
        account=state.broker.account_id, position=5,
        contract=SimpleNamespace(conId=999, symbol="SPY", secType="STK", currency="USD"),
    ))
    with pytest.raises(LifecycleBlocked, match="explicitly classified"):
        await state.runtime.verify_initialization_broker(state.broker)
    assert state.events == []


@pytest.mark.asyncio
async def test_private_cutover_missing_commission_prevents_settlement_and_stop(confirmed_cutover):
    state = confirmed_cutover
    state.commission = None
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert not await state.driver._trading_cycle()
    assert state.position.position == 0
    assert not await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT")]
    observation = await state.broker.get_fresh_shutdown_observation()
    assert observation.unresolved_commissions == 1
    with pytest.raises(RuntimeError, match="unsafe"):
        state.broker.assert_observation_generation_current(observation)


@pytest.mark.asyncio
async def test_private_cutover_same_process_warmup_and_new_process_proof_never_readmit(confirmed_cutover, fixture):
    state = confirmed_cutover
    state.now = fixture.session.opens - timedelta(minutes=20)
    fixture.owner["observed_at"] = state.now.isoformat()
    await state.runtime.verify_initialization_broker(state.broker)
    original = state.runtime._carryover
    assert state.runtime.begin_warmup(state.broker)
    await state.runtime.verify_management_broker(state.broker)
    assert state.runtime._carryover is original
    fixture.fence.resume(fixture.identity, fixture.session, state.now)
    from vibe.trading_bot.core.carryover_recovery import CarryoverRecovery
    replacement = CarryoverRecovery(
        state.runtime, state.broker, original.confirmation_path, original.review_path,
    )
    with pytest.raises(LifecycleBlocked, match="previous private confirmation"):
        await replacement.confirm()
    state.advance()
    with pytest.raises(LifecycleBlocked):
        fixture.fence.resume(fixture.identity, fixture.session, state.now)
    assert state.events == []
    assert fixture.risk.snapshot is state.original_e0


@pytest.mark.asyncio
async def test_private_cutover_warmup_preserves_e0_without_legacy_flatten_or_admission(
    confirmed_cutover, fixture, monkeypatch,
):
    state = confirmed_cutover
    await state.runtime.verify_initialization_broker(state.broker)
    manager, _ = management_warmup(fixture, state.runtime, state.now, monkeypatch)
    assert await manager.execute(send_notification=False)
    assert manager.last_outcome.exit_management_ready
    assert not manager.last_outcome.entry_ready
    manager._take_session_equity_snapshot.assert_not_awaited()
    manager._apply_carryover_position_policy.assert_not_awaited()
    assert fixture.risk.snapshot is state.original_e0
    assert fixture.risk.state_path.read_bytes() == state.original_risk
    assert state.events == []


@pytest.mark.asyncio
async def test_private_cutover_final_sdk_cancel_rechecks_private_proof(confirmed_cutover, monkeypatch):
    state = confirmed_cutover
    await state.runtime.verify_initialization_broker(state.broker)
    carryover = state.runtime._carryover
    prepare = carryover.prepare_cancel

    async def lose_proof(order_id):
        await prepare(order_id)
        state.proof_missing = True

    monkeypatch.setattr(carryover, "prepare_cancel", lose_proof)
    state.advance()
    assert not await state.driver._trading_cycle()
    assert state.events == []
    assert state.protective.orderStatus.status == "Submitted"
    state.driver._send_operator_alert.assert_awaited()


@pytest.mark.asyncio
async def test_private_cutover_preserves_explicit_foreign_order_without_cancel_all(confirmed_cutover):
    state = confirmed_cutover
    foreign = copy.deepcopy(state.protective)
    foreign.contract = SimpleNamespace(symbol="SPY", conId=999, secType="STK", currency="USD")
    foreign.order.orderId, foreign.order.permId, foreign.order.clientId = 9, 999, 999
    foreign.order.orderRef = ""
    state.trades.append(foreign)
    state.confirmation_options["unrelated_orders"] = ["999"]
    await state.runtime.verify_initialization_broker(state.broker)
    state.advance()
    assert await state.driver._trading_cycle()
    assert state.events == [("cancel", 8), ("place", "MKT")]
    assert foreign.orderStatus.status == "Submitted"
    observation = await state.broker.get_fresh_shutdown_observation()
    assert observation.working_orders == 1
    with pytest.raises(RuntimeError, match="unsafe"):
        state.broker.assert_observation_generation_current(observation)


@pytest.mark.asyncio
async def test_private_cutover_does_not_replace_already_adopted_same_day_session(confirmed_cutover):
    state = confirmed_cutover
    state.position.position, state.protective.orderStatus.status = 0, "Cancelled"
    await state.runtime.verify_startup_broker(state.broker)
    await state.runtime.admit(state.broker, state.driver.trade_executor.risk_manager, ready_warmup(state.now))
    state.position.position, state.protective.orderStatus.status = 10, "Submitted"
    assert state.runtime.begin_warmup(state.broker)
    await state.runtime.verify_management_broker(state.broker)
    with pytest.raises(LifecycleBlocked, match="original prepared paper runtime"):
        await state.runtime.verify_initialization_broker(state.broker)
    assert state.runtime._carryover is None and state.review is None
    assert state.events == []


@pytest.mark.parametrize("raw", [
    b'{"intent":"confirm","intent":"review"}', b'{"quantity":NaN}',
])
def test_private_cutover_reader_uses_existing_root_file_contract_and_strict_json(tmp_path, monkeypatch, raw):
    from vibe.trading_bot.core import carryover_recovery

    path = tmp_path / "synthetic-root-confirmation.json"
    path.write_bytes(raw)
    reader = Mock(return_value=raw)
    monkeypatch.setattr(carryover_recovery, "read_regular_file", reader)
    with pytest.raises((LifecycleBlocked, ValueError)):
        carryover_recovery.read_confirmation(path)
    reader.assert_called_once_with(path, 131072, expected_uid=0, forbidden_write_bits=0o227)


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != "posix", reason="Native recovered logging factory authority")
@pytest.mark.parametrize("change", [
    "intact", "intact_root", "new_active", "new_directory", "foreign_root",
    "foreign_directory", "identical", "different", "missing", "unknown",
])
async def test_prepared_logging_factory_retains_recovered_root_directory_and_first_file(
    bootstrap, monkeypatch, tmp_path, change, restored_logging,
):
    from vibe.trading_bot.config.logging_config import setup_owned_logging
    from vibe.trading_bot.core.owned_logging import LoggingRecoveryBinding
    import logging

    root = bootstrap.roots["logs/trading-bot"]
    directory = root if change == "intact_root" else root / "production"
    if directory != root and change != "new_directory":
        directory.mkdir()
    path = directory / "trading_bot.log"
    if change not in {"new_active", "new_directory"}:
        path.write_bytes(b"original recovered log\n")
    bootstrap.adopt_current_files()
    runtime = await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)

    def bound(*args):
        assert args[-1] == 1000
        return LoggingRecoveryBinding(*args[:-1], os.getuid())

    monkeypatch.setattr(module, "LoggingRecoveryBinding", bound)
    monkeypatch.chdir(root.parent)
    source, swapped = None, None
    foreign, displaced = tmp_path / "foreign-logs", tmp_path / "original-logs"
    original_root_fd = runtime._roots[root][0]
    try:
        if change in {"foreign_root", "foreign_directory"}:
            swapped = root if change == "foreign_root" else directory
            shutil.copytree(swapped, foreign)
            swapped.rename(displaced)
            foreign.rename(swapped)
        elif change in {"identical", "different", "missing"}:
            original = path.read_bytes()
            path.rename(tmp_path / "original-active.log")
            if change != "missing":
                path.write_bytes(original if change == "identical" else b"foreign recovered log\n")
        elif change == "unknown":
            (directory / "foreign.log").write_bytes(b"unknown history")
        if change not in {"intact", "intact_root", "new_active", "new_directory"}:
            history = {item: item.read_bytes() for item in tmp_path.rglob("*") if item.is_file()}
            with pytest.raises(LifecycleBlocked, match="authority|history"):
                runtime.bind_logging(directory)
            assert {item: item.read_bytes() for item in tmp_path.rglob("*") if item.is_file()} == history
            assert directory not in runtime._logging_bindings
        else:
            binding = runtime.bind_logging(directory)
            assert runtime.bind_logging(directory) is binding
            assert binding.root_descriptor == original_root_fd
            source = setup_owned_logging(
                environment="development" if directory == root else "production", recovery=binding,
            )
            assert source.handler._recovery_owner is binding
            descriptor, stream = source.handler._directory_owner[1], source.handler.stream.fileno()
            logging.getLogger("vibe.test").info("actual bound structured write")
            await source.close(1)
            source.assert_closed()
            for owned in (descriptor, stream):
                with pytest.raises(OSError) as closed:
                    os.fstat(owned)
                assert closed.value.errno == errno.EBADF
            assert b"actual bound structured write" in path.read_bytes()
            if change == "new_directory":
                assert directory.stat().st_mode & 0o777 == 0o700
        assert os.fstat(original_root_fd)
    finally:
        if source is not None:
            source.handler.close()
        if swapped is not None:
            swapped.rename(foreign)
            displaced.rename(swapped)
        await runtime.close()
        runtime._handles.close()


@pytest.mark.asyncio
async def test_cli_rejects_bootstrap_before_logging_or_store_constructor(monkeypatch, tmp_path, caplog):
    from vibe.trading_bot import main

    settings = settings_for(tmp_path)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    logging = Mock()
    constructor = Mock()
    monkeypatch.setattr(main, "setup_logging", logging)
    owned_logging = Mock()
    monkeypatch.setattr(main, "setup_owned_logging", owned_logging)
    monkeypatch.setattr(main, "TradingOrchestrator", constructor)
    monkeypatch.setattr(module.AzureSessionRuntime, "prepare", AsyncMock(side_effect=LifecycleBlocked("synthetic")))
    assert await main.TradingBotCLI().run(azure_bootstrap=tmp_path / "binding.json") == 1
    logging.assert_not_called()
    owned_logging.assert_not_called()
    constructor.assert_not_called()
    assert "pre-store bootstrap rejected" in caplog.text


@pytest.mark.asyncio
async def test_generic_cloud_setting_does_not_select_azure_bootstrap(monkeypatch, tmp_path):
    from vibe.trading_bot import main

    settings = settings_for(tmp_path)
    settings.cloud.cloud_provider = "azure"
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "setup_logging", Mock())
    owned_logging = Mock(return_value=None)
    monkeypatch.setattr(main, "setup_owned_logging", owned_logging)
    prepare = AsyncMock()
    monkeypatch.setattr(module.AzureSessionRuntime, "prepare", prepare)
    orchestrator = SimpleNamespace(run=AsyncMock(), shutdown=AsyncMock())
    constructor = Mock(return_value=orchestrator)
    monkeypatch.setattr(main, "TradingOrchestrator", constructor)
    app = main.TradingBotCLI()
    monkeypatch.setattr(app, "_setup_signal_handlers", Mock())
    assert await app.run() == 0
    prepare.assert_not_awaited()
    owned_logging.assert_not_called()
    constructor.assert_called_once_with(config=settings)


@pytest.mark.asyncio
@pytest.mark.parametrize("azure_enabled", [False, True])
@pytest.mark.parametrize("shutdown_failure", [False, True])
async def test_cli_retains_one_signal_shutdown_and_joins_before_runtime_close(
    monkeypatch, tmp_path, azure_enabled, shutdown_failure,
):
    from vibe.trading_bot import main

    settings = settings_for(tmp_path)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "setup_logging", Mock())
    log_source = object()
    owned_logging = Mock(return_value=log_source)
    monkeypatch.setattr(main, "setup_owned_logging", owned_logging)
    handlers = {main.signal.SIGTERM: main.signal.SIG_DFL, main.signal.SIGINT: main.signal.SIG_IGN}
    previous = dict(handlers)
    monkeypatch.setattr(main.signal, "signal", lambda signum, handler: handlers.__setitem__(signum, handler))
    monkeypatch.setattr(main.signal, "getsignal", lambda signum: handlers[signum])
    entered, release = asyncio.Event(), asyncio.Event()
    sequence, workers = [], []

    async def shutdown():
        workers.append(asyncio.current_task())
        entered.set()
        await release.wait()
        sequence.append("shutdown")
        if shutdown_failure:
            raise RuntimeError("Synthetic signal shutdown failure")

    async def run():
        handlers[main.signal.SIGTERM](main.signal.SIGTERM, None)
        handlers[main.signal.SIGINT](main.signal.SIGINT, None)
        await asyncio.sleep(0)

    driver = SimpleNamespace(
        run=AsyncMock(side_effect=run), shutdown=AsyncMock(side_effect=shutdown),
        request_shutdown=Mock(), _application_stop_evidence=None,
    )
    monkeypatch.setattr(main, "TradingOrchestrator", Mock(return_value=driver))
    recovery = object()
    runtime = SimpleNamespace(
        close=AsyncMock(side_effect=lambda: sequence.append("runtime")),
        bind_logging=Mock(return_value=recovery),
    )
    monkeypatch.setattr(module.AzureSessionRuntime, "prepare", AsyncMock(return_value=runtime))
    app = main.TradingBotCLI()
    app._send_error_alert = AsyncMock()
    running = asyncio.create_task(app.run(azure_bootstrap=tmp_path / "binding.json" if azure_enabled else None))
    try:
        await entered.wait()
        await asyncio.sleep(0)
        assert not running.done()
        runtime.close.assert_not_awaited()
        assert driver.request_shutdown.call_count == 2
        assert driver.shutdown.await_count == 1
        if azure_enabled:
            owned_logging.assert_called_once_with(
                level=settings.log_level, environment=settings.environment,
                recovery=recovery,
            )
            main.TradingOrchestrator.assert_called_once_with(
                config=settings, azure_runtime=runtime, logging_source=log_source,
            )
        else:
            owned_logging.assert_not_called()
        release.set()
        assert await asyncio.wait_for(running, 2) == (1 if azure_enabled or shutdown_failure else 0)
        assert driver.shutdown.await_count == 1
        assert handlers == previous
        assert sequence == (["shutdown", "runtime"] if azure_enabled and not shutdown_failure else ["shutdown"])
        app._send_error_alert.assert_not_awaited()
        if shutdown_failure:
            runtime.close.assert_not_awaited()
    finally:
        release.set()
        await asyncio.gather(running, *workers, return_exceptions=True)


@pytest.mark.asyncio
async def test_logging_failure_terminally_closes_bootstrap_before_orchestrator(monkeypatch, tmp_path):
    from vibe.trading_bot import main

    settings = settings_for(tmp_path)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    runtime = SimpleNamespace(close=AsyncMock(), bind_logging=Mock(return_value=object()))
    monkeypatch.setattr(module.AzureSessionRuntime, "prepare", AsyncMock(return_value=runtime))
    monkeypatch.setattr(main, "setup_owned_logging", Mock(side_effect=OSError("synthetic")))
    constructor = Mock()
    monkeypatch.setattr(main, "TradingOrchestrator", constructor)
    assert await main.TradingBotCLI().run(azure_bootstrap=tmp_path / "binding.json") == 1
    runtime.close.assert_awaited_once()
    constructor.assert_not_called()


@pytest.mark.asyncio
async def test_cli_logging_binding_failure_precedes_factory_and_orchestrator(monkeypatch, tmp_path):
    from vibe.trading_bot import main

    monkeypatch.setattr(main, "get_settings", lambda: settings_for(tmp_path))
    runtime = SimpleNamespace(
        close=AsyncMock(), bind_logging=Mock(side_effect=LifecycleBlocked("synthetic authority failure")),
    )
    monkeypatch.setattr(module.AzureSessionRuntime, "prepare", AsyncMock(return_value=runtime))
    factory, constructor = Mock(), Mock()
    monkeypatch.setattr(main, "setup_owned_logging", factory)
    monkeypatch.setattr(main, "TradingOrchestrator", constructor)
    assert await main.TradingBotCLI().run(azure_bootstrap=tmp_path / "binding.json") == 1
    factory.assert_not_called()
    constructor.assert_not_called()
    runtime.close.assert_awaited_once()

def test_cli_restores_partial_signal_installation_without_touching_unowned_handler(monkeypatch, tmp_path):
    from vibe.trading_bot import main

    monkeypatch.setattr(main, "get_settings", lambda: settings_for(tmp_path))
    handlers = {main.signal.SIGTERM: main.signal.SIG_DFL, main.signal.SIGINT: None}
    previous = dict(handlers)
    monkeypatch.setattr(main.signal, "getsignal", lambda signum: handlers[signum])
    monkeypatch.setattr(main.signal, "signal", lambda signum, handler: handlers.__setitem__(signum, handler))
    app = main.TradingBotCLI()
    with pytest.raises(RuntimeError, match="cannot be safely restored"):
        app._setup_signal_handlers()
    app._restore_signal_handlers()
    assert handlers == previous


def test_cli_preserves_conflicting_signal_replacement_and_rejects_restoration(monkeypatch, tmp_path):
    from vibe.trading_bot import main

    monkeypatch.setattr(main, "get_settings", lambda: settings_for(tmp_path))
    handlers = {main.signal.SIGTERM: main.signal.SIG_DFL, main.signal.SIGINT: main.signal.SIG_IGN}
    monkeypatch.setattr(main.signal, "getsignal", lambda signum: handlers[signum])
    monkeypatch.setattr(main.signal, "signal", lambda signum, handler: handlers.__setitem__(signum, handler))
    app = main.TradingBotCLI()
    app._setup_signal_handlers()
    replacement = lambda *_args: None
    handlers[main.signal.SIGTERM] = replacement
    with pytest.raises(RuntimeError, match="ownership changed"):
        app._restore_signal_handlers()
    assert handlers[main.signal.SIGTERM] is replacement
    assert handlers[main.signal.SIGINT] is app._signal_handler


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
    target = bootstrap.roots["logs/trading-bot"].stat()

    def unreadable(path):
        if (
            isinstance(path, int)
            and (os.fstat(path).st_dev, os.fstat(path).st_ino) == (target.st_dev, target.st_ino)
        ) or (not isinstance(path, int) and Path(path) == bootstrap.roots["logs/trading-bot"]):
            raise PermissionError("synthetic inaccessible subtree")
        return original(path)

    monkeypatch.setattr(module.os, "scandir", unreadable)
    with pytest.raises(LifecycleBlocked, match="authority"):
        await module.AzureSessionRuntime.prepare(bootstrap.path, bootstrap.settings)
    assert not (bootstrap.roots["data/trading-bot"] / "local" / "daily_lifecycle.db").exists()
