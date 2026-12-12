#!/usr/bin/env python3
"""Grade one week06 plugin (or the empty starter).

    python3 grade_week06.py --starter
    python3 grade_week06.py --role partitioning --plugin /path/to/group/week06/platform/plugins/partitioning.py
    python3 grade_week06.py --role partitioning --week06 /path/to/class/week06 --plugin ...
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent
DEFAULT_WEEK06 = HERE.parents[1] / "week06"

ROLES = (
    "partitioning",
    "replication",
    "write_completion",
    "leader_replication",
    "conflicts",
    "processing_guarantees",
    "request_routing",
    "leader_election",
    "session_models",
    "atomic_commit",
)


def load_tests(suite_name: str) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    tests_dir = HERE / "tests"
    if suite_name == "boot":
        names = ["test_boot.py"]
    elif suite_name == "roles":
        names = ["test_roles.py"]
    else:
        names = ["test_boot.py", "test_roles.py"]
    out = unittest.TestSuite()
    for name in names:
        path = tests_dir / name
        spec_name = f"csc36000_w06_{path.stem}"
        import importlib.util

        spec = importlib.util.spec_from_file_location(spec_name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec_name] = mod
        spec.loader.exec_module(mod)
        for obj in vars(mod).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, unittest.TestCase)
                and obj is not unittest.TestCase
                and obj.__module__ == spec_name
            ):
                out.addTests(loader.loadTestsFromTestCase(obj))
    return out


def as_records(result: unittest.TestResult) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for test, trace in result.failures:
        rows.append({"id": str(test), "status": "fail", "detail": trace.splitlines()[-1][:400]})
    for test, trace in result.errors:
        rows.append({"id": str(test), "status": "error", "detail": trace.splitlines()[-1][:400]})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--week06", type=Path, default=DEFAULT_WEEK06, help="class week06 starter")
    ap.add_argument("--role", choices=ROLES, default=None)
    ap.add_argument("--plugin", type=Path, default=None, help="student plugin file")
    ap.add_argument("--starter", action="store_true", help="empty plugins only (boot tests)")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--keep-tmp", action="store_true")
    args = ap.parse_args(argv)

    class_week06 = args.week06.resolve()
    if not (class_week06 / "platform" / "node.py").is_file():
        print(f"error: node.py missing under {class_week06}", file=sys.stderr)
        return 2

    from overlay import overlay

    tmp = Path(tempfile.mkdtemp(prefix="w06grade_"))
    tree = tmp / "week06"
    if args.starter:
        overlay(tree, class_week06, HERE / "reference", use_reference=False)
        role = "boot"
        suite_name = "boot"
    else:
        if not args.role or not args.plugin:
            print("error: --role and --plugin are required unless --starter", file=sys.stderr)
            return 2
        overlay(
            tree,
            class_week06,
            HERE / "reference",
            role=args.role,
            student_plugin=args.plugin.resolve(),
            use_reference=True,
        )
        role = args.role
        suite_name = "roles"

    os.environ["CSC36000_WEEK06"] = str(tree)
    os.environ["CSC36000_ROLE"] = role if role != "boot" else "boot"
    sys.path.insert(0, str(tree))
    sys.path.insert(0, str(HERE))

    print(f"[grade_week06] tree={tree} role={role} suite={suite_name}", flush=True)
    suite = load_tests(suite_name)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {
        "role": role,
        "tree": str(tree),
        "tests": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "passed": result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped),
        "skipped": len(result.skipped),
        "details": as_records(result),
    }
    print(
        f"[grade_week06] {report['passed']} passed, {report['failures']} failed, "
        f"{report['errors']} errors, {report['skipped']} skipped / {report['tests']} tests",
        flush=True,
    )
    if args.json:
        args.json.write_text(json.dumps(report, indent=2))
    if not args.keep_tmp:
        try:
            import shutil

            shutil.rmtree(tmp)
        except Exception:
            pass
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
