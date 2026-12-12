"""Observable workload promises, including real contention and repeat clicks."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from typing import cast
import unittest

from final_project.lab.catalog import DEFAULT_MODES, select_case
from final_project.lab.domain import Fault, Record, Settings
from final_project.lab.engine import Experiment, REPEAT_CLICK_DELAY


def settings(number: int) -> Settings:
    case = select_case(str(number))
    return Settings(case, {**DEFAULT_MODES, **case.defaults}, duration=60)


def run(s: Settings) -> tuple[Record, list[Record]]:
    with TemporaryDirectory() as name:
        directory = Path(name)
        result = Experiment(s, directory).run()
        rows = [cast(Record, json.loads(line)) for line in
                (directory / "observations.jsonl").read_text(encoding="utf-8").splitlines()]
        return result, rows


class WorkloadEdgeCases(unittest.TestCase):
    def test_other_cases_keep_their_seeded_base_schedule(self) -> None:
        for number in (2, 4, 6, 7):
            with self.subTest(number=number):
                s = settings(number)
                _, rows = run(s)
                rng = random.Random(s.seed)
                self.assertEqual(len(rows), s.requests)
                for index, row in enumerate(rows):
                    expected_task = "summarize" if rng.random() < s.case.summary_fraction else "chat"
                    expected_tenant = "alpha" if rng.random() < .8 else "beta"
                    rng.uniform(.8, 1.2)
                    self.assertEqual(row["request"], f"case-{number}-{index:04}-0")
                    self.assertAlmostEqual(cast(float, row["arrived"]), index / s.rate)
                    self.assertEqual((row["task"], row["tenant"]), (expected_task, expected_tenant))

    def test_wildlife_departments_visit_every_image_before_and_during_split(self) -> None:
        s = settings(3)
        self.assertEqual(s.modes["conflicts"], "APP_RECONCILE")
        s = replace(s, faults=(Fault("network-split", 5),),
                    modes={**s.modes, "conflicts": "OP_CRDT"})
        result, rows = run(s)
        _, same_rows = run(s)
        # Trace identifiers distinguish separate evidence runs; workload and
        # outcomes, rather than those identifiers, must be reproducible.
        fields = ("request", "arrived", "tenant", "task", "status", "storage_key", "write_acknowledged")
        self.assertEqual([tuple(row[field] for field in fields) for row in rows],
                         [tuple(row[field] for field in fields) for row in same_rows])
        expected = {(tenant, image) for tenant in ("alpha", "beta") for image in range(4)}
        for first, last in ((0, 5), (5, 20)):
            covered: set[tuple[str, int]] = set()
            for row in rows:
                if first <= cast(float, row["arrived"]) < last:
                    # Request IDs encode the scheduled base request number.
                    index = int(str(row["request"]).split("-")[2])
                    covered.add((str(row["tenant"]), index * 3 % 4))
            self.assertEqual(covered, expected)
            acknowledged = {(str(row["tenant"]), int(str(row["storage_key"]).rsplit(":", 1)[1]))
                            for row in rows if first <= cast(float, row["arrived"]) < last
                            and row["write_acknowledged"] is True and row["storage_key"] is not None}
            self.assertEqual(acknowledged, expected)
        self.assertEqual(len(rows), 60)
        shared = cast(Record, cast(Record, result["week06"])["shared_labels"])
        self.assertEqual(set(shared), {"n0", "n1", "n2"})
        for copies in shared.values():
            labels = cast(Record, copies)
            self.assertEqual(set(labels), {f"shared:image:{i}" for i in range(4)})
            self.assertTrue(all(value == "bird,wetland" for value in labels.values()))

    def test_caption_surge_exceeds_default_capacity_without_changing_base(self) -> None:
        s = settings(1)
        healthy, baseline_rows = run(s)
        surged, surge_rows = run(replace(s, faults=(Fault("surge", 5),)))
        healthy_counts = cast(Record, healthy["counts"])
        surge_counts = cast(Record, surged["counts"])
        self.assertEqual(healthy_counts["offered"], 60)
        self.assertEqual(healthy_counts["completed"], 60)
        self.assertEqual(surge_counts["offered"], 240)
        self.assertGreater(cast(int, surge_counts["runner_rejections"]), 0)
        base_rows = [row for row in surge_rows if str(row["request"]).endswith("-0")]
        self.assertEqual([(r["request"], r["arrived"], r["tenant"], r["task"]) for r in base_rows],
                         [(r["request"], r["arrived"], r["tenant"], r["task"]) for r in baseline_rows])

    def test_caption_memory_accepts_newer_results_after_a_surge(self) -> None:
        s = replace(settings(1), runners=4, faults=(Fault("surge", 5),), recover_at=12,
                    event_uses=("archive", "memory"))
        result, _ = run(s)
        state = cast(Record, cast(Record, result["messaging"])["state"])
        archive = cast(Record, state["archive"])
        memory = cast(Record, state["memory"])
        latest: dict[str, tuple[float, int]] = {}
        surge_keys: set[str] = set()
        for saved in archive.values():
            event = cast(Record, json.loads(str(saved)))
            key = f"{event['tenant']}:{event['conversation']}"
            occurrence = (float(str(event["occurred"])), int(str(event["sequence"])))
            latest[key] = max(latest.get(key, (-1., -1)), occurrence)
            if str(event["request_id"]).endswith(("-3", "-4")):
                surge_keys.add(key)
        self.assertEqual(set(latest), set(memory))
        self.assertTrue(any(latest[key][0] > s.recover_at for key in surge_keys))
        for key, (_, version) in latest.items():
            self.assertEqual(cast(Record, json.loads(str(memory[key])))["version"], version)

    def test_repeat_clicks_have_separate_response_budgets_and_one_effect(self) -> None:
        result, rows = run(replace(settings(5), mitigations=("idempotency",),
                                   event_uses=("usage", "archive")))
        by_id: dict[str, list[Record]] = {}
        for row in rows:
            by_id.setdefault(str(row["request"]), []).append(row)
        self.assertEqual(len(rows), 66)
        self.assertEqual(len(by_id), 60)
        repeated = [records for records in by_id.values() if len(records) == 2]
        self.assertEqual(len(repeated), 6)
        for records in repeated:
            self.assertAlmostEqual(cast(float, records[1]["arrived"]) - cast(float, records[0]["arrived"]),
                                   REPEAT_CLICK_DELAY)
            self.assertTrue(all(record["status"] == "completed" and
                                cast(float, record["elapsed"]) <= 8 for record in records))
        counts = cast(Record, result["counts"])
        messaging = cast(Record, result["messaging"])
        self.assertEqual(counts["ai_worker_starts"], 60)
        self.assertEqual(messaging["usage_charges"], 60)
        self.assertEqual(messaging["duplicate_usage_charges"], 0)


if __name__ == "__main__":
    unittest.main()
