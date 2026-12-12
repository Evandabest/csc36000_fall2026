"""Typed boundary to the unchanged, dynamically typed Week 6 implementation.

Week 6 calls its package 'platform', which also names a Python standard-library
module. A dedicated child interpreter avoids replacing that module in this lab.
The child imports the real Node and instructor reference plugins. Only transport
is replaced with an in-process link that injects controlled unreachability.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import cast

from .domain import Record


class Week06:
    def __init__(self, modes: dict[str, str]) -> None:
        worker = Path(__file__).with_name("week06_worker.py")
        self.process: subprocess.Popen[str] = subprocess.Popen(
            [sys.executable, str(worker)], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )
        try:
            self.call({"op": "init", "modes": dict(modes)})
        except BaseException:
            self.close()
            raise

    def call(self, message: Record) -> Record:
        if self.process.stdin is None or self.process.stdout is None:
            raise RuntimeError("The storage worker has no communication pipes.")
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
        except BrokenPipeError as exc:
            raise RuntimeError("The storage worker stopped unexpectedly.") from exc
        if not line:
            detail = self.process.stderr.read() if self.process.stderr is not None else ""
            raise RuntimeError("The storage worker could not load. Install final_project/requirements.txt. " + detail[-3000:])
        response = cast(Record, json.loads(line))
        if response.get("error"):
            raise RuntimeError("Storage worker: " + str(response["error"]))
        return response

    def close(self) -> None:
        if self.process.stdin is not None:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        for pipe in (self.process.stdout, self.process.stderr):
            if pipe is not None:
                pipe.close()
