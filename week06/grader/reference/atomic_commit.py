"""2PC to the owner of each key; saga with retried compensation; or refuse."""
from __future__ import annotations

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import RpcFailed, mode


class Plugin(PluginBase):
    def __init__(self) -> None:
        self.owners: dict[str, str] = {}

    def run(self, node: Node, request: node_pb2.TxnRequest) -> node_pb2.TxnResponse:
        txn_mode = mode(request.modes, "atomic_commit").upper()
        if txn_mode == "SINGLE_KEY_ONLY" and request.key_a != request.key_b:
            return node_pb2.TxnResponse(
                ok=False, error="two-key refused", txn_id=request.txn_id, state="refused"
            )
        if txn_mode == "SAGA":
            return self._saga(node, request)
        if txn_mode == "TWO_PC":
            return self._two_pc(node, request)
        if request.key_a != request.key_b:
            return node_pb2.TxnResponse(
                ok=False, error="two-key refused", txn_id=request.txn_id, state="refused"
            )
        write = node.Write(
            node_pb2.WriteRequest(key=request.key_a, value=request.value_a, modes=request.modes),
            None,
        )
        return node_pb2.TxnResponse(
            ok=write.ok,
            error=write.error,
            txn_id=request.txn_id,
            state="committed" if write.ok else "aborted",
        )

    def _saga(self, node: Node, request: node_pb2.TxnRequest) -> node_pb2.TxnResponse:
        with node.lock:
            old_a = node.store.get(request.key_a)
        write_a = node.Write(
            node_pb2.WriteRequest(key=request.key_a, value=request.value_a, modes=request.modes),
            None,
        )
        if not write_a.ok:
            return node_pb2.TxnResponse(
                ok=False, error=write_a.error, txn_id=request.txn_id, state="aborted"
            )
        write_b = node.Write(
            node_pb2.WriteRequest(key=request.key_b, value=request.value_b, modes=request.modes),
            None,
        )
        if write_b.ok:
            return node_pb2.TxnResponse(ok=True, txn_id=request.txn_id, state="committed")
        restored = self._restore(node, request.key_a, old_a, request.modes)
        return node_pb2.TxnResponse(
            ok=False,
            error=write_b.error,
            txn_id=request.txn_id,
            state="compensated" if restored else "compensate-failed",
        )

    def _restore(
        self, node: Node, key: bytes, old: bytes | None, modes: node_pb2.Modes
    ) -> bool:
        for _ in range(4):
            if old is None:
                with node.lock:
                    node.store.pop(key, None)
                owner = self._key_owner(node, key, modes)
                if owner != node.node_id:
                    try:
                        node.rpc(
                            owner,
                            "Replicate",
                            node_pb2.ReplicateRequest(
                                key=key, value=b"", kind="STATE", source=node.node_id, modes=modes
                            ),
                            timeout_s=0.8,
                        )
                    except RpcFailed:
                        continue
                return True
            write = node.Write(
                node_pb2.WriteRequest(key=key, value=old, modes=modes),
                None,
            )
            if write.ok:
                return True
        return False

    def _two_pc(self, node: Node, request: node_pb2.TxnRequest) -> node_pb2.TxnResponse:
        id_a = request.txn_id + ":a"
        id_b = request.txn_id + ":b"
        try:
            pa = self._prepare(node, id_a, request.key_a, request.value_a, request.modes)
            pb = self._prepare(node, id_b, request.key_b, request.value_b, request.modes)
        except RpcFailed:
            self._abort(node, id_a, request.modes)
            self._abort(node, id_b, request.modes)
            return node_pb2.TxnResponse(
                ok=False, error="prepare blocked", txn_id=request.txn_id, state="blocked"
            )
        if not (pa.ok and pb.ok):
            self._abort(node, id_a, request.modes)
            self._abort(node, id_b, request.modes)
            return node_pb2.TxnResponse(
                ok=False, error="prepare failed", txn_id=request.txn_id, state="aborted"
            )
        ca = self._commit(node, id_a, request.modes)
        cb = self._commit(node, id_b, request.modes)
        if not (ca and cb):
            self._abort(node, id_a, request.modes)
            self._abort(node, id_b, request.modes)
            return node_pb2.TxnResponse(
                ok=False, error="commit failed", txn_id=request.txn_id, state="aborted"
            )
        return node_pb2.TxnResponse(ok=True, txn_id=request.txn_id, state="committed")

    def _key_owner(self, node: Node, key: bytes, modes: node_pb2.Modes) -> str:
        place = node.plugins.get("partitioning")
        fn = getattr(place, "owner", None) if place is not None else None
        if fn is not None:
            try:
                got = fn(node, key, mode(modes, "partitioning"))
                if got:
                    return str(got)
            except NotImplementedError:
                pass
        return node.nodes[0] if node.nodes else node.node_id

    def _prepare(
        self, node: Node, txn_id: str, key: bytes, value: bytes, modes: node_pb2.Modes
    ) -> node_pb2.PrepareResponse:
        owner = self._key_owner(node, key, modes)
        self.owners[txn_id] = owner
        req = node_pb2.PrepareRequest(txn_id=txn_id, key=key, value=value)
        return node.rpc(owner, "Prepare", req, timeout_s=1.2)

    def _commit(self, node: Node, txn_id: str, modes: node_pb2.Modes) -> bool:
        owner = self.owners.get(txn_id, node.node_id)
        req = node_pb2.CommitRequest(txn_id=txn_id)
        for _ in range(3):
            try:
                resp = node.rpc(owner, "Commit", req, timeout_s=1.0)
                if getattr(resp, "ok", False):
                    return True
            except RpcFailed:
                continue
        return False

    def _abort(self, node: Node, txn_id: str, modes: node_pb2.Modes) -> None:
        owner = self.owners.get(txn_id, node.node_id)
        req = node_pb2.AbortRequest(txn_id=txn_id)
        try:
            node.rpc(owner, "Abort", req, timeout_s=0.8)
        except RpcFailed:
            pass

    def on_prepare(
        self, node: Node, request: node_pb2.PrepareRequest
    ) -> node_pb2.PrepareResponse:
        with node.lock:
            old = node.store.get(request.key)
            node.prepared[request.txn_id] = (request.key, old, request.value)
        return node_pb2.PrepareResponse(ok=True)

    def on_commit(self, node: Node, request: node_pb2.CommitRequest) -> node_pb2.AckResponse:
        with node.lock:
            item = node.prepared.pop(request.txn_id, None)
            if item is None:
                return node_pb2.AckResponse(ok=False, error="unknown txn")
            key, _old, value = item
            node.store[key] = value
            node.log.append((len(node.log), key, value))
        return node_pb2.AckResponse(ok=True)

    def on_abort(self, node: Node, request: node_pb2.AbortRequest) -> node_pb2.AckResponse:
        with node.lock:
            node.prepared.pop(request.txn_id, None)
        return node_pb2.AckResponse(ok=True)
