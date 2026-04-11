from __future__ import annotations

import json
from pathlib import Path

import pytest

import agent_harness.collector as collector_module
from agent_harness import (
    HarnessInstance,
    HarnessInterface,
    ResultCollector,
    WorkspaceManager,
    WorkspaceState,
)


def _ready_workspace(tmp_path: Path) -> WorkspaceManager:
    workspace = WorkspaceManager(tmp_path / "workspace")
    workspace.mount()
    workspace.activate()
    return workspace


def test_harness_instance_implements_interface(tmp_path: Path) -> None:
    workspace = _ready_workspace(tmp_path)
    instance = HarnessInstance(workspace)
    assert isinstance(instance, HarnessInterface)


def test_should_stop_at_80_percent_elapsed(tmp_path: Path) -> None:
    now = {"value": 100.0}

    def fake_clock() -> float:
        return now["value"]

    workspace = _ready_workspace(tmp_path)
    instance = HarnessInstance(workspace, time_budget=100, clock=fake_clock)
    now["value"] = 179.9
    assert instance.should_stop() is False
    now["value"] = 180.0
    assert instance.should_stop() is True


def test_report_metric_rejects_nan_inf_values(tmp_path: Path) -> None:
    workspace = _ready_workspace(tmp_path)
    instance = HarnessInstance(workspace)
    instance.report_metric("loss", 0.12)
    with pytest.raises(ValueError):
        instance.report_metric("bad_nan", float("nan"))
    with pytest.raises(ValueError):
        instance.report_metric("bad_inf", float("inf"))
    assert instance.collector.metrics == {"loss": 0.12}
    assert instance.collector.nan_count == 2


def test_finalize_uses_atomic_temp_rename(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = _ready_workspace(tmp_path)
    now = {"value": 10.0}

    def fake_clock() -> float:
        return now["value"]

    instance = HarnessInstance(workspace, time_budget=50, clock=fake_clock)
    instance.report_metric("accuracy", 0.91)
    instance.step()
    now["value"] = 20.0

    replace_calls: list[tuple[Path, Path]] = []
    original_replace = collector_module.os.replace

    def tracking_replace(source: str | Path, destination: str | Path) -> None:
        replace_calls.append((Path(source), Path(destination)))
        original_replace(source, destination)

    monkeypatch.setattr(collector_module.os, "replace", tracking_replace)
    instance.finalize()

    assert workspace.results_path.exists()
    assert len(replace_calls) == 1
    source, destination = replace_calls[0]
    assert destination == workspace.results_path
    assert source.parent == workspace.results_path.parent
    temp_candidates = list(workspace.results_path.parent.glob(f".{workspace.results_path.name}.*.tmp"))
    assert temp_candidates == []


def test_workspace_manager_lifecycle_is_explicit_and_logged(tmp_path: Path) -> None:
    workspace = WorkspaceManager(tmp_path / "workspace")
    assert workspace.state == WorkspaceState.CREATED
    with pytest.raises(RuntimeError):
        workspace.activate()
    workspace.mount()
    workspace.activate()
    snapshot_path = workspace.snapshot("snap-1")
    workspace.destroy()

    assert snapshot_path.exists()
    assert workspace.state == WorkspaceState.DESTROYED
    transitions = [
        (entry["from"], entry["to"])
        for entry in workspace.transition_log
        if entry["from"] is not None
    ]
    assert transitions == [
        ("CREATED", "MOUNTED"),
        ("MOUNTED", "ACTIVE"),
        ("ACTIVE", "SNAPSHOT"),
        ("SNAPSHOT", "DESTROYED"),
    ]


def test_result_collector_writes_workspace_output_path(tmp_path: Path) -> None:
    output_path = tmp_path / "workspace" / "output" / "results.json"
    collector = ResultCollector(output_path)
    collector.report_metric("score", 0.85)
    collector.add_partial_result({"variant": "A", "score": 0.85})
    collector.increment_step()
    collector.finalize(elapsed_sec=9.5, time_budget_sec=120)

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["metrics"] == {"score": 0.85}
    assert payload["partial_results"] == [{"variant": "A", "score": 0.85}]
    assert payload["step_count"] == 1
    assert payload["nan_count"] == 0
    assert payload["elapsed_sec"] == 9.5
    assert payload["time_budget_sec"] == 120


def test_no_runtime_layer_imports_in_agent_harness_module() -> None:
    src_dir = Path(__file__).resolve().parents[1] / "src" / "agent_harness"
    for source_file in src_dir.glob("*.py"):
        source_text = source_file.read_text(encoding="utf-8")
        assert "runtime-execution" not in source_text
        assert "runtime-gateway" not in source_text
        assert "runtime_execution" not in source_text
        assert "runtime_gateway" not in source_text
