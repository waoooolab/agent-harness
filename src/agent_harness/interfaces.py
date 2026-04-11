from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class HarnessInterface(Protocol):
    def should_stop(self) -> bool:
        ...

    def report_metric(self, name: str, value: float) -> None:
        ...

    def finalize(self) -> None:
        ...
