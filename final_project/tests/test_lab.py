"""Behavioral checks: failures, data effects, policy order, and the public CLI.

These tests assert what students can observe, rather than the implementation's
private control flow. No model server, API key, network listener, or sleep is used.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast
import unittest

from final_project.lab.catalog import DEFAULT_MODES, select_case
from final_project.lab.cli import configuration, mode_choices, parser, schedules, validate
from final_project.lab.clock import Clock
from final_project.lab.domain import Callback, Event, Fault, Record, Settings
from final_project.lab.engine import Experiment
from week06.messaging_streaming import Plugin


def settings(number: int = 2) -> Settings:
    case = select_case(str(number))
    return Settings(case, {**DEFAULT_MODES, **case.defaults}, requests=12)


def experiment(s: Settings) -> Record:
    with TemporaryDirectory() as directory:
        return Experiment(s, Path(directory)).run()


def counts(result: Record) -> Record:
    return cast(Record, result["counts"])


def messaging(result: Record) -> Record:
    return cast(Record, result["messaging"])


def ignore(name: str, fields: Record) -> None:
    del name, fields


class ClientTests(unittest.TestCase):
    def test_all_seven_cases_complete_without_faults(self) -> None:
        for number in range(1, 8):
            with self.subTest(case=number):
                result = experiment(settings(number))
                self.assertEqual(counts(result)["completed"], counts(result)["offered"])
                self.assertEqual(result["pending_requests"], 0)

    def test_identical_inputs_are_reproducible(self) -> None:
        s = replace(settings(), faults=(Fault("ai-worker-slow", 1),),
                    mitigations=("deadline", "retry", "attempt-timeout"), jitter=True)
        self.assertEqual(experiment(s), experiment(s))

    def test_each_week06_mode_is_loaded_and_runs(self) -> None:
        for domain, choices in mode_choices().items():
            for choice in choices:
                with self.subTest(domain=domain, choice=choice):
                    s = settings(5 if domain == "atomic_commit" else 2)
                    result = experiment(replace(s, requests=3, modes={**s.modes, domain: choice}))
                    self.assertGreater(cast(int, cast(Record, result["week06"])["operations"]), 0)
                    self.assertEqual(result["pending_requests"], 0)

    def test_retry_and_timeout_order_changes_attempts(self) -> None:
        s = replace(settings(), faults=(Fault("ai-worker-slow", .1),), cancel_remote=True,
                    attempt_timeout=.4, duration=12, recover_at=9)
        repeated = experiment(replace(s, mitigations=("retry", "attempt-timeout")))
        whole = experiment(replace(s, mitigations=("attempt-timeout", "retry")))
        self.assertGreater(cast(int, counts(repeated)["transport_attempts"]),
                           cast(int, counts(whole)["transport_attempts"]))

    def test_idempotency_avoids_duplicate_paid_work_and_usage(self) -> None:
        s = settings(5)
        unprotected = experiment(s)
        protected = experiment(replace(s, mitigations=("idempotency",)))
        self.assertGreater(cast(int, messaging(unprotected)["duplicate_usage_charges"]), 0)
        self.assertEqual(messaging(protected)["duplicate_usage_charges"], 0)
        self.assertEqual(counts(protected)["ai_worker_starts"], 12)
        self.assertEqual(counts(protected)["completed"], counts(protected)["offered"])

    def test_outbox_preserves_events_during_broker_outage(self) -> None:
        s = replace(settings(), messaging="STREAM", event_uses=("usage",),
                    faults=(Fault("broker-outage", .1),))
        lost = experiment(s)
        saved = experiment(replace(s, outbox=True))
        self.assertLess(cast(int, messaging(lost)["usage_charges"]), 12)
        self.assertEqual(messaging(saved)["usage_charges"], 12)
        self.assertEqual(messaging(saved)["outbox_pending"], 0)

    def test_request_transport_really_controls_when_work_runs(self) -> None:
        s = replace(settings(), messaging="QUEUE", messaging_use="requests", event_uses=(),
                    faults=(Fault("broker-outage", .1),))
        failed = experiment(s)
        recovered = experiment(replace(s, outbox=True))
        self.assertGreater(cast(int, counts(failed)["dependency-error"]), 0)
        self.assertEqual(counts(recovered)["completed"], 12)
        self.assertEqual(messaging(recovered)["retained_events"], 0)
        self.assertEqual(messaging(recovered)["stored_results"], 12)

    def test_request_only_outbox_does_not_republish_completion_events(self) -> None:
        s = replace(settings(), messaging="STREAM", messaging_use="requests", outbox=True,
                    event_uses=("usage",))
        result = experiment(s)
        self.assertEqual(messaging(result)["usage_charges"], 12)
        self.assertEqual(messaging(result)["retained_events"], 12)

    def test_repeated_buyers_get_responses_when_work_messages_are_deduplicated(self) -> None:
        # The workload offers nine purchases and one repeated submission of the
        # first purchase. The broker also creates duplicate copies of messages.
        # Separate caller submissions must be delivered, but duplicate copies of
        # one submission must not start work twice or create another charge.
        s = replace(settings(5), requests=9, messaging_use="requests", event_uses=("usage",),
                    faults=(Fault("duplicate-events", .1),), duration=12, recover_at=8,
                    runners=4, runner_capacity=2, outbox=True, inbox=True,
                    mitigations=("idempotency",))
        for transport in ("QUEUE", "STREAM"):
            with self.subTest(transport=transport):
                result = experiment(replace(s, messaging=transport))
                self.assertEqual(counts(result)["offered"], 10)
                self.assertEqual(counts(result)["completed"], 10)
                self.assertEqual(result["pending_requests"], 0)
                self.assertEqual(counts(result)["ai_worker_starts"], 9)
                self.assertEqual(messaging(result)["stored_results"], 9)
                self.assertEqual(messaging(result)["usage_charges"], 9)
                self.assertEqual(messaging(result)["duplicate_usage_charges"], 0)
                self.assertGreater(cast(int, cast(Record, messaging(result)["counters"])
                                        ["duplicates_suppressed"]), 0)

    def test_surge_increases_offered_demand_and_can_overload_worker(self) -> None:
        # Incoming demand and work actually accepted by a worker are different.
        base = replace(settings(), runners=1, runner_capacity=1, event_uses=())
        normal = counts(experiment(base))
        surge = counts(experiment(replace(base, faults=(Fault("surge", .1),))))
        self.assertEqual(normal["offered"], 12)
        self.assertEqual(surge["offered"], 34)
        self.assertGreater(cast(int, surge["runner_rejections"]), 0)
        self.assertLess(cast(int, surge["ai_worker_starts"]), cast(int, surge["offered"]))

    def test_state_needs_more_than_saved_offsets_after_reader_loss(self) -> None:
        s = replace(settings(), messaging="STREAM", event_uses=("usage",),
                    faults=(Fault("consumer-loss", 2),), requests=18, inbox=True)
        lost = experiment(replace(s, state_recovery="none"))
        restored = experiment(replace(s, state_recovery="changelog"))
        external = experiment(replace(s, state_location="external", state_recovery="none"))
        self.assertLess(cast(int, messaging(lost)["usage_charges"]), 18)
        self.assertEqual(messaging(restored)["usage_charges"], 18)
        self.assertEqual(messaging(external)["usage_charges"], 18)

    def test_poison_event_blocks_partition_until_quarantined(self) -> None:
        s = replace(settings(), messaging="STREAM", event_uses=("usage",), partitions=1,
                    faults=(Fault("poison-event", .1),))
        stuck = experiment(s)
        isolated = experiment(replace(s, dead_letter=True))
        self.assertGreater(cast(int, messaging(isolated)["usage_charges"]),
                           cast(int, messaging(stuck)["usage_charges"]))
        self.assertGreater(cast(int, cast(Record, messaging(isolated)["counters"])["quarantined"]), 0)

    def test_replay_does_not_create_more_ai_work_or_charges(self) -> None:
        s = replace(settings(5), messaging="STREAM", messaging_use="both", outbox=True,
                    inbox=True, mitigations=("idempotency",), replay=True)
        result = experiment(s)
        self.assertEqual(counts(result)["ai_worker_starts"], 12)
        self.assertEqual(cast(Record, result["replay"])["new_requests"], 0)
        self.assertEqual(messaging(result)["duplicate_usage_charges"], 0)

    def test_pending_is_not_reported_as_completed(self) -> None:
        s = replace(settings(), messaging="QUEUE", messaging_use="requests", event_uses=(),
                    duration=5, recover_at=4.9, faults=(Fault("consumer-loss", .1),))
        result = experiment(s)
        self.assertGreater(cast(int, result["pending_requests"]), 0)
        self.assertLess(cast(int, counts(result).get("completed", 0)), 12)

    def test_split_heals_real_reference_crdt_labels(self) -> None:
        s = settings(3)
        s = replace(s, requests=60, faults=(Fault("network-split", 1),),
                    modes={**s.modes, "conflicts": "OP_CRDT"})
        result = experiment(s)
        shared = cast(Record, cast(Record, result["week06"])["shared_labels"])
        self.assertEqual(shared["n0"], shared["n1"])
        self.assertEqual(shared["n0"], shared["n2"])
        self.assertTrue(all(value == "bird,wetland" for value in cast(Record, shared["n0"]).values()))

    def test_case_three_starts_with_replacement_that_loses_a_label(self) -> None:
        # The central decision is left to the student: the starting
        # configuration replaces values, so one department's label is lost.
        self.assertEqual(settings(3).modes["conflicts"], "APP_RECONCILE")
        with TemporaryDirectory() as directory:
            result = Experiment(replace(settings(3), requests=60), Path(directory)).run()
            rows = (Path(directory) / "observations.jsonl").read_text().splitlines()
        shared = cast(Record, cast(Record, result["week06"])["shared_labels"])
        self.assertTrue(any(value != "bird,wetland" for value in cast(Record, shared["n0"]).values()))
        # Evidence names each submission's record so acknowledged labels can be
        # reconciled per photograph.
        self.assertIn('"storage_key": "shared:image:', rows[0])

    def test_late_events_reorder_messages_with_spaced_sequence_numbers(self) -> None:
        # Case 1 numbers requests 0, 5, 10, ... (other cases 0, 3, 6, ...);
        # selection must still delay only every third message so that later
        # messages overtake it.
        s = replace(settings(1), messaging="STREAM", event_uses=("metrics",), window_size=2,
                    window_advance=2, faults=(Fault("late-events", .05),), duration=20, recover_at=15)
        broker = cast(Record, messaging(experiment(s))["counters"])
        delayed, published = cast(int, broker["delayed_publications"]), cast(int, broker["published"])
        self.assertEqual(delayed, published // 3)
        self.assertGreater(cast(int, broker.get("window_revisions", 0))
                           + cast(int, broker.get("late_window_updates_dropped", 0)), 0)

    def test_poison_event_selects_one_base_request_in_five_in_every_case(self) -> None:
        # Case 1 spaces its sequence numbers by 5; that must not make every one
        # of its completions invalid. Requests 0, 5, and 10 of 12 are selected.
        for number in (1, 2):
            with self.subTest(case=number):
                s = replace(settings(number), messaging="STREAM", event_uses=("archive",),
                            dead_letter=True, faults=(Fault("poison-event", .05),))
                broker = cast(Record, messaging(experiment(s))["counters"])
                self.assertEqual(broker["quarantined"], 3)

    def test_delayed_counter_counts_only_messages_that_arrived_late(self) -> None:
        # Late messages overlap a broker outage: delayed attempts that reach the
        # down broker are refused and retried without delay, so they are counted
        # separately rather than as late arrivals.
        s = replace(settings(1), messaging="STREAM", event_uses=("archive",), outbox=True,
                    faults=(Fault("late-events", .05), Fault("broker-outage", 1)), duration=30, recover_at=20)
        with TemporaryDirectory() as directory:
            result = Experiment(s, Path(directory)).run()
            rows = [line for line in (Path(directory) / "events.jsonl").read_text().splitlines()
                    if '"event": "event_published"' in line and '"arrival_delay": 8.0' in line]
        broker = cast(Record, messaging(result)["counters"])
        self.assertEqual(broker.get("delayed_publications", 0), len(rows))
        self.assertGreater(cast(int, broker["delayed_attempts_not_stored"]), 0)

    def test_processing_guarantee_does_not_switch_off_request_retry(self) -> None:
        s = settings(1)
        self.assertEqual(s.modes["processing_guarantees"], "AT_MOST_ONCE")
        result = counts(experiment(replace(s, mitigations=("retry",),
                                           faults=(Fault("ai-worker-unavailable", .1),))))
        self.assertGreater(cast(int, result["retries"]), 0)
        self.assertEqual(result["completed"], result["offered"])

    def test_deadline_expires_while_work_waits_in_broker(self) -> None:
        s = replace(settings(), messaging="QUEUE", messaging_use="requests", event_uses=(),
                    mitigations=("deadline",), deadline=1,
                    faults=(Fault("consumer-loss", .1),))
        result = experiment(s)
        self.assertEqual(counts(result).get("timed-out"), 12)
        self.assertEqual(counts(result).get("ai_worker_starts", 0), 0)
        self.assertEqual(cast(Record, result["latency"])["p95"], 1)
        self.assertEqual(result["pending_requests"], 0)

    def test_fault_matrix_contains_every_required_schedule_once(self) -> None:
        plans = schedules(("surge", "ai-worker-slow", "ai-worker-unavailable"), 5)
        self.assertEqual(len(plans), 16)
        self.assertEqual(len(set(plans)), 16)
        self.assertEqual([sum(len(plan) == i for plan in plans) for i in range(4)], [1, 3, 6, 6])

    def test_saved_fault_names_select_the_same_conditions_without_duplicates(self) -> None:
        # A compatible spelling cannot bypass the requirement to select three
        # different problems.
        for saved, current in (("slow-model", "ai-worker-slow"),
                               ("model-loss", "ai-worker-unavailable")):
            with self.subTest(fault=current):
                old = configuration(parser().parse_args([
                    "run", "--use-case", "2", "--fault", saved + "@5s"]))
                new = configuration(parser().parse_args([
                    "run", "--use-case", "2", "--fault", current + "@5s"]))
                self.assertEqual(old, new)
                self.assertEqual(old.faults, (Fault(current, 5),))
                with self.assertRaises(ValueError):
                    configuration(parser().parse_args([
                        "run", "--use-case", "2", "--fault", saved + "@5s",
                        "--fault", current + "@10s"]))
                with self.assertRaises(ValueError):
                    schedules((saved, current, "surge"), 5)
        args = parser().parse_args(["matrix", "--use-case", "2", "--problems",
                                    "slow-model", "model-loss", "surge"])
        self.assertEqual(args.problems, ["ai-worker-slow", "ai-worker-unavailable", "surge"])

    def test_unavailable_ai_worker_refuses_work_while_other_workers_continue(self) -> None:
        baseline = counts(experiment(settings()))
        failed = counts(experiment(replace(settings(), faults=(Fault("ai-worker-unavailable", .1),))))
        self.assertGreater(cast(int, failed["dependency-error"]), 0)
        self.assertGreater(cast(int, failed["completed"]), 0)
        self.assertLess(cast(int, failed["completed"]), cast(int, baseline["completed"]))

    def test_cli_student_can_disable_event_activities(self) -> None:
        args = parser().parse_args(["run", "--use-case", "4", "--messaging-streaming", "QUEUE",
                                    "--messaging-use", "requests", "--event-use", "none"])
        self.assertEqual(configuration(args).event_uses, ())

    def test_cli_rejects_impossible_or_ambiguous_configurations(self) -> None:
        for s in (replace(settings(), rate=float("nan")),
                  replace(settings(), outbox=True),
                  replace(settings(), messaging="QUEUE"),
                  replace(settings(), messaging="STREAM", messaging_use="both", compaction=True),
                  replace(settings(), faults=(Fault("surge", 26),)),
                  replace(settings(), mitigations=("retry", "retry"))):
            with self.subTest(settings=s), self.assertRaises(ValueError):
                validate(s)


class MessagingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.clock = Clock(10, ignore)
        self.active: set[str] = set()
        self.plugins: list[Plugin] = []

    def tearDown(self) -> None:
        for plugin in self.plugins:
            plugin.close()
        self.directory.cleanup()

    def plugin(self, s: Settings) -> Plugin:
        path = Path(self.directory.name) / f"{len(self.plugins)}.sqlite3"
        plugin = Plugin(s, self.clock, path, self.active.__contains__, ignore)
        self.plugins.append(plugin)
        return plugin

    @staticmethod
    def event(identity: str = "e", kind: str = "custom-work") -> Event:
        return Event(identity, identity, "alpha", "c", 1, 0, "custom payload", kind=kind)

    def test_plugin_accepts_arbitrary_client_handler_without_ai_dependencies(self) -> None:
        plugin = self.plugin(replace(settings(), messaging="QUEUE", event_uses=()))
        received: list[str] = []
        def handle(event: Event, acknowledge: Callback) -> None:
            received.append(event.text)
            acknowledge()
        plugin.register("custom-service", "custom-work", handle)
        plugin.send(self.event(), lambda ok: self.assertTrue(ok))
        self.clock.run()
        self.assertEqual(received, ["custom payload"])
        self.assertEqual(plugin.snapshot()["retained_events"], 0)

    def test_stream_has_independent_groups_and_retained_history(self) -> None:
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=()))
        received: list[str] = []
        def handle(event: Event, acknowledge: Callback) -> None:
            received.append(event.event_id)
            acknowledge()
        plugin.register("search-index", "custom-work", handle)
        plugin.register("audit", "custom-work", handle)
        plugin.send(self.event(), lambda ok: None)
        self.clock.run()
        self.assertEqual(received, ["e", "e"])
        self.assertEqual(plugin.snapshot()["retained_events"], 1)

    def test_inbox_protects_processing_from_duplicate_delivery(self) -> None:
        self.active.add("duplicate-events")
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=("usage",), inbox=True))
        plugin.send(self.event(kind="answer"), lambda ok: None)
        self.clock.run()
        self.assertEqual(plugin.snapshot()["usage_charges"], 1)
        self.assertEqual(plugin.snapshot()["retained_events"], 2)

    def test_archive_records_repeated_delivery_unless_inbox_suppresses_it(self) -> None:
        self.active.add("duplicate-events")
        for inbox, expected in ((False, ["e", "e#delivery-2"]), (True, ["e"])):
            with self.subTest(inbox=inbox):
                self.clock = Clock(10, ignore)  # A fresh simulated timeline per subtest.
                plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=("archive",), inbox=inbox))
                plugin.send(self.event(kind="answer"), lambda ok: None)
                self.clock.run()
                archive = cast(Record, cast(Record, plugin.snapshot()["state"])["archive"])
                self.assertEqual(sorted(archive), expected)

    def test_late_events_delay_every_third_publication(self) -> None:
        self.active.add("late-events")
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=(), partitions=1))
        for index in range(6):
            # Equal sequence numbers: selection must not depend on them.
            plugin.send(self.event(f"e{index}", "answer"), lambda ok: None)
        self.clock.run()
        appended = [row[0] for row in plugin.rows("SELECT appended FROM events ORDER BY offset")]
        self.assertEqual(cast(Record, plugin.snapshot()["counters"])["delayed_publications"], 2)
        self.assertEqual(appended, [0, 0, 0, 0, 8, 8])

    def test_recovered_watermark_keeps_old_windows_closed(self) -> None:
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=("metrics",),
                                     partitions=1, window_size=2, window_advance=2,
                                     allowed_lateness=1, state_recovery="changelog"))
        plugin.send(replace(self.event("new", "answer"), occurred=8), lambda ok: None)
        self.clock.after(1, plugin.reader_crash)
        self.clock.after(2, plugin.reader_recover)
        self.clock.after(3, lambda: plugin.send(self.event("late", "answer"), lambda ok: None))
        self.clock.run()
        self.assertEqual(cast(Record, plugin.snapshot()["counters"])["late_window_updates_dropped"], 1)

    def test_expired_retention_cannot_rebuild_history(self) -> None:
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=(), retention=1))
        plugin.send(self.event(kind="answer"), lambda ok: None)
        self.clock.run()
        self.assertFalse(plugin.replay_memory()["source_complete"])
        self.assertEqual(plugin.replay_memory()["records"], 0)

    def test_all_acks_refuses_when_in_sync_set_is_too_small(self) -> None:
        self.active.add("replica-lag")
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=()))
        confirmations: list[bool] = []
        plugin.send(self.event(), confirmations.append)
        self.clock.run()
        self.assertEqual(confirmations, [False])
        self.assertEqual(plugin.snapshot()["retained_events"], 0)

    def test_zero_acks_can_report_acceptance_without_storing_message(self) -> None:
        self.active.add("broker-outage")
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=(), producer_acks="0"))
        confirmations: list[bool] = []
        plugin.send(self.event(), confirmations.append)
        self.clock.run()
        self.assertEqual(confirmations, [True])
        self.assertEqual(plugin.snapshot()["retained_events"], 0)

    def test_late_events_can_revise_event_time_window(self) -> None:
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=("metrics",),
                                     partitions=1, window_size=2, window_advance=2, allowed_lateness=5))
        first = replace(self.event("new", "answer"), occurred=3)
        late = replace(self.event("late", "answer"), occurred=.5)
        plugin.send(first, lambda ok: None)
        self.clock.after(.5, lambda: plugin.send(late, lambda ok: None))
        self.clock.run()
        self.assertEqual(cast(Record, plugin.snapshot()["counters"])["window_revisions"], 1)

    def test_compacted_tombstone_survives_replay(self) -> None:
        plugin = self.plugin(replace(settings(), messaging="STREAM", event_uses=("knowledge",), compaction=True))
        plugin.send(self.event("before", "policy-change"), lambda ok: None)
        tombstone = replace(self.event("delete", "withdrawal"), sequence=2, text="")
        self.clock.after(1, lambda: plugin.send(tombstone, lambda ok: None))
        self.clock.run()
        plugin.replay_memory()
        self.assertEqual(plugin.snapshot()["retained_events"], 1)
        self.assertIn('"deleted": true', str(plugin.rows("SELECT value FROM state WHERE reader='replay-memory'")))


if __name__ == "__main__":
    unittest.main()
