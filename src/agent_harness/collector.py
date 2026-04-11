from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any


class ResultCollector:
    def __init__(self, output_path: Path | str):
        self.output_path = Path(output_path)
        self.metrics: dict[str, float] = {}
        self.partial_results: list[dict[str, Any]] = []
        self.step_count = 0
        self.nan_count = 0

    def report_metric(self, name: str, value: float) -> None:
        if not name:
            raise ValueError("Metric name must not be empty")
        if isinstance(value, bool):
            raise ValueError("Metric values must be numeric, bool is not allowed")
        try:
            numeric_value = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Metric value for '{name}' is not numeric") from error
        if math.isnan(numeric_value) or math.isinf(numeric_value):
            self.nan_count += 1
            raise ValueError(f"Metric value for '{name}' must be finite")
        self.metrics[name] = numeric_value

    def add_partial_result(self, result: dict[str, Any]) -> None:
        self.partial_results.append(result)

    def increment_step(self, amount: int = 1) -> None:
        if amount < 0:
            raise ValueError("Step increment must be non-negative")
        self.step_count += amount

    def finalize(self, *, elapsed_sec: float, time_budget_sec: int) -> Path:
        payload = {
            "metrics": self.metrics,
            "partial_results": self.partial_results,
            "step_count": self.step_count,
            "nan_count": self.nan_count,
            "elapsed_sec": round(elapsed_sec, 6),
            "time_budget_sec": time_budget_sec,
        }
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_json_atomic(self.output_path, payload)
        return self.output_path

    @staticmethod
    def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
        descriptor, temp_path_str = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=str(path.parent),
        )
        temp_path = Path(temp_path_str)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, sort_keys=True)
            os.replace(temp_path, path)
        finally:
            if temp_path.exists():
                temp_path.unlink()
