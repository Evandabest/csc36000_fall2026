"""Shared vocabulary. Times are simulated seconds, never wall-clock claims."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Literal, TypeAlias

from week06.messaging_streaming import Callback as Callback, Event as Event, JSON as JSON, Record as Record

Use: TypeAlias = Literal["metrics", "memory", "usage", "archive", "notifications", "knowledge"]

# A fixed value keeps workloads and retry jitter repeatable. It is retained in
# the saved configuration so recorded experiments can be reproduced.
FIXED_WORKLOAD_SEED = 7


@dataclass(frozen=True)
class Case:
    number: int
    slug: str
    title: str
    situation: str
    question: str
    summary_fraction: float
    service_seconds: float
    defaults: dict[str, str]
    suggested_faults: tuple[str, str, str]


@dataclass(frozen=True)
class Fault:
    name: str
    at: float


@dataclass(frozen=True)
class Settings:
    case: Case
    modes: dict[str, str]
    requests: int = 60
    rate: float = 3.0
    seed: int = FIXED_WORKLOAD_SEED
    duration: float = 40.0
    recover_at: float = 25.0
    faults: tuple[Fault, ...] = ()
    mitigations: tuple[str, ...] = ()
    workers: int = 4
    runners: int = 2
    runner_capacity: int = 2
    rate_limit: float = 5.0
    queue_limit: int = 20
    deadline: float = 5.0
    attempt_timeout: float = 1.0
    max_attempts: int = 3
    backoff: str = "exponential"
    jitter: bool = False
    retry_policy: str = "transient"
    breaker_threshold: int = 2
    breaker_cooldown: float = 2.0
    rate_policy: str = "token-bucket"
    cancel_remote: bool = False
    messaging: str = "DIRECT"
    messaging_use: str = "events"
    event_uses: tuple[Use, ...] = ("metrics", "memory", "usage")
    partitions: int = 3
    consumers: int = 2
    event_key: str = "conversation"
    time_basis: str = "event"
    window_size: float = 10.0
    window_advance: float = 10.0
    allowed_lateness: float = 5.0
    late_policy: str = "revise"
    retention: float = 120.0
    compaction: bool = False
    outbox: bool = False
    inbox: bool = False
    idempotent_consumers: bool = False
    pending_limit: int = 200
    state_recovery: str = "changelog"
    state_location: str = "local"
    dead_letter: bool = False
    producer_acks: str = "all"
    min_in_sync: int = 2
    replay: bool = False
    # Exploratory runs can use a larger budget, but do not count as assessed work.
    exploratory: bool = False

    def __post_init__(self) -> None:
        if self.seed != FIXED_WORKLOAD_SEED:
            raise ValueError("The lab uses a fixed workload pattern for comparable experiments.")


class Status(str, Enum):
    SUCCESS = "completed"
    DEGRADED = "degraded"
    TRANSIENT = "dependency-error"
    PERMANENT = "invalid-request"
    OVERLOAD = "overloaded"
    TIMEOUT = "timed-out"
    OPEN = "circuit-open"


@dataclass(frozen=True)
class Outcome:
    status: Status
    text: str

    @property
    def successful(self) -> bool:
        return self.status in (Status.SUCCESS, Status.DEGRADED)


Done: TypeAlias = Callable[[Outcome], None]


@dataclass
class Job:
    request_id: str
    tenant: str
    conversation: str
    sequence: int
    task: str
    prompt: str
    arrived: float
    service_seconds: float
    attempts: int = 0
    accepted: bool = False
    terminal: bool = False
    runner: int = 0
    submission: int = 0
    expired: bool = False
    # The request's place in the shared base numbering (3 per base arrival).
    # Case 1 spaces `sequence` by 5 for its larger surge; fault selection uses
    # this value so every case selects the same base requests.
    input_sequence: int = 0


@dataclass
class Cancel:
    """Cancellation propagates to child calls; each wrapper owns its cleanup.

    Cancelling a caller is distinct from cancelling remote work. The simulator
    only releases a runner early when cancel_remote is explicitly enabled.
    """
    cancelled: bool = False
    callbacks: list[Callback] = field(default_factory=list)

    def add(self, callback: Callback) -> None:
        if self.cancelled:
            callback()
        else:
            self.callbacks.append(callback)

    def stop(self) -> None:
        if self.cancelled:
            return
        self.cancelled = True
        callbacks, self.callbacks = self.callbacks, []
        for callback in callbacks:
            callback()
