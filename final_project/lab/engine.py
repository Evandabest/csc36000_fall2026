"""A complete finite request flow with an explicitly ordered protection chain.

The first --mitigation is the outermost protection. It sees the whole operation
inside it. Moving retry outside a bulkhead releases a permit between attempts;
moving it inside holds the permit during backoff. These are executable effects,
not labels attached to a precomputed outcome.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from functools import partial
from contextvars import copy_context
import hashlib
import json
from pathlib import Path
import random
from typing import Callable

from .clock import Clock
from .observability import Telemetry, TimedOperation
from week06.messaging_streaming import Plugin
from .domain import Callback, Cancel, Done, Event, Job, JSON, Outcome, Record, Settings, Status
from .week06_bridge import Week06


# A second click represents the same purchase, after the customer has waited.
REPEAT_CLICK_DELAY = 0.5


@dataclass
class Gate:
    active: int = 0
    waiting: list[tuple[Cancel, Callback]] = field(default_factory=list)


@dataclass
class Breaker:
    failures: int = 0
    until: float = 0.0
    probe: bool = False


class Experiment:
    def __init__(self, settings: Settings, directory: Path) -> None:
        self.s = settings
        self.directory = directory
        self.clock = Clock(settings.duration, self.emit)
        self.faults: set[str] = set()
        self.counts: Counter[str] = Counter()
        self.tenant_counts: dict[str, Counter[str]] = {"alpha": Counter(), "beta": Counter()}
        self.jobs: list[Job] = []
        self.roots: list[Cancel] = []
        self.job_calls: dict[int, list[Cancel]] = {}
        self.latencies: list[float] = []
        self.outcomes: list[Record] = []
        self.rng = random.Random(settings.seed)
        self.runner_active: list[int] = [0] * settings.runners
        self.gates: dict[str, Gate] = {}
        self.breakers: dict[int, Breaker] = {}
        self.buckets: dict[str, tuple[float, float]] = {}
        self.next_client: dict[str, float] = {}
        self.cached: dict[str, Outcome] = {}
        self.inflight_ids: dict[str, list[Done]] = {}
        self.telemetry = Telemetry(directory, settings, lambda: self.clock.now, self._resources)
        self.request_spans: dict[int, TimedOperation] = {}
        self.week6 = Week06(settings.modes)
        self.messaging = Plugin(settings, self.clock, directory / "state.sqlite3", self.fault_active, self.emit, self.telemetry)
        self.messaging.register("execution", "job", self._delivered_job)

    def emit(self, name: str, fields: Record) -> None:
        self.telemetry.emit(name, fields)

    def _resources(self) -> Record:
        return {"active_faults": [name for name in sorted(self.faults)], "ai_worker_active": sum(self.runner_active),
                "queue_waiting": sum(len(gate.waiting) for gate in self.gates.values()),
                "ai_worker_capacity": self.s.runners * self.s.runner_capacity}

    def _storage(self, operation: Record) -> Record:
        # Existing Week 6 code is called unchanged. It has no simulated RPC delay:
        # a zero-duration span proves association, not real storage performance.
        span = self.telemetry.start("week06." + str(operation["op"]), {"timing": "RPC latency not simulated"})
        with span.activate():
            result = self.week6.call(operation)
            self.emit("week06_" + str(operation["op"]) + "_result", result)
        span.end("completed" if result.get("ok", True) else "failed", result)
        return result

    def fault_active(self, name: str) -> bool:
        return name in self.faults

    def _fault(self, name: str) -> None:
        self.faults.add(name)
        self.emit("fault_started", {"fault": name})
        if name == "consumer-loss":
            self.messaging.reader_crash()
        if name in ("storage-loss", "network-split"):
            result = self.week6.call({"op": "fault", "time": self.clock.now,
                                     "storage_loss": "storage-loss" in self.faults,
                                     "network_split": "network-split" in self.faults})
            self.emit("week06_election", result)

    def _recover(self) -> None:
        had_reader_loss = "consumer-loss" in self.faults
        self.emit("faults_removed", {"faults": [name for name in sorted(self.faults)]})
        self.faults.clear()
        self.week6.call({"op": "fault", "time": self.clock.now, "storage_loss": False, "network_split": False})
        if had_reader_loss:
            self.messaging.reader_recover()

    def _arrivals(self, sequence: int, task: str, tenant: str, service: float) -> None:
        # The generated base workload is independent of policy/random retry
        # behavior. The same schedule/seed remains comparable across settings.
        # Short caption computations need a larger simultaneous burst to
        # exceed the default worker capacity. Other cases use three arrivals.
        copies = (5 if self.s.case.number == 1 else 3) if self.fault_active("surge") else 1
        for extra in range(copies):
            identity = f"case-{self.s.case.number}-{sequence:04}-{extra}"
            # Five slots per caption arrival keep the burst identifiers unique
            # and chronological, including after the surge ends. Versioned
            # readers can then accept newer events instead of treating them as
            # older than a burst event. Preserve each base request's previous
            # conversation and prompt assignment separately.
            event_sequence = sequence * (5 if self.s.case.number == 1 else 3) + extra
            self._submit(event_sequence, identity, task, tenant, service, sequence * 3 + extra)
        if self.s.case.number == 5 and sequence % 10 == 0:
            # The paid-report fixture includes intentional user duplicates,
            # independent of the separately selectable duplicate-event fault.
            # Their arrival and response budgets start at the later click.
            self.clock.after(REPEAT_CLICK_DELAY, partial(
                self._submit, sequence * 3, f"case-5-{sequence:04}-0", task, tenant, service))

    def _submit(self, sequence: int, identity: str, task: str, tenant: str, service: float,
                logical_sequence: int | None = None) -> None:
        input_sequence = sequence if logical_sequence is None else logical_sequence
        job = Job(identity, tenant, f"{tenant}-conversation-{input_sequence % 4}", sequence,
                  task, f"{self.s.case.title}: request {input_sequence}", self.clock.now, service)
        job.input_sequence = input_sequence
        job.submission = len(self.jobs)
        self.jobs.append(job)
        self.counts["offered"] += 1
        self.tenant_counts[tenant]["offered"] += 1
        span = self.telemetry.start("request", {"request": identity, "submission": job.submission,
                                    "tenant": tenant, "conversation": job.conversation,
                                    "task": task, "arrived": job.arrived})
        self.request_spans[job.submission] = span
        with span.activate():
            self._accept_submission(job)

    def _accept_submission(self, job: Job) -> None:
        self.emit("request_scheduled", {})
        if (self.s.messaging != "DIRECT" and self.s.messaging_use in ("requests", "both")
                and "deadline" in self.s.mitigations):
            # A worker cannot enforce the caller's waiting budget while the
            # broker is unavailable. Simulate that caller-side timer explicitly.
            self.clock.after(self.s.deadline, lambda: self._expire_waiting_job(job))
        self._arrive(job)

    def _expire_waiting_job(self, job: Job) -> None:
        if job.terminal:
            return
        job.expired = True
        for token in self.job_calls.get(job.submission, []):
            token.stop()
        self._finish(job, Outcome(Status.TIMEOUT, "request deadline expired while waiting for dispatched work"))

    def _arrive(self, job: Job) -> None:
        if job.expired:
            return
        if self.next_client.get(job.tenant, 0) > self.clock.now:
            self.counts["client_deferrals"] += 1
            wait = self.telemetry.start("client.backpressure_wait")
            def resume() -> None:
                wait.end("completed")
                self._arrive(job)
            self.clock.at(self.next_client[job.tenant], resume)
            return
        self.counts["submitted"] += 1
        job.runner = job.submission % self.s.runners
        # Reserve a finite allowance before committing more accepted work.
        if self.s.outbox and self.messaging.pending() + sum(not j.terminal and j is not job for j in self.jobs) >= self.s.pending_limit:
            self._finish(job, Outcome(Status.OVERLOAD, "durable pending-work allowance reached"))
            return
        if self.s.messaging_use in ("requests", "both"):
            submission = job.submission
            # The payload references a finite supplied request, not generated
            # code. A real receiver would reconstruct it from the envelope.
            # A repeated caller submission needs its own delivery and response,
            # even when it refers to the same logical request. Broker duplicates
            # of this envelope retain this ID; application idempotency still
            # uses request_id to join or reuse the logical work.
            event = Event(f"{job.request_id}:job:{submission}", job.request_id, job.tenant, job.conversation,
                          job.sequence, self.clock.now, job.prompt, kind="job",
                          data={"submission": submission})
            def accepted(ok: bool) -> None:
                if not ok:
                    self._finish(job, Outcome(Status.TRANSIENT, "work could not be handed to the selected transport"))
            self.messaging.send(event, accepted)
        else:
            self._start_job(job, lambda: None)

    def _start_job(self, job: Job, acknowledged: Callback) -> None:
        acknowledged_once = False
        def acknowledge() -> None:
            nonlocal acknowledged_once
            if not acknowledged_once:
                acknowledged_once = True
                acknowledged()
        def finished(result: Outcome) -> None:
            self._finish(job, result)
            acknowledge()
        token = self._invoke(job, 0, finished)
        self.roots.append(token)
        self.job_calls.setdefault(job.submission, []).append(token)
        # Release the delivery slot on cancellation too, even when a simulated
        # remote call continues to use its own capacity after caller timeout.
        token.add(acknowledge)

    def _delivered_job(self, event: Event, acknowledged: Callback) -> None:
        submission = int(str(event.data["submission"]))
        job = self.jobs[submission]
        if job.expired:
            self.counts["expired_jobs_discarded"] += 1
            acknowledged()
        else:
            self._start_job(job, acknowledged)

    def _finish(self, job: Job, result: Outcome) -> None:
        if job.terminal:
            return
        job.terminal = True
        self.counts[result.status.value] += 1
        self.tenant_counts[job.tenant][result.status.value] += 1
        elapsed = self.clock.now-job.arrived
        self.latencies.append(elapsed)
        row: Record = {"request": job.request_id, "tenant": job.tenant, "task": job.task,
                       "status": result.status.value, "attempts": job.attempts,
                       "elapsed": round(elapsed, 6), "submission": job.submission,
                       "trace_id": self.request_spans[job.submission].trace_id,
                       "arrived": job.arrived, "finished": round(self.clock.now, 6)}
        self.outcomes.append(row)
        with self.request_spans[job.submission].activate():
            self.emit("request_finished", row)
        self.request_spans[job.submission].end(result.status.value)

    def _invoke(self, job: Job, index: int, done: Done) -> Cancel:
        name = self.s.mitigations[index] if index < len(self.s.mitigations) else "dispatch"
        operation = self.telemetry.start("protection." + name, {"position": index})
        scope = Cancel()
        def finished(outcome: Outcome) -> None:
            with operation.activate():
                operation.end(outcome.status.value)
                done(outcome)
        with operation.activate():
            self._invoke_scoped(job, index, finished, scope, operation)
        # Stop only after the real result has been recorded. Caller cancellation
        # can close nested scopes before their normal callbacks are reached.
        scope.add(lambda: operation.end("cancelled"))
        return scope

    def _invoke_scoped(self, job: Job, index: int, done: Done, scope: Cancel, operation: TimedOperation) -> None:
        context = copy_context()
        def finish(outcome: Outcome) -> None:
            if not scope.cancelled:
                # End this protection with its observed outcome before its
                # cancellation callbacks release nested work and resources.
                operation.end(outcome.status.value)
                scope.stop()
                context.copy().run(done, outcome)
        if index >= len(self.s.mitigations):
            self._ai_worker(job, scope, finish)
            return
        name = self.s.mitigations[index]
        self.counts["entered_" + name] += 1
        self.emit("protection_entered", {"request": job.request_id, "protection": name, "position": index})
        def child(callback: Done = finish) -> None:
            if not scope.cancelled:
                nested = self._invoke(job, index+1, callback)
                scope.add(nested.stop)

        if name in ("deadline", "attempt-timeout"):
            allowance = (job.arrived + self.s.deadline - self.clock.now) if name == "deadline" else self.s.attempt_timeout
            if allowance <= 0:
                finish(Outcome(Status.TIMEOUT, "overall request budget expired"))
            else:
                self.clock.after(allowance, lambda: finish(Outcome(Status.TIMEOUT, name + " expired")))
                child()
        elif name == "retry":
            self._retry(job, scope, child, finish)
        elif name == "rate-limit":
            if self._rate(job.tenant):
                child()
            else:
                self.counts["rate_rejections"] += 1
                finish(Outcome(Status.OVERLOAD, "tenant rate allowance exhausted"))
        elif name == "backpressure":
            def feedback(outcome: Outcome) -> None:
                if outcome.status in (Status.OVERLOAD, Status.OPEN):
                    self.next_client[job.tenant] = max(self.next_client.get(job.tenant, 0), self.clock.now + 1.0)
                    self.counts["feedback_signals"] += 1
                finish(outcome)
            child(feedback)
        elif name in ("queue", "bulkhead"):
            key = "all" if name == "queue" else job.task
            capacity = self.s.workers if name == "queue" else max(1, self.s.workers // 2)
            waiting = self.s.queue_limit if name == "queue" else 0
            self._gate(name + ":" + key, capacity, waiting, scope, child, finish)
        elif name == "circuit-breaker":
            self._breaker(job, scope, child, finish)
        elif name == "degrade":
            def degrade(outcome: Outcome) -> None:
                if not outcome.successful and outcome.status != Status.PERMANENT:
                    finish(Outcome(Status.DEGRADED, "Generation unavailable. Stored guidance remains readable; no new grounded answer was produced."))
                else:
                    finish(outcome)
            child(degrade)
        elif name == "idempotency":
            identity = job.tenant + ":" + job.request_id
            if identity in self.cached:
                self.counts["duplicate_requests_suppressed"] += 1
                finish(self.cached[identity])
            elif identity in self.inflight_ids:
                self.counts["duplicate_requests_joined"] += 1
                self.inflight_ids[identity].append(finish)
            else:
                self.inflight_ids[identity] = [finish]
                def resolved(outcome: Outcome) -> None:
                    self.cached[identity] = outcome
                    for waiter in self.inflight_ids.pop(identity, []):
                        waiter(outcome)
                child(resolved)
                def abandoned() -> None:
                    if identity in self.inflight_ids:
                        waiters = self.inflight_ids.pop(identity)
                        for waiter in waiters:
                            waiter(Outcome(Status.TIMEOUT, "original operation was cancelled"))
                scope.add(abandoned)

    def _retry(self, job: Job, scope: Cancel, child: Callable[[Done], None], finish: Done) -> None:
        calls = 0
        # One random stream per request prevents identical client jitter and
        # prevents changing retries from changing the generated input workload.
        seed = int.from_bytes(hashlib.sha256(f"{self.s.seed}:{job.request_id}".encode()).digest()[:8], "big")
        rng = random.Random(seed)
        def attempt() -> None:
            nonlocal calls
            if scope.cancelled:
                return
            calls += 1
            if calls > 1:
                job.runner = (job.runner + 1) % self.s.runners
            child(received)
        def received(outcome: Outcome) -> None:
            retryable = outcome.status in (Status.TRANSIENT, Status.TIMEOUT, Status.OVERLOAD, Status.OPEN)
            if self.s.retry_policy == "all":
                retryable = not outcome.successful
            # --processing-guarantees governs only the supplied one-step storage
            # workflow. It must not silently switch this request protection off;
            # students choose retry, its attempt limit, and its policy directly.
            if not retryable or calls >= self.s.max_attempts:
                finish(outcome)
                return
            delay = min(2.0, .2 * (2 ** (calls-1))) if self.s.backoff == "exponential" else .2
            if self.s.jitter:
                delay = rng.uniform(.01, delay)
            self.counts["retries"] += 1
            self.emit("retry_scheduled", {"request": job.request_id, "delay": round(delay, 6), "attempt": calls+1})
            wait = self.telemetry.start("retry.backoff", {"delay": delay, "next_attempt": calls+1})
            scope.add(lambda: wait.end("cancelled"))
            def ready() -> None:
                wait.end("completed")
                attempt()
            self.clock.after(delay, ready)
        attempt()

    def _rate(self, tenant: str) -> bool:
        balance, updated = self.buckets.get(tenant, (self.s.rate_limit, self.clock.now))
        if self.s.rate_policy == "leaky-bucket":
            # A fixed drain interval, with no hidden extra waiting queue.
            if tenant in self.buckets and self.clock.now < updated:
                return False
            self.buckets[tenant] = (0.0, self.clock.now + 1/self.s.rate_limit)
            return True
        balance = min(self.s.rate_limit, balance + (self.clock.now-updated)*self.s.rate_limit)
        accepted = balance >= 1
        self.buckets[tenant] = (balance-1 if accepted else balance, self.clock.now)
        return accepted

    def _gate(self, key: str, capacity: int, waiting_limit: int, scope: Cancel,
              child: Callable[[Done], None], finish: Done) -> None:
        gate = self.gates.setdefault(key, Gate())
        held = False
        context = copy_context()
        wait: TimedOperation | None = None
        def pump() -> None:
            while gate.waiting and gate.active < capacity:
                token, start_call = gate.waiting.pop(0)
                if not token.cancelled:
                    start_call()
        def release() -> None:
            nonlocal held
            if held:
                held = False
                gate.active -= 1
                self.clock.after(0, pump)
            gate.waiting[:] = [(token, fn) for token, fn in gate.waiting if token is not scope]
            if wait is not None:
                wait.end("cancelled")
        def received(outcome: Outcome) -> None:
            release()
            finish(outcome)
        def start() -> None:
            nonlocal held
            if scope.cancelled:
                return
            if wait is not None:
                wait.end("completed")
            held = True
            gate.active += 1
            self.counts["peak_" + key] = max(self.counts["peak_" + key], gate.active)
            context.copy().run(child, received)
        scope.add(release)
        if gate.active < capacity:
            start()
        elif len(gate.waiting) < waiting_limit:
            wait = self.telemetry.start("queue.wait", {"pool": key})
            gate.waiting.append((scope, start))
            self.counts["peak_waiting"] = max(self.counts["peak_waiting"], len(gate.waiting))
            self.emit("queued", {"pool": key, "waiting": len(gate.waiting)})
        else:
            finish(Outcome(Status.OVERLOAD, key + " is full"))

    def _breaker(self, job: Job, scope: Cancel, child: Callable[[Done], None], finish: Done) -> None:
        runner = job.runner
        breaker = self.breakers.setdefault(runner, Breaker())
        if breaker.until > self.clock.now or breaker.probe:
            self.counts["breaker_refusals"] += 1
            finish(Outcome(Status.OPEN, "dependency circuit is open"))
            return
        probe = breaker.until > 0
        if probe:
            breaker.probe = True
            self.emit("breaker_half_open", {"runner": runner})
        def release_probe() -> None:
            breaker.probe = False
        scope.add(release_probe)
        def received(outcome: Outcome) -> None:
            release_probe()
            if outcome.successful:
                if breaker.until:
                    self.emit("breaker_closed", {"runner": runner})
                breaker.failures = 0
                breaker.until = 0
            elif outcome.status in (Status.TRANSIENT, Status.TIMEOUT):
                breaker.failures += 1
                if probe or breaker.failures >= self.s.breaker_threshold:
                    breaker.until = self.clock.now + self.s.breaker_cooldown
                    self.counts["breaker_openings"] += 1
                    self.emit("breaker_opened", {"runner": runner, "until": breaker.until})
            finish(outcome)
        child(received)

    def _ai_worker(self, job: Job, scope: Cancel, finish: Done) -> None:
        operation = self.telemetry.start("worker.attempt", {"attempt": job.attempts+1, "runner": job.runner})
        def finished(result: Outcome) -> None:
            operation.end(result.status.value)
            finish(result)
        with operation.activate():
            self._ai_worker_scoped(job, scope, finished, operation)

    def _ai_worker_scoped(self, job: Job, scope: Cancel, finish: Done, operation: TimedOperation) -> None:
        job.attempts += 1
        self.counts["transport_attempts"] += 1
        self.emit("ai_worker_attempt", {"request": job.request_id, "attempt": job.attempts, "runner": job.runner})
        runner = job.runner
        if self.fault_active("ai-worker-unavailable") and runner == self.s.runners-1:
            finish(Outcome(Status.TRANSIENT, "selected runner is stopped"))
            return
        if self.runner_active[runner] >= self.s.runner_capacity:
            self.counts["runner_rejections"] += 1
            finish(Outcome(Status.OVERLOAD, "selected runner has no free work slot"))
            return
        self.runner_active[runner] += 1
        self.counts["ai_worker_starts"] += 1
        self.counts["peak_ai_worker_active"] = max(self.counts["peak_ai_worker_active"], sum(self.runner_active))
        if not job.accepted:
            job.accepted = True
            self.counts["accepted_submissions"] += 1
        duration = job.service_seconds * (8 if self.fault_active("ai-worker-slow") else 1)
        if job.task == "summarize" and self.fault_active("slow-documents"):
            duration += 3
        computation = self.telemetry.start("ai_worker.compute", {"simulation": "fixed-response-fixture", "inference": "not performed"})
        released = False
        def release(outcome: str = "completed") -> None:
            nonlocal released
            if not released:
                self.runner_active[runner] -= 1
                released = True
                computation.end(outcome)
        def cancel() -> None:
            if self.s.cancel_remote and not released:
                self.counts["remote_cancellations"] += 1
                operation.end("cancelled")
                release("cancelled")
        scope.add(cancel)
        attempt = job.attempts
        def completed() -> None:
            if released:
                return
            release()
            self.counts["ai_worker_completions"] += 1
            if scope.cancelled:
                self.counts["late_ai_worker_completions"] += 1
                self.emit("late_ai_worker_completion", {"request": job.request_id})
                operation.end("late_completion")
                return
            if self.fault_active("lost-reply") and attempt == 1:
                self.counts["lost_ai_worker_replies"] += 1
                finish(Outcome(Status.TRANSIENT, "reply lost after AI worker computation"))
                return
            self._complete(job, finish)
        self.clock.after(duration, completed)

    def _complete(self, job: Job, finish: Done) -> None:
        self.emit("ai_worker_completed", {"request": job.request_id, "attempt": job.attempts})
        answers: dict[int, str] = {
            1: "Caption: distributed services exchange messages.",
            2: "Dear Professor, may I request an extension? Thank you for considering my request.",
            3: "bird,wetland", 4: "Summary: ownership, replication, and recovery require explicit policies.",
            5: "Prepared report: fictional analysis completed.", 6: "Study plan: room and tutor requested.",
            7: "Policy answer: consult the current department document.",
        }
        answer = answers[self.s.case.number]
        if self.s.case.number == 3:
            answer = "bird" if job.tenant == "alpha" else "wetland"
        value = answer if self.s.case.number == 3 else json.dumps({"version": job.sequence, "state": "COMPLETED", "answer": answer})
        base: Record = {"time": self.clock.now, "request_id": job.request_id,
                        "key": f"tenant:{job.tenant}:request:{job.request_id}", "value": value,
                        "session": f"{job.tenant}:{job.conversation}"}
        if self.s.case.number == 2:
            base["key"] = f"tenant:{job.tenant}:conversation:{job.conversation}:latest"
        if self.s.case.number == 3:
            # Both departments label the same four images, entering through
            # different nodes. A partition now creates real concurrent additions.
            base["key"] = f"shared:image:{job.sequence % 4}"
            base["writer"] = "n0" if job.tenant == "alpha" else "n2"
        if self.s.case.number == 7:
            base["pin"] = "n0" if job.tenant == "alpha" else "n2"
        if self.s.case.number in (5, 6):
            transaction = self._storage({**base, "op": "transaction",
                                          "key_b": f"tenant:{job.tenant}:charge:{job.request_id}", "value_b": "1"})
            self.emit("week06_transaction", {**transaction, "storage_key": base["key"]})
            if transaction.get("partial_effect"):
                self.counts["week06_partial_transactions"] += 1
            if not transaction.get("ok"):
                self.counts["week06_transaction_failures"] += 1
                finish(Outcome(Status.TRANSIENT, "Storage transaction: " + str(transaction.get("state"))))
                return
        # Exercise the actual processing plugin and the ordinary session-bearing
        # write/read path. Neither is advertised as a durable production workflow.
        run = self._storage({**base, "op": "run"})
        self.emit("week06_run", run)
        view = self._storage({**base, "op": "write"})
        # Name the record so evidence can be grouped by it (for example, which
        # photograph in case 3 received each acknowledged label).
        self.emit("week06_projection", {**view, "storage_key": base["key"]})
        self.counts["owner_" + str(view.get("owner"))] += 1
        if not run.get("ok"):
            self.counts["week06_run_failures"] += 1
        if not view.get("ok"):
            self.counts["week06_write_failures"] += 1
        if not view.get("matches_written_value"):
            self.counts["week06_view_mismatches"] += 1
        # Select from the shared base numbering, not job.sequence: case 1 spaces
        # its sequence numbers by 5, which would make every one of its
        # completions invalid instead of one base request in five.
        schema = 999 if self.fault_active("poison-event") and job.input_sequence % 5 == 0 else 1
        event = Event(job.request_id + ":completed", job.request_id, job.tenant, job.conversation,
                      job.sequence, self.clock.now, answer, schema=schema,
                      data={"reference": "classification catalog v1" if self.s.case.number == 3 else "", "submission": job.submission})
        self.messaging.commit(event, lambda: finish(Outcome(Status.SUCCESS, answer)))

    def _policy_change(self, version: int, withdraw: bool) -> None:
        event = Event(f"policy:{version}", f"policy:{version}", "alpha", "policy-catalog",
                      10000+version, self.clock.now, "" if withdraw else f"Policy reference version {version}",
                      kind="withdrawal" if withdraw else "policy-change")
        self.messaging.commit(event, lambda: None)

    def run(self) -> Record:
        try:
            self.emit("experiment_started", {"case": self.s.case.number, "seed": self.s.seed,
                                            "mitigation_order": list(self.s.mitigations),
                                            "simulation": "discrete event; no wall-clock performance claim"})
            for fault in self.s.faults:
                self.clock.at(fault.at, partial(self._fault, fault.name))
            self.clock.at(self.s.recover_at, self._recover)
            for i in range(self.s.requests):
                task = "summarize" if self.rng.random() < self.s.case.summary_fraction else "chat"
                tenant = "alpha" if self.rng.random() < .8 else "beta"
                if self.s.case.number == 3:
                    # Every consecutive group of eight base arrivals contains
                    # a real request from each department for each image.
                    # Consume the ordinary tenant draw above so the other
                    # random choices remain stable for reproducible runs.
                    tenant = "alpha" if (i // 4) % 2 == 0 else "beta"
                service = self.s.case.service_seconds * self.rng.uniform(.8, 1.2)
                self.clock.at(i/self.s.rate, partial(self._arrivals, i, task, tenant, service))
            if self.s.case.number == 7:
                for version, at in enumerate((2.0, 8.0, 18.0), start=1):
                    if at < self.s.duration:
                        self.clock.at(at, partial(self._policy_change, version, version == 3))
            self.clock.run()
            pending = sum(not job.terminal for job in self.jobs)
            result: Record = {
                "case": self.s.case.number, "title": self.s.case.title,
                "simulated_seconds": self.s.duration, "counts": dict(self.counts),
                "pending_requests": pending, "active_ai_worker_calls_at_stop": sum(self.runner_active),
                "tenant_counts": {tenant: dict(counts) for tenant, counts in self.tenant_counts.items()},
                "latency": self._latency(), "messaging": self.messaging.snapshot(),
                "week06": self.week6.call({"op": "status"}),
                "mitigation_order": list(self.s.mitigations),
                "fault_order": [fault.name for fault in sorted(self.s.faults, key=lambda f: f.at)],
            }
            if self.s.replay:
                result["replay"] = self.messaging.replay_memory()
            with (self.directory / "requests.jsonl").open("w", encoding="utf-8") as file:
                for row in self.outcomes:
                    file.write(json.dumps(row, sort_keys=True) + "\n")
            self._observations()
            self.emit("experiment_finished", {"pending_requests": pending})
            return result
        finally:
            self.messaging.close()
            self.week6.close()
            self.telemetry.close()

    def _observations(self) -> None:
        finished = {int(str(row["submission"])): row for row in self.outcomes}
        for job in self.jobs:
            events = [row for row in self.telemetry.events if row.get("submission") == job.submission]
            projections = [row for row in events if row.get("event") == "week06_projection"]
            transactions = [row for row in events if row.get("event") == "week06_transaction"]
            row: Record = {"request": job.request_id, "submission": job.submission, "tenant": job.tenant,
                           "conversation": job.conversation, "task": job.task, "arrived": job.arrived,
                           "status": "pending", "elapsed": round(self.clock.now-job.arrived, 6),
                           "attempts": job.attempts, "trace_id": self.request_spans[job.submission].trace_id,
                           "observation_end": self.clock.now, **finished.get(job.submission, {})}
            row["storage_key"] = projections[-1].get("storage_key") if projections else None
            row["write_acknowledged"] = projections[-1].get("ok") if projections else None
            row["read_matches_write"] = projections[-1].get("matches_written_value") if projections else None
            row["transaction_ok"] = transactions[-1].get("ok") if transactions else None
            row["partial_effect_seen"] = any(event.get("partial_effect") for event in transactions)
            self.telemetry.write("observations", row)

    def _latency(self) -> Record:
        ordered = sorted(self.latencies)
        def percentile(fraction: float) -> float:
            return round(ordered[min(len(ordered)-1, int((len(ordered)-1)*fraction))], 6) if ordered else 0.0
        return {"unit": "simulated seconds", "samples": len(ordered),
                "p50": percentile(.5), "p95": percentile(.95),
                "note": "Caller outcomes, including failures; pending work is reported separately."}
