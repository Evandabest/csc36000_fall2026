"""Fictional distributed AI service workflows; students select exactly one case."""
from __future__ import annotations

from .domain import Case

CASES: tuple[Case, ...] = (
    Case(1, "live-captions", "AI lecture captions",
         "A lecture application needs timely captions during class and a saved record to review afterward.",
         "How can captions stay timely while the saved record and activity counts catch up?", 0.0, .12,
         {"processing_guarantees": "AT_MOST_ONCE", "write_completion": "ACK_ONE", "session_models": "NO_SESSION"},
         ("ai-worker-slow", "surge", "late-events")),
    Case(2, "writing-assistant", "AI writing assistant",
         "You ask for a more polite email, then a shorter paragraph, and expect the latest revision and earlier history to be saved.",
         "How can the conversation keep moving without forgetting revisions or creating duplicates when work is retried?", .15, .28,
         {"partitioning": "SLOTS", "session_models": "READ_OWN_WRITES"},
         ("lost-reply", "consumer-slow", "storage-loss")),
    Case(3, "wildlife-labeling", "AI wildlife labeling",
         "Two departments use an image-labeling service for the same photographs: one adds bird and the other adds wetland. Both labels must survive.",
         "How can both departments add labels without one department's work overwriting the other's?", .65, .35,
         # Starts with replacement (APP_RECONCILE, the shared default) so the
         # case's central conflict-resolution decision is left to the student.
         {"leader_replication": "MULTI_LEADER", "write_completion": "ACK_ONE"},
         ("network-split", "slow-documents", "duplicate-events")),
    Case(4, "document-analysis", "AI document analysis",
         "A librarian requests summaries of 60 documents and needs every summary saved and counted, or its saving problem explained.",
         "How can interrupted work resume without any document disappearing or being counted twice?", 1.0, .55,
         {"replication": "LOG_WITH_SNAPSHOT", "processing_guarantees": "AT_LEAST_ONCE", "resume": "SNAPSHOT",
          "request_routing": "CLIENT_AWARE", "leader_election": "BULLY"},
         ("consumer-loss", "broker-outage", "poison-event")),
    Case(5, "paid-report", "AI reports with fictional credits",
         "You buy a resume review from the service for one credit. Clicking again while waiting must return the same purchase without another charge.",
         "How can the service retry uncertain work and finish delayed bookkeeping without turning one purchase into two?", .8, .45,
         {"processing_guarantees": "EXACTLY_ONCE", "atomic_commit": "TWO_PC",
          "leader_replication": "SINGLE_LEADER", "leader_election": "RAFT_STYLE"},
         ("lost-reply", "broker-outage", "duplicate-events")),
    Case(6, "study-planner", "AI study-session planner",
         "You ask a campus assistant service to arrange a study session with a tutor and a room. Both reservations must be recorded before confirmation.",
         "How can the service keep providing useful plans while only confirming bookings that are complete?", .5, .35,
         {"atomic_commit": "SAGA", "session_models": "MONOTONIC_READS"},
         ("slow-documents", "ai-worker-unavailable", "surge")),
    Case(7, "department-assistants", "Department AI policy assistants",
         "Two departments share an AI service. A busy department must not crowd out the other, and a withdrawn policy must stay withdrawn after a restart.",
         "How can both departments receive useful responses while policy records stay current through delays and restarts?", .7, .3,
         {"partitioning": "DIRECTORY", "request_routing": "DIRECTORY_TIER"},
         ("slow-documents", "ai-worker-unavailable", "surge")),
)

DEFAULT_MODES: dict[str, str] = {
    "partitioning": "HASH_MOD", "replication": "STATE", "write_completion": "ACK_QUORUM",
    "leader_replication": "", "conflicts": "APP_RECONCILE", "processing_guarantees": "AT_LEAST_ONCE",
    "request_routing": "FORWARD", "leader_election": "RAFT_STYLE",
    "session_models": "NO_SESSION", "atomic_commit": "SINGLE_KEY_ONLY", "resume": "LOG",
}

# The keys are stable CLI identifiers. The descriptions lead with vocabulary
# from the readings; they do not claim that a guide uses these invented keys.
FAULTS: dict[str, str] = {
    "ai-worker-slow": "Timeouts: simulated AI worker computations take eight times as long; this is a service slowdown.",
    "slow-documents": "Timeouts / Progressive Collapse: document preparation adds three seconds and holds capacity longer.",
    "ai-worker-unavailable": "When retries are appropriate / Circuit breakers: the last configured AI worker refuses new attempts until recovery; other workers remain available. No AI model or stored data is deleted.",
    "surge": "Five ways to handle too much work / Thundering Herds: each scheduled arrival adds four requests in use case 1 and two in the other cases; this simulates excess demand.",
    "lost-reply": "Retries and Idempotency / Is Retrying Safe?: the first worker response is not received after computation, before the lab commits a result.",
    "broker-outage": "Temporal decoupling / Transactional outbox: the broker cannot accept or deliver messages.",
    "consumer-slow": "Temporal decoupling / Delivery vs processing: message handling takes two seconds instead of 0.02 seconds.",
    "consumer-loss": "Delivery vs processing / Message replay: readers stop and local views are lost; saved positions alone do not restore those views.",
    "duplicate-events": "Delivery guarantees / Idempotent operations: publication creates two copies with the same event identity.",
    "late-events": "Time Windows; Out-of-Sequence Events: the first publication attempt for every third distinct broker message is delayed eight seconds while the fault is active. Retries after a refused attempt are not delayed again; out-of-order arrivals depend on traffic and other faults. DIRECT delivery is unaffected.",
    "poison-event": "Dead letter queue: some completion messages have an unsupported format.",
    "storage-loss": "When retries are appropriate: storage node n2 is temporarily unreachable; its stored data is not deleted.",
    "network-split": "Storage replication and conflict resolution: node n2 cannot communicate with n0 or n1; the data is not erased.",
    "replica-lag": "Message-broker Replication / Produce Requests; Fetch Requests: only the broker leader is in sync, affecting producer acknowledgments.",
}

MITIGATIONS: tuple[str, ...] = (
    "deadline", "rate-limit", "queue", "retry", "circuit-breaker",
    "bulkhead", "degrade", "idempotency", "backpressure", "attempt-timeout",
)


def canonical_fault(name: str) -> str:
    """Accept saved commands while displaying unambiguous names in new evidence.

    Normalize before checking for duplicates: two names for the same condition
    must never count as two different problems in a run or experiment matrix.
    """
    aliases = {"slow-model": "ai-worker-slow", "model-loss": "ai-worker-unavailable"}
    canonical = aliases.get(name, name)
    if canonical not in FAULTS:
        raise ValueError(f"Unknown problem {name!r}; run list for the available names.")
    return canonical


def select_case(value: str) -> Case:
    for case in CASES:
        if value in (str(case.number), case.slug):
            return case
    raise ValueError(f"Unknown use case {value!r}; use the list command.")
