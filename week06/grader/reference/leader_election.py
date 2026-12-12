"""Bully, ring, and Raft-style majority. Not a Raft log."""
from __future__ import annotations

from platform import node_pb2
from platform.node import Node
from platform.plugins.base import PluginBase
from platform.util import RpcFailed, mode


class Plugin(PluginBase):
    def _majority(self, node: Node) -> int:
        return len(node.nodes) // 2 + 1

    def on_elect(self, node: Node, request: node_pb2.ElectRequest) -> node_pb2.ElectResponse:
        el_mode = mode(request.modes, "leader_election").upper() or "BULLY"
        reachable = node.reachable()
        candidate = (request.candidate or "").strip()

        if candidate and candidate != node.node_id:
            return self._on_message(node, request, el_mode, reachable, candidate)

        return self._start(node, request, el_mode, reachable)

    def _on_message(
        self,
        node: Node,
        request: node_pb2.ElectRequest,
        el_mode: str,
        reachable: list[str],
        candidate: str,
    ) -> node_pb2.ElectResponse:
        if el_mode == "RAFT_STYLE":
            if len(reachable) < self._majority(node):
                return node_pb2.ElectResponse(
                    ok=True, granted=False, leader=node.leader, term=node.term
                )
            if int(request.term or 0) >= node.term:
                node.term = int(request.term)
                node.leader = candidate
                return node_pb2.ElectResponse(
                    ok=True, granted=True, leader=node.leader, term=node.term
                )
            return node_pb2.ElectResponse(
                ok=True, granted=False, leader=node.leader, term=node.term
            )

        if el_mode == "BULLY":
            if node.node_id > candidate:
                # Higher id answers and takes over.
                return self._start(node, request, el_mode, reachable)
            node.leader = candidate
            return node_pb2.ElectResponse(
                ok=True, granted=True, leader=node.leader, term=node.term
            )

        # RING: record the candidate if it is further around the ring; otherwise pass on.
        node.leader = max(reachable) if reachable else node.node_id
        return node_pb2.ElectResponse(
            ok=True, granted=True, leader=node.leader, term=node.term
        )

    def _start(
        self,
        node: Node,
        request: node_pb2.ElectRequest,
        el_mode: str,
        reachable: list[str],
    ) -> node_pb2.ElectResponse:
        if el_mode == "RAFT_STYLE":
            if len(reachable) < self._majority(node):
                node.leader = ""
                return node_pb2.ElectResponse(
                    ok=True, granted=False, leader="", term=node.term
                )
            node.term = max(node.term, int(request.term or 0)) + 1
            votes = 1
            for peer in reachable:
                if peer == node.node_id:
                    continue
                try:
                    resp = node.rpc(
                        peer,
                        "Elect",
                        node_pb2.ElectRequest(
                            candidate=node.node_id, term=node.term, modes=request.modes
                        ),
                        timeout_s=1.0,
                    )
                    if resp.granted:
                        votes += 1
                except RpcFailed:
                    pass
            if votes >= self._majority(node):
                node.leader = node.node_id
            else:
                node.leader = ""
            return node_pb2.ElectResponse(
                ok=True, granted=votes >= 1, leader=node.leader, term=node.term
            )

        if el_mode == "RING":
            ordered = sorted(node.nodes)
            idx = ordered.index(node.node_id) if node.node_id in ordered else 0
            winner = node.node_id
            for step in range(1, len(ordered)):
                nxt = ordered[(idx + step) % len(ordered)]
                if nxt not in reachable:
                    continue
                winner = max(winner, nxt)
                try:
                    node.rpc(
                        nxt,
                        "Elect",
                        node_pb2.ElectRequest(candidate=winner, term=node.term, modes=request.modes),
                        timeout_s=0.8,
                    )
                except RpcFailed:
                    pass
            node.leader = max(reachable) if reachable else node.node_id
            return node_pb2.ElectResponse(
                ok=True, granted=True, leader=node.leader, term=node.term
            )

        # BULLY: contact every higher id we can reach. If none answer, we win.
        higher = [n for n in reachable if n > node.node_id]
        if not higher:
            node.leader = node.node_id
            for peer in reachable:
                if peer == node.node_id:
                    continue
                try:
                    node.rpc(
                        peer,
                        "Elect",
                        node_pb2.ElectRequest(
                            candidate=node.node_id, term=node.term, modes=request.modes
                        ),
                        timeout_s=0.8,
                    )
                except RpcFailed:
                    pass
            return node_pb2.ElectResponse(
                ok=True, granted=True, leader=node.leader, term=node.term
            )
        answered = False
        seen_leader = node.node_id
        for h in higher:
            try:
                resp = node.rpc(
                    h,
                    "Elect",
                    node_pb2.ElectRequest(candidate=node.node_id, term=node.term, modes=request.modes),
                    timeout_s=1.0,
                )
                answered = True
                if resp.leader:
                    seen_leader = resp.leader
            except RpcFailed:
                pass
        node.leader = seen_leader if answered else node.node_id
        return node_pb2.ElectResponse(
            ok=True, granted=True, leader=node.leader, term=node.term
        )
