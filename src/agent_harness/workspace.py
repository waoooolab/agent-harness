from __future__ import annotations

import logging
import shutil
import time
from enum import Enum
from pathlib import Path
from typing import Any


class WorkspaceState(str, Enum):
    CREATED = "CREATED"
    MOUNTED = "MOUNTED"
    ACTIVE = "ACTIVE"
    SNAPSHOT = "SNAPSHOT"
    DESTROYED = "DESTROYED"


class WorkspaceManager:
    def __init__(self, workspace_root: Path | str):
        self.workspace_root = Path(workspace_root)
        self.output_path = self.workspace_root / "output"
        self.snapshots_path = self.workspace_root / "snapshots"
        self.state = WorkspaceState.CREATED
        self.transition_log: list[dict[str, Any]] = []
        self._logger = logging.getLogger("agent_harness.workspace")
        self._record_transition(previous_state=None, next_state=self.state, action="create")

    @property
    def results_path(self) -> Path:
        return self.output_path / "results.json"

    def mount(self) -> None:
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.output_path.mkdir(parents=True, exist_ok=True)
        self.snapshots_path.mkdir(parents=True, exist_ok=True)
        self._transition(
            expected_state=WorkspaceState.CREATED,
            next_state=WorkspaceState.MOUNTED,
            action="mount",
        )

    def activate(self) -> None:
        self._transition(
            expected_state=WorkspaceState.MOUNTED,
            next_state=WorkspaceState.ACTIVE,
            action="activate",
        )

    def snapshot(self, snapshot_name: str | None = None) -> Path:
        self._transition(
            expected_state=WorkspaceState.ACTIVE,
            next_state=WorkspaceState.SNAPSHOT,
            action="snapshot",
        )
        name = snapshot_name or f"snapshot-{int(time.time())}"
        snapshot_path = self.snapshots_path / name
        snapshot_path.mkdir(parents=True, exist_ok=True)
        return snapshot_path

    def destroy(self, *, cleanup: bool = False) -> None:
        self._transition(
            expected_state=WorkspaceState.SNAPSHOT,
            next_state=WorkspaceState.DESTROYED,
            action="destroy",
        )
        if cleanup and self.workspace_root.exists():
            shutil.rmtree(self.workspace_root)

    def _transition(
        self,
        *,
        expected_state: WorkspaceState,
        next_state: WorkspaceState,
        action: str,
    ) -> None:
        if self.state != expected_state:
            raise RuntimeError(
                f"Invalid workspace transition for action '{action}': "
                f"expected {expected_state.value}, got {self.state.value}"
            )
        previous_state = self.state
        self.state = next_state
        self._record_transition(
            previous_state=previous_state,
            next_state=next_state,
            action=action,
        )

    def _record_transition(
        self,
        *,
        previous_state: WorkspaceState | None,
        next_state: WorkspaceState,
        action: str,
    ) -> None:
        entry = {
            "timestamp": time.time(),
            "action": action,
            "from": previous_state.value if previous_state is not None else None,
            "to": next_state.value,
        }
        self.transition_log.append(entry)
        self._logger.info(
            "workspace transition action=%s from=%s to=%s",
            action,
            entry["from"],
            entry["to"],
        )
