"""A bounded event clock makes every run fast, inspectable, and reproducible."""
from __future__ import annotations

from contextvars import copy_context
import heapq
from typing import Callable

from .domain import Callback, Record


class Clock:
    def __init__(self, duration: float, emit: Callable[[str, Record], None]) -> None:
        self.now = 0.0
        self.duration = duration
        self._serial = 0
        self._events: list[tuple[float, int, Callback]] = []
        self.emit = emit
        self.steps = 0

    def at(self, when: float, callback: Callback) -> None:
        if when < self.now - 1e-9:
            raise ValueError("A simulation event cannot travel backwards in time.")
        self._serial += 1
        context = copy_context()
        heapq.heappush(self._events, (when, self._serial, lambda: context.run(callback)))

    def after(self, delay: float, callback: Callback) -> None:
        self.at(self.now + max(0.0, delay), callback)

    def run(self) -> None:
        while self._events:
            when, _, callback = heapq.heappop(self._events)
            if when > self.duration:
                break
            self.now = when
            self.steps += 1
            if self.steps > 250_000:
                raise RuntimeError("Experiment exceeded its finite event limit.")
            callback()
        self.now = self.duration
