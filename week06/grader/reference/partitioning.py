"""Where a key lives, and AddNode / pin / rebalance that actually ship bytes."""
from __future__ import annotations

import hashlib

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import RpcFailed, mode


def _h(key: bytes) -> int:
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


class Plugin(PluginBase):
    def owner(self, node: Node, key: bytes, place_mode: str) -> str:
        nodes = list(node.nodes)
        if not nodes:
            return ""
        n = len(nodes)
        place_mode = (place_mode or "HASH_MOD").upper()
        if place_mode == "DIRECTORY":
            pinned = node.directory.get(key)
            if pinned and pinned in nodes:
                return pinned
            return nodes[_h(key) % n]
        if place_mode == "ITEM":
            return nodes[_h(key) % n]
        if place_mode == "KEY_RANGE":
            return self._range_owner(nodes, key)
        if place_mode == "SLOTS":
            return self._rendezvous(nodes, key)
        return nodes[_h(key) % n]

    def on_add_node(self, node: Node, request: node_pb2.AddNodeRequest) -> node_pb2.StatusResponse:
        place_mode = mode(request.modes, "partitioning").upper()
        if request.pin_key:
            return self._pin(node, request, place_mode)
        self._join(node, request)
        self._share_membership(node, request)
        self._ship(node, place_mode, request.modes)
        return node.status_now()

    def rebalance(self, node: Node, modes: node_pb2.Modes) -> None:
        place_mode = mode(modes, "partitioning") or node.last_partitioning
        self._ship(node, place_mode, modes)

    def _pin(
        self, node: Node, request: node_pb2.AddNodeRequest, place_mode: str
    ) -> node_pb2.StatusResponse:
        if place_mode == "ITEM":
            st = node.status_now()
            st.ok = False
            return st
        with node.lock:
            node.directory[bytes(request.pin_key)] = request.node_id
        self._ship(node, place_mode or "DIRECTORY", request.modes)
        return node.status_now()

    def _join(self, node: Node, request: node_pb2.AddNodeRequest) -> None:
        with node.lock:
            if request.node_id and request.node_id not in node.nodes:
                node.nodes.append(request.node_id)
                node.nodes.sort(key=lambda x: (len(x), x))
            if request.node_id and request.host:
                node.peers[request.node_id] = (request.host, int(request.port or 0))

    def _ship(self, node: Node, place_mode: str, modes: node_pb2.Modes) -> None:
        place_mode = (place_mode or "HASH_MOD").upper()
        with node.lock:
            items = list(node.store.items())
        for key, value in items:
            dest = self.owner(node, key, place_mode)
            if dest == node.node_id:
                continue
            if dest not in node.peers:
                continue
            if not self._send_key(node, dest, key, value, modes):
                continue

    def _send_key(
        self,
        node: Node,
        dest: str,
        key: bytes,
        value: bytes,
        modes: node_pb2.Modes,
    ) -> bool:
        meta = b""
        conf = node.plugins.get("conflicts")
        exp = getattr(conf, "export_meta", None) if conf is not None else None
        if exp is not None:
            try:
                meta = exp(node, key, value, mode(modes, "conflicts")) or b""
            except (NotImplementedError, TypeError):
                meta = b""
        req = node_pb2.ReplicateRequest(
            key=key,
            value=value,
            kind="STATE",
            source=node.node_id,
            modes=modes,
            meta=meta,
        )
        for _ in range(2):
            try:
                resp = node.rpc(dest, "Replicate", req, timeout_s=0.8)
            except RpcFailed:
                continue
            if getattr(resp, "ok", False):
                return True
        return False

    def _rendezvous(self, nodes: list[str], key: bytes) -> str:
        best_n = nodes[0]
        best: int | None = None
        for nid in nodes:
            hv = _h(key + nid.encode("utf-8"))
            if best is None or hv < best:
                best, best_n = hv, nid
        return best_n

    def _range_owner(self, nodes: list[str], key: bytes) -> str:
        n = len(nodes)
        b = key[0] if key else 0
        cuts = [i * 256 // n for i in range(n)]
        idx = 0
        for i, cut in enumerate(cuts):
            if b >= cut:
                idx = i
        return nodes[min(idx, n - 1)]

    def _share_membership(self, node: Node, request: node_pb2.AddNodeRequest) -> None:
        if request.pin_key or not request.node_id:
            return
        if int(request.port or 0) <= 0:
            return
        gossip = node_pb2.AddNodeRequest(
            node_id=request.node_id,
            host=request.host,
            port=0,
            modes=request.modes,
        )
        for peer in node.other_nodes():
            if peer == request.node_id:
                continue
            try:
                node.rpc(peer, "AddNode", gossip, timeout_s=0.5)
            except RpcFailed:
                continue
