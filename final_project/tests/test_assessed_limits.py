"""Checks for project limits and the explicit exploratory escape hatch."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

from final_project.lab.cli import configuration, parser
from final_project.lab.domain import Record

ROOT = Path(__file__).resolve().parents[2]
ENTRY = ROOT / "final_project" / "distributed_ai_lab.py"


def arguments(command: str) -> list[str]:
    result = [command, "--use-case", "1"]
    if command == "matrix":
        result += ["--problems", "lost-reply", "consumer-slow", "storage-loss"]
    return result


class AssessedLimitTests(unittest.TestCase):
    def test_limits_apply_to_run_and_matrix_and_exploration_is_explicit(self) -> None:
        for command in ("run", "matrix"):
            for option, value in (("--runners", 5), ("--runner-capacity", 3),
                                  ("--workers", 9), ("--queue-limit", 61),
                                  ("--pending-limit", 201), ("--partitions", 7),
                                  ("--consumers", 7), ("--max-attempts", 6)):
                with self.subTest(command=command, option=option):
                    args = arguments(command) + [option, str(value)]
                    with self.assertRaisesRegex(ValueError, option):
                        configuration(parser().parse_args(args))
                    settings = configuration(parser().parse_args(args + ["--exploratory"]))
                    self.assertTrue(settings.exploratory)

    def test_all_budget_boundaries_are_valid(self) -> None:
        boundary = ["--runners", "4", "--runner-capacity", "2", "--workers", "8",
                    "--queue-limit", "60", "--pending-limit", "200", "--partitions", "6",
                    "--consumers", "6", "--max-attempts", "5"]
        for command in ("run", "matrix"):
            with self.subTest(command=command):
                self.assertFalse(configuration(parser().parse_args(arguments(command) + boundary)).exploratory)

    def test_exploration_does_not_remove_simulator_bounds(self) -> None:
        for command in ("run", "matrix"):
            for option, value in (("--workers", 33), ("--max-attempts", 11),
                                  ("--queue-limit", 501), ("--pending-limit", 2001)):
                with self.subTest(command=command, option=option):
                    with self.assertRaises(ValueError):
                        configuration(parser().parse_args(arguments(command) + [option, str(value), "--exploratory"]))

    def test_case_five_final_repeat_must_fit_but_boundary_is_allowed(self) -> None:
        for command in ("run", "matrix"):
            # The last original is at 1s and its repeat is at 1.5s.
            args = arguments(command)
            args[args.index("--use-case") + 1] = "5"
            args += ["--requests", "11", "--rate", "10", "--recover-at", "0.5s"]
            with self.subTest(command=command):
                with self.assertRaisesRegex(ValueError, "repeat clicks"):
                    configuration(parser().parse_args(args + ["--duration", "1.3s"]))
                configuration(parser().parse_args(args + ["--duration", "1.5s"]))
                # With only ten requests, the last repeat is at 0.5s.
                fewer = args.copy()
                fewer[fewer.index("--requests") + 1] = "10"
                configuration(parser().parse_args(fewer + ["--duration", "1s"]))

    def test_evidence_records_run_and_matrix_exploration(self) -> None:
        with TemporaryDirectory() as temp:
            for command in ("run", "matrix"):
                for exploratory in (False, True):
                    with self.subTest(command=command, exploratory=exploratory):
                        output = Path(temp) / f"{command}-{exploratory}"
                        args = arguments(command) + ["--requests", "3", "--output", str(output)]
                        if exploratory:
                            args += ["--exploratory", "--runners", "5"]
                        subprocess.run([sys.executable, str(ENTRY), *args], cwd=ROOT,
                                       capture_output=True, text=True, check=True)
                        paths = [output] if command == "run" else sorted(output.glob("[0-9][0-9]-*"))
                        self.assertEqual(len(paths), 1 if command == "run" else 16)
                        for path in paths:
                            for name in ("config.json", "summary.json"):
                                data = cast(Record, json.loads((path / name).read_text()))
                                self.assertEqual(data["exploratory"], exploratory)
                        if command == "matrix":
                            matrix = cast(list[Record], json.loads((output / "matrix.json").read_text()))
                            self.assertTrue(all(row["exploratory"] == exploratory for row in matrix))

    def test_optional_diagnostics_remain_available_without_crowding_main_help(self) -> None:
        main_help = subprocess.run([sys.executable, str(ENTRY), "--help"], cwd=ROOT,
                                   capture_output=True, text=True, check=True).stdout
        for command in ("observe", "trace", "slo", "sample"):
            with self.subTest(command=command):
                self.assertNotRegex(main_help, rf"(?<![a-z-]){command}(?![a-z-])")
                result = subprocess.run([sys.executable, str(ENTRY), command, "--help"], cwd=ROOT,
                                        capture_output=True, text=True, check=True)
                self.assertIn("usage:", result.stdout)


if __name__ == "__main__":
    unittest.main()
