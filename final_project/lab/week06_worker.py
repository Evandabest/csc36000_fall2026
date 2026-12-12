"""Isolated import adapter, not a replacement implementation of Week 6.

Everything deciding placement, replication, acknowledgments, conflicts, runs,
sessions, elections, and transactions is imported from the instructor repo.
Protocols below describe only the legacy surface this adapter consumes.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from typing import Callable, Protocol, cast

# Deliberately local to this child interpreter. Never edit the Week 6 package or
# substitute its name in the parent application's sys.modules.
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from final_project.lab.domain import JSON, Record

WEEK06 = ROOT / "week06"
sys.path.insert(0, str(WEEK06))


class LegacyNode(Protocol):
    node_id: str
    nodes: list[str]
    plugins: dict[str, object]
    store: dict[bytes, bytes]
    leader: str
    term: int

    def _owner(self, key: bytes, mode: str) -> str: ...
    def Write(self, request: object, context: object) -> object: ...
    def Read(self, request: object, context: object) -> object: ...
    def RunStart(self, request: object, context: object) -> object: ...
    def RunResume(self, request: object, context: object) -> object: ...
    def Txn(self, request: object, context: object) -> object: ...
    def Elect(self, request: object, context: object) -> object: ...
    def AddNode(self, request: object, context: object) -> object: ...
    def Rebalance(self, request: object, context: object) -> object: ...


Factory = Callable[..., object]
NodeFactory = Callable[..., LegacyNode]
Method = Callable[[object, object], object]


class Cluster:
    def __init__(self, modes: dict[str, str]) -> None:
        node_module = importlib.import_module("platform.node")
        self.pb = importlib.import_module("platform.node_pb2")
        util = importlib.import_module("platform.util")
        self.failure = cast(type[Exception], getattr(util, "RpcFailed"))
        self.modes = modes
        self.now = 0.0
        self.down = False
        self.split = False
        self.rpc_count = 0
        self.operations = 0
        self.nodes: dict[str, LegacyNode] = {}
        peers = {f"n{i}": ("127.0.0.1", 9600+i) for i in range(3)}
        make_node = cast(NodeFactory, getattr(node_module, "Node"))
        self.references: dict[str, ModuleType] = {}
        for role in modes:
            if role == "resume":
                continue
            source = WEEK06 / "grader" / "reference" / f"{role}.py"
            spec = importlib.util.spec_from_file_location(f"ai_lab_reference_{role}", source)
            if spec is None or spec.loader is None:
                raise RuntimeError(f"Cannot import reference plugin: {source}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            # Legacy timestamp/cache decisions use the experiment clock. This
            # changes their clock source, not their algorithms or source files.
            if hasattr(module, "time"):
                setattr(module, "time", SimpleNamespace(time=lambda: self.now))
            self.references[role] = module
        for i in range(3):
            node = make_node(f"n{i}", "127.0.0.1", 9600+i, peers)
            node.plugins = {
                role: cast(Factory, getattr(module, "Plugin"))()
                for role, module in self.references.items()
            }
            self.nodes[node.node_id] = node
            setattr(node, "rpc", self.transport(node.node_id))
        self.elect()

    def message(self, name: str, **fields: object) -> object:
        return cast(Factory, getattr(self.pb, name))(**fields)

    def md(self) -> object:
        return self.message("Modes", **self.modes)

    def transport(self, source: str) -> Callable[..., object]:
        def rpc(peer: str, method: str, request: object, timeout_s: float = 1.5) -> object:
            # No sockets and no sleeping: link failures are immediate and every
            # attempted RPC is counted. Wall-clock latency is not benchmarked.
            del timeout_s
            self.rpc_count += 1
            isolated = (source == "n2") != (peer == "n2")
            if peer not in self.nodes or (self.down and "n2" in (source, peer)) or (self.split and isolated):
                raise self.failure("simulated unreachable link")
            return cast(Method, getattr(self.nodes[peer], method))(request, None)
        return rpc

    def elect(self) -> str:
        result = self.nodes["n0"].Elect(self.message("ElectRequest", modes=self.md()), None)
        return str(getattr(result, "leader"))

    def apply(self, msg: Record) -> Record:
        self.now = float(str(msg.get("time", 0))) + .000001 * self.operations
        op = msg.get("op")
        if op == "fault":
            recovering = self.down or self.split
            self.down = bool(msg.get("storage_loss"))
            self.split = bool(msg.get("network_split"))
            leader = self.elect()
            if recovering and not self.down and not self.split:
                # Invoke the supplied repair/merge/catch-up hooks after healing.
                for node in self.nodes.values():
                    node.Rebalance(self.message("RebalanceRequest", modes=self.md()), None)
            return {"leader": leader, "rpc_count": self.rpc_count}
        if op == "status":
            return {"rpc_count": self.rpc_count, "operations": self.operations,
                    "leaders": {k: n.leader for k, n in self.nodes.items()},
                    "keys": {k: len(n.store) for k, n in self.nodes.items()},
                    "shared_labels": {k: {key.decode(): value.decode(errors="replace")
                        for key, value in n.store.items() if key.startswith(b"shared:")}
                        for k, n in self.nodes.items()}}
        self.operations += 1
        key = str(msg["key"]).encode()
        value = str(msg["value"]).encode()
        sid = str(msg.get("session", ""))
        if self.modes["partitioning"] == "DIRECTORY" and msg.get("pin"):
            # The application explicitly places a department's keys. Directory
            # policy itself still comes from the unchanged reference plugin.
            for node in self.nodes.values():
                node.AddNode(self.message("AddNodeRequest", node_id=str(msg["pin"]),
                                          pin_key=key, modes=self.md()), None)
        owner = self.nodes["n0"]._owner(key, self.modes["partitioning"])
        sender = self.nodes[owner] if self.modes["request_routing"] == "CLIENT_AWARE" else self.nodes[str(msg.get("writer", "n0"))]
        # With an informed client, an unreachable owner remains unavailable;
        # this adapter does not silently route around the student's policy.
        if self.down and sender.node_id == "n2":
            return {"ok": False, "owner": owner, "state": "owner unavailable", "rpc_count": self.rpc_count}
        before = self.rpc_count
        if op == "transaction":
            key_b = str(msg["key_b"]).encode()
            result = sender.Txn(self.message(
                "TxnRequest", txn_id=str(msg["request_id"]), key_a=key, value_a=value,
                key_b=key_b, value_b=str(msg["value_b"]).encode(), modes=self.md()), None)
            a_copies = sum(n.store.get(key) == value for n in self.nodes.values())
            b_copies = sum(n.store.get(key_b) == str(msg["value_b"]).encode() for n in self.nodes.values())
            return {"ok": bool(getattr(result, "ok")), "state": str(getattr(result, "state")),
                    "owner": owner, "a_copies": a_copies, "b_copies": b_copies,
                    "partial_effect": bool(a_copies) != bool(b_copies), "rpc_calls": self.rpc_count-before}
        if op == "run":
            step = self.message("RunStep", key=key, value=value)
            result = sender.RunStart(self.message("RunStartRequest", run_id=str(msg["request_id"]),
                                                  steps=[step], modes=self.md()), None)
            if str(getattr(result, "state")) == "uncertain":
                result = sender.RunResume(self.message("RunResumeRequest", run_id=str(msg["request_id"]),
                                                        modes=self.md()), None)
        else:
            result = sender.Write(self.message("WriteRequest", key=key, value=value, session_id=sid,
                                               idempotency_key=str(msg.get("idempotency_key", "")),
                                               modes=self.md()), None)
        reader = self.nodes["n1"]
        read = reader.Read(self.message("ReadRequest", key=key, session_id=sid, modes=self.md()), None)
        observed = cast(bytes, getattr(read, "value", b"")).decode("utf-8", errors="replace")
        return {"ok": bool(getattr(result, "ok")), "owner": owner,
                "state": str(getattr(result, "state", "")), "observed": observed,
                "matches_written_value": observed == value.decode(),
                "copies": sum(n.store.get(key) == value for n in self.nodes.values()),
                "rpc_calls": self.rpc_count-before}


def main() -> int:
    cluster: Cluster | None = None
    for line in sys.stdin:
        try:
            msg = cast(Record, json.loads(line))
            if msg.get("op") == "init":
                raw = cast(dict[str, JSON], msg["modes"])
                cluster = Cluster({key: str(value) for key, value in raw.items()})
                response: Record = {"ready": True}
            elif cluster is None:
                raise ValueError("Initialize the worker first.")
            else:
                response = cluster.apply(msg)
        except Exception as exc:
            response = {"error": f"{type(exc).__name__}: {exc}"}
        print(json.dumps(response), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
