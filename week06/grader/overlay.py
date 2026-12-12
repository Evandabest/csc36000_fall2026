"""Build a throwaway week06 tree: class starter + reference plugins + one student plugin."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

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


def overlay(
    dest: Path,
    class_week06: Path,
    reference_dir: Path,
    role: Optional[str] = None,
    student_plugin: Optional[Path] = None,
    use_reference: bool = True,
) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(class_week06, dest, ignore=shutil.ignore_patterns("__pycache__", ".test_logs"))
    plugins = dest / "platform" / "plugins"
    if use_reference:
        for src in sorted(reference_dir.glob("*.py")):
            shutil.copy(src, plugins / src.name)
    if role and student_plugin:
        target = plugins / f"{role}.py"
        shutil.copy(student_plugin, target)
    return dest
