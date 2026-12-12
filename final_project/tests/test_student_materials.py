"""Student-facing CLI and report-template integration checks."""
from __future__ import annotations

import subprocess
import sys
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "final_project" / "distributed_ai_lab.py"


class StudentMaterialsTests(unittest.TestCase):
    def test_workload_is_repeatable_without_student_seed_option(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for command in ("run", "matrix"):
                help_output = subprocess.run([sys.executable, str(CLI), command, "--help"],
                                             cwd=root, text=True, capture_output=True, check=True)
                self.assertNotIn("--seed", help_output.stdout)
            results: list[dict[str, object]] = []
            for index in range(2):
                output = root / f"run-{index}"
                args = [sys.executable, str(CLI), "run", "--use-case", "2", "--requests", "6",
                        "--output", str(output)]
                # The compatibility form uses the same fixed value.
                if index:
                    args.extend(["--seed", "7"])
                subprocess.run(args, cwd=root, text=True, capture_output=True, check=True)
                config = json.loads((output / "config.json").read_text(encoding="utf-8"))
                self.assertEqual(config["seed"], 7)
                head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
                self.assertEqual(config["repository_commit"], head)
                self.assertEqual(config["instructor_commit"], head)
                self.assertIn("does not record uncommitted changes", (output / "summary.md").read_text())
                metadata = json.loads((output / "telemetry_metadata.json").read_text(encoding="utf-8"))
                self.assertEqual(metadata["repository_commit"], head)
                results.append(json.loads((output / "summary.json").read_text(encoding="utf-8")))
            for field in ("counts", "latency", "tenant_counts", "pending_requests"):
                self.assertEqual(results[0][field], results[1][field])
            rejected = subprocess.run([sys.executable, str(CLI), "run", "--use-case", "2",
                                       "--seed", "8"], cwd=root, text=True, capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)

    def test_every_case_can_be_described_from_another_directory(self) -> None:
        with TemporaryDirectory() as directory:
            for number in range(1, 8):
                with self.subTest(case=number):
                    run = subprocess.run(
                        [sys.executable, str(CLI), "describe", "--use-case", str(number)],
                        cwd=directory, text=True, capture_output=True, check=True,
                    )
                    self.assertIn(f"--use-case {number}", run.stdout)
                    self.assertIn("**Normal service", run.stdout)
                    self.assertIn("--partitioning", run.stdout)
                    self.assertIn("--atomic-commit", run.stdout)
                    self.assertIn("--messaging-use", run.stdout)
                    self.assertIn("final_project/README.md", run.stdout)

    def test_report_template_populates_case_without_overwriting(self) -> None:
        with TemporaryDirectory() as directory:
            report = Path(directory) / "use_case_5.md"
            args = [sys.executable, str(CLI), "report-template", "--use-case", "5", "--output", str(report)]
            subprocess.run(args, cwd=directory, text=True, capture_output=True, check=True)
            text = report.read_text(encoding="utf-8")
            self.assertIn("use case 5", text.lower())
            self.assertIn("use_cases/use_case_5.md", text)
            self.assertNotIn("{{CASE_", text)
            self.assertIn("C→B→A", text)
            self.assertIn("not demonstrated", text)
            repeated = subprocess.run(args, cwd=directory, text=True, capture_output=True)
            self.assertNotEqual(repeated.returncode, 0)
            self.assertEqual(report.read_text(encoding="utf-8"), text)


if __name__ == "__main__":
    unittest.main()
