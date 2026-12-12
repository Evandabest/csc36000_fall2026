"""Optional instrumentation interface for reusable Week 6 clients.

The transport depends on this small interface, not on an AI application or an
OpenTelemetry installation. The final-project client supplies the real exporter.
"""
from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from typing import Protocol, TypeAlias

JSON: TypeAlias = None | bool | int | float | str | list["JSON"] | dict[str, "JSON"]
Record: TypeAlias = dict[str, JSON]


class Operation(Protocol):
    @property
    def carrier(self) -> Record: ...
    def activate(self) -> AbstractContextManager[None]: ...
    def end(self, outcome: str, fields: Record | None = None) -> None: ...


class Observer(Protocol):
    def start(self, name: str, fields: Record | None = None,
              carrier: Record | None = None, linked: bool = False) -> Operation: ...
    def capture(self) -> Record: ...


class QuietOperation:
    @property
    def carrier(self) -> Record:
        return {}

    def activate(self) -> AbstractContextManager[None]:
        return nullcontext()

    def end(self, outcome: str, fields: Record | None = None) -> None:
        pass


class QuietObserver:
    def start(self, name: str, fields: Record | None = None,
              carrier: Record | None = None, linked: bool = False) -> Operation:
        return QuietOperation()

    def capture(self) -> Record:
        return {}
