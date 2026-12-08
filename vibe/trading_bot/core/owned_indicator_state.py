"""Known indicator IO ownership; not recovered-tree or snapshot certification."""

from __future__ import annotations

import logging
import math
import os
import pickle
import re
import stat
import threading
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from vibe.common.indicators.engine import IndicatorState
from vibe.trading_bot.core.durable_files import (
    DurableFileBinding, DurableFileError, DurableFileReadback, _require_directory, _signature,
    atomic_write_durable_evidence, read_regular_file_evidence,
)
from vibe.trading_bot.data.owned_work import OwnedSourceWork
from vibe.trading_bot.core.recovery_sets import MAX_COMPONENTS

logger = logging.getLogger(__name__)
_InventoryRow = tuple[str, tuple[str, tuple[int, int, int, int, int], str | None]]


def _require_state_key(key: str) -> None:
    if not isinstance(key, str) or re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,239}", key) is None:
        raise ValueError("Unsupported indicator state key")


@dataclass(frozen=True)
class IndicatorRecoveryBinding:
    directory: Path
    parent: DurableFileBinding
    directory_identity: tuple[int, int] | None
    files: tuple[tuple[str, tuple[int, int, int, int, int]], ...]

    def __post_init__(self) -> None:
        if (
            type(self.parent) is not DurableFileBinding
            or self.parent.initial_signature is None
            or self.directory != self.directory.absolute()
            or self.parent.path != self.directory.parent / "session_risk_state.json"
            or type(self.files) is not tuple or len(self.files) > MAX_COMPONENTS
            or (self.directory_identity is not None and (
                type(self.directory_identity) is not tuple or len(self.directory_identity) != 2
                or any(type(value) is not int or value < 0 for value in self.directory_identity)
            ))
            or (self.directory_identity is None and self.files)
        ):
            raise ValueError("Unsupported recovered indicator binding")
        keys = set()
        for key, signature in self.files:
            _require_state_key(key)
            if (
                key in keys or type(signature) is not tuple or len(signature) != 5
                or any(type(value) is not int for value in signature)
                or any(value < 0 for value in signature[:3])
            ):
                raise ValueError("Unsupported recovered indicator file signature")
            keys.add(key)

    def require_parent(self) -> None:
        self.parent.require_current(self.parent.path)

    def signature(self, key: str) -> tuple[int, int, int, int, int] | None:
        return next((signature for selected, signature in self.files if selected == key), None)


class OwnedIndicatorStateStore:
    def __init__(
        self, state_dir: Path, *, expected_uid: int = 1000,
        recovery: IndicatorRecoveryBinding | None = None,
    ):
        if os.name != "posix":
            raise RuntimeError("Owned indicator persistence requires native Linux IO")
        if type(expected_uid) is not int or expected_uid < 0:
            raise ValueError("Indicator persistence requires an explicit native owner UID")
        self.state_dir = state_dir.absolute()
        self._directory_owner = self.state_dir
        self._source_work = self._work_owner = OwnedSourceWork()
        self._thread_owner = threading.current_thread()
        self._source_thread = self._thread_owner
        self._calls = 0
        self._handles = self._handles_owner = ExitStack()
        self._handles_closed = False
        self._expected_uid = expected_uid
        self._uid_owner = expected_uid
        self._recovery = self._recovery_owner = recovery
        self._verified_keys = self._verified_keys_owner = set()
        self._file_records: dict[str, DurableFileReadback | None] = {}
        self._file_records_owner = self._file_records
        self._inventory_task = self._inventory_task_owner = None
        self._inventory_thread_owner = None
        self._file_inventory = self._file_inventory_owner = None
        try:
            root = self.state_dir.parent
            if recovery is not None:
                if (
                    type(recovery) is not IndicatorRecoveryBinding
                    or recovery.directory != self.state_dir
                    or recovery.parent.expected_uid != expected_uid
                ):
                    raise DurableFileError("Original recovered indicator parent required")
                self._file_records_owner.update((key, None) for key, _ in recovery.files)
                recovery.require_parent()
                root_descriptor = os.dup(recovery.parent.parent_descriptor)
            else:
                root_descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self._handles_owner.callback(os.close, root_descriptor)
            row = os.fstat(root_descriptor)
            root_identity = (
                (row.st_dev, row.st_ino) if recovery is None else recovery.parent.parent_identity
            )
            _require_directory(root, root_descriptor, root_identity)
            if row.st_uid != expected_uid or row.st_mode & 0o022:
                raise DurableFileError("Restricted indicator parent required")
            if recovery is None or recovery.directory_identity is None:
                try:
                    os.mkdir(self.state_dir.name, 0o700, dir_fd=root_descriptor)
                    if recovery is not None:
                        recovery.require_parent()
                        _require_directory(root, root_descriptor, root_identity)
                        os.fsync(root_descriptor)
                        recovery.require_parent()
                        _require_directory(root, root_descriptor, root_identity)
                except FileExistsError:
                    if recovery is not None:
                        raise DurableFileError("Unadopted indicator directory cannot be initialized") from None
            parent_descriptor = os.open(
                self.state_dir.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=root_descriptor,
            )
            self._handles_owner.callback(os.close, parent_descriptor)
            parent = os.fstat(parent_descriptor)
            if recovery is not None and recovery.directory_identity is not None:
                _require_directory(self.state_dir, parent_descriptor, recovery.directory_identity)
            self._authority = (
                root_descriptor, (row.st_dev, row.st_ino),
                parent_descriptor, (parent.st_dev, parent.st_ino),
            )
            self._authority_owner = self._authority
            self._require_source_owner()
            self._binding("probe").require_current(self.state_dir / "probe.pkl")
        except BaseException:
            self._handles_owner.close()
            raise

    def _require_source_owner(self, *, check_recovery: bool = True, readback: bool = False) -> None:
        if (
            type(self) is not OwnedIndicatorStateStore
            or self._source_work is not self._work_owner
            or self.state_dir != self._directory_owner
            or self._authority is not self._authority_owner
            or self._handles is not self._handles_owner
            or self._expected_uid != self._uid_owner
            or self._thread_owner is not self._source_thread
            or (threading.current_thread() is not self._thread_owner and not (
                readback and threading.current_thread() is self._inventory_thread_owner
            ))
            or type(self._calls) is not int or self._calls < 0
            or self._recovery is not self._recovery_owner
            or self._verified_keys is not self._verified_keys_owner
            or self._file_records is not self._file_records_owner
            or self._inventory_task is not self._inventory_task_owner
            or self._file_inventory is not self._file_inventory_owner
        ):
            self.mark_failed()
            raise RuntimeError("Indicator state source ownership changed")
        if check_recovery and self._recovery_owner is not None and not self._handles_closed:
            try:
                self._recovery_owner.require_parent()
            except (DurableFileError, OSError):
                self.mark_failed()
                logger.error("Recovered indicator parent authority failed; history requires reconciliation")
                raise RuntimeError("Recovered indicator parent authority failed") from None

    def require_live(self) -> None:
        with self._operation():
            pass

    def mark_failed(self) -> None:
        self._work_owner.mark_failed()

    def _binding(self, key: str) -> DurableFileBinding:
        _require_state_key(key)
        root_fd, root_identity, parent_fd, parent_identity = self._authority
        signature = None if self._recovery_owner is None else self._recovery_owner.signature(key)
        previous = self._file_records_owner.get(key)
        if self._recovery_owner is not None and previous is not None:
            if type(previous) is not DurableFileReadback:
                raise DurableFileError("Original indicator file evidence required")
            signature = previous.signature
        return DurableFileBinding(
            self._directory_owner / f"{key}.pkl", self._directory_owner.parent,
            root_fd, root_identity, parent_fd, parent_identity,
            signature,
            self._expected_uid,
        )

    def _read_evidence(self, key: str, binding: DurableFileBinding) -> DurableFileReadback:
        evidence = read_regular_file_evidence(
            binding.path, file_binding=binding, forbidden_write_bits=0o022,
            initial=self._recovery_owner is not None,
        )
        previous = self._file_records_owner.get(key)
        if (
            self._recovery_owner is not None and previous is not None
            and evidence.content_sha256 != previous.content_sha256
        ):
            raise DurableFileError("Indicator file disagrees with its owned IO")
        return evidence

    @contextmanager
    def _operation(self):
        self._require_source_owner(check_recovery=False)
        self._work_owner.require_live()
        self._calls += 1
        completed = False
        try:
            self._require_source_owner()
            yield
            completed = True
        finally:
            if not completed:
                self.mark_failed()
            try:
                self._require_source_owner()
            except BaseException:
                self.mark_failed()
                raise
            finally:
                self._calls -= 1

    def load(self, key: str) -> IndicatorState | None:
        _require_state_key(key)
        with self._operation():
            try:
                binding = self._binding(key)
                binding.require_current(binding.path)
                initial = self._recovery_owner is not None
                try:
                    os.stat(binding.path.name, dir_fd=binding.parent_descriptor, follow_symlinks=False)
                except FileNotFoundError:
                    if initial and binding.initial_signature is not None:
                        raise DurableFileError("Recovered indicator file is missing") from None
                    return None
                if initial and binding.initial_signature is None:
                    raise DurableFileError("Unadopted indicator history cannot be loaded")
                evidence = self._read_evidence(key, binding)
                state = pickle.loads(evidence.data)
                if type(state) is not IndicatorState:
                    raise ValueError("Unsupported indicator state")
                binding.require_current(binding.path)
                self._verified_keys_owner.add(key)
                self._file_records_owner[key] = evidence
                return state
            except (DurableFileError, OSError, pickle.PickleError, EOFError, ValueError, TypeError,
                    AttributeError, ImportError):
                self.mark_failed()
                logger.error("Indicator state readback failed; retained history requires reconciliation")
                raise RuntimeError("Indicator state readback failed") from None

    def save(self, key: str, state: IndicatorState) -> None:
        if type(state) is not IndicatorState:
            raise ValueError("Unsupported indicator state")
        _require_state_key(key)
        with self._operation():
            try:
                binding = self._binding(key)
                if self._recovery_owner is not None:
                    try:
                        os.stat(binding.path.name, dir_fd=binding.parent_descriptor, follow_symlinks=False)
                    except FileNotFoundError:
                        if binding.initial_signature is not None:
                            raise DurableFileError("Recovered indicator file is missing") from None
                    else:
                        if binding.initial_signature is None:
                            raise DurableFileError("Unadopted indicator history cannot be overwritten")
                        self._read_evidence(key, binding)
                raw = pickle.dumps(state)
                evidence = atomic_write_durable_evidence(binding.path, raw, file_binding=binding)
                self._verified_keys_owner.add(key)
                self._file_records_owner[key] = evidence
            except (DurableFileError, OSError, pickle.PickleError, ValueError, TypeError):
                self.mark_failed()
                logger.error("Indicator state persistence failed; retained history requires reconciliation")
                raise RuntimeError("Indicator state persistence failed") from None

    async def close(
        self, timeout_seconds: float, require_current: Callable[[], None] | None = None,
    ) -> None:
        if (
            isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
        ):
            raise ValueError("Indicator source close requires a finite positive timeout")
        self._require_source_owner()
        if self._work_owner._failed:
            raise RuntimeError("Retained data source failed; indicator closure is unverified")
        if self._calls and self._inventory_thread_owner is None:
            self.mark_failed()
            raise RuntimeError("Indicator state IO cannot join itself")
        if self._inventory_task_owner is None and not self._work_owner._closing:
            self._inventory_task = self._inventory_task_owner = self._work_owner.start(
                lambda: self._work_owner.run_thread(self._read_file_inventory),
            )
        def require_owner() -> None:
            self._require_source_owner()
            if require_current is not None:
                require_current()

        await self._work_owner.close(timeout_seconds, require_owner)
        self._require_source_owner()
        self._work_owner.assert_closed()
        if self._calls:
            self.mark_failed()
            raise RuntimeError("Indicator inventory calls have not joined")
        if self._inventory_task_owner is not None and self._file_inventory_owner is None:
            self._file_inventory = self._file_inventory_owner = self._inventory_task_owner.result()
        closed = False
        try:
            self._handles_owner.close()
            closed = True
            self._handles_closed = True
        finally:
            if not closed:
                self.mark_failed()
                logger.error("Indicator handle disposal failed; closure requires reconciliation")

    def assert_closed(self) -> None:
        self._require_source_owner()
        self._work_owner.assert_closed()
        if self._calls or not self._handles_closed:
            raise RuntimeError("Indicator state handles have not closed")

    def _read_file_inventory(self) -> tuple[_InventoryRow, ...] | None:
        if (
            self._inventory_task_owner is None or self._inventory_task_owner.done()
            or not self._work_owner._closing or self._inventory_thread_owner is not None
        ):
            self.mark_failed()
            raise RuntimeError("Original retained indicator inventory worker required")
        self._inventory_thread_owner = threading.current_thread()
        self._require_source_owner(check_recovery=False, readback=True)
        self._calls += 1
        completed = False
        try:
            self._require_source_owner(readback=True)
            if self._recovery_owner is None:
                completed = True
                return None
            root_fd, root_identity, parent_fd, parent_identity = self._authority_owner
            self._binding("probe").require_current(self.state_dir / "probe.pkl")
            _require_directory(self.state_dir.parent, root_fd, root_identity)
            _require_directory(self.state_dir, parent_fd, parent_identity)
            before = _signature(os.fstat(parent_fd))
            names = sorted(os.listdir(parent_fd))
            if len(names) > MAX_COMPONENTS:
                raise DurableFileError("Indicator file inventory exceeds its bounded namespace")
            records: list[_InventoryRow] = []
            for name in names:
                row = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
                key = name[:-4] if name.endswith(".pkl") else None
                if key is None or key not in self._file_records_owner:
                    records.append((name, ("unsupported_unverified", _signature(row), None)))
                    continue
                binding = self._binding(key)
                evidence = self._read_evidence(key, binding)
                records.append((name, ("local_only", evidence.signature, evidence.content_sha256)))
            if any(f"{key}.pkl" not in names for key in self._file_records_owner):
                raise DurableFileError("Known indicator inventory file is missing")
            for name, record in records:
                if _signature(os.stat(name, dir_fd=parent_fd, follow_symlinks=False)) != record[1]:
                    raise DurableFileError("Indicator inventory candidate changed during readback")
            self._binding("probe").require_current(self.state_dir / "probe.pkl")
            _require_directory(self.state_dir, parent_fd, parent_identity)
            if (
                _signature(os.fstat(parent_fd)) != before
                or sorted(os.listdir(parent_fd)) != names
                or not stat.S_ISDIR(os.fstat(parent_fd).st_mode)
            ):
                raise DurableFileError("Indicator namespace changed during inventory")
            self._require_source_owner(readback=True)
            completed = True
            return tuple(records)
        except (DurableFileError, OSError):
            logger.error("Indicator inventory readback failed; retained history requires reconciliation")
            raise RuntimeError("Indicator inventory readback failed") from None
        finally:
            if not completed:
                self.mark_failed()
            try:
                self._require_source_owner(readback=True)
            finally:
                self._calls -= 1

    def retained_file_inventory(self) -> dict:
        self.assert_closed()
        if self._recovery_owner is None:
            return {"provenance": "unverified", "inventory": "unverified"}
        if self._file_inventory_owner is None:
            raise RuntimeError("Indicator file inventory has not joined")
        return {
            "provenance": "native_bound",
            "files": {
                name: {
                    "publication_role": record[0], "size_bytes": record[1][2],
                    "content_sha256": record[2], "projection": "unverified",
                }
                for name, record in self._file_inventory_owner
            },
            "source_coverage": "unverified", "projection": "unverified",
        }
