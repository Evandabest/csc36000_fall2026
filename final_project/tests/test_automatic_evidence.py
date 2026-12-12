"""A saved experiment needs no extra flag; practice results are disposable."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from final_project.lab import cli


class AutomaticEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        # The experiment still imports the real supplied plugins. Only the
        # output root changes, so these tests never create student evidence.
        modes = cli.mode_choices()
        root_patch = patch.object(cli, "ROOT", self.root)
        modes_patch = patch.object(cli, "mode_choices", return_value=modes)
        root_patch.start()
        modes_patch.start()
        self.addCleanup(root_patch.stop)
        self.addCleanup(modes_patch.stop)

    def run_cli(self, arguments: list[str]) -> str:
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(arguments), 0)
        return out.getvalue()

    def test_runs_are_saved_automatically_under_the_selected_case_and_unique(self) -> None:
        args = ["run", "--use-case", "2", "--requests", "1", "--duration", "30s"]
        first = self.run_cli(args)
        second = self.run_cli(args)
        case_dir = self.root / "final_project" / "submission_evidence" / "use_case_2"
        folders = sorted(case_dir.iterdir())
        self.assertEqual(len(folders), 2)
        self.assertNotEqual(folders[0], folders[1])
        for folder in folders:
            self.assertTrue(folder.name.startswith("run-"))
            self.assertTrue((folder / "config.json").is_file())
            self.assertTrue((folder / "summary.md").is_file())
            self.assertIn("--use-case 2", json.loads((folder / "config.json").read_text())["command"])
            self.assertTrue(str(folder) in first or str(folder) in second)
        self.assertTrue(all(str(folder) in first + second for folder in folders))

    def test_matrix_is_saved_automatically_with_all_child_evidence(self) -> None:
        out = self.run_cli(["matrix", "--use-case", "2", "--requests", "1", "--duration", "30s",
                            "--problems", "lost-reply", "consumer-slow", "storage-loss"])
        case_dir = self.root / "final_project" / "submission_evidence" / "use_case_2"
        folders = list(case_dir.iterdir())
        self.assertEqual(len(folders), 1)
        self.assertTrue(folders[0].name.startswith("matrix-"))
        matrix = json.loads((folders[0] / "matrix.json").read_text())
        self.assertEqual(len(matrix), 16)
        self.assertTrue(all((folders[0] / row["directory"] / "config.json").is_file() for row in matrix))
        self.assertIn(str(folders[0]), out)

    def test_practice_run_and_matrix_leave_no_saved_files(self) -> None:
        def practice_directory(prefix: str) -> tempfile.TemporaryDirectory[str]:
            return tempfile.TemporaryDirectory(dir=self.root, prefix=prefix)

        for command in ("run", "matrix"):
            with self.subTest(command=command):
                args = [command, "--use-case", "1", "--requests", "1", "--duration", "30s", "--no-evidence"]
                if command == "matrix":
                    args += ["--problems", "ai-worker-slow", "surge", "late-events"]
                with patch.object(cli, "TemporaryDirectory", side_effect=practice_directory):
                    out = self.run_cli(args)
                self.assertIn("no evidence saved", out.lower())
                self.assertNotIn("evidence:", out.lower())
                self.assertFalse((self.root / "final_project" / "submission_evidence").exists())
                self.assertEqual(list(self.root.glob("distributed-ai-practice-*")), [])

    def test_custom_path_remains_available_and_conflicts_with_no_evidence(self) -> None:
        destination = self.root / "custom"
        args = ["run", "--use-case", "2", "--requests", "1", "--duration", "30s"]
        out = self.run_cli(args + ["--output", str(destination)])
        self.assertTrue((destination / "summary.json").is_file())
        self.assertIn(str(destination), out)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            cli.main(args + ["--output", str(self.root / "other"), "--no-evidence"])
        self.assertEqual(error.exception.code, 2)
        self.assertFalse((self.root / "other").exists())


if __name__ == "__main__":
    unittest.main()
