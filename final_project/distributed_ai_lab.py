#!/usr/bin/env python3
"""The only student-facing entry point: run, inspect, and compare one AI case."""
from __future__ import annotations

from pathlib import Path
import sys

# Running a file by path puts final_project/, rather than the repository root,
# on Python's import path. Add the root without changing any Week 6 source.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from final_project.lab.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
