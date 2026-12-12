"""Per-session sequence numbers: read-own-writes wait/pull; monotonic refuse older."""
from __future__ import annotations

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import MAX_HOP, RpcFailed, copy_with_hop, hop_count, mode


class Plugin(PluginBase):
    def __init__(self) -> None:
        self.clock: int = 0
        self.key_seq: dict[bytes, int] = {}
        self.write_seq: dict[tuple[str, bytes], int] = {}
        self.write_val: dict[tuple[str, bytes], bytes] = {}
        self.read_seq: dict[tuple[str, bytes], int] = {}

    def on_write(self, node: Node, request: node_pb2.WriteRequest, value: bytes) -> None:
        self.clock += 1
        seq = self.clock
        self.key_seq[request.key] = seq
        if not request.session_id:
            return
        sid = request.session_id
        self.write_seq[(sid, request.key)] = seq
        self.write_val[(sid, request.key)] = value

    def on_read(
        self, node: Node, request: node_pb2.ReadRequest, owner: str
    ) -> node_pb2.ReadResponse | None:
        sess_mode = mode(request.modes, "session_models").upper()
        if not request.session_id or sess_mode in ("", "NO_SESSION"):
            return None
        if hop_count(request) > 0:
            return None
        if hop_count(request) > MAX_HOP:
            return node_pb2.ReadResponse(ok=False, error="hop limit")
        sid = request.session_id
        key = request.key
        local_seq = int(self.key_seq.get(key, 0))
        with node.lock:
            has_local = key in node.store
            local = node.store.get(key, b"")

        if sess_mode == "READ_OWN_WRITES":
            return self._read_own_writes(
                node, request, owner, sid, key, local_seq, has_local, local
            )
        if sess_mode == "MONOTONIC_READS":
            return self._monotonic(
                node, request, owner, sid, key, local_seq, has_local, local
            )
        return None

    def _read_own_writes(
        self,
        node: Node,
        request: node_pb2.ReadRequest,
        owner: str,
        sid: str,
        key: bytes,
        local_seq: int,
        has_local: bool,
        local: bytes,
    ) -> node_pb2.ReadResponse:
        want = self.write_seq.get((sid, key))
        expected = self.write_val.get((sid, key))
        if want is not None and has_local and local_seq >= want:
            if expected is None or local == expected or local_seq >= want:
                return self._serve(node, request, sid, key, local, local_seq, True)
        for _ in range(3):
            pulled = self._pull(node, request, owner)
            if pulled is not None:
                seq = max(local_seq, want or 0, self.key_seq.get(key, 0))
                self.key_seq[key] = seq
                return self._serve(node, request, sid, key, pulled, seq, True)
            if want is None:
                break
        if has_local:
            return self._serve(node, request, sid, key, local, local_seq, True)
        return node_pb2.ReadResponse(ok=True, found=False, served_by=node.node_id)

    def _monotonic(
        self,
        node: Node,
        request: node_pb2.ReadRequest,
        owner: str,
        sid: str,
        key: bytes,
        local_seq: int,
        has_local: bool,
        local: bytes,
    ) -> node_pb2.ReadResponse:
        last = int(self.read_seq.get((sid, key), 0))
        if has_local and local_seq >= last:
            return self._serve(node, request, sid, key, local, local_seq, True)
        pulled = self._pull(node, request, owner)
        if pulled is not None:
            seq = max(local_seq, last, self.key_seq.get(key, 0))
            if seq < last:
                return node_pb2.ReadResponse(
                    ok=False, error="stale read", served_by=node.node_id
                )
            self.key_seq[key] = seq
            return self._serve(node, request, sid, key, pulled, seq, True)
        if last and (not has_local or local_seq < last):
            return node_pb2.ReadResponse(
                ok=False, error="stale read", served_by=node.node_id
            )
        return self._serve(node, request, sid, key, local, local_seq, has_local)

    def _serve(
        self,
        node: Node,
        request: node_pb2.ReadRequest,
        sid: str,
        key: bytes,
        value: bytes,
        seq: int,
        found: bool,
    ) -> node_pb2.ReadResponse:
        if found:
            self.read_seq[(sid, key)] = seq
            with node.lock:
                node.sessions_read.setdefault(sid, {})[key] = value
        return node_pb2.ReadResponse(
            ok=True, value=value, found=found, served_by=node.node_id
        )

    def _pull(
        self, node: Node, request: node_pb2.ReadRequest, owner: str
    ) -> bytes | None:
        targets: list[str] = []
        if owner and owner != node.node_id:
            targets.append(owner)
        for peer in node.other_nodes():
            if peer not in targets:
                targets.append(peer)
        for peer in targets:
            fwd = copy_with_hop(request)
            if hop_count(fwd) > MAX_HOP:
                break
            try:
                got = node.rpc(peer, "Read", fwd, timeout_s=1.5)
            except RpcFailed:
                continue
            if got.found:
                with node.lock:
                    node.store[request.key] = got.value
                return got.value
        return None
