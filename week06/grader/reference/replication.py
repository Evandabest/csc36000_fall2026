"""State vs log vs snapshot catch-up, with a per-peer next index."""
from __future__ import annotations

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import RpcFailed, decode_store, encode_store, mode

SNAPSHOT_BEHIND = 2


class Plugin(PluginBase):
    def __init__(self) -> None:
        self.next_index: dict[str, int] = {}
        self.pending: dict[int, tuple[bytes, bytes]] = {}

    def install(
        self, node: Node, key: bytes, value: bytes, modes: node_pb2.Modes
    ) -> node_pb2.ReplicateRequest:
        repl_mode = mode(modes, "replication")
        kind = self._kind(repl_mode, catch_up=False, behind=0)
        with node.lock:
            index = len(node.log)
            node.log.append((index, key, value))
            node.store[key] = value
            node.last_applied = index
        return node_pb2.ReplicateRequest(
            key=key,
            value=value,
            kind=kind,
            index=index,
            source=node.node_id,
            modes=modes,
        )

    def on_replicate(
        self, node: Node, request: node_pb2.ReplicateRequest
    ) -> node_pb2.ReplicateResponse:
        merged = self._conflicts(node, request)
        if merged is not None:
            return merged
        kind = (request.kind or "STATE").upper()
        with node.lock:
            if kind == "SNAPSHOT" and request.snapshot_blob:
                node.store.clear()
                node.store.update(decode_store(request.snapshot_blob))
                node.last_applied = max(node.last_applied, int(request.index))
                return node_pb2.ReplicateResponse(ok=True, applied_index=node.last_applied)
            if not request.key:
                return node_pb2.ReplicateResponse(ok=True, applied_index=node.last_applied)
            index = int(request.index)
            if kind == "LOG":
                return self._apply_log(node, index, request.key, request.value)
            node.store[request.key] = request.value
            if index >= 0 and (not node.log or node.log[-1][0] < index):
                node.log.append((index, request.key, request.value))
            node.last_applied = max(node.last_applied, index)
            return node_pb2.ReplicateResponse(ok=True, applied_index=node.last_applied)

    def catch_up(self, node: Node, modes: node_pb2.Modes) -> None:
        repl_mode = mode(modes, "replication")
        with node.lock:
            log_copy = list(node.log)
            snapshot = encode_store(node.store)
            last = int(node.last_applied)
        for peer in node.other_nodes():
            self._push_peer(node, peer, repl_mode, log_copy, snapshot, last, modes)

    def _push_peer(
        self,
        node: Node,
        peer: str,
        repl_mode: str,
        log_copy: list[tuple[int, bytes, bytes]],
        snapshot: bytes,
        last: int,
        modes: node_pb2.Modes,
    ) -> None:
        nxt = int(self.next_index.get(peer, 0))
        suffix = [e for e in log_copy if e[0] >= nxt]
        kind = self._kind(repl_mode, catch_up=True, behind=len(suffix))
        try:
            if kind == "SNAPSHOT":
                resp = node.rpc(
                    peer,
                    "Replicate",
                    node_pb2.ReplicateRequest(
                        kind="SNAPSHOT",
                        index=last,
                        snapshot_blob=snapshot,
                        source=node.node_id,
                        modes=modes,
                    ),
                    timeout_s=1.5,
                )
                if getattr(resp, "ok", False):
                    self.next_index[peer] = last + 1
                return
            advanced = nxt
            for index, key, value in suffix:
                resp = node.rpc(
                    peer,
                    "Replicate",
                    node_pb2.ReplicateRequest(
                        kind=kind,
                        key=key,
                        value=value,
                        index=index,
                        source=node.node_id,
                        modes=modes,
                    ),
                    timeout_s=1.0,
                )
                if not getattr(resp, "ok", False):
                    break
                advanced = index + 1
            self.next_index[peer] = advanced
        except RpcFailed:
            return

    def _kind(self, repl_mode: str, catch_up: bool, behind: int) -> str:
        repl_mode = (repl_mode or "STATE").upper()
        if catch_up and repl_mode == "LOG_WITH_SNAPSHOT" and behind >= SNAPSHOT_BEHIND:
            return "SNAPSHOT"
        if repl_mode in ("LOG", "LOG_WITH_SNAPSHOT"):
            return "LOG"
        return "STATE"

    def _apply_log(
        self, node: Node, index: int, key: bytes, value: bytes
    ) -> node_pb2.ReplicateResponse:
        if any(e[0] == index for e in node.log):
            return node_pb2.ReplicateResponse(ok=True, applied_index=node.last_applied)
        self.pending[index] = (key, value)
        while True:
            nxt = node.last_applied + 1
            if nxt not in self.pending:
                if node.last_applied < 0 and self.pending:
                    nxt = min(self.pending)
                else:
                    break
            k, v = self.pending.pop(nxt)
            node.store[k] = v
            if not node.log or node.log[-1][0] < nxt:
                node.log.append((nxt, k, v))
            node.last_applied = max(node.last_applied, nxt)
        return node_pb2.ReplicateResponse(ok=True, applied_index=node.last_applied)

    def _conflicts(
        self, node: Node, request: node_pb2.ReplicateRequest
    ) -> node_pb2.ReplicateResponse | None:
        if not request.meta and not mode(request.modes, "conflicts"):
            return None
        conf = node.plugins.get("conflicts")
        fn = getattr(conf, "on_replicate", None) if conf is not None else None
        if fn is None:
            return None
        try:
            return fn(node, request)
        except NotImplementedError:
            return None
