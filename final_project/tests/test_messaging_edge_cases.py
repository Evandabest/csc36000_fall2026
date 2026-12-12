"""Messaging identity, delivery and retry regressions."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast
import unittest

from final_project.lab.clock import Clock
from final_project.lab.domain import Event, Record
from final_project.lab.investigate import slo
from final_project.tests.test_lab import ignore, settings
from week06.messaging_streaming import Plugin


class MessagingIdentityTests(unittest.TestCase):
    def test_outbox_retries_do_not_count_as_distinct_late_messages(self) -> None:
        with TemporaryDirectory() as temporary:
            active = {"broker-outage", "late-events"}
            clock = Clock(12, ignore)
            plugin = Plugin(replace(settings(), messaging="STREAM", event_uses=(), outbox=True),
                            clock, Path(temporary) / "db", active.__contains__, ignore)
            try:
                event = Event("first", "first", "a", "c", 0, 0, "answer")
                plugin.send(event, lambda ok: None)
                clock.at(2, lambda: active.remove("broker-outage"))
                clock.run()
                records = plugin.rows("SELECT appended FROM events")
                self.assertEqual(len(records), 1)
                self.assertLess(float(str(records[0][0])), 2.3)
                self.assertEqual(plugin.late_candidates, 1)
                self.assertEqual(plugin.counts["delayed_publications"], 0)
                self.assertEqual(plugin.pending(), 0)
            finally:
                plugin.close()

    def test_outage_retries_and_duplicates_preserve_each_third_selection(self) -> None:
        with TemporaryDirectory() as temporary:
            active = {"broker-outage", "late-events", "duplicate-events"}
            clock = Clock(12, ignore)
            plugin = Plugin(replace(settings(), messaging="STREAM", event_uses=(), outbox=True, partitions=1),
                            clock, Path(temporary) / "db", active.__contains__, ignore)
            try:
                for identity in ("one", "two", "three", "four"):
                    plugin.send(Event(identity, identity, "a", "c", 0, 0, "answer"), lambda ok: None)
                clock.at(2, lambda: active.remove("broker-outage"))
                clock.run()
                arrivals = [(Plugin.decode(str(body)).event_id, float(str(when))) for body, when in
                            plugin.rows("SELECT body,appended FROM events ORDER BY offset")]
                self.assertEqual(plugin.late_candidates, 4)
                self.assertEqual(plugin.counts["delayed_publications"], 1)
                self.assertEqual(len(arrivals), 8)
                self.assertTrue(all(2 <= when < 2.3 for name, when in arrivals if name != "three"))
                self.assertTrue(all(8 <= when < 8.3 for name, when in arrivals if name == "three"))
                self.assertEqual(plugin.pending(), 0)
            finally:
                plugin.close()

    def test_refused_delayed_attempt_is_not_delayed_again(self) -> None:
        with TemporaryDirectory() as temporary:
            active = {"broker-outage", "late-events"}
            clock = Clock(12, ignore)
            plugin = Plugin(replace(settings(), messaging="STREAM", event_uses=(), outbox=True),
                            clock, Path(temporary) / "db", active.__contains__, ignore)
            try:
                for identity in ("one", "two", "three"):
                    plugin.send(Event(identity, identity, "a", "c", 0, 0, "answer"), lambda ok: None)
                # The selected third message first arrives at the still-failed
                # broker at t=8.1. Its next retry should not wait another 8s.
                clock.at(9, lambda: active.remove("broker-outage"))
                clock.run()
                arrivals = {Plugin.decode(str(body)).event_id: float(str(when)) for body, when in
                            plugin.rows("SELECT body,appended FROM events")}
                self.assertEqual(len(arrivals), 3)
                self.assertLess(arrivals["three"], 9.3)
                self.assertEqual(plugin.late_candidates, 3)
                # "three" was selected and delayed, but the broker refused that
                # attempt, so it did not arrive late; the counters say so.
                self.assertEqual(plugin.counts["delayed_publications"], 0)
                self.assertEqual(plugin.counts["delayed_attempts_not_stored"], 1)
                self.assertEqual(plugin.pending(), 0)
            finally:
                plugin.close()

    def test_literal_delivery_suffix_and_reserved_prefix_do_not_collide(self) -> None:
        for inbox in (False, True):
            with self.subTest(inbox=inbox), TemporaryDirectory() as temporary:
                active = {"duplicate-events"}
                clock = Clock(10, ignore)
                plugin = Plugin(replace(settings(), messaging="STREAM", event_uses=("archive", "notifications"),
                                        inbox=inbox, state_recovery="changelog"),
                                clock, Path(temporary) / "db", active.__contains__, ignore)
                try:
                    identities = ("e", "e#delivery-2", "__delivery_v1__:repeat:65:2", "café")
                    for identity in identities:
                        plugin.send(Event(identity, identity, "a", "c", 0, 0, "answer"), lambda ok: None)
                    clock.run()
                    for reader in ("archive", "notifications"):
                        state = cast(Record, cast(Record, plugin.snapshot()["state"])[reader])
                        actual = [Plugin.decode(str(value)).event_id for value in state.values()]
                        for identity in identities:
                            self.assertEqual(actual.count(identity), 1 if inbox else 2)
                        self.assertEqual(len(state), len(identities) * (1 if inbox else 2))
                        self.assertIn("e#delivery-2", state)
                finally:
                    plugin.close()

    def test_slo_checks_envelope_identity_in_legacy_and_current_evidence(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            request = "r"
            event = Event(request + ":completed", request, "a", "c", 0, 0, "answer")
            other = replace(event, event_id=event.event_id + "#delivery-2")
            observation = {"request": request, "submission": request, "tenant": "a", "conversation": "c",
                           "arrived": 0, "finished": 1, "observation_end": 10, "status": "completed"}
            receipt = {"request": request, "event": "event_processed", "reader": "archive", "time": 1}
            (directory / "observations.jsonl").write_text(json.dumps(observation) + "\n")
            (directory / "events.jsonl").write_text(json.dumps(receipt) + "\n")
            (directory / "config.json").write_text(json.dumps({"event_uses": ["archive"]}))
            def assess(records: dict[str, str]) -> Record:
                (directory / "summary.json").write_text(json.dumps({"messaging": {"state": {"archive": records}}}))
                return cast(Record, slo(directory, 5, 95, "request", "fresh", ["archive"], 5)["overall"])
            # A suffix-shaped real event is not a duplicate of the first event.
            self.assertEqual(assess({event.event_id: Plugin.encode(event), other.event_id: Plugin.encode(other)})["good"], 1)
            # Both old and current display labels are interpreted by content.
            for label in (event.event_id + "#delivery-2", "__delivery_v1__:repeat:abc:2"):
                self.assertEqual(assess({event.event_id: Plugin.encode(event), label: Plugin.encode(event)})["bad"], 1)


if __name__ == "__main__":
    unittest.main()
