"""Behavioral checks for evidence students rely on, including async context."""
from __future__ import annotations

from dataclasses import asdict, replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast
import unittest
from unittest.mock import patch

from final_project.lab.catalog import DEFAULT_MODES, select_case
from final_project.lab.domain import Fault, Record, Settings
from final_project.lab.engine import Experiment
from final_project.lab.investigate import observe, read_rows, sample, slo, trace_report


def run(directory: Path, s: Settings) -> Record:
    (directory / "config.json").write_text(json.dumps(asdict(s)))
    result = Experiment(s, directory).run()
    (directory / "summary.json").write_text(json.dumps(result))
    return result


def settings(number: int = 2) -> Settings:
    case = select_case(str(number))
    return Settings(case, {**DEFAULT_MODES, **case.defaults}, requests=12, duration=12, recover_at=9)


class ObservabilityTests(unittest.TestCase):
    def test_direct_result_without_activities_has_no_reader_delay_or_loss(self) -> None:
        """Reader faults affect selected readers, not an absent result path."""
        observed: list[list[tuple[object, object, object]]] = []
        for faults in ((), (Fault("consumer-slow", .001),), (Fault("consumer-loss", .001),)):
            with self.subTest(faults=faults), TemporaryDirectory() as temporary:
                directory = Path(temporary)
                result = run(directory, replace(settings(), messaging="DIRECT", event_uses=(), faults=faults))
                rows = read_rows(directory, "observations")
                observed.append([(row["request"], row["status"], row["elapsed"]) for row in rows])
                counters = cast(Record, cast(Record, result["messaging"])["counters"])
                self.assertEqual(counters.get("direct_updates_lost", 0), 0)
                self.assertFalse(any(row["name"] == "messaging.direct_wait"
                                     for row in read_rows(directory, "spans")))
        self.assertEqual(observed[0], observed[1])
        self.assertEqual(observed[0], observed[2])

        # A selected activity really can be slowed; the fix must not suppress
        # a reader fault when there is actual result processing to perform.
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            run(directory, replace(settings(), messaging="DIRECT", event_uses=("archive",),
                                   faults=(Fault("consumer-slow", .001),)))
            rows = read_rows(directory, "observations")
            self.assertTrue(all(cast(float, row["elapsed"]) > 2.0 for row in rows))

    def test_complete_context_and_linked_background_work_without_metrics_reader(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            run(directory, replace(settings(), messaging="STREAM", messaging_use="both", event_uses=("archive",),
                                   outbox=True, inbox=True, mitigations=("deadline", "queue", "retry"),
                                   faults=(Fault("broker-outage", 1),), deadline=11))
            spans = read_rows(directory, "spans")
            events = read_rows(directory, "events")
            offered = read_rows(directory, "observations")
            self.assertEqual(len(offered), 12)
            self.assertEqual(len({row["trace_id"] for row in offered}), 12)
            identifiers = {(row["trace_id"], row["span_id"]) for row in spans}
            linked = 0
            for span in spans:
                self.assertGreaterEqual(cast(float, span["elapsed"]), 0)
                if span["parent_span_id"]:
                    self.assertIn((span["trace_id"], span["parent_span_id"]), identifiers)
                for link in cast(list[Record], span["links"]):
                    linked += 1
                    self.assertIn((link["trace_id"], link["span_id"]), identifiers)
            self.assertGreater(linked, 20)
            indexed = {row["submission"]: row for row in offered}
            for event in events:
                if "submission" in event:
                    original = indexed[event["submission"]]
                    self.assertEqual(event["request"], original["request"])
                    self.assertEqual(event["tenant"], original["tenant"])
                if event["event"] in ("week06_projection", "event_processed"):
                    self.assertIn("submission", event)
                    self.assertTrue(event["trace_id"])
            sdk = read_rows(directory, "otel_spans")
            self.assertEqual(len(sdk), len(spans))
            self.assertIn("messaging.publish", trace_report(directory, "case-2-0006-0", None, None))
            for signal in ("events", "spans", "observations"):
                for row in read_rows(directory, signal):
                    self.assertFalse({"prompt", "answer", "text", "observed", "value"} & row.keys())
            health = json.loads((directory / "telemetry_health.json").read_text())
            self.assertEqual(health["rows_written"]["events"], len(events))

    def test_full_export_is_independent_of_environment_sampling_and_tracks_replay(self) -> None:
        with TemporaryDirectory() as temporary, patch.dict("os.environ", {"OTEL_TRACES_SAMPLER": "always_off"}):
            directory = Path(temporary)
            run(directory, replace(settings(), messaging="STREAM", event_uses=("archive",), replay=True))
            spans = read_rows(directory, "spans")
            self.assertEqual(len(spans), len(read_rows(directory, "otel_spans")))
            replay = [row for row in spans if row["name"] == "messaging.replay_record"]
            self.assertTrue(replay)
            self.assertTrue(all(row["links"] for row in replay))

    def test_zero_acknowledgments_do_not_claim_confirmed_storage(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            run(directory, replace(settings(), messaging="STREAM", producer_acks="0",
                                   faults=(Fault("broker-outage", .1),)))
            publications = [row for row in read_rows(directory, "spans") if row["name"] == "messaging.publish"]
            self.assertTrue(publications)
            self.assertTrue(all("confirmed" not in row and row["producer_acks"] == "0" for row in publications))
            self.assertTrue(any(row["event"] == "publication_lost" for row in read_rows(directory, "events")))

    def test_queue_context_is_not_borrowed_from_previous_request(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            run(directory, replace(settings(), workers=1, rate=20, mitigations=("queue",)))
            spans = read_rows(directory, "spans")
            self.assertTrue(any(row["name"] == "queue.wait" and cast(float, row["elapsed"]) > 0 for row in spans))
            ids = {row["span_id"]: row for row in spans}
            for row in spans:
                if row["parent_span_id"]:
                    self.assertEqual(row.get("submission"), ids[row["parent_span_id"]].get("submission"))
            for row in read_rows(directory, "events"):
                if row["event"] == "ai_worker_attempt":
                    self.assertEqual(row["request"], ids[row["span_id"]]["request"])

    def test_slo_separates_duplicate_submissions_and_duplicate_charges(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            run(directory, replace(settings(5), messaging="STREAM", event_uses=("usage",),
                                   mitigations=("idempotency",), faults=(Fault("duplicate-events", .1),)))
            rows = read_rows(directory, "observations")
            self.assertEqual(len(rows), 14)
            self.assertEqual(len({row["trace_id"] for row in rows}), 14)
            response = slo(directory, 10, 95, "request", "fresh", [], 5)
            business = slo(directory, 10, 95, "request", "fresh", ["transaction", "single-charge"], 5)
            self.assertEqual(cast(Record, response["overall"])["eligible"], 12)
            self.assertEqual(cast(Record, response["overall"])["good"], 12)
            self.assertGreater(cast(int, cast(Record, business["overall"])["bad"]), 0)

    def test_slo_rejects_a_repeated_archive_record(self) -> None:
        for inbox in (False, True):
            with self.subTest(inbox=inbox), TemporaryDirectory() as temporary:
                directory = Path(temporary)
                run(directory, replace(settings(), messaging="STREAM", event_uses=("archive",), inbox=inbox,
                                       faults=(Fault("duplicate-events", .1),)))
                overall = cast(Record, slo(directory, 10, 95, "request", "fresh", ["archive"], 5)["overall"])
                reasons = [reason for row in cast(list[Record], slo(directory, 10, 95, "request", "fresh",
                           ["archive"], 5)["assessments"]) for reason in cast(list[str], row["reasons"])]
                if inbox:
                    self.assertEqual(overall["bad"], 0)
                else:
                    self.assertGreater(cast(int, overall["bad"]), 0)
                    self.assertIn("archive has a repeated record for one event", reasons)

    def test_pending_is_unknown_until_its_budget_has_expired(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            run(directory, replace(settings(4), requests=3, duration=2, recover_at=1.9,
                                   messaging="STREAM", messaging_use="requests", outbox=True,
                                   faults=(Fault("broker-outage", .01),)))
            long = cast(Record, slo(directory, 20, 95, "submission", "fresh", [], 1)["overall"])
            short = cast(Record, slo(directory, .01, 95, "submission", "fresh", [], 1)["overall"])
            self.assertEqual(long["eligible"], 3)
            self.assertGreater(cast(int, long["unknown"]), 0)
            self.assertEqual(short["unknown"], 0)
            self.assertEqual(short["bad"], 3)
            self.assertTrue(any(row["status"] == "incomplete" for row in read_rows(directory, "spans")))

    def test_queries_and_offline_sampling_preserve_whole_workflows(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "full"
            directory.mkdir()
            run(directory, replace(settings(), messaging="STREAM", event_uses=(), mitigations=("attempt-timeout",), attempt_timeout=.25))
            query = observe(directory, "observations", ["tenant=alpha", "status!=completed"], ["task"], False, 20)
            expected = [row for row in read_rows(directory, "observations") if row["tenant"] == "alpha" and row["status"] != "completed"]
            self.assertEqual(query["matched"], len(expected))
            with self.assertRaises(ValueError):
                observe(directory, "observations", ["tennat=alpha"], [], False, 20)
            sample(directory, root / "sample", .2, "tail")
            retained = read_rows(root / "sample", "spans")
            ids = {(row["trace_id"], row["span_id"]) for row in retained}
            for row in retained:
                for link in cast(list[Record], row["links"]):
                    self.assertIn((link["trace_id"], link["span_id"]), ids)
                self.assertGreaterEqual(cast(float, row["sample_weight"]), 1)
            self.assertTrue((directory / "telemetry_health.json").exists())


if __name__ == "__main__":
    unittest.main()
