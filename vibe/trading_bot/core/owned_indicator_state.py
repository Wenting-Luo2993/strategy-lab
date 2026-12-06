"""Known indicator IO ownership; not recovered-tree or snapshot certification."""

from __future__ import annotations

import logging
import math
import os
import pickle
import re
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path

from vibe.common.indicators.engine import IndicatorState
from vibe.trading_bot.core.durable_files import (
    DurableFileBinding, DurableFileError, _require_directory,
    atomic_write_durable, read_regular_file,
)
from vibe.trading_bot.data.owned_work import OwnedSourceWork

logger = logging.getLogger(__name__)


class OwnedIndicatorStateStore:
    def __init__(self, state_dir: Path, *, expected_uid: int = 1000):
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
        try:
            root = self.state_dir.parent
            root_descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self._handles_owner.callback(os.close, root_descriptor)
            row = os.fstat(root_descriptor)
            _require_directory(root, root_descriptor, (row.st_dev, row.st_ino))
            if row.st_uid != expected_uid or row.st_mode & 0o022:
                raise DurableFileError("Restricted indicator parent required")
            try:
                os.mkdir(self.state_dir.name, 0o700, dir_fd=root_descriptor)
            except FileExistsError:
                pass
            parent_descriptor = os.open(
                self.state_dir.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=root_descriptor,
            )
            self._handles_owner.callback(os.close, parent_descriptor)
            parent = os.fstat(parent_descriptor)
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

    def _require_source_owner(self) -> None:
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
        ):
            self.mark_failed()
            raise RuntimeError("Indicator state source ownership changed")

    def require_live(self) -> None:
        self._require_source_owner()
        self._work_owner.require_live()

    def mark_failed(self) -> None:
        self._work_owner.mark_failed()

    def _binding(self, key: str) -> DurableFileBinding:
        if not isinstance(key, str) or re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,239}", key) is None:
            raise ValueError("Unsupported indicator state key")
        root_fd, root_identity, parent_fd, parent_identity = self._authority
        return DurableFileBinding(
            self._directory_owner / f"{key}.pkl", self._directory_owner.parent,
            root_fd, root_identity, parent_fd, parent_identity, None,
            self._expected_uid,
        )

    @contextmanager
    def _operation(self):
        self.require_live()
        self._calls += 1
        completed = False
        try:
            yield
            completed = True
        finally:
            if not completed:
                self.mark_failed()
            self._calls -= 1
            self._require_source_owner()

    def load(self, key: str) -> IndicatorState | None:
        binding = self._binding(key)
        with self._operation():
            try:
                binding.require_current(binding.path)
                try:
                    os.stat(binding.path.name, dir_fd=binding.parent_descriptor, follow_symlinks=False)
                except FileNotFoundError:
                    return None
                raw = read_regular_file(binding.path, file_binding=binding, forbidden_write_bits=0o022)
                state = pickle.loads(raw)
                if type(state) is not IndicatorState:
                    raise ValueError("Unsupported indicator state")
                binding.require_current(binding.path)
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
                raw = pickle.dumps(state)
                atomic_write_durable(binding.path, raw, file_binding=binding)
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
