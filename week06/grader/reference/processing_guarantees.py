"""Durable run record: skip vs retry vs exactly-once; resume from log or snapshot."""
from __future__ import annotations

from typing import Any

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import mode


class Plugin(PluginBase):
    def start(self, node: Node, request: node_pb2.RunStartRequest) -> node_pb2.RunResponse:
        run = self._new_run(request)
        with node.lock:
            node.runs[request.run_id] = run
        return self._continue(node, run)

    def get(self, node: Node, request: node_pb2.RunGetRequest) -> node_pb2.RunResponse:
        run = node.runs.get(request.run_id)
        if not run:
            return node_pb2.RunResponse(ok=False, error="unknown run", run_id=request.run_id)
        return self._response(run)

    def resume(self, node: Node, request: node_pb2.RunResumeRequest) -> node_pb2.RunResponse:
        run = node.runs.get(request.run_id)
        if not run:
            return node_pb2.RunResponse(ok=False, error="unknown run", run_id=request.run_id)
        resume = mode(request.modes, "resume") or mode(run["modes"], "resume")
        self._rebuild_applied(run)
        if resume.upper() == "SNAPSHOT":
            snap = run.get("checkpoints") or [int(run.get("snapshot_step", 0))]
            run["next_step"] = int(snap[-1]) if snap else 0
            run["in_doubt"] = None
        elif run.get("in_doubt") is not None:
            run["next_step"] = int(run["in_doubt"])
        run["state"] = "running"
        return self._continue(node, run)

    def _rebuild_applied(self, run: dict[str, Any]) -> None:
        seen: list[str] = []
        for rec in run.get("log") or []:
            key_hex = rec.get("key")
            if rec.get("ok") and key_hex and key_hex not in seen:
                seen.append(str(key_hex))
        if seen:
            run["applied"] = seen

    def _new_run(self, request: node_pb2.RunStartRequest) -> dict[str, Any]:
        return {
            "run_id": request.run_id,
            "steps": [(s.key, s.value) for s in request.steps],
            "modes": request.modes,
            "next_step": 0,
            "applied": [],
            "state": "running",
            "snapshot_step": 0,
            "in_doubt": None,
            "attempts": {},
            "last_error": "",
            "log": [],
            "checkpoints": [0],
        }

    def _on_uncertain(self, wf: str) -> str:
        wf = (wf or "AT_MOST_ONCE").upper()
        if wf == "AT_MOST_ONCE":
            return "skip"
        if wf == "EXACTLY_ONCE":
            return "retry_idempotent"
        return "retry"

    def _continue(self, node: Node, run: dict[str, Any]) -> node_pb2.RunResponse:
        wf = mode(run["modes"], "processing_guarantees")
        steps: list[tuple[bytes, bytes]] = run["steps"]
        while run["next_step"] < len(steps):
            idx = int(run["next_step"])
            key, value = steps[idx]
            if not self._apply_step(node, run, wf, idx, key, value):
                break
        if run["next_step"] >= len(steps):
            run["state"] = "completed"
            run["in_doubt"] = None
        with node.lock:
            node.runs[run["run_id"]] = run
        return self._response(run)

    def _apply_step(
        self,
        node: Node,
        run: dict[str, Any],
        wf: str,
        idx: int,
        key: bytes,
        value: bytes,
    ) -> bool:
        action = self._on_uncertain(wf)
        idem = ""
        if wf.upper() == "EXACTLY_ONCE" or action == "retry_idempotent":
            idem = f"{run['run_id']}:{idx}"
        write = self._write(node, run, key, value, idem)
        attempts: dict[int, int] = run["attempts"]
        attempts[idx] = int(attempts.get(idx, 0)) + 1
        run["log"].append(
            {"step": idx, "ok": bool(write.ok), "error": write.error, "key": key.hex()}
        )
        if write.ok:
            run["applied"].append(key.hex())
            run["next_step"] = idx + 1
            run["snapshot_step"] = idx + 1
            run["checkpoints"] = list(run.get("checkpoints") or []) + [idx + 1]
            run["in_doubt"] = None
            run["last_error"] = ""
            return True
        if action == "skip":
            run["next_step"] = idx + 1
            run["in_doubt"] = None
            run["last_error"] = write.error
            return True
        if action == "retry" and attempts[idx] < 2:
            write = self._write(node, run, key, value, idem)
            run["log"].append(
                {"step": idx, "ok": bool(write.ok), "error": write.error, "key": key.hex()}
            )
            if write.ok:
                run["applied"].append(key.hex())
                run["next_step"] = idx + 1
                run["snapshot_step"] = idx + 1
                run["checkpoints"] = list(run.get("checkpoints") or []) + [idx + 1]
                run["in_doubt"] = None
                return True
        run["state"] = "uncertain"
        run["in_doubt"] = idx
        run["last_error"] = write.error
        return False

    def _write(
        self, node: Node, run: dict[str, Any], key: bytes, value: bytes, idem: str
    ) -> node_pb2.WriteResponse:
        return node.Write(
            node_pb2.WriteRequest(
                key=key, value=value, modes=run["modes"], idempotency_key=idem
            ),
            None,
        )

    def _response(self, run: dict[str, Any]) -> node_pb2.RunResponse:
        return node_pb2.RunResponse(
            ok=run["state"] != "uncertain",
            run_id=run["run_id"],
            state=run["state"],
            next_step=run["next_step"],
            applied=list(run["applied"]),
        )
