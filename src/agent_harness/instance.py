from __future__ import annotations

import time
from typing import Callable

from .collector import ResultCollector
from .interfaces import HarnessInterface
from .workspace import WorkspaceManager


class HarnessInstance(HarnessInterface):
    def __init__(
        self,
        workspace_manager: WorkspaceManager,
        *,
        time_budget: int = 120,
        collector: ResultCollector | None = None,
        clock: Callable[[], float] | None = None,
    ):
        if int(time_budget) <= 0:
            raise ValueError("time_budget must be positive")
        self.workspace_manager = workspace_manager
        self.time_budget = int(time_budget)
        self._clock = clock or time.monotonic
        self._start_time = self._clock()
        self.collector = collector or ResultCollector(self.workspace_manager.results_path)

    @property
    def elapsed(self) -> float:
        return max(0.0, self._clock() - self._start_time)

    def should_stop(self) -> bool:
        return self.elapsed >= self.time_budget * 0.8

    def report_metric(self, name: str, value: float) -> None:
        self.collector.report_metric(name, value)

    def add_partial_result(self, result: dict[str, object]) -> None:
        self.collector.add_partial_result(result)

    def step(self, amount: int = 1) -> None:
        self.collector.increment_step(amount)

    def finalize(self) -> None:
        self.collector.finalize(
            elapsed_sec=self.elapsed,
            time_budget_sec=self.time_budget,
        )
