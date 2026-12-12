"""Forward, directory lookup with a cache and one retry, or reject. Guard hops."""
from __future__ import annotations

import time

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import MAX_HOP, RpcFailed, copy_with_hop, hop_count, mode


class Plugin(PluginBase):
    def __init__(self) -> None:
        self.cache: dict[bytes, tuple[str, float]] = {}
        self.cache_hits: int = 0
        self.cache_misses: int = 0
        self.ttl_s: float = 5.0

    def _action(self, routing_mode: str) -> str:
        routing_mode = (routing_mode or "FORWARD").upper()
        if routing_mode == "CLIENT_AWARE":
            return "reject"
        if routing_mode == "DIRECTORY_TIER":
            return "lookup"
        return "forward"

    def on_write(
        self, node: Node, request: node_pb2.WriteRequest, owner: str
    ) -> node_pb2.WriteResponse | None:
        if owner == node.node_id:
            return None
        if hop_count(request) > MAX_HOP:
            return node_pb2.WriteResponse(ok=False, error="hop limit", owner=owner)
        action = self._action(mode(request.modes, "request_routing"))
        if action == "reject":
            return node_pb2.WriteResponse(ok=False, error="not owner", owner=owner)
        target = self._target(node, request.key, request.modes, owner, action)
        if target == node.node_id:
            return None
        return self._send_write(node, request, owner, target, action, retry=True)

    def on_read(
        self, node: Node, request: node_pb2.ReadRequest, owner: str
    ) -> node_pb2.ReadResponse | None:
        with node.lock:
            local = request.key in node.store
        if owner == node.node_id or local:
            return None
        if hop_count(request) > MAX_HOP:
            return node_pb2.ReadResponse(ok=False, error="hop limit", served_by=node.node_id)
        action = self._action(mode(request.modes, "request_routing"))
        if action == "reject":
            return node_pb2.ReadResponse(ok=False, error="not owner", served_by=node.node_id)
        target = self._target(node, request.key, request.modes, owner, action)
        if target == node.node_id:
            return None
        return self._send_read(node, request, target, action, retry=True)

    def _target(
        self,
        node: Node,
        key: bytes,
        modes: node_pb2.Modes,
        owner: str,
        action: str,
    ) -> str:
        if action != "lookup":
            return owner
        cached = self._cached(key)
        if cached:
            self.cache_hits += 1
            return cached
        self.cache_misses += 1
        looked = self._lookup(node, key, modes)
        if looked:
            self.cache[key] = (looked, time.time())
            return looked
        return owner

    def _cached(self, key: bytes) -> str:
        item = self.cache.get(key)
        if not item:
            return ""
        owner, ts = item
        if time.time() - ts > self.ttl_s:
            self.cache.pop(key, None)
            return ""
        return owner

    def _lookup(self, node: Node, key: bytes, modes: node_pb2.Modes) -> str:
        place = mode(modes, "partitioning")
        directories = list(node.nodes[:2]) or [node.node_id]
        for directory in directories:
            if directory == node.node_id:
                return node._owner(key, place)
            try:
                st = node.rpc(directory, "Status", node_pb2.StatusRequest(), timeout_s=1.0)
            except RpcFailed:
                continue
            mapped = dict(st.owners).get(key.hex())
            if mapped:
                return mapped
        return self._cached(key)

    def _send_write(
        self,
        node: Node,
        request: node_pb2.WriteRequest,
        owner: str,
        target: str,
        action: str,
        retry: bool,
    ) -> node_pb2.WriteResponse:
        fwd = copy_with_hop(request)
        if hop_count(fwd) > MAX_HOP:
            return node_pb2.WriteResponse(ok=False, error="hop limit", owner=owner)
        try:
            resp = node.rpc(target, "Write", fwd, timeout_s=3.0)
        except RpcFailed:
            resp = node_pb2.WriteResponse(ok=False, error="forward failed", owner=owner)
        stale = (not resp.ok) and resp.error in ("not owner", "forward failed", "not leader")
        if stale and retry:
            self.cache.pop(request.key, None)
            fresh = self._lookup(node, request.key, request.modes) or owner
            if fresh and fresh != target:
                return self._send_write(node, request, owner, fresh, action, retry=False)
        if resp.ok and target:
            self.cache[request.key] = (target, time.time())
        return resp

    def _send_read(
        self,
        node: Node,
        request: node_pb2.ReadRequest,
        target: str,
        action: str,
        retry: bool,
    ) -> node_pb2.ReadResponse:
        fwd = copy_with_hop(request)
        if hop_count(fwd) > MAX_HOP:
            return node_pb2.ReadResponse(ok=False, error="hop limit", served_by=node.node_id)
        try:
            resp = node.rpc(target, "Read", fwd, timeout_s=2.0)
        except RpcFailed:
            resp = node_pb2.ReadResponse(ok=False, error="forward failed", served_by=node.node_id)
        if (not resp.ok or not resp.found) and retry:
            self.cache.pop(request.key, None)
            fresh = self._lookup(node, request.key, request.modes) or target
            if fresh and fresh != target:
                return self._send_read(node, request, fresh, action, retry=False)
        return resp
