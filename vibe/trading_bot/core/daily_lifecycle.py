"""Durable, fail-closed daily admission contracts for the scheduled paper host."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import stat
import threading
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable, TYPE_CHECKING
from zoneinfo import ZoneInfo

from vibe.trading_bot.brokers.base import BrokerOrder, BrokerShutdownObservation
from vibe.trading_bot.storage.sqlite_store import (
    ManagedSQLiteConnection, SQLiteConnectionRegistry, SQLiteFileBinding,
    install_connection_authority, require_connection_authority, require_close_timeout,
    retained_sqlite_inventory,
)

if TYPE_CHECKING:
    from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI
    from vibe.trading_bot.core.phases.warmup import WarmupOutcome
    from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager

MARKET_ZONE = ZoneInfo("America/New_York")


class LifecycleBlocked(RuntimeError):
    """No admission/shutdown authorization can be inferred from failed evidence."""


def digest(value: dict) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise LifecycleBlocked("Lifecycle timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Session:
    day: str
    opens: datetime
    closes: datetime
    early_close: bool

    @property
    def eligible(self) -> bool:
        return not self.early_close

    def check_resume_window(self, now: datetime) -> None:
        if not self.eligible or not self.opens - timedelta(hours=1) <= aware(now) < self.opens - timedelta(minutes=15):
            raise LifecycleBlocked("Daily resume is outside the approved full-day boot window")


class SessionManifest:
    """A reviewed, hash-pinned manifest covers every date, including closed days."""

    def __init__(self, document: dict, expected_hash: str):
        if (
            set(document) != {"schema", "calendar", "version", "first_day", "last_day", "sessions"}
            or type(document["schema"]) is not int or document["schema"] != 1
            or document["calendar"] != "XNYS"
            or not isinstance(document["version"], str)
            or not document["version"] or digest(document) != expected_hash
        ):
            raise LifecycleBlocked("Missing/conflicting pinned exchange calendar")
        first = date.fromisoformat(document["first_day"])
        last = date.fromisoformat(document["last_day"])
        if last < first or (last - first).days > 400:
            raise LifecycleBlocked("Unsupported calendar coverage")
        expected_days = {
            (first + timedelta(days=offset)).isoformat()
            for offset in range((last - first).days + 1)
        }
        if set(document["sessions"]) != expected_days:
            raise LifecycleBlocked("Calendar must explicitly classify every covered day")
        self.sessions = {}
        self.hash = expected_hash
        for day, row in document["sessions"].items():
            if row is None:
                self.sessions[day] = None
                continue
            if set(row) != {"open", "close", "early_close"} or type(row["early_close"]) is not bool:
                raise LifecycleBlocked("Invalid exchange session schema")
            opens = aware(datetime.fromisoformat(row["open"]))
            closes = aware(datetime.fromisoformat(row["close"]))
            local_open = opens.astimezone(MARKET_ZONE)
            local_close = closes.astimezone(MARKET_ZONE)
            if (
                local_open.date().isoformat() != day or local_close.date().isoformat() != day
                or local_open.weekday() >= 5
                or local_open.time() != time(9, 30) or closes <= opens
                or (not row["early_close"] and local_close.time() != time(16))
                or (row["early_close"] and local_close.time() >= time(16))
            ):
                raise LifecycleBlocked("Session boundaries conflict with the full-day ruleset")
            self.sessions[day] = Session(day, opens, closes, row["early_close"])

    def session_at(self, now: datetime) -> Session | None:
        day = aware(now).astimezone(MARKET_ZONE).date().isoformat()
        if day not in self.sessions:
            raise LifecycleBlocked("Pinned exchange calendar is stale or missing")
        return self.sessions[day]


@dataclass(frozen=True)
class Identity:
    session: str
    vm_id: str
    boot_id: str
    release_sha: str
    config_sha: str
    calendar_sha: str
    owner_generation: int
    image_sha: str

    def __post_init__(self):
        date.fromisoformat(self.session)
        if not self.vm_id.startswith("/subscriptions/") or not self.boot_id:
            raise LifecycleBlocked("Explicit VM/boot identity required")
        for value, lengths in (
            (self.release_sha, (40, 64)), (self.config_sha, (64,)),
            (self.calendar_sha, (64,)), (self.image_sha, (64,)),
        ):
            if len(value) not in lengths or any(c not in "0123456789abcdef" for c in value):
                raise LifecycleBlocked("Immutable release/config/calendar/image digest required")
        if type(self.owner_generation) is not int or self.owner_generation <= 0:
            raise LifecycleBlocked("Owner generation must be positive")

    @property
    def sha(self) -> str:
        return digest(asdict(self))


def verify_owner(owner: dict, identity: Identity, now: datetime) -> None:
    admission = owner.get("admission")
    if (
        not isinstance(admission, dict)
        or set(admission) != {"session", "mode", "grant_id"}
        or admission["session"] != identity.session
        or admission["mode"] not in {"operator_session", "scheduled"}
        or not isinstance(admission["grant_id"], str)
        or len(admission["grant_id"]) != 32
        or any(c not in "0123456789abcdef" for c in admission["grant_id"])
        or (admission["mode"] == "operator_session" and owner.get("armed") is not False)
        or (admission["mode"] == "scheduled" and owner.get("armed") is not True)
    ):
        raise LifecycleBlocked("Explicit session-scoped cloud admission grant required")
    if (
        type(owner.get("schema")) is not int or owner["schema"] != 1
        or owner.get("paused") is not False or owner.get("owner_vm") != identity.vm_id
        or type(owner.get("generation")) is not int
        or owner.get("generation") != identity.owner_generation
        or owner.get("release_sha") != identity.release_sha
        or owner.get("config_sha") != identity.config_sha
        or owner.get("calendar_sha") != identity.calendar_sha
        or owner.get("image_sha") != identity.image_sha
    ):
        raise LifecycleBlocked("Current cloud owner/admission identity is not authorized")
    observed = aware(datetime.fromisoformat(owner["observed_at"]))
    if not 0 <= (aware(now) - observed).total_seconds() <= 60:
        raise LifecycleBlocked("Fresh cloud ownership observation required")


def verify_entry_window(identity: Identity, session: Session, now: datetime) -> None:
    cutoff = datetime.combine(date.fromisoformat(session.day), time(15), MARKET_ZONE)
    if (
        identity.session != session.day or not session.eligible
        or not session.opens <= aware(now) < cutoff
    ):
        raise LifecycleBlocked("New entries are outside the reviewed exchange session/cutoff")


class DailyFence:
    """SQLite transactions preserve admission closure and attempt history across boots."""

    def __init__(
        self, path: Path, expected_file_identity: tuple[int, int] | None = None, *,
        file_binding: SQLiteFileBinding | None = None,
    ):
        if not path.parent.is_dir():
            raise LifecycleBlocked("Existing persistent lifecycle directory required")
        self.path = path
        self._file_identity = expected_file_identity
        self.file_binding = file_binding
        self._binding_opened = False
        self._connection_lock = threading.Lock()
        self._connections = SQLiteConnectionRegistry()
        if file_binding is not None:
            file_binding.require_current(path, initial=True)
            if expected_file_identity is not None and expected_file_identity != file_binding.signature[:2]:
                raise LifecycleBlocked("Daily fence identity conflicts with its verified recovery binding")
            self._file_identity = file_binding.signature[:2]
        with self.transaction() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS daily_lifecycle (
                   session TEXT PRIMARY KEY, identity_sha TEXT NOT NULL,
                   identity_json TEXT NOT NULL, phase TEXT NOT NULL,
                   changed_at TEXT NOT NULL, reason TEXT NOT NULL,
                   evidence_json TEXT NOT NULL DEFAULT '{}')"""
            )

    @contextmanager
    def transaction(self):
        with self._connection_lock:
            self._connections.require_live()
            bound = self._file_identity
            if bound is not None and self._path_identity() != bound:
                raise LifecycleBlocked("Daily fence was replaced after binding")
            self._require_binding(initial=not self._binding_opened)
            connection = sqlite3.connect(
                self.path.absolute().as_uri() + ("?mode=rwc" if bound is None else "?mode=rw"),
                uri=True, timeout=5, isolation_level=None, factory=ManagedSQLiteConnection,
            )
            try:
                opened = self._path_identity()
                if bound is not None and opened != bound:
                    raise LifecycleBlocked("Daily fence was replaced during connection opening")
                self._require_binding(initial=not self._binding_opened)
                if self.file_binding is not None:
                    install_connection_authority(connection)
                    require_connection_authority(connection)
                if self._file_identity is None:
                    self._file_identity = opened
                elif opened != self._file_identity:
                    raise LifecycleBlocked("Daily fence cannot rebind its first identity")
                connection.row_factory = sqlite3.Row
                self._connections.register(connection)
                self._binding_opened = True
            except BaseException:
                connection.close()
                raise
        try:
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("BEGIN IMMEDIATE")
            if self._path_identity() != self._file_identity:
                raise LifecycleBlocked("Daily fence changed while acquiring its transaction")
            self._require_binding(initial=False, connection=connection)
            yield connection
            if self._path_identity() != self._file_identity:
                raise LifecycleBlocked("Daily fence changed before committing its transaction")
            self._require_binding(initial=False, connection=connection)
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            with self._connection_lock:
                self._connections.close_current(connection)

    def _require_binding(self, *, initial: bool, connection: sqlite3.Connection | None = None) -> None:
        if self.file_binding is not None:
            self.file_binding.require_current(self.path, initial=initial)
            if connection is not None:
                require_connection_authority(connection)

    def seal_and_close(self, timeout_seconds: float) -> None:
        require_close_timeout(timeout_seconds)
        self._connections.begin_close()
        if not self._connection_lock.acquire(timeout=timeout_seconds):
            raise LifecycleBlocked("Daily fence connection registration did not join")
        try:
            self._require_binding(initial=False)
            self._connections.seal_and_close(require_authority=self.file_binding is not None)
            self._connections.assert_closed()
        finally:
            self._connection_lock.release()

    def assert_connections_closed(self) -> None:
        with self._connection_lock:
            self._connections.assert_closed()

    def retained_inventory(self) -> dict:
        self.assert_connections_closed()
        return retained_sqlite_inventory(self.path, self.file_binding)

    def _path_identity(self) -> tuple[int, int]:
        row = self.path.lstat()
        if not stat.S_ISREG(row.st_mode) or row.st_nlink != 1:
            raise LifecycleBlocked("Daily fence requires its original regular single-link file")
        return row.st_dev, row.st_ino

    def resume(self, identity: Identity, session: Session, now: datetime) -> None:
        if identity.session != session.day:
            raise LifecycleBlocked("Resume session identity mismatch")
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM daily_lifecycle WHERE session=?", (identity.session,),
            ).fetchone()
            if (
                row is not None and row["identity_sha"] == identity.sha
                and row["phase"] == "fenced" and row["reason"] == "carryover_exit_only"
                and session.eligible and session.opens - timedelta(hours=1) <= aware(now) < session.closes
            ):
                # Restart can request new private proof, never reopen admission.
                return
            session.check_resume_window(now)
            if row is not None:
                if row["identity_sha"] == identity.sha and row["phase"] == "resumed":
                    return
                raise LifecycleBlocked("Existing daily admission cannot be reopened or reset by reboot")
            connection.execute(
                "INSERT INTO daily_lifecycle VALUES (?,?,?,?,?,?,?)",
                (identity.session, identity.sha, json.dumps(asdict(identity)), "resumed",
                 aware(now).isoformat(), "default_closed", "{}"),
            )

    def consume_carryover(self, identity: Identity, now: datetime, review_sha: str, confirmation_sha: str) -> None:
        """One reviewed confirmation per nonce; retain an exit-only audit, never admission."""
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM daily_lifecycle WHERE session=?", (identity.session,),
            ).fetchone()
            if row is None or row["identity_sha"] != identity.sha or not (
                row["phase"] == "resumed"
                or (row["phase"] == "fenced" and row["reason"] == "carryover_exit_only")
            ):
                raise LifecycleBlocked("Carryover confirmation cannot replace existing daily authority")
            evidence = json.loads(row["evidence_json"])
            attempts = evidence.setdefault("carryover_confirmations", [])
            if len(attempts) >= 16 or any(item["confirmation_sha"] == confirmation_sha for item in attempts):
                raise LifecycleBlocked("Carryover confirmation was consumed or its bounded attempts are exhausted")
            attempts.append({"review_sha": review_sha, "confirmation_sha": confirmation_sha})
            connection.execute(
                """UPDATE daily_lifecycle SET phase='fenced',reason='carryover_exit_only',
                   changed_at=?,evidence_json=? WHERE session=? AND identity_sha=?""",
                (aware(now).isoformat(), json.dumps(evidence, sort_keys=True), identity.session, identity.sha),
            )

    def admit(
        self, identity: Identity, session: Session, owner: dict,
        observation: BrokerShutdownObservation, *, warmup_outcome: WarmupOutcome,
        risk_manager: PortfolioRiskManager,
        broker: InteractiveBrokersAPI, expected_account_id: str,
        clock: Callable = lambda: datetime.now(timezone.utc),
    ) -> None:
        from vibe.trading_bot.core.durable_files import DurableFileError
        from vibe.trading_bot.brokers.interactive_brokers import InteractiveBrokersAPI
        from vibe.trading_bot.core.phases.warmup import WarmupOutcome
        from vibe.trading_bot.execution.portfolio_risk import PortfolioRiskManager

        if not isinstance(risk_manager, PortfolioRiskManager):
            raise LifecycleBlocked("Actual durable session-risk admission evidence required")
        if not isinstance(warmup_outcome, WarmupOutcome):
            raise LifecycleBlocked("Actual structured warm-up admission evidence required")
        if not isinstance(broker, InteractiveBrokersAPI):
            raise LifecycleBlocked("Actual recovered broker/journal admission evidence required")
        with self.transaction() as connection:
            now = aware(clock())
            verify_owner(owner, identity, now)
            if (
                not session.eligible or not session.opens - timedelta(minutes=5) <= now < session.opens
                or identity.session != session.day or identity.calendar_sha != owner["calendar_sha"]
                or any(ready is not True for ready in (
                    warmup_outcome.prepared, warmup_outcome.healthy, warmup_outcome.equity_ready,
                    warmup_outcome.entry_ready, warmup_outcome.exit_management_ready,
                ))
                or warmup_outcome.entry_blocked_reason is not None
                or not 0 <= (now - aware(warmup_outcome.observed_at)).total_seconds() <= 5
                or not observation.flat_and_settled
                or not expected_account_id or observation.account_id != expected_account_id
                or not 0 <= (now - aware(observation.observed_at)).total_seconds() <= 5
            ):
                raise LifecycleBlocked("Fresh warm-up/equity/broker/journal admission evidence required")
            try:
                broker.assert_shutdown_observation_current(observation)
            except (RuntimeError, OSError, sqlite3.Error, ValueError):
                raise LifecycleBlocked("Fresh durable broker/journal admission evidence required") from None
            try:
                snapshot = risk_manager.require_persisted_snapshot(
                    date.fromisoformat(session.day), expected_account_id, session.opens, now,
                )
            except (DurableFileError, RuntimeError, ValueError, TypeError):
                raise LifecycleBlocked("Verified durable pre-open risk admission evidence required") from None
            blocked = risk_manager.entries_blocked_reason()
            if blocked is not None:
                raise LifecycleBlocked(f"Session risk admission evidence blocked: {blocked}")
            evidence = {
                "schema": 1,
                "snapshot_sha": digest({
                    key: value.isoformat() if isinstance(value, (date, datetime)) else value
                    for key, value in asdict(snapshot).items()
                }),
                "broker_sha": digest({
                    key: aware(value).isoformat() if isinstance(value, datetime) else value
                    for key, value in asdict(observation).items()
                }),
                "journal_sha": observation.journal_sha,
                "warmup_sha": digest({
                    **asdict(warmup_outcome),
                    "observed_at": aware(warmup_outcome.observed_at).isoformat(),
                }),
            }
            try:
                broker.assert_shutdown_observation_current(observation)
            except (RuntimeError, OSError, sqlite3.Error, ValueError):
                raise LifecycleBlocked("Fresh post-readback broker/journal admission evidence required") from None
            now = aware(clock())
            verify_owner(owner, identity, now)
            if (
                not session.opens - timedelta(minutes=5) <= now < session.opens
                or not 0 <= (now - aware(observation.observed_at)).total_seconds() <= 5
                or not 0 <= (now - aware(warmup_outcome.observed_at)).total_seconds() <= 5
            ):
                raise LifecycleBlocked("Fresh post-readback broker/time admission evidence required")
            cursor = connection.execute(
                """UPDATE daily_lifecycle SET phase='admitted', changed_at=?, reason='warmup_verified',
                   evidence_json=?
                   WHERE session=? AND identity_sha=? AND phase='resumed'""",
                (aware(now).isoformat(), json.dumps(evidence, sort_keys=True), identity.session, identity.sha),
            )
            if cursor.rowcount != 1:
                raise LifecycleBlocked("Admission is stale, already used or durably fenced")

    def assert_entry(self, identity: Identity, session: Session, now: datetime, owner: dict) -> None:
        with self.entry_scope(identity, session, now, owner):
            pass

    @contextmanager
    def entry_scope(
        self, identity: Identity, session: Session, now: datetime, owner: dict,
        *, clock: Callable | None = None,
    ):
        with self.transaction() as connection:
            # Lock acquisition may wait; never authorize using a pre-wait clock.
            checked_at = clock() if clock is not None else now
            verify_owner(owner, identity, checked_at)
            verify_entry_window(identity, session, checked_at)
            row = connection.execute(
                "SELECT identity_sha,phase FROM daily_lifecycle WHERE session=?", (identity.session,),
            ).fetchone()
            if row is None or row["identity_sha"] != identity.sha or row["phase"] != "admitted":
                raise LifecycleBlocked("New entries are durably fenced")
            yield

    def close_entries(self, identity: Identity, now: datetime, reason: str) -> None:
        with self.transaction() as connection:
            cursor = connection.execute(
                """UPDATE daily_lifecycle SET phase='fenced',changed_at=?,reason=?
                   WHERE session=? AND identity_sha=? AND phase IN ('resumed','admitted','fenced')""",
                (aware(now).isoformat(), reason, identity.session, identity.sha),
            )
            if cursor.rowcount != 1:
                raise LifecycleBlocked("Cannot fence a different or completed daily identity")


class EntryGuard:
    """Every opening transmission independently reads authenticated cloud state."""

    def __init__(
        self, fence: DailyFence, identity: Identity, manifest: SessionManifest,
        read_owner: Callable, clock: Callable = lambda: datetime.now(timezone.utc),
        *, admission_check: Callable[[], None] | None = None,
        admission_invalidator: Callable[[str], None] | None = None,
    ):
        self.fence, self.identity, self.manifest = fence, identity, manifest
        if identity.calendar_sha != manifest.hash:
            raise LifecycleBlocked("Host and controller calendar hashes disagree")
        self.read_owner, self.clock = read_owner, clock
        self.admission_check = admission_check
        self.admission_invalidator = admission_invalidator
        self._owner: dict | None = None
        self._closed = False
        self._fence_tasks: set[asyncio.Task] = set()
        self._scope_mutex = asyncio.Lock()
        self._scope_context: ContextVar[tuple[dict, Session, threading.Event] | None] = ContextVar(
            "daily_entry_reservation", default=None,
        )

    def invalidate_admission(self, reason: str) -> None:
        """Revoke local entry authority without resetting the durable daily fence."""
        self._owner = None
        if self.admission_invalidator is not None:
            self.admission_invalidator(reason)

    async def _fence_work(self, operation: Callable, *args) -> None:
        task = asyncio.create_task(asyncio.to_thread(operation, *args))
        self._fence_tasks.add(task)
        task.add_done_callback(lambda completed: None if completed.cancelled() else completed.exception())
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=5)
        except asyncio.TimeoutError:
            raise LifecycleBlocked("Fence work exceeded its bounded wait; retained work must drain") from None
        finally:
            if task.done():
                self._fence_tasks.discard(task)

    def begin_close(self) -> None:
        """Synchronously revoke opening authority, without removing protection."""
        self._closed = True
        self._owner = None

    async def close_entries(self, reason: str) -> None:
        """Terminate this producer before durably fencing, without removing protection."""
        self.begin_close()
        await self._fence_work(self.fence.close_entries, self.identity, self.clock(), reason)

    async def drain_fence_work(self) -> None:
        """Join retained fence workers; this is not all-producer/shutdown proof."""
        pending = tuple(self._fence_tasks)
        if not pending:
            return
        try:
            await asyncio.wait_for(
                asyncio.shield(asyncio.gather(*pending)), timeout=5,
            )
        except asyncio.TimeoutError:
            raise LifecycleBlocked("Retained fence workers did not drain") from None
        self._fence_tasks.difference_update(pending)

    @staticmethod
    def manages_exposure(order: BrokerOrder) -> bool:
        if order.order_role == "entry" and order.exit_reason:
            raise LifecycleBlocked("Opening order has conflicting exit metadata")
        return order.order_role in {"exit", "protective_stop"} or (
            order.order_role is None and bool(order.exit_reason)
        )

    async def __call__(self, order: BrokerOrder) -> None:
        if self.manages_exposure(order):
            return
        if self._closed:
            raise LifecycleBlocked("Entry producer is terminally closed")
        if self.admission_check is not None:
            self.admission_check()
        now = self.clock()
        session = self.manifest.session_at(now)
        if session is None:
            raise LifecycleBlocked("No eligible session for entry")
        self._owner = None
        try:
            self._owner = await self.read_owner()
            if self._closed:
                raise LifecycleBlocked("Entry producer is terminally closed")
            checked_at = self.clock()
            session = self.manifest.session_at(checked_at)
            if session is None:
                raise LifecycleBlocked("No eligible session for entry")
            await self._fence_work(
                self.fence.assert_entry, self.identity, session, checked_at, self._owner,
            )
            if self._closed:
                raise LifecycleBlocked("Entry producer is terminally closed")
        except BaseException:
            self._owner = None
            raise

    def assert_current(self, order: BrokerOrder) -> None:
        if self.manages_exposure(order):
            return
        if self._closed:
            raise LifecycleBlocked("Entry producer is terminally closed")
        if self.admission_check is not None:
            self.admission_check()
        reserved = self._scope_context.get()
        if reserved is not None:
            owner, session, finished = reserved
            if finished.is_set():
                raise LifecycleBlocked("Entry reservation is no longer held")
            verify_owner(owner, self.identity, self.clock())
            verify_entry_window(self.identity, session, self.clock())
            return
        now = self.clock()
        session = self.manifest.session_at(now)
        if session is None or self._owner is None:
            raise LifecycleBlocked("Fresh authenticated owner read required before entry")
        self.fence.assert_entry(self.identity, session, now, self._owner)

    @asynccontextmanager
    async def async_submission_scope(self, orders: list[BrokerOrder]):
        if not orders:
            raise LifecycleBlocked("An explicit submission group is required")
        if all(self.manages_exposure(order) for order in orders):
            yield None
            return
        if self._closed:
            raise LifecycleBlocked("Entry producer is terminally closed")
        try:
            async with asyncio.timeout(5):
                await self._scope_mutex.acquire()
        except asyncio.TimeoutError:
            raise LifecycleBlocked("Entry reservation exceeded its bounded wait") from None
        release = threading.Event()
        finished = threading.Event()
        ready = asyncio.get_running_loop().create_future()
        loop = asyncio.get_running_loop()
        task = None
        token = None
        try:
            if self._closed:
                raise LifecycleBlocked("Entry producer is terminally closed")
            now = self.clock()
            session, owner = self.manifest.session_at(now), self._owner
            if session is None or owner is None:
                raise LifecycleBlocked("Fresh authenticated owner read required before entry")

            def announce():
                if not ready.done() and not release.is_set():
                    ready.set_result(None)

            def reserve():
                try:
                    with self.fence.entry_scope(
                        self.identity, session, now, owner, clock=self.clock,
                    ):
                        if not release.is_set():
                            loop.call_soon_threadsafe(announce)
                            # Never release a lock on a timer while a synchronous
                            # broker send might still be in flight.
                            release.wait()
                finally:
                    finished.set()

            task = asyncio.create_task(asyncio.to_thread(reserve))
            self._fence_tasks.add(task)

            def completed(worker):
                if worker.cancelled():
                    return
                error = worker.exception()
                if error is not None and not ready.done() and not release.is_set():
                    ready.set_exception(error)

            task.add_done_callback(completed)
            try:
                await asyncio.wait_for(asyncio.shield(ready), timeout=5)
            except asyncio.TimeoutError:
                raise LifecycleBlocked("Entry reservation exceeded its bounded wait") from None
            token = self._scope_context.set((owner, session, finished))

            def recheck():
                if self._closed or finished.is_set():
                    raise LifecycleBlocked("Entry reservation is no longer held")
                if self.admission_check is not None:
                    self.admission_check()
                checked_at = self.clock()
                verify_owner(owner, self.identity, checked_at)
                verify_entry_window(self.identity, session, checked_at)

            recheck()
            yield recheck
        finally:
            if token is not None:
                self._scope_context.reset(token)
            ready.cancel()
            release.set()
            try:
                if task is not None:
                    await asyncio.wait_for(asyncio.shield(task), timeout=5)
            except BaseException:
                self._closed = True
                raise
            finally:
                if task is not None and task.done():
                    self._fence_tasks.discard(task)
                self._scope_mutex.release()

    @contextmanager
    def submission_scope(self, order: BrokerOrder):
        if self.manages_exposure(order):
            yield
            return
        if self._closed:
            raise LifecycleBlocked("Entry producer is terminally closed")
        now = self.clock()
        session = self.manifest.session_at(now)
        owner = self._owner
        if session is None or owner is None:
            raise LifecycleBlocked("Fresh authenticated owner read required before entry")
        with self.fence.entry_scope(self.identity, session, now, owner, clock=self.clock):
            # Hold the cross-process fence lock through the synchronous API send.
            def recheck():
                if self._closed:
                    raise LifecycleBlocked("Entry producer is terminally closed")
                if self.admission_check is not None:
                    self.admission_check()
                checked_at = self.clock()
                verify_owner(owner, self.identity, checked_at)
                verify_entry_window(self.identity, session, checked_at)

            yield recheck
