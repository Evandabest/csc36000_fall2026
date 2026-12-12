"""Op-log CRDT, version-vector CRDT, and last-writer-wins. Heal after a split."""
from __future__ import annotations

import time
from typing import Any

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import RpcFailed, decode_meta, encode_meta, mode


def _tokens(blob: bytes) -> list[str]:
    if not blob:
        return []
    return [t for t in blob.decode("utf-8", "replace").split(",") if t]


def _join(parts: list[str] | set[str]) -> bytes:
    return ",".join(sorted(set(parts))).encode("utf-8")


class Plugin(PluginBase):
    def __init__(self) -> None:
        self.ops: dict[bytes, dict[str, dict[str, Any]]] = {}
        self.vv: dict[bytes, dict[str, int]] = {}
        self.lww: dict[bytes, tuple[float, str]] = {}
        self.local_seq: int = 0

    def combine(self, left: bytes, right: bytes, merge_mode: str) -> bytes:
        merge_mode = (merge_mode or "APP_RECONCILE").upper()
        if merge_mode == "APP_RECONCILE":
            return right
        return _join(_tokens(left) + _tokens(right))

    def on_write(self, node: Node, key: bytes, incoming: bytes, merge_mode: str) -> bytes:
        merge_mode = (merge_mode or "APP_RECONCILE").upper()
        self.local_seq += 1
        src = node.node_id
        if merge_mode == "OP_CRDT":
            return self._apply_op(key, src, incoming)
        if merge_mode == "STATE_CRDT":
            return self._apply_state(node, key, src, incoming)
        now = time.time()
        self.lww[key] = (now, src)
        return incoming

    def export_meta(self, node: Node, key: bytes, value: bytes, merge_mode: str) -> bytes:
        merge_mode = (merge_mode or "APP_RECONCILE").upper()
        if merge_mode == "OP_CRDT":
            return encode_meta(
                {"mode": "OP_CRDT", "ops": list(self.ops.get(key, {}).values())}
            )
        if merge_mode == "STATE_CRDT":
            return encode_meta({"mode": "STATE_CRDT", "vv": dict(self.vv.get(key, {}))})
        ts, src = self.lww.get(key, (time.time(), node.node_id))
        return encode_meta({"mode": "APP_RECONCILE", "ts": ts, "src": src})

    def on_replicate(
        self, node: Node, request: node_pb2.ReplicateRequest
    ) -> node_pb2.ReplicateResponse:
        key = request.key
        if not key:
            return node_pb2.ReplicateResponse(ok=True, applied_index=node.last_applied)
        meta = decode_meta(request.meta)
        merge_mode = mode(request.modes, "conflicts").upper() or str(meta.get("mode") or "").upper()
        if merge_mode == "OP_CRDT":
            value = self._merge_ops(key, request, meta)
        elif merge_mode == "STATE_CRDT":
            value = self._merge_vv(node, key, request, meta)
        elif merge_mode == "APP_RECONCILE":
            value = self._merge_lww(node, key, request, meta)
        else:
            value = request.value
            with node.lock:
                node.store[key] = value
        self._append_log(node, request, value)
        return node_pb2.ReplicateResponse(ok=True, applied_index=node.last_applied)

    def heal(self, node: Node, modes: node_pb2.Modes) -> None:
        merge_mode = mode(modes, "conflicts")
        with node.lock:
            items = list(node.store.items())
        for key, value in items:
            blob = self.export_meta(node, key, value, merge_mode)
            req = node_pb2.ReplicateRequest(
                key=key,
                value=value,
                kind="STATE",
                source=node.node_id,
                modes=modes,
                meta=blob,
            )
            for peer in node.other_nodes():
                try:
                    node.rpc(peer, "Replicate", req, timeout_s=1.0)
                except RpcFailed:
                    continue

    def _apply_op(self, key: bytes, src: str, incoming: bytes) -> bytes:
        op_id = f"{src}:{self.local_seq}"
        bucket = self.ops.setdefault(key, {})
        bucket[op_id] = {"id": op_id, "src": src, "add": _tokens(incoming)}
        return _join(t for op in bucket.values() for t in op.get("add") or [])

    def _apply_state(self, node: Node, key: bytes, src: str, incoming: bytes) -> bytes:
        vv = self.vv.setdefault(key, {})
        vv[src] = int(vv.get(src, 0)) + 1
        with node.lock:
            existing = node.store.get(key, b"")
        return _join(_tokens(existing) + _tokens(incoming))

    def _merge_ops(
        self, key: bytes, request: node_pb2.ReplicateRequest, meta: dict[str, Any]
    ) -> bytes:
        bucket = self.ops.setdefault(key, {})
        incoming_ops = meta.get("ops") or []
        if isinstance(incoming_ops, list):
            for op in incoming_ops:
                if isinstance(op, dict) and op.get("id"):
                    bucket[str(op["id"])] = op
        if not incoming_ops and request.value:
            oid = f"{request.source}:wire:{int(request.index)}"
            bucket[oid] = {
                "id": oid,
                "src": request.source,
                "add": _tokens(request.value),
            }
        return _join(t for op in bucket.values() for t in (op.get("add") or []))

    def _merge_vv(
        self,
        node: Node,
        key: bytes,
        request: node_pb2.ReplicateRequest,
        meta: dict[str, Any],
    ) -> bytes:
        mine = self.vv.setdefault(key, {})
        theirs = meta.get("vv") or {}
        if isinstance(theirs, dict):
            for nid, count in theirs.items():
                mine[str(nid)] = max(int(count), int(mine.get(str(nid), 0)))
        src = request.source or ""
        if src:
            mine[src] = max(int(mine.get(src, 0)), 1)
        with node.lock:
            existing = node.store.get(key, b"")
        return _join(_tokens(existing) + _tokens(request.value))

    def _merge_lww(
        self,
        node: Node,
        key: bytes,
        request: node_pb2.ReplicateRequest,
        meta: dict[str, Any],
    ) -> bytes:
        their_ts = float(meta.get("ts") or 0.0)
        their_src = str(meta.get("src") or request.source or "")
        mine_ts, mine_src = self.lww.get(key, (0.0, ""))
        with node.lock:
            have = key in node.store
            existing = node.store.get(key, b"")
        if not have or (their_ts, their_src) >= (mine_ts, mine_src):
            self.lww[key] = (their_ts, their_src)
            return request.value
        return existing

    def _append_log(
        self, node: Node, request: node_pb2.ReplicateRequest, value: bytes
    ) -> None:
        with node.lock:
            node.store[request.key] = value
            idx = int(request.index)
            if idx >= 0 and (not node.log or node.log[-1][0] < idx):
                node.log.append((idx, request.key, value))
            node.last_applied = max(node.last_applied, idx)
