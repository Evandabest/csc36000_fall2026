"""Localhost node cluster for instructor tests."""
from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import grpc

from platform import node_pb2, node_pb2_grpc


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def modes(**kwargs: str) -> node_pb2.Modes:
    return node_pb2.Modes(**{k: v for k, v in kwargs.items() if v})


@dataclass
class Proc:
    node_id: str
    port: int
    popen: subprocess.Popen
    log_path: Path

    def stub(self) -> node_pb2_grpc.NodeStub:
        ch = grpc.insecure_channel(f"127.0.0.1:{self.port}")
        return node_pb2_grpc.NodeStub(ch)

    def alive(self) -> bool:
        return self.popen.poll() is None

    def kill(self) -> None:
        if self.popen.poll() is None:
            try:
                os.killpg(self.popen.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                self.popen.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass

    def log_tail(self, n: int = 40) -> str:
        try:
            lines = self.log_path.read_text(errors="replace").splitlines()
        except FileNotFoundError:
            return ""
        return "\n".join(lines[-n:])


class Cluster:
    def __init__(self, week06: Path, n: int = 3, python: str = sys.executable):
        self.week06 = Path(week06).resolve()
        self.n = n
        self.python = python
        self.log_dir = self.week06 / ".test_logs"
        self.log_dir.mkdir(exist_ok=True)
        self.procs: List[Proc] = []

    def __enter__(self) -> "Cluster":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    def start(self, wait_s: float = 8.0) -> None:
        ids_ports = [(f"n{i}", free_port()) for i in range(self.n)]
        peers = ",".join(f"{nid}=127.0.0.1:{port}" for nid, port in ids_ports)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", PYTHONPATH=str(self.week06))
        node_py = self.week06 / "platform" / "node.py"
        for nid, port in ids_ports:
            log_path = self.log_dir / f"{nid}.log"
            fh = open(log_path, "w")
            popen = subprocess.Popen(
                [
                    self.python,
                    "-u",
                    str(node_py),
                    "--node-id",
                    nid,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--peers",
                    peers,
                ],
                cwd=str(self.week06),
                stdout=fh,
                stderr=subprocess.STDOUT,
                env=env,
                start_new_session=True,
            )
            fh.close()
            self.procs.append(Proc(node_id=nid, port=port, popen=popen, log_path=log_path))
        self._wait_health(wait_s)

    def _wait_health(self, wait_s: float) -> None:
        deadline = time.time() + wait_s
        while time.time() < deadline:
            ready = 0
            for p in self.procs:
                if not p.alive():
                    raise RuntimeError(f"{p.node_id} exited:\n{p.log_tail()}")
                try:
                    r = p.stub().Health(node_pb2.HealthRequest(), timeout=0.4)
                    if r.ok:
                        ready += 1
                except Exception:
                    pass
            if ready == len(self.procs):
                return
            time.sleep(0.1)
        tails = "\n".join(f"--- {p.node_id} ---\n{p.log_tail()}" for p in self.procs)
        raise RuntimeError(f"nodes did not become healthy\n{tails}")

    def stub(self, idx: int = 0) -> node_pb2_grpc.NodeStub:
        return self.procs[idx].stub()

    def stub_named(self, node_id: str) -> node_pb2_grpc.NodeStub:
        for p in self.procs:
            if p.node_id == node_id:
                return p.stub()
        raise KeyError(node_id)

    def fault(self, idx: int, **kwargs: Any) -> node_pb2.StatusResponse:
        req = node_pb2.FaultRequest()
        if "pause" in kwargs:
            req.set_pause = True
            req.pause = bool(kwargs["pause"])
        if "delay_ms" in kwargs:
            req.set_delay = True
            req.delay_ms = int(kwargs["delay_ms"])
        if "drop_to" in kwargs:
            req.set_drop_to = True
            req.drop_to.extend(list(kwargs["drop_to"]))
        if "isolate" in kwargs:
            req.set_isolate = True
            req.isolate = bool(kwargs["isolate"])
        return self.stub(idx).Fault(req, timeout=2)

    def partition(self, groups: List[List[int]]) -> None:
        n = len(self.procs)
        listed = {i for g in groups for i in g}
        groups = list(groups) + [[i] for i in range(n) if i not in listed]
        members = set(range(n))
        for g in groups:
            gset = set(g)
            others = [self.procs[j].node_id for j in members if j not in gset]
            for i in g:
                self.fault(i, drop_to=others)

    def heal(self) -> None:
        for i, p in enumerate(self.procs):
            if p.alive():
                self.fault(i, drop_to=[], isolate=False, pause=False, delay_ms=0)

    def stop(self) -> None:
        for p in self.procs:
            p.kill()
        self.procs = []
