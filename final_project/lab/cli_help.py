"""Student-facing instructions shown directly by argparse.

Descriptions use the reading's vocabulary. Fault and mitigation identifiers come
from the same catalog as argument validation, so help lists the real options.
These examples demonstrate experiment controls, not a guaranteed passing design.
"""
from __future__ import annotations

from textwrap import dedent, fill

from .catalog import FAULTS, MITIGATIONS

ROOT_HELP = dedent("""
    Run one finite DISTRIBUTED AI service workflow using the supplied system.

    The AI service is the whole application. Its workflow crosses separate
    request handlers, AI workers, storage nodes, and message readers. Plugins
    control how they share work, copy records, and communicate. The lab simulates
    these participants on one machine; it does not require a real server cluster.
    An AI worker is a simulated service component that produces a fixed response.
    --fault ai-worker-unavailable@5s makes one worker refuse new attempts at 5s.
    --fault ai-worker-slow@5s makes computations take eight times as long.
    These are service faults; no AI model is trained, run, or deleted.

    Trigger a problem with run --fault NAME@TIME, for example
    --fault lost-reply@5s. Select protections separately with --mitigation.
    Faults start at simulated times; protections run in the order you list them.

    Use run --help for fault descriptions and one/two/three-fault examples.
    A matrix is a batch of 16 experiments for one use case and configuration:
    a healthy baseline, single problems, ordered pairs, and ordered triples.
    Use matrix --help for the breakdown and an example.
""").strip()

ROOT_EPILOG = dedent("""
    Discover the supplied options:
      python final_project/distributed_ai_lab.py list
      python final_project/distributed_ai_lab.py run --help
      python final_project/distributed_ai_lab.py matrix --help

    Each case file sets fixed outcomes; the README sets fault menus and limits.
    final_project/TERMINOLOGY.md connects CLI identifiers to the course readings.
    The supplied system records the results; students do not write application code.
""").strip()

RUN_HELP = dedent("""
    Run ONE use case with zero, one, two, or three injected problems.

    Trigger a fault: --fault NAME@TIME, for example --fault lost-reply@5s.
    Repeat --fault to combine up to three DIFFERENT problems. Omit it for a
    healthy baseline. Start times must be after zero and before --recover-at.
    The @TIME values determine when faults start, not their position in the
    command. Times are simulated seconds; 5, 5s, and 5000ms mean the same time.

    Faults OVERLAP: with starts at 5s, 10s, and 15s, the first problem remains
    active when the second and third begin. --recover-at 25s removes all injected
    conditions together. Recovery does not undo lost messages or duplicate
    effects; queues and views may still need to catch up. --duration stops the
    observation, including any work still pending. A 60s run does not require
    waiting a real minute.

    A fault does not enable a protection. Select protections separately with
    repeated --mitigation NAME options. They apply throughout the run; the FIRST
    surrounds everything that follows. For example, deadline -> retry ->
    attempt-timeout gives retries one shared deadline and each inner attempt its
    own timeout. Changing this order changes what the timers and limits cover.
""").strip()

MATRIX_HELP = dedent("""
    A "matrix" is a batch of 16 experiments for ONE use case and configuration.
    One command runs the batch, saving you from typing 16 separate run commands.

    Use --problems A B C with three DIFFERENT names, WITHOUT @TIME.
    Do not use --fault here; use run for a hand-written fault schedule.

    For example, with --problems lost-reply consumer-slow storage-loss:
      A = lost-reply: a worker's first reply is not received.
      B = consumer-slow: a message reader takes longer to process messages.
      C = storage-loss: a storage node is unreachable; its data is not deleted.
    A, B, and C are just shorthand for your three chosen problems.

    The 16 experiments are:
      1 healthy baseline: no injected problems.
      3 singles: A, B, C.
      6 ordered pairs: A->B, B->A, A->C, C->A, B->C, C->B.
      6 ordered triples: A->B->C, A->C->B, B->A->C, B->C->A, C->A->B, C->B->A.
    Total: 1 + 3 + 6 + 6 = 16 runs.

    The arrow means "starts first, then," not "finishes, then."
    With --fault-spacing 5s and --recover-at 25s (the defaults), A->B means:
      At 5s, replies start being lost.
      At 10s, the reader also becomes slow; both problems are now active.
      At 25s, both injected conditions are removed.
    A triple adds its third problem at 15s. Problems OVERLAP until recovery.
    All selected problems must start before recovery; the observation must end
    after recovery.

    Each schedule uses the same chosen configuration and base workload.
    A surge intentionally adds submissions. All times are simulated seconds.
    Removing a fault does not undo lost messages or duplicate effects; unfinished
    work remains visible when --duration ends the observation.

    Fault order and protection order are separate. --problems generates every
    fault order; repeated --mitigation NAME options define ONE protection order
    used in all 16 runs. The FIRST protection surrounds the remaining ones.
    The matrix does not choose or vary your settings or protections for you.
    Run it once without request protections, then again with your selected
    protections: that is 16 + 16 = 32 experiments for comparison.
    Repeat with a different protection order to compare that choice too.
    No mitigation is enabled automatically by selecting a problem.
""").strip()

RUN_EXAMPLES = dedent(r"""
    Examples (run from the repository root):
      One problem:
        python final_project/distributed_ai_lab.py run --use-case 2 \
          --fault lost-reply@5s --recover-at 25s --duration 60s

      Two overlapping problems:
        python final_project/distributed_ai_lab.py run --use-case 2 \
          --fault lost-reply@5s --fault storage-loss@10s \
          --recover-at 25s --duration 60s

      Three overlapping problems with message readers:
        python final_project/distributed_ai_lab.py run --use-case 2 \
          --messaging-streaming STREAM --messaging-use events \
          --event-use memory --event-use archive \
          --fault lost-reply@5s --fault consumer-slow@10s \
          --fault storage-loss@15s --recover-at 25s --duration 60s

      To investigate protections, append these options to a run above:
        --mitigation deadline --mitigation retry --mitigation attempt-timeout \
        --deadline 6s --attempt-timeout 500ms --max-attempts 3

    These examples illustrate controls. Add your case's required activities and
    policies, and measure whether the fixed requirements are actually met.
""").strip()

MATRIX_EXAMPLES = dedent(r"""
    Example (run from the repository root):
      python final_project/distributed_ai_lab.py matrix --use-case 2 \
        --messaging-streaming STREAM --messaging-use events \
        --event-use memory --event-use archive \
        --problems lost-reply consumer-slow storage-loss \
        --fault-spacing 5s --recover-at 25s --duration 60s

    This creates 16 run directories in a new folder for the selected case.
    To compare protection configurations, repeat with your ordered --mitigation
    options; the lab automatically chooses a different folder.
    The example is an experiment, not a guarantee that the case requirements pass.
""").strip()

PROTECTION_HELP: dict[str, str] = {
    "deadline": "Timeout propagation: one budget from the original arrival, including waiting and retries inside the chain.",
    "rate-limit": "Load shedding / token bucket or leaky bucket: refuse work beyond a tenant's allowance.",
    "queue": "Five ways to handle too much work: wait for a free slot in a bounded queue; waiting consumes time.",
    "retry": "Retries and Idempotency: repeat eligible failed inner work with bounded attempts, backoff, and optional jitter.",
    "circuit-breaker": "Circuit breakers: temporarily stop calls to a repeatedly failing worker, then test recovery.",
    "bulkhead": "Bulkheads: separate admission allowances for quick and document tasks; AI workers remain shared.",
    "degrade": "Graceful degradation: return clearly reduced guidance; it is not a fresh answer or confirmed booking.",
    "idempotency": "Idempotent operations: join or reuse work for the same logical request; event effects need separate deduplication.",
    "backpressure": "Back pressure: inner refusal delays later submissions; check the total elapsed time from original arrival.",
    "attempt-timeout": "Pattern: Timeout: limit the inner operation on each entry; its meaning changes when it surrounds retry.",
}


def experiment_epilog(matrix: bool) -> str:
    """Keep the menu synchronized with the selectable identifiers."""
    sections = [
                "Terminology: the AI service is the whole application. Its workflow is\n"
                "distributed across request handling, response generation, storage, and messaging.\n"
                "Plugins control communication, record placement, copies, and coordination.\n"
                "The lab simulates these separate participants on one machine.\n"
                "An AI worker is specifically the simulated response-generation component.\n"
                "An AI model is the underlying AI software; this lab uses fixed responses.\n"
                "ai-worker-unavailable means one worker refuses new attempts until recovery.\n"
                "ai-worker-slow means computations take eight times their usual duration.\n"
                "Neither fault deletes an AI model or changes a training-loss measurement.",
                MATRIX_EXAMPLES if matrix else RUN_EXAMPLES,
                "Available problems: study-guide connection, explanation, then CLI name."]
    for name, explanation in FAULTS.items():
        sections.append(fill(explanation, width=78, initial_indent="  ", subsequent_indent="  ")
                        + f"\n    Name: {name}")
    sections.append("Ordered protections (repeat --mitigation NAME; first is outermost):")
    for name in MITIGATIONS:
        sections.append(fill(f"{name}: {PROTECTION_HELP[name]}", width=78,
                             initial_indent="  ", subsequent_indent="    "))
    sections.append(dedent("""
        A fault only matters if its affected path is used. For example,
        broker-outage affects QUEUE/STREAM work, not a DIRECT-only path.
        Use --messaging-use requests, events, or both to choose that path.
        By default, the lab saves complete results in a new folder under
        final_project/submission_evidence/use_case_N/ for the selected case.
        It prints the actual folder. Use --output to choose a new custom folder.
        For practice only, --no-evidence deletes temporary results when the
        command ends; there will be no saved evidence to submit. --no-evidence
        cannot be combined with --output. Existing output is never overwritten.

        Other protections are separate options, not ordered middleware:
          --outbox on        preserve publication intent
          --inbox on         deduplicate local reader effects
          --dead-letter on   retain invalid messages for operator review
          --cancel-remote on release simulated computation capacity on cancellation
        Moving these options in the command does not reorder their boundaries.

        For assessed work, choose from your case's permitted menu in
        final_project/README.md; meet the outcomes in your case file and the
        resource limits in the README.
        The project resource limits apply to run and matrix by default. Use
        --exploratory to try larger settings within the simulator's limits;
        exploratory runs do not count as assessed work. The saved configuration
        and summary identify exploratory runs. A command that runs successfully
        still needs to meet the other project requirements. Required durations are
        50s for case 1, 80s for case 4, and 60s for the others. The CLI's default
        40s duration is a quick-start setting. See final_project/TERMINOLOGY.md
        for the reading sections behind these names and explanations.
    """).strip())
    return "\n\n".join(sections)
