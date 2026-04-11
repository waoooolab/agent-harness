"""Governance lifecycle adapter abstractions and adapter selection."""

from __future__ import annotations

from abc import ABC, abstractmethod
import json
import os
from pathlib import Path
import sqlite3
from datetime import datetime, timezone
from typing import Any, Mapping


class GovernanceAdapter(ABC):
    """Abstract interface for governance lifecycle operations."""

    @abstractmethod
    def create_task(self, task_id: str, payload: Mapping[str, Any]) -> None:
        """Create a governance task in the target backend."""

    @abstractmethod
    def transition_task(
        self,
        task_id: str,
        state: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        """Transition a governance task state in the target backend."""

    @abstractmethod
    def open_approval_gate(
        self,
        task_id: str,
        gate_id: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        """Open an approval gate for a governance task."""

    @abstractmethod
    def close_approval_gate(
        self,
        task_id: str,
        gate_id: str,
        outcome: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        """Close an approval gate for a governance task."""

    @abstractmethod
    def close_task(
        self,
        task_id: str,
        resolution: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        """Close a governance task in the target backend."""


class GitHubAdapter(GovernanceAdapter):
    """Stub adapter for Git/GitHub-backed governance lifecycle behavior."""

    def create_task(self, task_id: str, payload: Mapping[str, Any]) -> None:
        raise NotImplementedError("GitHubAdapter.create_task is not implemented yet")

    def transition_task(
        self,
        task_id: str,
        state: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        raise NotImplementedError("GitHubAdapter.transition_task is not implemented yet")

    def open_approval_gate(
        self,
        task_id: str,
        gate_id: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        raise NotImplementedError("GitHubAdapter.open_approval_gate is not implemented yet")

    def close_approval_gate(
        self,
        task_id: str,
        gate_id: str,
        outcome: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        raise NotImplementedError("GitHubAdapter.close_approval_gate is not implemented yet")

    def close_task(
        self,
        task_id: str,
        resolution: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        raise NotImplementedError("GitHubAdapter.close_task is not implemented yet")


class LocalAdapter(GovernanceAdapter):
    """Local file + sqlite-backed governance lifecycle adapter."""

    def __init__(
        self,
        *,
        root_dir: str | Path | None = None,
        db_path: str | Path | None = None,
        events_path: str | Path | None = None,
    ) -> None:
        default_root = os.getenv("OWA_GOVERNANCE_LOCAL_ROOT", ".governance-local")
        self.root_dir = Path(root_dir or default_root).expanduser().resolve()
        self.tasks_dir = self.root_dir / "tasks"
        self.db_path = Path(db_path).expanduser().resolve() if db_path else self.root_dir / "governance.db"
        self.events_path = (
            Path(events_path).expanduser().resolve() if events_path else self.root_dir / "events.jsonl"
        )

        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @staticmethod
    def _now_iso() -> str:
        return (
            datetime.now(tz=timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )

    @staticmethod
    def _normalize_mapping(value: Mapping[str, Any] | None) -> dict[str, Any]:
        if value is None:
            return {}
        return dict(value)

    @staticmethod
    def _json_dump(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)

    @staticmethod
    def _ensure_non_empty(value: str, *, field: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{field} must not be empty")
        return normalized

    def _task_path(self, task_id: str) -> Path:
        safe_task_id = task_id.replace("/", "__")
        return self.tasks_dir / f"{safe_task_id}.json"

    def _load_task(self, task_id: str) -> dict[str, Any] | None:
        path = self._task_path(task_id)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _require_task(self, task_id: str) -> dict[str, Any]:
        task = self._load_task(task_id)
        if task is None:
            raise KeyError(f"Task '{task_id}' does not exist")
        return task

    def _write_task(self, task_id: str, payload: Mapping[str, Any]) -> None:
        path = self._task_path(task_id)
        tmp_path = path.with_name(f".{path.name}.tmp")
        tmp_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True, default=str) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp_path, path)

    def _append_event_file(self, event_record: Mapping[str, Any]) -> None:
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(self._json_dump(event_record) + "\n")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _init_db(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    metadata_json TEXT,
                    resolution TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    closed_at TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS task_transitions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    state TEXT NOT NULL,
                    metadata_json TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS approval_gates (
                    task_id TEXT NOT NULL,
                    gate_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    outcome TEXT,
                    metadata_json TEXT,
                    opened_at TEXT NOT NULL,
                    closed_at TEXT,
                    PRIMARY KEY(task_id, gate_id),
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS event_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                )
                """
            )

    def create_task(self, task_id: str, payload: Mapping[str, Any]) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        if self._load_task(normalized_task_id) is not None:
            raise ValueError(f"Task '{normalized_task_id}' already exists")

        now = self._now_iso()
        payload_data = dict(payload)
        snapshot = {
            "task_id": normalized_task_id,
            "payload": payload_data,
            "status": "created",
            "resolution": None,
            "created_at": now,
            "updated_at": now,
            "closed_at": None,
            "transitions": [{"state": "created", "at": now, "metadata": {}}],
            "approval_gates": {},
            "metadata_events": [],
        }
        self._write_task(normalized_task_id, snapshot)

        event_payload = {"task_id": normalized_task_id, "payload": payload_data, "status": "created"}
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO tasks(task_id, status, payload_json, metadata_json, resolution, created_at, updated_at, closed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    normalized_task_id,
                    "created",
                    self._json_dump(payload_data),
                    self._json_dump({}),
                    None,
                    now,
                    now,
                    None,
                ),
            )
            connection.execute(
                """
                INSERT INTO task_transitions(task_id, state, metadata_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "created", self._json_dump({}), now),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "create_task", self._json_dump(event_payload), now),
            )

        self._append_event_file(
            {
                "task_id": normalized_task_id,
                "event_type": "create_task",
                "created_at": now,
                "payload": event_payload,
            }
        )

    def transition_task(
        self,
        task_id: str,
        state: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        normalized_state = self._ensure_non_empty(state, field="state")
        metadata_data = self._normalize_mapping(metadata)
        now = self._now_iso()

        snapshot = self._require_task(normalized_task_id)
        snapshot["status"] = normalized_state
        snapshot["updated_at"] = now
        snapshot.setdefault("transitions", []).append(
            {"state": normalized_state, "at": now, "metadata": metadata_data}
        )
        if metadata_data:
            snapshot.setdefault("metadata_events", []).append(
                {"event": "transition_task", "at": now, "metadata": metadata_data}
            )
        self._write_task(normalized_task_id, snapshot)

        event_payload = {
            "task_id": normalized_task_id,
            "state": normalized_state,
            "metadata": metadata_data,
        }
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET status = ?, metadata_json = ?, updated_at = ?
                WHERE task_id = ?
                """,
                (normalized_state, self._json_dump(metadata_data), now, normalized_task_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Task '{normalized_task_id}' does not exist")
            connection.execute(
                """
                INSERT INTO task_transitions(task_id, state, metadata_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, normalized_state, self._json_dump(metadata_data), now),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "transition_task", self._json_dump(event_payload), now),
            )

        self._append_event_file(
            {
                "task_id": normalized_task_id,
                "event_type": "transition_task",
                "created_at": now,
                "payload": event_payload,
            }
        )

    def open_approval_gate(
        self,
        task_id: str,
        gate_id: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        normalized_gate_id = self._ensure_non_empty(gate_id, field="gate_id")
        metadata_data = self._normalize_mapping(metadata)
        now = self._now_iso()

        snapshot = self._require_task(normalized_task_id)
        gates = snapshot.setdefault("approval_gates", {})
        gate_snapshot = gates.get(normalized_gate_id)
        if gate_snapshot and gate_snapshot.get("status") == "open":
            raise ValueError(f"Gate '{normalized_gate_id}' is already open for task '{normalized_task_id}'")

        history = []
        if gate_snapshot and isinstance(gate_snapshot.get("history"), list):
            history = list(gate_snapshot["history"])
        history.append({"action": "open", "at": now, "metadata": metadata_data})
        gates[normalized_gate_id] = {
            "status": "open",
            "opened_at": now,
            "closed_at": None,
            "outcome": None,
            "metadata": metadata_data,
            "history": history,
        }
        snapshot["updated_at"] = now
        self._write_task(normalized_task_id, snapshot)

        event_payload = {
            "task_id": normalized_task_id,
            "gate_id": normalized_gate_id,
            "metadata": metadata_data,
        }
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET updated_at = ?, metadata_json = ?
                WHERE task_id = ?
                """,
                (now, self._json_dump(metadata_data), normalized_task_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Task '{normalized_task_id}' does not exist")
            connection.execute(
                """
                INSERT INTO approval_gates(task_id, gate_id, status, outcome, metadata_json, opened_at, closed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id, gate_id)
                DO UPDATE SET
                    status = excluded.status,
                    outcome = excluded.outcome,
                    metadata_json = excluded.metadata_json,
                    opened_at = excluded.opened_at,
                    closed_at = excluded.closed_at
                """,
                (
                    normalized_task_id,
                    normalized_gate_id,
                    "open",
                    None,
                    self._json_dump(metadata_data),
                    now,
                    None,
                ),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "open_approval_gate", self._json_dump(event_payload), now),
            )

        self._append_event_file(
            {
                "task_id": normalized_task_id,
                "event_type": "open_approval_gate",
                "created_at": now,
                "payload": event_payload,
            }
        )

    def close_approval_gate(
        self,
        task_id: str,
        gate_id: str,
        outcome: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        normalized_gate_id = self._ensure_non_empty(gate_id, field="gate_id")
        normalized_outcome = self._ensure_non_empty(outcome, field="outcome")
        metadata_data = self._normalize_mapping(metadata)
        now = self._now_iso()

        snapshot = self._require_task(normalized_task_id)
        gates = snapshot.setdefault("approval_gates", {})
        gate_snapshot = gates.get(normalized_gate_id)
        if gate_snapshot is None:
            raise KeyError(f"Gate '{normalized_gate_id}' does not exist for task '{normalized_task_id}'")
        if gate_snapshot.get("status") != "open":
            raise ValueError(f"Gate '{normalized_gate_id}' is not open for task '{normalized_task_id}'")

        history = []
        if isinstance(gate_snapshot.get("history"), list):
            history = list(gate_snapshot["history"])
        history.append(
            {
                "action": "close",
                "at": now,
                "outcome": normalized_outcome,
                "metadata": metadata_data,
            }
        )
        gates[normalized_gate_id] = {
            "status": "closed",
            "opened_at": gate_snapshot.get("opened_at", now),
            "closed_at": now,
            "outcome": normalized_outcome,
            "metadata": metadata_data,
            "history": history,
        }
        snapshot["updated_at"] = now
        self._write_task(normalized_task_id, snapshot)

        event_payload = {
            "task_id": normalized_task_id,
            "gate_id": normalized_gate_id,
            "outcome": normalized_outcome,
            "metadata": metadata_data,
        }
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET updated_at = ?, metadata_json = ?
                WHERE task_id = ?
                """,
                (now, self._json_dump(metadata_data), normalized_task_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Task '{normalized_task_id}' does not exist")
            gate_cursor = connection.execute(
                """
                UPDATE approval_gates
                SET status = ?, outcome = ?, metadata_json = ?, closed_at = ?
                WHERE task_id = ? AND gate_id = ?
                """,
                (
                    "closed",
                    normalized_outcome,
                    self._json_dump(metadata_data),
                    now,
                    normalized_task_id,
                    normalized_gate_id,
                ),
            )
            if gate_cursor.rowcount == 0:
                raise KeyError(f"Gate '{normalized_gate_id}' does not exist for task '{normalized_task_id}'")
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "close_approval_gate", self._json_dump(event_payload), now),
            )

        self._append_event_file(
            {
                "task_id": normalized_task_id,
                "event_type": "close_approval_gate",
                "created_at": now,
                "payload": event_payload,
            }
        )

    def close_task(
        self,
        task_id: str,
        resolution: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        normalized_resolution = self._ensure_non_empty(resolution, field="resolution")
        metadata_data = self._normalize_mapping(metadata)
        now = self._now_iso()

        snapshot = self._require_task(normalized_task_id)
        if snapshot.get("status") == "closed":
            raise ValueError(f"Task '{normalized_task_id}' is already closed")

        snapshot["status"] = "closed"
        snapshot["resolution"] = normalized_resolution
        snapshot["updated_at"] = now
        snapshot["closed_at"] = now
        snapshot.setdefault("transitions", []).append(
            {"state": "closed", "at": now, "metadata": metadata_data}
        )
        if metadata_data:
            snapshot.setdefault("metadata_events", []).append(
                {"event": "close_task", "at": now, "metadata": metadata_data}
            )
        self._write_task(normalized_task_id, snapshot)

        event_payload = {
            "task_id": normalized_task_id,
            "resolution": normalized_resolution,
            "metadata": metadata_data,
        }
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET status = ?, resolution = ?, metadata_json = ?, updated_at = ?, closed_at = ?
                WHERE task_id = ?
                """,
                (
                    "closed",
                    normalized_resolution,
                    self._json_dump(metadata_data),
                    now,
                    now,
                    normalized_task_id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Task '{normalized_task_id}' does not exist")
            connection.execute(
                """
                INSERT INTO task_transitions(task_id, state, metadata_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "closed", self._json_dump(metadata_data), now),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "close_task", self._json_dump(event_payload), now),
            )

        self._append_event_file(
            {
                "task_id": normalized_task_id,
                "event_type": "close_task",
                "created_at": now,
                "payload": event_payload,
            }
        )


class DedicatedDBAdapter(GovernanceAdapter):
    """Dedicated sqlite adapter tuned for higher-volume governance state workloads."""

    def __init__(
        self,
        *,
        db_path: str | Path | None = None,
        root_dir: str | Path | None = None,
    ) -> None:
        default_root = os.getenv("OWA_GOVERNANCE_DEDICATED_DB_ROOT", ".governance-db")
        root = Path(root_dir or default_root).expanduser().resolve()
        env_db_path = os.getenv("OWA_GOVERNANCE_DEDICATED_DB_PATH")
        if db_path is not None:
            resolved_db_path = Path(db_path).expanduser().resolve()
        elif env_db_path:
            resolved_db_path = Path(env_db_path).expanduser().resolve()
        else:
            resolved_db_path = root / "governance-dedicated.db"
        self.db_path = resolved_db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @staticmethod
    def _now_iso() -> str:
        return (
            datetime.now(tz=timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )

    @staticmethod
    def _normalize_mapping(value: Mapping[str, Any] | None) -> dict[str, Any]:
        if value is None:
            return {}
        return dict(value)

    @staticmethod
    def _json_dump(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)

    @staticmethod
    def _ensure_non_empty(value: str, *, field: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{field} must not be empty")
        return normalized

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        connection.execute("PRAGMA temp_store = MEMORY")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _init_db(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    resolution TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    closed_at TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS task_transitions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    state TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS approval_gates (
                    task_id TEXT NOT NULL,
                    gate_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    outcome TEXT,
                    metadata_json TEXT NOT NULL,
                    opened_at TEXT NOT NULL,
                    closed_at TEXT,
                    PRIMARY KEY(task_id, gate_id),
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS event_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_status_updated_at ON tasks(status, updated_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_task_transitions_task_created_at ON task_transitions(task_id, created_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_approval_gates_status_opened_at ON approval_gates(status, opened_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_event_log_task_created_at ON event_log(task_id, created_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_event_log_event_type_created_at ON event_log(event_type, created_at)"
            )

    def create_task(self, task_id: str, payload: Mapping[str, Any]) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        payload_data = dict(payload)
        now = self._now_iso()
        event_payload = {"task_id": normalized_task_id, "payload": payload_data, "status": "created"}
        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO tasks(task_id, status, payload_json, metadata_json, resolution, created_at, updated_at, closed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        normalized_task_id,
                        "created",
                        self._json_dump(payload_data),
                        self._json_dump({}),
                        None,
                        now,
                        now,
                        None,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Task '{normalized_task_id}' already exists") from exc
            connection.execute(
                """
                INSERT INTO task_transitions(task_id, state, metadata_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "created", self._json_dump({}), now),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "create_task", self._json_dump(event_payload), now),
            )

    def transition_task(
        self,
        task_id: str,
        state: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        normalized_state = self._ensure_non_empty(state, field="state")
        metadata_data = self._normalize_mapping(metadata)
        now = self._now_iso()
        event_payload = {
            "task_id": normalized_task_id,
            "state": normalized_state,
            "metadata": metadata_data,
        }
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET status = ?, metadata_json = ?, updated_at = ?
                WHERE task_id = ?
                """,
                (normalized_state, self._json_dump(metadata_data), now, normalized_task_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Task '{normalized_task_id}' does not exist")
            connection.execute(
                """
                INSERT INTO task_transitions(task_id, state, metadata_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, normalized_state, self._json_dump(metadata_data), now),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "transition_task", self._json_dump(event_payload), now),
            )

    def open_approval_gate(
        self,
        task_id: str,
        gate_id: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        normalized_gate_id = self._ensure_non_empty(gate_id, field="gate_id")
        metadata_data = self._normalize_mapping(metadata)
        now = self._now_iso()
        event_payload = {
            "task_id": normalized_task_id,
            "gate_id": normalized_gate_id,
            "metadata": metadata_data,
        }
        with self._connect() as connection:
            task_row = connection.execute(
                "SELECT task_id FROM tasks WHERE task_id = ?",
                (normalized_task_id,),
            ).fetchone()
            if task_row is None:
                raise KeyError(f"Task '{normalized_task_id}' does not exist")
            gate_row = connection.execute(
                "SELECT status FROM approval_gates WHERE task_id = ? AND gate_id = ?",
                (normalized_task_id, normalized_gate_id),
            ).fetchone()
            if gate_row and gate_row[0] == "open":
                raise ValueError(f"Gate '{normalized_gate_id}' is already open for task '{normalized_task_id}'")
            if gate_row is None:
                connection.execute(
                    """
                    INSERT INTO approval_gates(task_id, gate_id, status, outcome, metadata_json, opened_at, closed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        normalized_task_id,
                        normalized_gate_id,
                        "open",
                        None,
                        self._json_dump(metadata_data),
                        now,
                        None,
                    ),
                )
            else:
                connection.execute(
                    """
                    UPDATE approval_gates
                    SET status = ?, outcome = ?, metadata_json = ?, opened_at = ?, closed_at = ?
                    WHERE task_id = ? AND gate_id = ?
                    """,
                    (
                        "open",
                        None,
                        self._json_dump(metadata_data),
                        now,
                        None,
                        normalized_task_id,
                        normalized_gate_id,
                    ),
                )
            connection.execute(
                """
                UPDATE tasks
                SET updated_at = ?, metadata_json = ?
                WHERE task_id = ?
                """,
                (now, self._json_dump(metadata_data), normalized_task_id),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "open_approval_gate", self._json_dump(event_payload), now),
            )

    def close_approval_gate(
        self,
        task_id: str,
        gate_id: str,
        outcome: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        normalized_gate_id = self._ensure_non_empty(gate_id, field="gate_id")
        normalized_outcome = self._ensure_non_empty(outcome, field="outcome")
        metadata_data = self._normalize_mapping(metadata)
        now = self._now_iso()
        event_payload = {
            "task_id": normalized_task_id,
            "gate_id": normalized_gate_id,
            "outcome": normalized_outcome,
            "metadata": metadata_data,
        }
        with self._connect() as connection:
            gate_row = connection.execute(
                "SELECT status FROM approval_gates WHERE task_id = ? AND gate_id = ?",
                (normalized_task_id, normalized_gate_id),
            ).fetchone()
            if gate_row is None:
                raise KeyError(f"Gate '{normalized_gate_id}' does not exist for task '{normalized_task_id}'")
            if gate_row[0] != "open":
                raise ValueError(f"Gate '{normalized_gate_id}' is not open for task '{normalized_task_id}'")
            connection.execute(
                """
                UPDATE approval_gates
                SET status = ?, outcome = ?, metadata_json = ?, closed_at = ?
                WHERE task_id = ? AND gate_id = ?
                """,
                (
                    "closed",
                    normalized_outcome,
                    self._json_dump(metadata_data),
                    now,
                    normalized_task_id,
                    normalized_gate_id,
                ),
            )
            connection.execute(
                """
                UPDATE tasks
                SET updated_at = ?, metadata_json = ?
                WHERE task_id = ?
                """,
                (now, self._json_dump(metadata_data), normalized_task_id),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "close_approval_gate", self._json_dump(event_payload), now),
            )

    def close_task(
        self,
        task_id: str,
        resolution: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        normalized_task_id = self._ensure_non_empty(task_id, field="task_id")
        normalized_resolution = self._ensure_non_empty(resolution, field="resolution")
        metadata_data = self._normalize_mapping(metadata)
        now = self._now_iso()
        event_payload = {
            "task_id": normalized_task_id,
            "resolution": normalized_resolution,
            "metadata": metadata_data,
        }
        with self._connect() as connection:
            task_row = connection.execute(
                "SELECT status FROM tasks WHERE task_id = ?",
                (normalized_task_id,),
            ).fetchone()
            if task_row is None:
                raise KeyError(f"Task '{normalized_task_id}' does not exist")
            if task_row[0] == "closed":
                raise ValueError(f"Task '{normalized_task_id}' is already closed")
            connection.execute(
                """
                UPDATE tasks
                SET status = ?, resolution = ?, metadata_json = ?, updated_at = ?, closed_at = ?
                WHERE task_id = ?
                """,
                (
                    "closed",
                    normalized_resolution,
                    self._json_dump(metadata_data),
                    now,
                    now,
                    normalized_task_id,
                ),
            )
            connection.execute(
                """
                INSERT INTO task_transitions(task_id, state, metadata_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "closed", self._json_dump(metadata_data), now),
            )
            connection.execute(
                """
                INSERT INTO event_log(task_id, event_type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_task_id, "close_task", self._json_dump(event_payload), now),
            )


def get_adapter(mode: str | None = None) -> GovernanceAdapter:
    """Resolve governance adapter from mode string."""

    resolved_mode = mode if mode is not None else os.getenv("GOVERNANCE_ADAPTER", "git")
    normalized = resolved_mode.strip().lower()
    if normalized in {"git", "github"}:
        return GitHubAdapter()
    if normalized in {"local", "local_file", "local_db"}:
        return LocalAdapter()
    if normalized in {"db", "database", "dedicated_db", "sqlite"}:
        return DedicatedDBAdapter()
    raise ValueError(f"Unsupported governance adapter mode: {resolved_mode}")
