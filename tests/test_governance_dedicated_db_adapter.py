from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from governance.adapter import DedicatedDBAdapter, GitHubAdapter, LocalAdapter, get_adapter


def _event_types(connection: sqlite3.Connection, task_id: str) -> list[str]:
    rows = connection.execute(
        "SELECT event_type FROM event_log WHERE task_id = ? ORDER BY id ASC",
        (task_id,),
    ).fetchall()
    return [row[0] for row in rows]


def test_dedicated_db_adapter_persists_lifecycle_for_single_task(tmp_path: Path) -> None:
    adapter = DedicatedDBAdapter(db_path=tmp_path / "dedicated" / "governance.db")
    task_id = "OWA-20260411-575"

    adapter.create_task(task_id, {"scope": "large_governance"})
    adapter.transition_task(task_id, "in_progress", {"owner": "lead-agent"})
    adapter.open_approval_gate(task_id, "ci", {"guard_count": 8})
    adapter.close_approval_gate(task_id, "ci", "passed", {"duration_sec": 11})
    adapter.close_task(task_id, "merged", {"pr_ref": "#24"})

    with sqlite3.connect(tmp_path / "dedicated" / "governance.db") as connection:
        task_row = connection.execute(
            "SELECT status, resolution, closed_at FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        assert task_row is not None
        assert task_row[0] == "closed"
        assert task_row[1] == "merged"
        assert task_row[2] is not None

        transition_rows = connection.execute(
            "SELECT state FROM task_transitions WHERE task_id = ? ORDER BY id ASC",
            (task_id,),
        ).fetchall()
        assert [row[0] for row in transition_rows] == ["created", "in_progress", "closed"]

        gate_row = connection.execute(
            "SELECT status, outcome, closed_at FROM approval_gates WHERE task_id = ? AND gate_id = ?",
            (task_id, "ci"),
        ).fetchone()
        assert gate_row is not None
        assert gate_row[0] == "closed"
        assert gate_row[1] == "passed"
        assert gate_row[2] is not None

        assert _event_types(connection, task_id) == [
            "create_task",
            "transition_task",
            "open_approval_gate",
            "close_approval_gate",
            "close_task",
        ]

        index_rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name IN ('tasks', 'task_transitions', 'approval_gates', 'event_log')"
        ).fetchall()
        index_names = {row[0] for row in index_rows}
        assert "idx_tasks_status_updated_at" in index_names
        assert "idx_task_transitions_task_created_at" in index_names
        assert "idx_approval_gates_status_opened_at" in index_names
        assert "idx_event_log_task_created_at" in index_names
        assert "idx_event_log_event_type_created_at" in index_names


def test_dedicated_db_adapter_rejects_invalid_lifecycle_order(tmp_path: Path) -> None:
    adapter = DedicatedDBAdapter(db_path=tmp_path / "dedicated" / "governance.db")

    with pytest.raises(KeyError):
        adapter.transition_task("missing-task", "in_progress")

    adapter.create_task("OWA-1", {"title": "first"})

    with pytest.raises(ValueError):
        adapter.create_task("OWA-1", {"title": "duplicate"})

    with pytest.raises(KeyError):
        adapter.close_approval_gate("OWA-1", "ci", "passed")

    adapter.open_approval_gate("OWA-1", "ci")
    with pytest.raises(ValueError):
        adapter.open_approval_gate("OWA-1", "ci")

    adapter.close_approval_gate("OWA-1", "ci", "passed")
    with pytest.raises(ValueError):
        adapter.close_approval_gate("OWA-1", "ci", "passed")

    adapter.close_task("OWA-1", "merged")
    with pytest.raises(ValueError):
        adapter.close_task("OWA-1", "merged")


def test_get_adapter_resolves_dedicated_db_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOVERNANCE_ADAPTER", raising=False)
    assert isinstance(get_adapter(), GitHubAdapter)

    monkeypatch.setenv("GOVERNANCE_ADAPTER", "local")
    assert isinstance(get_adapter(), LocalAdapter)

    monkeypatch.setenv("GOVERNANCE_ADAPTER", "db")
    assert isinstance(get_adapter(), DedicatedDBAdapter)

    assert isinstance(get_adapter("dedicated_db"), DedicatedDBAdapter)
