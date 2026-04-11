from __future__ import annotations

import json
from pathlib import Path
import sqlite3

import pytest

from governance.adapter import GitHubAdapter, LocalAdapter, get_adapter


def _read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_local_adapter_runs_task_lifecycle_with_file_and_db_backends(tmp_path: Path) -> None:
    adapter = LocalAdapter(root_dir=tmp_path / "governance")
    task_id = "OWA-20260411-574"

    adapter.create_task(task_id, {"title": "Implement local adapter"})
    adapter.transition_task(task_id, "in_progress", {"actor": "lead-agent"})
    adapter.open_approval_gate(task_id, "ci", {"required_guards": 8})
    adapter.close_approval_gate(task_id, "ci", "passed", {"duration_sec": 5})
    adapter.close_task(task_id, "merged", {"pr_ref": "#123"})

    task_snapshot = _read_json(tmp_path / "governance" / "tasks" / f"{task_id}.json")
    assert task_snapshot["status"] == "closed"
    assert task_snapshot["resolution"] == "merged"
    assert task_snapshot["closed_at"] is not None
    transitions = [entry["state"] for entry in task_snapshot["transitions"]]
    assert transitions == ["created", "in_progress", "closed"]
    gate = task_snapshot["approval_gates"]["ci"]
    assert gate["status"] == "closed"
    assert gate["outcome"] == "passed"
    assert gate["closed_at"] is not None

    event_lines = (tmp_path / "governance" / "events.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(event_lines) == 5
    event_types = [json.loads(line)["event_type"] for line in event_lines]
    assert event_types == [
        "create_task",
        "transition_task",
        "open_approval_gate",
        "close_approval_gate",
        "close_task",
    ]

    with sqlite3.connect(tmp_path / "governance" / "governance.db") as connection:
        task_row = connection.execute(
            "SELECT status, resolution FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        assert task_row == ("closed", "merged")

        gate_row = connection.execute(
            "SELECT status, outcome FROM approval_gates WHERE task_id = ? AND gate_id = ?",
            (task_id, "ci"),
        ).fetchone()
        assert gate_row == ("closed", "passed")

        transition_count = connection.execute(
            "SELECT COUNT(*) FROM task_transitions WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        assert transition_count == (3,)

        event_count = connection.execute(
            "SELECT COUNT(*) FROM event_log WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        assert event_count == (5,)


def test_local_adapter_rejects_duplicate_or_invalid_state_transitions(tmp_path: Path) -> None:
    adapter = LocalAdapter(root_dir=tmp_path / "governance")

    with pytest.raises(KeyError):
        adapter.transition_task("missing", "in_progress")

    adapter.create_task("OWA-1", {"title": "example"})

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


def test_get_adapter_resolves_local_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOVERNANCE_ADAPTER", raising=False)
    assert isinstance(get_adapter(), GitHubAdapter)

    monkeypatch.setenv("GOVERNANCE_ADAPTER", "local")
    assert isinstance(get_adapter(), LocalAdapter)

