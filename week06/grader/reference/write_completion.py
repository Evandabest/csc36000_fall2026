"""Wait for W acks; remember failed copies; repair on Rebalance and on Read."""
from __future__ import annotations

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import MAX_HOP, RpcFailed, hop_count, mode


class Plugin(PluginBase):
    def __init__(self) -> None:
        self.hints: dict[str, list[node_pb2.ReplicateRequest]] = {}

    def write_needed(self, n: int, ack_mode: str) -> int:
        ack_mode = (ack_mode or "ACK_ONE").upper()
        if ack_mode == "ACK_ALL":
            return n
        if ack_mode == "ACK_QUORUM":
            return n // 2 + 1
        return 1

    def spread(
        self,
        node: Node,
        key: bytes,
        value: bytes,
        owner: str,
        modes: node_pb2.Modes,
    ) -> node_pb2.WriteResponse:
        ack_mode = mode(modes, "write_completion")
        n = max(1, len(node.nodes))
        needed = self.write_needed(n, ack_mode)
        req = self._install(node, key, value, modes)
        self._attach_meta(node, key, value, modes, req)

        acked: list[str] = [node.node_id]
        timeout = 1.5 if needed > 1 else 0.4
        for peer in node.other_nodes():
            waiting = len(acked) < needed
            try:
                resp = node.rpc(peer, "Replicate", req, timeout_s=timeout if waiting else 0.3)
                if getattr(resp, "ok", False):
                    acked.append(peer)
                    self._drop_hint(peer, key)
                else:
                    self._hint(peer, req)
            except RpcFailed:
                self._hint(peer, req)
            if ack_mode == "ACK_ONE" and len(acked) >= needed:
                timeout = 0.3
        if len(acked) < needed:
            return node_pb2.WriteResponse(
                ok=False, error="ack timeout", owner=owner, acked_by=acked
            )
        return node_pb2.WriteResponse(ok=True, owner=owner, acked_by=acked)

    def repair(self, node: Node, modes: node_pb2.Modes) -> None:
        for peer, pending in list(self.hints.items()):
            still: list[node_pb2.ReplicateRequest] = []
            for req in pending:
                try:
                    resp = node.rpc(peer, "Replicate", req, timeout_s=1.0)
                    if not getattr(resp, "ok", False):
                        still.append(req)
                except RpcFailed:
                    still.append(req)
            if still:
                self.hints[peer] = still
            else:
                self.hints.pop(peer, None)

    def on_read(
        self, node: Node, request: node_pb2.ReadRequest, owner: str
    ) -> node_pb2.ReadResponse | None:
        if hop_count(request) > 0:
            return None
        with node.lock:
            has = request.key in node.store
            local = node.store.get(request.key, b"")
        if owner == node.node_id:
            return None
        pulled = self._pull(node, request, owner)
        if pulled is None:
            return None
        if (not has) or pulled != local:
            self._install(node, request.key, pulled, request.modes)
        return node_pb2.ReadResponse(
            ok=True, value=pulled, found=True, served_by=node.node_id
        )

    def _pull(self, node: Node, request: node_pb2.ReadRequest, owner: str) -> bytes | None:
        md = node_pb2.Modes()
        md.CopyFrom(request.modes)
        md.request_routing = "CLIENT_AWARE"
        targets: list[str] = []
        if owner and owner != node.node_id:
            targets.append(owner)
        for peer in node.other_nodes():
            if peer not in targets:
                targets.append(peer)
        for peer in targets:
            rr = node_pb2.ReadRequest(
                key=request.key, session_id=request.session_id, modes=md
            )
            rr.hop = hop_count(request) + 1
            if rr.hop > MAX_HOP:
                break
            try:
                got = node.rpc(peer, "Read", rr, timeout_s=1.0)
            except RpcFailed:
                continue
            if got.found and got.value:
                return got.value
        return None

    def _install(
        self, node: Node, key: bytes, value: bytes, modes: node_pb2.Modes
    ) -> node_pb2.ReplicateRequest:
        repl = node.plugins.get("replication")
        install = getattr(repl, "install", None) if repl is not None else None
        if install is not None:
            try:
                req = install(node, key, value, modes)
                if req is not None:
                    return req
            except NotImplementedError:
                pass
        with node.lock:
            index = len(node.log)
            node.log.append((index, key, value))
            node.store[key] = value
            node.last_applied = index
        return node_pb2.ReplicateRequest(
            key=key,
            value=value,
            kind="STATE",
            index=index,
            source=node.node_id,
            modes=modes,
        )

    def _attach_meta(
        self,
        node: Node,
        key: bytes,
        value: bytes,
        modes: node_pb2.Modes,
        req: node_pb2.ReplicateRequest,
    ) -> None:
        conf = node.plugins.get("conflicts")
        exp = getattr(conf, "export_meta", None) if conf is not None else None
        if exp is None:
            return
        try:
            blob = exp(node, key, value, mode(modes, "conflicts"))
        except (NotImplementedError, TypeError):
            return
        if blob:
            req.meta = blob

    def _hint(self, peer: str, req: node_pb2.ReplicateRequest) -> None:
        held = self.hints.setdefault(peer, [])
        key = req.key
        held[:] = [old for old in held if old.key != key]
        held.append(req)

    def _drop_hint(self, peer: str, key: bytes) -> None:
        held = self.hints.get(peer)
        if not held:
            return
        self.hints[peer] = [old for old in held if old.key != key]
        if not self.hints[peer]:
            self.hints.pop(peer, None)
