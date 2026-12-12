"""Who may accept a Write: single-leader forward, multileader copy, leaderless local."""
from __future__ import annotations

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import MAX_HOP, RpcFailed, copy_with_hop, hop_count, mode


class Plugin(PluginBase):
    def __init__(self) -> None:
        self.cached_leader: str = ""
        self.cached_term: int = 0
        self.forward_fail: dict[str, int] = {}

    def admit(
        self, node: Node, request: node_pb2.WriteRequest, owner: str
    ) -> node_pb2.WriteResponse | None:
        if hop_count(request) > MAX_HOP:
            return node_pb2.WriteResponse(ok=False, error="hop limit", owner=owner)
        adm = mode(request.modes, "leader_replication").upper()
        if adm == "LEADERLESS":
            return None
        if adm == "MULTI_LEADER":
            return None
        if adm == "SINGLE_LEADER":
            return self._admit_single(node, request, owner)
        if owner == node.node_id:
            return None
        return self._delegate_routing(node, request, owner)

    def after_local_write(
        self,
        node: Node,
        request: node_pb2.WriteRequest,
        value: bytes,
        owner: str,
    ) -> None:
        adm = mode(request.modes, "leader_replication").upper()
        if adm != "MULTI_LEADER":
            return
        req = self._copy_req(node, request.key, value, request.modes)
        for peer in node.other_nodes():
            try:
                node.rpc(peer, "Replicate", req, timeout_s=0.5)
            except RpcFailed:
                continue

    def _admit_single(
        self, node: Node, request: node_pb2.WriteRequest, owner: str
    ) -> node_pb2.WriteResponse | None:
        leader = self._leader_id(node)
        if leader and node.node_id == leader:
            return None
        if not leader or leader not in node.reachable():
            return node_pb2.WriteResponse(ok=False, error="not leader", owner=owner)
        return self._forward_to_leader(node, request, owner, leader)

    def _leader_id(self, node: Node) -> str:
        if node.leader:
            self.cached_leader = node.leader
            self.cached_term = int(node.term or 0)
            return node.leader
        if self.cached_leader and self.cached_leader in node.nodes:
            return self.cached_leader
        return node.nodes[0] if node.nodes else node.node_id

    def _forward_to_leader(
        self,
        node: Node,
        request: node_pb2.WriteRequest,
        owner: str,
        leader: str,
    ) -> node_pb2.WriteResponse:
        fwd = copy_with_hop(request)
        if hop_count(fwd) > MAX_HOP:
            return node_pb2.WriteResponse(ok=False, error="hop limit", owner=owner)
        try:
            resp = node.rpc(leader, "Write", fwd, timeout_s=3.0)
        except RpcFailed:
            self.forward_fail[leader] = self.forward_fail.get(leader, 0) + 1
            refreshed = self._refresh_leader(node, request)
            if refreshed and refreshed != leader and refreshed in node.reachable():
                try:
                    return node.rpc(refreshed, "Write", copy_with_hop(request), timeout_s=2.0)
                except RpcFailed:
                    pass
            return node_pb2.WriteResponse(ok=False, error="not leader", owner=owner)
        if not resp.ok and resp.error == "not leader":
            refreshed = self._refresh_leader(node, request)
            if refreshed and refreshed != leader:
                try:
                    return node.rpc(refreshed, "Write", copy_with_hop(request), timeout_s=2.0)
                except RpcFailed:
                    return node_pb2.WriteResponse(ok=False, error="not leader", owner=owner)
        return resp

    def _refresh_leader(self, node: Node, request: node_pb2.WriteRequest) -> str:
        for peer in node.reachable():
            if peer == node.node_id:
                continue
            try:
                st = node.rpc(peer, "Status", node_pb2.StatusRequest(), timeout_s=0.6)
            except RpcFailed:
                continue
            if st.leader:
                self.cached_leader = st.leader
                self.cached_term = int(st.term or 0)
                node.leader = st.leader
                return st.leader
        return node.leader or self.cached_leader

    def _delegate_routing(
        self, node: Node, request: node_pb2.WriteRequest, owner: str
    ) -> node_pb2.WriteResponse | None:
        routing = node.plugins.get("request_routing")
        fn = getattr(routing, "on_write", None) if routing is not None else None
        if fn is None:
            return node_pb2.WriteResponse(ok=False, error="not owner", owner=owner)
        try:
            got = fn(node, request, owner)
        except NotImplementedError:
            return node_pb2.WriteResponse(ok=False, error="not owner", owner=owner)
        if got is None:
            return None
        return got

    def _copy_req(
        self, node: Node, key: bytes, value: bytes, modes: node_pb2.Modes
    ) -> node_pb2.ReplicateRequest:
        meta = b""
        conf = node.plugins.get("conflicts")
        exp = getattr(conf, "export_meta", None) if conf is not None else None
        if exp is not None:
            try:
                meta = exp(node, key, value, mode(modes, "conflicts")) or b""
            except (NotImplementedError, TypeError):
                meta = b""
        index = 0
        with node.lock:
            if node.log:
                index = int(node.log[-1][0])
        return node_pb2.ReplicateRequest(
            key=key,
            value=value,
            kind="STATE",
            index=index,
            source=node.node_id,
            modes=modes,
            meta=meta,
        )
