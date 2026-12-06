"""Known indicator IO ownership; not recovered-tree or snapshot certification."""

from __future__ import annotations

import logging
import math
import os
import pickle
import re
import threading
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

from vibe.common.indicators.engine import IndicatorState
from vibe.trading_bot.core.durable_files import (
    DurableFileBinding, DurableFileError, _require_directory,
    atomic_write_durable, read_regular_file,
)
from vibe.trading_bot.data.owned_work import OwnedSourceWork
from vibe.trading_bot.core.recovery_sets import MAX_COMPONENTS

logger = logging.getLogger(__name__)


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
        try:
            root = self.state_dir.parent
            if recovery is not None:
                if (
                    type(recovery) is not IndicatorRecoveryBinding
                    or recovery.directory != self.state_dir
                    or recovery.parent.expected_uid != expected_uid
                ):
                    raise DurableFileError("Original recovered indicator parent required")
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

    def _require_source_owner(self, *, check_recovery: bool = True) -> None:
        if (
            type(self) is not OwnedIndicatorStateStore
            or self._source_work is not self._work_owner
            or self.state_dir != self._directory_owner
            or self._authority is not self._authority_owner
            or self._handles is not self._handles_owner
            or self._expected_uid != self._uid_owner
            or self._thread_owner is not self._source_thread
            or threading.current_thread() is not self._thread_owner
            or type(self._calls) is not int or self._calls < 0
            or self._recovery is not self._recovery_owner
            or self._verified_keys is not self._verified_keys_owner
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
        return DurableFileBinding(
            self._directory_owner / f"{key}.pkl", self._directory_owner.parent,
            root_fd, root_identity, parent_fd, parent_identity,
            None if self._recovery_owner is None else self._recovery_owner.signature(key),
            self._expected_uid,
        )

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
        binding = self._binding(key)
        with self._operation():
            try:
                binding.require_current(binding.path)
                initial = self._recovery_owner is not None and key not in self._verified_keys_owner
                try:
                    os.stat(binding.path.name, dir_fd=binding.parent_descriptor, follow_symlinks=False)
                except FileNotFoundError:
                    if initial and binding.initial_signature is not None:
                        raise DurableFileError("Recovered indicator file is missing") from None
                    return None
                if initial and binding.initial_signature is None:
                    raise DurableFileError("Unadopted indicator history cannot be loaded")
                raw = read_regular_file(
                    binding.path, file_binding=binding, forbidden_write_bits=0o022, initial=initial,
                )
                state = pickle.loads(raw)
                if type(state) is not IndicatorState:
                    raise ValueError("Unsupported indicator state")
                binding.require_current(binding.path)
                self._verified_keys_owner.add(key)
                return state
            except (DurableFileError, OSError, pickle.PickleError, EOFError, ValueError, TypeError,
                    AttributeError, ImportError):
                self.mark_failed()
                logger.error("Indicator state readback failed; retained history requires reconciliation")
                raise RuntimeError("Indicator state readback failed") from None

    def save(self, key: str, state: IndicatorState) -> None:
        if type(state) is not IndicatorState:
            raise ValueError("Unsupported indicator state")
        binding = self._binding(key)
        with self._operation():
            try:
                if self._recovery_owner is not None and key not in self._verified_keys_owner:
                    try:
                        os.stat(binding.path.name, dir_fd=binding.parent_descriptor, follow_symlinks=False)
                    except FileNotFoundError:
                        if binding.initial_signature is not None:
                            raise DurableFileError("Recovered indicator file is missing") from None
                    else:
                        if binding.initial_signature is None:
                            raise DurableFileError("Unadopted indicator history cannot be overwritten")
                        read_regular_file(
                            binding.path, file_binding=binding, forbidden_write_bits=0o022, initial=True,
                        )
                raw = pickle.dumps(state)
                atomic_write_durable(binding.path, raw, file_binding=binding)
                self._verified_keys_owner.add(key)
            except (DurableFileError, OSError, pickle.PickleError, ValueError, TypeError):
                self.mark_failed()
                logger.error("Indicator state persistence failed; retained history requires reconciliation")
                raise RuntimeError("Indicator state persistence failed") from None

    async def close(self, timeout_seconds: float) -> None:
        if (
            isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0
        ):
            raise ValueError("Indicator source close requires a finite positive timeout")
        self._require_source_owner()
        if self._calls:
            self.mark_failed()
            raise RuntimeError("Indicator state IO cannot join itself")
        await self._work_owner.close(timeout_seconds)
        self._require_source_owner()
        self._work_owner.assert_closed()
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
        if not self._handles_closed:
            raise RuntimeError("Indicator state handles have not closed")
