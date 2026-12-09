"""Explicit Azure bootstrap and entry lifecycle, never a safe-stop receipt."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
import tempfile
import time
from contextlib import ExitStack, closing
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from vibe.common.ruleset.loader import RuleSetLoader
from vibe.trading_bot.config.settings import AppSettings
from vibe.trading_bot.core.azure_coordination import AzureOwnerReader, read_json_url
from vibe.trading_bot.core.daily_lifecycle import (
    DailyFence, EntryGuard, Identity, LifecycleBlocked, SessionManifest, digest, verify_owner,
)
from vibe.trading_bot.core.durable_files import (
    DurableFileBinding, DurableFileError, _require_directory, read_regular_file, read_regular_file_evidence,
)
from vibe.trading_bot.core.owned_indicator_state import IndicatorRecoveryBinding
from vibe.trading_bot.core.owned_logging import LoggingRecoveryBinding
from vibe.trading_bot.core.recovery_sets import (
    MAX_COMPONENTS, MAX_MANIFEST_BYTES, VerifiedRecoverySets, parse_manifest,
)
from vibe.trading_bot.core.release_identity import require_image_release
from vibe.trading_bot.core.first_install import (
    COMMITTED, INTENT, STARTED, create_once, validate_first_install,
)
from vibe.trading_bot.storage.sync import AzureRecoveryStorage
from vibe.trading_bot.storage.sqlite_store import SQLiteFileBinding, file_signature

if TYPE_CHECKING:
    from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI
    from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager

logger = logging.getLogger(__name__)
TERMINAL_CLOSE_TIMEOUT_SECONDS = 120

ROOTS = {
    "data/trading-bot": Path("/app/data"),
    "logs/trading-bot": Path("/app/logs"),
    "deployment": Path("/run/strategy-lab/deployment"),
}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise LifecycleBlocked("Duplicate Azure bootstrap key")
        result[key] = value
    return result


def _reject_constant(value):
    raise LifecycleBlocked("Nonfinite Azure bootstrap value")


def _read_binding(path: Path) -> dict:
    document = json.loads(
        read_regular_file(path, 131072, expected_uid=0, forbidden_write_bits=0o222),
        object_pairs_hook=_unique, parse_constant=_reject_constant,
    )
    if (
        not isinstance(document, dict)
        or set(document) not in (
            {"schema", "policy", "session", "boot_id", "grant_id", "data_device", "recovery", "gateway_sha"},
            {"schema", "policy", "session", "boot_id", "grant_id", "data_device", "recovery", "gateway_sha", "first_install"},
        )
        or type(document["schema"]) is not int or document["schema"] != 1
        or not isinstance(document["data_device"], list) or len(document["data_device"]) != 2
        or any(type(value) is not int or value < 0 for value in document["data_device"])
        or not isinstance(document["gateway_sha"], str)
        or re.fullmatch(r"[0-9a-f]{64}", document["gateway_sha"]) is None
    ):
        raise LifecycleBlocked("Unsupported root-reviewed Azure bootstrap binding")
    policy = document["policy"]
    if (
        not isinstance(policy, dict)
        or set(policy) != {
            "schema", "storage", "vm_id", "data_uuid", "release_sha",
            "image_sha", "settings_sha", "ruleset_sha", "calendar",
        }
        or type(policy["schema"]) is not int or policy["schema"] != 1
        or not isinstance(policy["data_uuid"], str) or not policy["data_uuid"]
    ):
        raise LifecycleBlocked("Unsupported reviewed Azure runtime policy")
    return document


def _settings_sha(settings: AppSettings) -> str:
    return digest(settings.model_dump(mode="json"))


def _check_settings(settings: AppSettings, policy: dict) -> None:
    broker, dashboard, metrics = settings.broker, settings.dashboard, settings.operational_metrics
    if (
        _settings_sha(settings) != policy["settings_sha"]
        or settings.active_ruleset != "orb_resting_stop_paper_5sym"
        or settings.trading.market_type != "stocks" or settings.trading.exchange != "NYSE"
        or settings.trading.symbols != ["QQQ", "AMZN", "GOOGL", "MSFT", "TSLA"]
        or broker.broker_type != "interactive_brokers" or broker.mode != "paper"
        or broker.ib_host != "ib-gateway" or broker.ib_port != 4004 or broker.ib_client_id != 201
        or broker.ib_currency != "USD" or broker.ib_account_base_currency not in {"CAD", "USD"}
        or not broker.ib_account_id or broker.ib_model_code != "" or broker.ib_market_data_type != 1
        or settings.data.primary_provider != "interactive_brokers"
        or settings.data.secondary_provider is not None
        or settings.cloud.enable_cloud_sync
        or not dashboard.enabled or dashboard.remote_provider != "supabase"
        or dashboard.symbols != ["QQQ", "AMZN", "GOOGL", "MSFT", "TSLA"]
        or not dashboard.account_id or not dashboard.supabase_service_key
        or not metrics.enabled or not metrics.remote_enabled or metrics.remote_provider != "supabase"
        or not metrics.supabase_anon_key or dashboard.supabase_url != metrics.supabase_url
    ):
        raise LifecycleBlocked("Actual runtime settings conflict with the reviewed five-symbol paper policy")
    ruleset = RuleSetLoader.from_name(settings.active_ruleset)
    if (
        digest(ruleset.model_dump(mode="json")) != policy["ruleset_sha"]
        or ruleset.instruments.symbols != ["QQQ", "AMZN", "GOOGL", "MSFT", "TSLA"]
        or ruleset.portfolio is None
    ):
        raise LifecycleBlocked("Actual immutable ruleset conflicts with the reviewed runtime policy")


def _file_fingerprint(
    path: Path, parent_descriptor: int, require_current: Callable[[], None],
) -> tuple[tuple[int, int, int, int, int], int, str]:
    require_current()
    named = os.stat(path.name, dir_fd=parent_descriptor, follow_symlinks=False)
    with ExitStack() as handles:
        descriptor = os.open(
            path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_descriptor,
        )
        handles.callback(os.close, descriptor)
        before = os.fstat(descriptor)
        if (
            not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or file_signature(before) != file_signature(named)
            or path.resolve() != path.absolute()
        ):
            raise LifecycleBlocked("Recovery source is not a regular unaliased file")
        require_current()
        checksum, size = hashlib.sha256(), 0
        # The stack owns the FD even when the non-owning wrapper cannot be built.
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            while chunk := stream.read(1048576):
                checksum.update(chunk)
                size += len(chunk)
        after = os.fstat(descriptor)
        current = os.stat(path.name, dir_fd=parent_descriptor, follow_symlinks=False)
        require_current()
        if (
            file_signature(before) != file_signature(after)
            or file_signature(before) != file_signature(current)
            or size != before.st_size or after.st_nlink != 1 or current.st_nlink != 1
        ):
            raise LifecycleBlocked("Recovery source changed during bootstrap verification")
    return file_signature(before), size, checksum.hexdigest()


def _required_stores(settings: AppSettings) -> list[Path]:
    return [
        Path(settings.database_path).absolute(),
        Path(settings.broker.ib_execution_db_path).absolute(),
        Path(settings.operational_metrics.local_database_path).absolute(),
        Path(settings.dashboard.local_price_db_path).absolute(),
        Path(settings.dashboard.local_dashboard_db_path).absolute(),
        Path(settings.dashboard.local_outbox_db_path).absolute(),
    ]


class AzureSessionRuntime:
    """One explicit bootstrap binding; actual entry admission defaults closed."""

    def __init__(self):
        self._handles = ExitStack()
        self._roots = {}
        self._files = {}
        self._directories: dict[Path, tuple[int, int]] = {}
        self._store_bindings: dict[Path, SQLiteFileBinding] = {}
        self._state_bindings: dict[Path, DurableFileBinding] = {}
        self._indicator_bindings: dict[Path, IndicatorRecoveryBinding] = {}
        self._logging_bindings: dict[Path, LoggingRecoveryBinding] = {}
        self._work: set[asyncio.Task] = set()
        self._stopping = False
        self._entry_close_requested = False
        self._entry_close_task: asyncio.Task | None = None
        self._admitted_identity: str | None = None
        self._startup_broker: InteractiveBrokersAPI | None = None
        self._admitted_broker: InteractiveBrokersAPI | None = None
        self._admitted_generation: int | None = None
        self._admission_revoked_reason: str | None = None
        self._binding: dict | None = None
        self._close_task: asyncio.Task | None = None
        self._prepared_settings: AppSettings | None = None
        self._checkpoint_task: asyncio.Task | None = None
        self._checkpoint_evidence: dict | None = None
        self.execution_history_start: datetime | None = None

    async def _off_loop(self, operation, *args, state_source: PortfolioRiskManager | None = None):
        if self._stopping:
            raise LifecycleBlocked("Azure bootstrap producer is terminally closed")
        pending = (
            asyncio.to_thread(operation, *args) if state_source is None
            else state_source.run_state_readback(lambda: operation(*args))
        )
        task = asyncio.create_task(pending)
        self._work.add(task)
        task.add_done_callback(lambda completed: None if completed.cancelled() else completed.exception())
        try:
            result = await asyncio.wait_for(asyncio.shield(task), timeout=120)
            if self._stopping:
                raise LifecycleBlocked("Azure bootstrap closed before result publication")
            return result
        except asyncio.TimeoutError:
            raise LifecycleBlocked("Azure bootstrap work exceeded its bounded wait") from None
        finally:
            if task.done():
                self._work.discard(task)

    def _probe_mounts(self, binding: dict) -> None:
        if os.name != "posix" or os.getuid() != 1000:
            raise LifecycleBlocked("Azure runtime requires the reviewed Linux UID")
        boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        if boot_id != binding["boot_id"]:
            raise LifecycleBlocked("Azure bootstrap binding belongs to another actual kernel boot")
        if not os.statvfs("/app").f_flag & os.ST_RDONLY:
            raise LifecycleBlocked("Azure application image must run on a read-only root filesystem")
        mounts = {}
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            fields = line.split()
            if len(fields) >= 6:
                mounts[fields[4]] = (fields[2], fields[3])
        if any(
            point.startswith("/app/") and point not in {"/app/data", "/app/logs"}
            for point in mounts
        ):
            raise LifecycleBlocked("Unexpected nested application mount defeats immutable image verification")
        device = tuple(binding["data_device"])
        for relative, path in ROOTS.items():
            metadata = path.lstat()
            expected_root = "/" + relative
            if (
                mounts.get(str(path)) != (f"{device[0]}:{device[1]}", expected_root)
                or not stat.S_ISDIR(metadata.st_mode) or path.resolve() != path.absolute()
                or metadata.st_uid != 1000 or stat.S_IMODE(metadata.st_mode) & 0o022
                or (os.major(metadata.st_dev), os.minor(metadata.st_dev)) != device
            ):
                raise LifecycleBlocked("Actual persistent bind mount/UID conflicts with the verified disk")
            descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self._handles.callback(os.close, descriptor)
            self._roots[path] = (descriptor, metadata.st_dev, metadata.st_ino)

    def _lock_host(self) -> None:
        import fcntl

        lock = os.open(
            ROOTS["data/trading-bot"] / ".azure-runtime.lock",
            os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600,
        )
        self._handles.callback(os.close, lock)
        metadata = os.fstat(lock)
        if (
            not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
            or metadata.st_uid != 1000 or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            raise LifecycleBlocked("Restricted existing-host runtime lock required")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LifecycleBlocked("Another process owns this persistent paper runtime") from None

    def _verify_recovery(self, binding: dict, storage: AzureRecoveryStorage) -> None:
        recovery = binding["recovery"]
        if not isinstance(recovery, dict) or set(recovery) != {"manifest", "sha256"}:
            raise LifecycleBlocked("An explicit authenticated recovery adoption is required")
        raw = storage.read(recovery["manifest"], MAX_MANIFEST_BYTES)
        if hashlib.sha256(raw).hexdigest() != recovery["sha256"]:
            raise LifecycleBlocked("Adopted recovery manifest conflicts with cloud ownership")
        document = parse_manifest(raw, recovery["manifest"])
        if VerifiedRecoverySets(storage).verify(recovery["manifest"]) != document:
            raise LifecycleBlocked("Adopted private recovery set changed during verification")
        self._verify_local_history(binding, document)

    def _verify_local_history(self, binding: dict, document: dict) -> None:
        roots = self._roots
        declared = tuple(ROOTS.items())
        if set(roots) != {root for _, root in declared}:
            raise LifecycleBlocked("Recovery requires the original complete root authority")
        authority = tuple((relative, root, roots[root]) for relative, root in declared)

        def require_roots():
            if self._roots is not roots or tuple(ROOTS.items()) != declared:
                raise LifecycleBlocked("Recovery root authority changed")
            for _, root, binding in authority:
                if roots.get(root) != binding:
                    raise LifecycleBlocked("Recovery root authority changed")
                descriptor, device, inode = binding
                _require_directory(root, descriptor, (device, inode))

        selected, directories, fingerprints = {}, [], {}
        try:
            with ExitStack() as handles:
                require_roots()
                for relative, root, (root_descriptor, device, inode) in authority:
                    pending = [(root, root_descriptor, (device, inode))]
                    while pending:
                        parent, parent_descriptor, identity = pending.pop()
                        require_roots()
                        _require_directory(parent, parent_descriptor, identity)
                        names = []
                        with os.scandir(parent_descriptor) as entries:
                            for entry in entries:
                                names.append(entry.name)
                                if len(names) > MAX_COMPONENTS * 2:
                                    raise LifecycleBlocked("Recovery directory exceeds its bounded inventory")
                                require_roots()
                                _require_directory(parent, parent_descriptor, identity)
                                path = parent / entry.name
                                row = os.stat(entry.name, dir_fd=parent_descriptor, follow_symlinks=False)
                                if row.st_dev != device:
                                    raise LifecycleBlocked("Recovery tree crossed its original filesystem")
                                if stat.S_ISDIR(row.st_mode):
                                    if len(directories) + len(pending) >= MAX_COMPONENTS:
                                        raise LifecycleBlocked("Recovery directory coverage exceeds its bound")
                                    child_descriptor = os.open(
                                        entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                        dir_fd=parent_descriptor,
                                    )
                                    handles.callback(os.close, child_descriptor)
                                    child_identity = (row.st_dev, row.st_ino)
                                    _require_directory(path, child_descriptor, child_identity)
                                    pending.append((path, child_descriptor, child_identity))
                                    continue
                                if not stat.S_ISREG(row.st_mode):
                                    raise LifecycleBlocked("Recovery tree contains an unsupported alias/special file")
                                if path.name == ".azure-runtime.lock" and parent == ROOTS["data/trading-bot"]:
                                    continue
                                name = relative + "/" + path.relative_to(root).as_posix()
                                selected[name] = (path, parent_descriptor, identity)
                                if len(selected) > MAX_COMPONENTS:
                                    raise LifecycleBlocked("Local recovery coverage exceeds the reviewed component bound")
                        directories.append((parent, parent_descriptor, identity, sorted(names)))
                bot_files = {
                    name: metadata for name, metadata in document["files"].items()
                    if any(name.startswith(prefix + "/") for prefix in ROOTS)
                }
                gateway_files = {
                    name: metadata for name, metadata in document["files"].items()
                    if name.startswith("gateway/")
                }
                if gateway_files and digest(gateway_files) != binding["gateway_sha"]:
                    raise LifecycleBlocked("Host Gateway adoption conflicts with the final recovery set")
                if set(document["files"]) - set(bot_files) - set(gateway_files) - {
                    "logs/containers/trading-bot.jsonl", "logs/containers/ib-gateway.jsonl",
                }:
                    raise LifecycleBlocked("Recovery set has unconfigured external source components")
                if set(selected) != set(bot_files):
                    raise LifecycleBlocked("Local durable history does not match complete adopted recovery coverage")
                for name, (path, parent_descriptor, identity) in selected.items():
                    def require_parent():
                        require_roots()
                        _require_directory(path.parent, parent_descriptor, identity)

                    fingerprint, size, checksum = _file_fingerprint(path, parent_descriptor, require_parent)
                    if document["files"][name] != {"size": size, "sha256": checksum}:
                        raise LifecycleBlocked("Local durable history conflicts with adopted recovery checksums")
                    fingerprints[path] = fingerprint
                require_roots()
                for parent, descriptor, identity, names in directories:
                    _require_directory(parent, descriptor, identity)
                    if sorted(os.listdir(descriptor)) != names:
                        raise LifecycleBlocked("Recovery directory membership changed during readback")
                for path, parent_descriptor, identity in selected.values():
                    _require_directory(path.parent, parent_descriptor, identity)
                    if file_signature(os.stat(path.name, dir_fd=parent_descriptor, follow_symlinks=False)) != fingerprints[path]:
                        raise LifecycleBlocked("Recovery file changed before complete adoption")
                require_roots()
        except (DurableFileError, OSError):
            raise LifecycleBlocked("Recovery directory/file authority is unavailable") from None
        self._files.update(fingerprints)
        self._directories.update({path: identity for path, _, identity, _ in directories})

    def _initialize_genesis(self, binding: dict, settings: AppSettings, owner: dict) -> None:
        from vibe.common.risk.position_sizer import PositionSizer
        from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager
        from vibe.trading_bot.storage.dashboard_store import DashboardStore, PriceBarStore, PublishOutboxStore
        from vibe.trading_bot.storage.ib_execution_store import IBExecutionStore
        from vibe.trading_bot.storage.metrics_store import MetricsStore
        from vibe.trading_bot.storage.trade_store import TradeStore

        authorization = binding["first_install"]
        validate_first_install(authorization, binding["policy"], owner, self.identity, datetime.now(timezone.utc))
        if (
            settings.broker.ib_account_id != authorization["account_id"]
            or settings.dashboard.account_id != authorization["dashboard_account_id"]
            or settings.broker.ib_client_id != authorization["client_id"]
        ):
            raise LifecycleBlocked("First-install account/client/reporting identity conflicts with actual settings")

        def check():
            if self._stopping:
                raise LifecycleBlocked("Genesis initialization is terminally closed")
            for root, (descriptor, device, inode) in self._roots.items():
                _require_directory(root, descriptor, (device, inode))
            self.session.check_resume_window(datetime.now(timezone.utc))
            self._verify_owner_binding(self.reader._read(), datetime.now(timezone.utc))

        check()
        data, deployment = ROOTS["data/trading-bot"], ROOTS["deployment"]
        for root, allowed in (
            (data, {".azure-runtime.lock"}), (ROOTS["logs/trading-bot"], set()), (deployment, {INTENT}),
        ):
            if set(os.listdir(self._roots[root][0])) != allowed:
                raise LifecycleBlocked("Genesis refuses existing, partial or repeated initialization")
        intent = {"schema": 1, "authorization": authorization, "identity": asdict(self.identity)}
        if json.loads(
            read_regular_file(deployment / INTENT, expected_uid=1000, forbidden_write_bits=0o077),
            object_pairs_hook=_unique, parse_constant=_reject_constant,
        ) != intent:
            raise LifecycleBlocked("Actual host genesis intent differs from the authorized boot/namespace")
        started = {**intent, "created_at": datetime.now(timezone.utc).isoformat()}
        create_once(
            deployment / STARTED, json.dumps(started, sort_keys=True).encode(),
            parent_descriptor=self._roots[deployment][0],
        )
        storage = AzureRecoveryStorage(binding["policy"]["storage"], check=check)
        try:
            with storage.exclusive():
                name = f"genesis/{authorization['lineage_id']}/started.json"
                storage.create(name, deployment / STARTED)
                if storage.read(name, MAX_MANIFEST_BYTES) != (deployment / STARTED).read_bytes():
                    raise LifecycleBlocked("Genesis cloud claim failed exact readback")
        finally:
            storage.close()
        check()
        local = data / "local"
        os.mkdir("local", mode=0o750, dir_fd=self._roots[data][0])
        local_descriptor = os.open(
            "local", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self._roots[data][0],
        )
        self._handles.callback(os.close, local_descriptor)
        os.fsync(self._roots[data][0])
        paths = _required_stores(settings)
        if len(set(paths)) != 6 or any(path.parent not in {data, local} for path in paths):
            raise LifecycleBlocked("Genesis requires six distinct stores inside the reviewed data namespace")
        factories = (TradeStore, IBExecutionStore, MetricsStore, PriceBarStore, DashboardStore, PublishOutboxStore)
        for factory, path in zip(factories, paths):
            check()
            create_once(
                path, b"", parent_descriptor=local_descriptor if path.parent == local else self._roots[data][0],
            )
            self._files[path] = file_signature(path.lstat())
            store = factory(str(path), file_binding=self.bind_store(str(path)))
            try:
                store.seal_and_close(TERMINAL_CLOSE_TIMEOUT_SECONDS)
                store.assert_connections_closed()
            finally:
                store.close()
            self._store_bindings.pop(path)
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
                if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise LifecycleBlocked("Actual genesis store failed integrity verification")
            with path.open("rb") as stream:
                os.fsync(stream.fileno())
        risk = local / "session_risk_state.json"
        ruleset = RuleSetLoader.from_name(settings.active_ruleset)
        manager = PortfolioRiskManager(
            ruleset.portfolio, PositionSizer(risk_pct=ruleset.position_size.value),
            state_path=risk, require_durable_state=True,
            account_base_currency=settings.broker.ib_account_base_currency,
            expected_account_id=settings.broker.ib_account_id,
        )
        manager.begin_session(date.fromisoformat(self.identity.session))
        raw = json.dumps(manager._state_payload(), sort_keys=True, allow_nan=False).encode()
        manager._decode_durable_state(raw)
        create_once(risk, raw, parent_descriptor=local_descriptor)
        fence_path = local / "daily_lifecycle.db"
        create_once(fence_path, b"", parent_descriptor=local_descriptor)
        self._files[fence_path] = file_signature(fence_path.lstat())
        fence = DailyFence(fence_path, file_binding=self.bind_store(str(fence_path)))
        try:
            fence.resume(self.identity, self.session, datetime.now(timezone.utc))
        finally:
            fence.seal_and_close(TERMINAL_CLOSE_TIMEOUT_SECONDS)
        self._store_bindings.pop(fence_path)
        os.fsync(local_descriptor)
        check()
        create_once(deployment / COMMITTED, json.dumps({
            **started, "status": "stores_initialized_entries_closed",
        }, sort_keys=True).encode(), parent_descriptor=self._roots[deployment][0])
        # Genesis inventory is local evidence, never an invented Oracle recovery manifest.
        files = {}
        for prefix, root in ROOTS.items():
            for path in root.rglob("*"):
                if path.is_file() and path.name != ".azure-runtime.lock":
                    raw = read_regular_file(path)
                    files[prefix + "/" + path.relative_to(root).as_posix()] = {
                        "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                    }
        self._verify_local_history(binding, {"files": files})
        check()

    def _read_genesis_period(self) -> None:
        path = ROOTS["deployment"] / COMMITTED
        if path not in self._files:
            if any(ROOTS["deployment"] / name in self._files for name in (INTENT, STARTED)):
                raise LifecycleBlocked("Interrupted genesis cannot become ordinary recovered history")
            return
        readback = read_regular_file_evidence(path, expected_uid=1000, forbidden_write_bits=0o077)
        if readback.signature != self._files[path]:
            raise LifecycleBlocked("Genesis provenance changed after recovery verification")
        document = json.loads(readback.data, object_pairs_hook=_unique, parse_constant=_reject_constant)
        if (
            set(document) != {"schema", "authorization", "identity", "created_at", "status"}
            or type(document["schema"]) is not int or document["schema"] != 1
            or document["status"] != "stores_initialized_entries_closed"
            or document["authorization"]["account_id"] != self._prepared_account
            or document["authorization"]["dashboard_account_id"] != self._prepared_dashboard
        ):
            raise LifecycleBlocked("Recovered genesis provenance conflicts with the configured period")
        origin = Identity(**document["identity"])
        boundary = datetime.fromisoformat(document["created_at"])
        if boundary.tzinfo is None or boundary.utcoffset() is None or boundary.date().isoformat() < origin.session:
            raise LifecycleBlocked("Recovered genesis period boundary is invalid")
        self.execution_history_start = boundary

    @classmethod
    async def prepare(cls, path: Path, settings: AppSettings) -> AzureSessionRuntime:
        runtime = cls()
        try:
            binding = await runtime._off_loop(_read_binding, path)
            policy = binding["policy"]
            _check_settings(settings, policy)
            require_image_release(policy["release_sha"])
            await runtime._off_loop(runtime._probe_mounts, binding)
            failure = ROOTS["deployment"] / "azure-stop-failed.json"
            if failure.exists() or failure.is_symlink():
                raise LifecycleBlocked("Failed stop requires operator reconciliation; automatic resumption refused")
            await runtime._off_loop(runtime._lock_host)
            vm = await runtime._off_loop(
                read_json_url,
                "http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01",
                {"Metadata": "true"},
            )
            if vm.get("resourceId") != policy["vm_id"]:
                raise LifecycleBlocked("Actual managed-identity VM conflicts with the reviewed owner")
            runtime.manifest = SessionManifest(policy["calendar"], digest(policy["calendar"]))
            now = datetime.now(timezone.utc)
            runtime.session = runtime.manifest.session_at(now)
            if runtime.session is None:
                raise LifecycleBlocked("Azure bootstrap requires an eligible reviewed exchange session")
            runtime.session.check_resume_window(now)
            if runtime.session.day != binding["session"]:
                raise LifecycleBlocked("Bootstrap binding belongs to another exchange session")
            runtime.reader = AzureOwnerReader(policy["storage"])
            owner = await runtime.reader()
            runtime.identity = Identity(
                session=binding["session"], vm_id=policy["vm_id"], boot_id=binding["boot_id"],
                release_sha=policy["release_sha"], config_sha=digest(policy),
                calendar_sha=runtime.manifest.hash, image_sha=policy["image_sha"],
                owner_generation=owner["generation"],
            )
            runtime._binding = binding
            runtime._verify_owner_binding(owner, now)
            if binding.get("first_install") is not None:
                await runtime._off_loop(runtime._initialize_genesis, binding, settings, owner)
            else:
                storage = AzureRecoveryStorage(policy["storage"])
                try:
                    await runtime._off_loop(runtime._verify_recovery, binding, storage)
                finally:
                    if hasattr(storage, "close"):
                        storage.close()
            runtime._prepared_account = settings.broker.ib_account_id
            runtime._prepared_dashboard = settings.dashboard.account_id
            await runtime._off_loop(runtime._read_genesis_period)
            owner = await runtime.reader()
            runtime._verify_owner_binding(owner, datetime.now(timezone.utc))
            runtime._owner = owner
            runtime.assert_pre_store_current(settings)
            fence_path = ROOTS["data/trading-bot"] / "local" / "daily_lifecycle.db"
            runtime.fence = await runtime._off_loop(runtime._prepare_fence, fence_path)
            await runtime._off_loop(runtime.fence.resume, runtime.identity, runtime.session, datetime.now(timezone.utc))
            runtime.entry_guard = EntryGuard(
                runtime.fence, runtime.identity, runtime.manifest, runtime.read_owner,
                admission_check=runtime.require_admission,
                admission_invalidator=runtime.invalidate_admission,
            )
            runtime._prepared_settings = settings
            return runtime
        except BaseException:
            await runtime.drain()
            runtime._handles.close()
            raise

    def _verify_owner_binding(self, owner: dict, now: datetime) -> None:
        verify_owner(owner, self.identity, now)
        if (
            owner["admission"]["grant_id"] != self._binding["grant_id"]
            or owner.get("recovery") != self._binding["recovery"]
            or owner.get("gateway_sha") != self._binding["gateway_sha"]
            or owner.get("first_install") != self._binding.get("first_install")
        ):
            raise LifecycleBlocked("Fresh cloud grant/recovery adoption conflicts with the host binding")

    async def read_owner(self) -> dict:
        owner = await self.reader()
        self._verify_owner_binding(owner, datetime.now(timezone.utc))
        return owner

    @property
    def prepared_shutdown(self) -> bool:
        """Constructor-only test/legacy runtimes still cannot issue stop evidence."""
        return self._prepared_settings is not None

    async def checkpoint_for_stop(self, deadline: float) -> dict:
        from vibe.trading_bot.core.shutdown_snapshot import require_nonsecret_files, snapshot

        if not self.prepared_shutdown or not self._stopping:
            raise LifecycleBlocked("Checkpoint requires the actual prepared and drained Azure runtime")
        now = datetime.now(timezone.utc)
        if not self.session.eligible or now < self.session.closes or self.identity.session != self.session.day:
            raise LifecycleBlocked("Checkpoint is outside the completed eligible exchange session")
        settings = self._prepared_settings
        roots = dict(ROOTS)

        def check():
            if time.monotonic() >= deadline:
                raise LifecycleBlocked("Bot checkpoint deadline expired; no shutdown evidence")
            for root, (descriptor, device, inode) in self._roots.items():
                _require_directory(root, descriptor, (device, inode))

        def capture():
            check()
            databases = set(_required_stores(settings)) | {self.fence.path.absolute()}
            storage = AzureRecoveryStorage(self._binding["policy"]["storage"], check=check)
            try:
                with tempfile.TemporaryDirectory(prefix="strategy-lab-checkpoint-") as directory:
                    files = snapshot(roots, databases, Path(directory), check)
                    require_nonsecret_files(files, (
                        settings.notifications.discord_webhook_url or "",
                        settings.dashboard.supabase_service_key or "",
                        settings.operational_metrics.supabase_anon_key or "",
                    ), check)
                    manifest = VerifiedRecoverySets(storage, check).checkpoint(files, self.identity, now)
                    check()
                    raw = storage.read(manifest, MAX_MANIFEST_BYTES)
                    document = parse_manifest(raw, manifest, checkpoint=True)
                    if document["identity"] != asdict(self.identity):
                        raise LifecycleBlocked("Bot checkpoint identity changed during readback")
                    return {"manifest": manifest, "sha256": hashlib.sha256(raw).hexdigest()}
            finally:
                storage.close()

        if self._checkpoint_task is None:
            self._checkpoint_task = asyncio.create_task(asyncio.to_thread(capture))
            self._checkpoint_task.add_done_callback(self._close_done)
        result = await asyncio.wait_for(
            asyncio.shield(self._checkpoint_task), timeout=max(.001, deadline - time.monotonic()),
        )
        check()
        self._checkpoint_evidence = result
        return result

    def record_application_stop(self, evidence: dict, deadline: float) -> None:
        from vibe.trading_bot.core.durable_files import atomic_write_durable

        if not self.prepared_shutdown or self._checkpoint_evidence is None or time.monotonic() >= deadline:
            raise LifecycleBlocked("Verified provisional checkpoint and unexpired stop deadline required")
        if evidence["identity"] != asdict(self.identity) or evidence["checkpoint"] != self._checkpoint_evidence:
            raise LifecycleBlocked("Application stop chain conflicts with its actual runtime")
        root = ROOTS["deployment"]
        descriptor, device, inode = self._roots[root]
        _require_directory(root, descriptor, (device, inode))
        target = root / f"stop-{self.identity.sha}.json"
        if target.exists() or target.is_symlink():
            raise LifecycleBlocked("An existing stop chain cannot be overwritten or replayed")
        atomic_write_durable(
            target, json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(),
        )
        _require_directory(root, descriptor, (device, inode))
        if time.monotonic() >= deadline:
            raise LifecycleBlocked("Application stop record completed after its original deadline")

    def require_admission(self) -> None:
        if self._stopping or self._entry_close_requested or self._admitted_identity != self.identity.sha:
            raise LifecycleBlocked("This actual Azure runtime has not completed entry admission")
        broker = self._admitted_broker
        if (
            broker is None or broker is not self._startup_broker
            or broker.entry_guard is not self.entry_guard
            or broker._connection_generation != self._admitted_generation
            or not broker.ib.isConnected() or broker._last_upstream_code in {1100, 2110}
        ):
            self.invalidate_admission("Azure admission lost its owning IB connection incarnation")
            raise LifecycleBlocked(self._admission_revoked_reason)

    def invalidate_admission(self, reason: str) -> None:
        from vibe.trading_bot.api.health import set_readiness_blocker

        if self._startup_broker is not None or self._admitted_identity is not None:
            self._admission_revoked_reason = self._admission_revoked_reason or reason
        self._admitted_identity = None
        set_readiness_blocker("azure_admission", self._admission_revoked_reason or reason)

    def begin_warmup(self, broker: InteractiveBrokersAPI) -> bool:
        """Cold adoption runs once; an owned session can recover management only."""
        from vibe.trading_bot.api.health import set_readiness_blocker

        if self._startup_broker is not None:
            self.invalidate_admission("Azure same-session recovery is management-only; entry readmission is not approved")
        else:
            set_readiness_blocker("azure_admission", "Azure daily entry admission is pending")
        if self._stopping or (self._entry_close_requested and self._startup_broker is None) or broker is None or (
            self._startup_broker is not None and self._startup_broker is not broker
        ):
            raise LifecycleBlocked("Azure recovery cannot replace the owning session broker")
        return self._startup_broker is broker

    def recovery_entry_blocked_reason(self) -> str:
        return self._admission_revoked_reason or "Azure entry admission has not completed"

    def session_finished(self, now: datetime) -> bool:
        from datetime import timedelta

        return now >= self.session.closes + timedelta(minutes=5)

    async def _verify_cold_broker(self, broker) -> None:
        from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI

        if (
            self._stopping or self._entry_close_requested or not isinstance(broker, InteractiveBrokersAPI)
            or self._startup_broker is not None or broker.entry_guard is not self.entry_guard
            or broker.execution_history_start != self.execution_history_start
            or (self._prepared_settings is not None and (
                broker.account_id != self._prepared_settings.broker.ib_account_id
                or broker.client_id != self._prepared_settings.broker.ib_client_id
                or broker.host != self._prepared_settings.broker.ib_host
                or broker.port != self._prepared_settings.broker.ib_port
            ))
        ):
            raise LifecycleBlocked("Azure startup requires the actual owning IB broker")
        try:
            if self._binding is not None:
                await self.read_owner()
            observation = await broker.get_fresh_shutdown_observation()
            if self._binding is not None:
                await self.read_owner()
            broker.assert_observation_generation_current(observation)
        except (RuntimeError, OSError, sqlite3.Error, ValueError):
            raise LifecycleBlocked("Inherited account/orders/journal require operator reconciliation") from None
        if self._stopping or self._entry_close_requested or self._startup_broker is not None or broker.entry_guard is not self.entry_guard:
            raise LifecycleBlocked("Azure cold broker ownership changed during reconciliation")

    async def verify_initialization_broker(self, broker) -> None:
        """Reject inherited exposure before legacy restoration can start producers."""
        await self._verify_cold_broker(broker)

    async def verify_startup_broker(self, broker) -> None:
        await self._verify_cold_broker(broker)
        self._startup_broker = broker

    async def verify_management_broker(self, broker: InteractiveBrokersAPI) -> None:
        if self._stopping or self._startup_broker is not broker:
            raise LifecycleBlocked("Management recovery requires the original cold-adopted session broker")
        observation = await broker.get_fresh_shutdown_observation()
        broker.assert_management_observation_current(observation)

    async def admit(self, broker, risk_manager, outcome) -> None:
        from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI
        from vibe.trading_bot.core.phases.warmup import WarmupOutcome
        from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager

        self._admitted_identity = None
        if (
            not isinstance(broker, InteractiveBrokersAPI)
            or not isinstance(risk_manager, PortfolioRiskManager)
            or not isinstance(outcome, WarmupOutcome)
        ):
            raise LifecycleBlocked("Actual owning broker, durable risk and structured warm-up are required")
        if self._stopping:
            raise LifecycleBlocked("Azure runtime is terminally stopping")
        if self._entry_close_requested:
            raise LifecycleBlocked("Azure opening authority is permanently closed for this stop")
        if self._admission_revoked_reason is not None:
            raise LifecycleBlocked(self._admission_revoked_reason)
        if broker.entry_guard is not self.entry_guard or (
            self._startup_broker is not None and self._startup_broker is not broker
        ):
            raise LifecycleBlocked("Azure admission requires its original guarded IB broker")
        if outcome.entry_ready is not True:
            raise LifecycleBlocked(outcome.entry_blocked_reason or "Actual warm-up entry readiness is blocked")
        owner = await self.read_owner()
        try:
            if self._stopping or self._entry_close_requested:
                raise LifecycleBlocked("Azure entry admission closed during owner verification")
            observation = await broker.get_fresh_shutdown_observation()

            def commit():
                try:
                    self.fence.admit(
                        self.identity, self.session, owner, observation,
                        warmup_outcome=outcome, risk_manager=risk_manager,
                        broker=broker, expected_account_id=broker.account_id,
                        clock=lambda: datetime.now(timezone.utc),
                    )
                finally:
                    broker.execution_store.close()

            await self._off_loop(commit, state_source=risk_manager)
            # Hashing ran off-loop; queued broker callbacks must not be hidden
            # by crediting the commit time as a new response timestamp.
            broker.assert_observation_generation_current(observation)
            if (
                self._stopping or self._entry_close_requested or self._admission_revoked_reason is not None
                or risk_manager.entries_blocked_reason() is not None
            ):
                raise LifecycleBlocked("Runtime/risk admission changed during durable verification")
        except (RuntimeError, OSError, sqlite3.Error, ValueError):
            await self.entry_guard.close_entries("admission_failed")
            raise LifecycleBlocked("Actual broker/risk/durable admission failed; entries remain closed") from None
        self._startup_broker = broker
        self._admitted_broker = broker
        self._admitted_generation = observation.connection_generation
        self._admitted_identity = self.identity.sha

    def assert_pre_store_current(self, settings: AppSettings) -> None:
        if self._binding is None or self._stopping:
            raise LifecycleBlocked("No verified Azure pre-store bootstrap is active")
        _check_settings(settings, self._binding["policy"])
        require_image_release(self.identity.release_sha)
        self._verify_owner_binding(self._owner, datetime.now(timezone.utc))
        for path, (descriptor, device, inode) in self._roots.items():
            current, opened = path.lstat(), os.fstat(descriptor)
            if (current.st_dev, current.st_ino) != (device, inode) or (opened.st_dev, opened.st_ino) != (device, inode):
                raise LifecycleBlocked("Verified persistent directory changed before store construction")
        for path in _required_stores(settings):
            if path not in self._files:
                raise LifecycleBlocked("An inherited durable store is missing; a fresh journal is forbidden")
            row = path.lstat()
            current = file_signature(row)
            if current != self._files[path]:
                raise LifecycleBlocked("An inherited store changed after recovery verification")

    def _prepare_fence(self, path: Path) -> DailyFence:
        """Create only the missing default-closed fence, anchored to the retained root."""
        root = ROOTS["data/trading-bot"]
        if (
            self._binding is None or self._stopping or root not in self._roots
            or path != root / "local" / "daily_lifecycle.db"
        ):
            raise LifecycleBlocked("Daily fence requires its verified persistent location")
        if path not in self._files:
            root_descriptor, device, inode = self._roots[root]
            current, opened = root.lstat(), os.fstat(root_descriptor)
            if (
                not stat.S_ISDIR(current.st_mode) or root.resolve() != root.absolute()
                or (current.st_dev, current.st_ino) != (device, inode)
                or (opened.st_dev, opened.st_ino) != (device, inode)
            ):
                raise LifecycleBlocked("Daily fence root changed before first creation")
            with ExitStack() as handles:
                parent_descriptor = os.open(
                    "local", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_descriptor,
                )
                handles.callback(os.close, parent_descriptor)
                parent = os.fstat(parent_descriptor)
                named_parent = path.parent.lstat()
                if (
                    (parent.st_dev, parent.st_ino) != (named_parent.st_dev, named_parent.st_ino)
                    or path.parent.resolve() != path.parent.absolute()
                    or parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) & 0o022
                ):
                    raise LifecycleBlocked("Daily fence parent is not its restricted persistent directory")
                try:
                    descriptor = os.open(
                        path.name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o600, dir_fd=parent_descriptor,
                    )
                except FileExistsError:
                    raise LifecycleBlocked("An unadopted existing daily fence cannot be rebound") from None
                self._handles.callback(os.close, descriptor)
                os.fsync(descriptor)
                os.fsync(parent_descriptor)
                metadata, named = os.fstat(descriptor), path.lstat()
                current_parent = path.parent.lstat()
                if (
                    not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                    or stat.S_IMODE(metadata.st_mode) != 0o600
                    or file_signature(metadata) != file_signature(named)
                    or (current_parent.st_dev, current_parent.st_ino) != (parent.st_dev, parent.st_ino)
                    or path.resolve() != path.absolute()
                ):
                    raise LifecycleBlocked("First daily fence creation lost its original file/root authority")
                self._files[path] = file_signature(metadata)
        return DailyFence(path, file_binding=self.bind_store(str(path)))

    def bind_store(self, path: str) -> SQLiteFileBinding:
        """Carry independently verified file/root identity into actual opening."""
        selected, root = Path(path).absolute(), ROOTS["data/trading-bot"]
        if self._binding is None or self._stopping or selected not in self._files:
            raise LifecycleBlocked("No verified inherited store binding is available")
        if root not in selected.parents or root not in self._roots:
            raise LifecycleBlocked("Inherited SQLite stores require the verified persistent data root")
        if selected in self._store_bindings:
            binding = self._store_bindings[selected]
            binding.require_current(selected, initial=False)
            return binding
        root_descriptor, device, inode = self._roots[root]
        descriptor = os.open(selected, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            binding = SQLiteFileBinding(
                selected, self._files[selected], descriptor, root, root_descriptor, (device, inode),
                tuple(
                    (sidecar, self._files.get(sidecar))
                    for sidecar in (Path(str(selected) + suffix) for suffix in ("-wal", "-shm", "-journal"))
                ),
            )
            binding.require_current(selected, initial=True)
        except BaseException:
            os.close(descriptor)
            raise
        self._handles.callback(os.close, descriptor)
        self._store_bindings[selected] = binding
        return binding

    def bind_risk_state(self, path: Path) -> DurableFileBinding:
        selected, root = path.absolute(), ROOTS["data/trading-bot"]
        if (
            self._binding is None or self._stopping or selected not in self._files
            or selected != root / "local" / "session_risk_state.json"
            or root not in self._roots
        ):
            raise LifecycleBlocked("Risk state requires its explicitly recovered persistent file")
        if selected in self._state_bindings:
            binding = self._state_bindings[selected]
            binding.require_current(selected)
            return binding
        root_descriptor, device, inode = self._roots[root]
        parent_descriptor = os.open(
            selected.parent.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            dir_fd=root_descriptor,
        )
        try:
            parent = os.fstat(parent_descriptor)
            binding = DurableFileBinding(
                selected, root, root_descriptor, (device, inode),
                parent_descriptor, (parent.st_dev, parent.st_ino), self._files[selected], 1000,
            )
            read_regular_file(selected, file_binding=binding, initial=True)
        except BaseException:
            os.close(parent_descriptor)
            raise
        self._handles.callback(os.close, parent_descriptor)
        self._state_bindings[selected] = binding
        return binding

    def bind_indicator_state(self, directory: Path) -> IndicatorRecoveryBinding:
        selected, root = directory.absolute(), ROOTS["data/trading-bot"]
        if (
            self._binding is None or self._stopping
            or selected != root / "local" / "indicator_state" or root not in self._roots
        ):
            raise LifecycleBlocked("Indicator state requires its explicitly recovered persistent parent")
        parent = self.bind_risk_state(selected.parent / "session_risk_state.json")
        if self._directories.get(selected.parent) != parent.parent_identity:
            raise LifecycleBlocked("Indicator local parent was not adopted from the original recovery tree")
        binding = self._indicator_bindings.get(selected)
        if binding is None:
            binding = IndicatorRecoveryBinding(
                selected, parent, self._directories.get(selected),
                tuple(sorted(
                    (path.name.removesuffix(".pkl"), signature)
                    for path, signature in self._files.items() if path.parent == selected
                )),
            )
        if binding.parent is not parent:
            raise LifecycleBlocked("Original recovered indicator parent binding changed")
        binding.require_parent()
        try:
            if binding.directory_identity is None:
                try:
                    os.stat(selected.name, dir_fd=parent.parent_descriptor, follow_symlinks=False)
                except FileNotFoundError:
                    self._indicator_bindings[selected] = binding
                    return binding
                raise LifecycleBlocked("An unadopted indicator directory cannot be rebound")
            with ExitStack() as handles:
                descriptor = os.open(
                    selected.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=parent.parent_descriptor,
                )
                handles.callback(os.close, descriptor)
                _require_directory(selected, descriptor, binding.directory_identity)
                names = sorted(f"{key}.pkl" for key, _ in binding.files)
                if sorted(os.listdir(descriptor)) != names:
                    raise LifecycleBlocked("Recovered indicator directory contains unsupported or changed history")
                for key, signature in binding.files:
                    file_binding = DurableFileBinding(
                        selected / f"{key}.pkl", selected.parent,
                        parent.parent_descriptor, parent.parent_identity,
                        descriptor, binding.directory_identity, signature, 1000,
                    )
                    read_regular_file(
                        file_binding.path, file_binding=file_binding, initial=True, forbidden_write_bits=0o022,
                    )
                    binding.require_parent()
                    _require_directory(selected, descriptor, binding.directory_identity)
                if sorted(os.listdir(descriptor)) != names:
                    raise LifecycleBlocked("Recovered indicator directory changed during binding")
                binding.require_parent()
            self._indicator_bindings[selected] = binding
            return binding
        except (DurableFileError, OSError):
            raise LifecycleBlocked("Recovered indicator directory/file authority is unavailable") from None

    def bind_logging(self, directory: Path) -> LoggingRecoveryBinding:
        selected, root = directory.absolute(), ROOTS["logs/trading-bot"]
        if (
            self._binding is None or self._stopping or root not in self._roots
            or (selected != root and selected.parent != root)
        ):
            raise LifecycleBlocked("Logging requires its explicitly recovered persistent root")
        binding = self._logging_bindings.get(selected)
        if binding is None:
            root_descriptor, device, inode = self._roots[root]
            binding = LoggingRecoveryBinding(
                selected, root, root_descriptor, (device, inode),
                (device, inode) if selected == root else self._directories.get(selected),
                tuple(sorted(
                    (path.name, signature) for path, signature in self._files.items()
                    if path.parent == selected
                )), 1000,
            )
        try:
            binding.require_root()
            if binding.directory_identity is None:
                try:
                    os.stat(selected.name, dir_fd=binding.root_descriptor, follow_symlinks=False)
                except FileNotFoundError:
                    self._logging_bindings[selected] = binding
                    return binding
                raise LifecycleBlocked("Unadopted logging directory cannot be rebound")
            with ExitStack() as handles:
                descriptor = (
                    os.dup(binding.root_descriptor) if selected == root else os.open(
                        selected.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=binding.root_descriptor,
                    )
                )
                handles.callback(os.close, descriptor)
                identity = binding.directory_identity
                names = sorted(
                    [name for name, _ in binding.files]
                    + [path.name for path in self._directories if path.parent == selected]
                )

                def require_directory():
                    binding.require_directory(descriptor, identity)

                require_directory()
                if sorted(os.listdir(descriptor)) != names:
                    raise LifecycleBlocked("Recovered logging directory contains changed history")
                for name, signature in binding.files:
                    row = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
                    if row.st_uid != binding.expected_uid or stat.S_IMODE(row.st_mode) & 0o022:
                        raise LifecycleBlocked("Recovered logging files require restricted ownership")
                    actual, _, _ = _file_fingerprint(selected / name, descriptor, require_directory)
                    if actual != signature:
                        raise LifecycleBlocked("Recovered logging file authority changed")
                require_directory()
                if sorted(os.listdir(descriptor)) != names:
                    raise LifecycleBlocked("Recovered logging directory changed during binding")
                for name, signature in binding.files:
                    if file_signature(os.stat(name, dir_fd=descriptor, follow_symlinks=False)) != signature:
                        raise LifecycleBlocked("Recovered logging history changed during binding")
            self._logging_bindings[selected] = binding
            return binding
        except (DurableFileError, OSError):
            raise LifecycleBlocked("Recovered logging root/directory/file authority is unavailable") from None

    async def _drain_bootstrap_work(self) -> None:
        pending = tuple(self._work)
        if pending:
            try:
                await asyncio.wait_for(asyncio.shield(asyncio.gather(*pending)), timeout=120)
            except asyncio.TimeoutError:
                raise LifecycleBlocked("Azure bootstrap workers did not drain") from None
            self._work.difference_update(pending)

    @staticmethod
    async def _join_operations(operations) -> None:
        results = await asyncio.gather(*operations, return_exceptions=True)
        if any(isinstance(result, BaseException) for result in results):
            raise LifecycleBlocked("Azure retained work failed; terminal reconciliation is required")

    async def drain(self) -> None:
        operations = [self._drain_bootstrap_work()]
        if hasattr(self, "reader"):
            operations.append(self.reader.drain())
        await self._join_operations(operations)

    async def _close_workers(self) -> None:
        guard = getattr(self, "entry_guard", None)
        fence = getattr(self, "fence", None)

        async def close_fence():
            if guard is not None:
                try:
                    if self._entry_close_task is not None:
                        await asyncio.shield(self._entry_close_task)
                    else:
                        await guard.close_entries("runtime_stopping")
                finally:
                    await guard.drain_fence_work()

        operations = [close_fence(), self._drain_bootstrap_work()]
        if hasattr(self, "reader"):
            operations.append(self.reader.close())
        await self._join_operations(operations)
        if (
            getattr(self, "entry_guard", None) is not guard or getattr(self, "fence", None) is not fence
            or (guard is not None and fence is not None and getattr(guard, "fence", None) is not fence)
        ):
            raise LifecycleBlocked("Original daily fence closure ownership changed")
        if fence is not None:
            fence.seal_and_close(TERMINAL_CLOSE_TIMEOUT_SECONDS)

    @staticmethod
    def _close_done(task: asyncio.Task) -> None:
        if task.cancelled():
            logger.error("Azure retained close worker was unexpectedly cancelled")
        elif task.exception() is not None:
            logger.error("Azure retained close worker failed (%s)", type(task.exception()).__name__)

    def begin_close(self) -> None:
        self._stopping = True
        self.invalidate_admission("Azure runtime is terminally stopping")
        if hasattr(self, "reader"):
            self.reader.begin_close()

    def begin_entry_close(self) -> None:
        """Fence entries while original management/read producers remain available."""
        self._entry_close_requested = True
        self.invalidate_admission("Azure stop requested; entry readmission is permanently blocked")
        self.entry_guard.begin_close()

    async def fence_entries_for_stop(self) -> None:
        self.begin_entry_close()
        if self._entry_close_task is None:
            self._entry_close_task = asyncio.create_task(
                self.entry_guard.close_entries("runtime_stop_requested")
            )
            self._entry_close_task.add_done_callback(self._close_done)
        if asyncio.current_task() is self._entry_close_task:
            raise LifecycleBlocked("Entry fencing cannot join its own retained worker")
        try:
            await asyncio.wait_for(
                asyncio.shield(self._entry_close_task), timeout=TERMINAL_CLOSE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            raise LifecycleBlocked("Entry fencing did not join; original work must be reconciled") from None

    async def close(self) -> None:
        self.begin_close()
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close_workers())
            self._close_task.add_done_callback(self._close_done)
        try:
            await asyncio.wait_for(
                asyncio.shield(self._close_task), timeout=TERMINAL_CLOSE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            raise LifecycleBlocked("Azure terminal workers did not drain; retained close must be joined") from None
        # Retain process/directory descriptors until process exit. Joining only
        # these workers does not certify that all application writers stopped.
