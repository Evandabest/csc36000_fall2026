"""Behavior tests. Keys/timings differ from week06/README.md. Cluster size is not 3."""
from __future__ import annotations

import os
import unittest

from harness import Cluster, modes
from platform import node_pb2

WEEK06 = os.environ["CSC36000_WEEK06"]
ROLE = os.environ.get("CSC36000_ROLE", "all")
N = 5


def skip_unless(*roles: str):
    return unittest.skipUnless(ROLE in roles or ROLE == "all", f"role={ROLE}")


def cluster() -> Cluster:
    return Cluster(WEEK06, n=N)


class PlacementTests(unittest.TestCase):
    @skip_unless("partitioning")
    def test_hash_mod_spreads_and_add_node_moves_most(self):
        with cluster() as c:
            keys = [f"hk{i:03d}".encode() for i in range(40)]
            md = modes(partitioning="HASH_MOD", request_routing="FORWARD", write_completion="ACK_ONE")
            for k in keys:
                r = c.stub(0).Write(node_pb2.WriteRequest(key=k, value=b"x", modes=md), timeout=4)
                self.assertTrue(r.ok, r.error)
            st = c.stub(0).Status(node_pb2.StatusRequest(), timeout=2)
            owners = dict(st.owners)
            used = set(owners.values())
            self.assertGreaterEqual(len(used), 2, owners)
            before = dict(owners)
            new_id = f"n{c.n}"
            c.stub(0).AddNode(
                node_pb2.AddNodeRequest(node_id=new_id, host="127.0.0.1", port=1, modes=md),
                timeout=2,
            )
            st2 = c.stub(0).Status(node_pb2.StatusRequest(), timeout=2)
            after = dict(st2.owners)
            moved = sum(1 for k, o in before.items() if after.get(k) != o)
            self.assertGreaterEqual(moved, int(0.5 * len(before)), (moved, before, after))

    @skip_unless("partitioning")
    def test_slots_moves_fewer_than_half(self):
        with cluster() as c:
            keys = [f"sk{i:03d}".encode() for i in range(40)]
            md = modes(partitioning="SLOTS", request_routing="FORWARD", write_completion="ACK_ONE")
            for k in keys:
                r = c.stub(0).Write(node_pb2.WriteRequest(key=k, value=b"x", modes=md), timeout=4)
                self.assertTrue(r.ok, r.error)
            st = c.stub(0).Status(node_pb2.StatusRequest(), timeout=2)
            before = dict(st.owners)
            new_id = f"n{c.n}"
            c.stub(0).AddNode(
                node_pb2.AddNodeRequest(node_id=new_id, host="127.0.0.1", port=1, modes=md),
                timeout=2,
            )
            after = dict(c.stub(0).Status(node_pb2.StatusRequest(), timeout=2).owners)
            moved = sum(1 for k, o in before.items() if after.get(k) != o)
            self.assertLess(moved, int(0.45 * max(1, len(before))), (moved, len(before)))

    @skip_unless("partitioning")
    def test_item_pin_rejected_directory_pin_holds(self):
        with cluster() as c:
            md_item = modes(partitioning="ITEM")
            pin = c.stub(0).AddNode(
                node_pb2.AddNodeRequest(node_id="n1", pin_key=b"hotkey", modes=md_item),
                timeout=2,
            )
            self.assertFalse(pin.ok)
            md_dir = modes(partitioning="DIRECTORY", request_routing="FORWARD", write_completion="ACK_ONE")
            c.stub(0).AddNode(
                node_pb2.AddNodeRequest(node_id="n1", pin_key=b"pinned", modes=md_dir),
                timeout=2,
            )
            r = c.stub(0).Write(
                node_pb2.WriteRequest(key=b"pinned", value=b"held", modes=md_dir), timeout=4
            )
            self.assertTrue(r.ok, r.error)
            c.stub(0).AddNode(
                node_pb2.AddNodeRequest(
                    node_id=f"n{c.n}", host="127.0.0.1", port=1, modes=md_dir
                ),
                timeout=2,
            )
            st = c.stub(0).Status(node_pb2.StatusRequest(), timeout=2)
            self.assertEqual(dict(st.owners).get(b"pinned".hex()), "n1")

    @skip_unless("partitioning")
    def test_directory_pin_moves_bytes(self):
        with cluster() as c:
            md = modes(
                partitioning="DIRECTORY",
                request_routing="FORWARD",
                write_completion="ACK_ONE",
            )
            key = _write_owned_by(c, "n0", "pinb", b"held", md)
            c.stub(0).AddNode(
                node_pb2.AddNodeRequest(node_id="n1", pin_key=key, modes=md),
                timeout=2,
            )
            c.stub(0).Rebalance(node_pb2.RebalanceRequest(modes=md), timeout=4)
            got = c.stub(1).Read(
                node_pb2.ReadRequest(
                    key=key,
                    modes=modes(partitioning="DIRECTORY", request_routing="CLIENT_AWARE"),
                ),
                timeout=3,
            )
            self.assertTrue(got.found, got.error)
            self.assertEqual(got.value, b"held")


def _write_owned_by(c, owner: str, prefix: str, value: bytes, md) -> bytes:
    for i in range(80):
        k = f"{prefix}{i}".encode()
        r = c.stub(0).Write(node_pb2.WriteRequest(key=k, value=value, modes=md), timeout=4)
        if r.ok and r.owner == owner:
            return k
    raise AssertionError(f"no key owned by {owner}")


class AckTests(unittest.TestCase):
    @skip_unless("write_completion")
    def test_ack_one_returns_while_node_paused(self):
        with cluster() as c:
            md = modes(write_completion="ACK_ONE", request_routing="FORWARD", partitioning="HASH_MOD")
            key = _write_owned_by(c, "n0", "q9x", b"seed", md)
            c.fault(c.n - 1, pause=True)
            r = c.stub(0).Write(
                node_pb2.WriteRequest(key=key, value=b"qv", modes=md), timeout=4
            )
            self.assertTrue(r.ok, r.error)

    @skip_unless("write_completion")
    def test_ack_all_fails_while_node_paused(self):
        with cluster() as c:
            md_one = modes(write_completion="ACK_ONE", request_routing="FORWARD", partitioning="HASH_MOD")
            key = _write_owned_by(c, "n0", "q8x", b"seed", md_one)
            c.fault(c.n - 1, pause=True)
            md = modes(write_completion="ACK_ALL", request_routing="FORWARD", partitioning="HASH_MOD")
            r = c.stub(0).Write(
                node_pb2.WriteRequest(key=key, value=b"qv", modes=md), timeout=8
            )
            self.assertFalse(r.ok)

    @skip_unless("write_completion")
    def test_ack_quorum_is_majority_of_membership(self):
        with cluster() as c:
            md = modes(write_completion="ACK_QUORUM", request_routing="FORWARD", partitioning="HASH_MOD")
            key = _write_owned_by(c, "n0", "q7x", b"seed", md)
            # Five members, majority 3. Pause two: still 3 can ack.
            c.fault(c.n - 1, pause=True)
            c.fault(c.n - 2, pause=True)
            r = c.stub(0).Write(
                node_pb2.WriteRequest(key=key, value=b"qv", modes=md), timeout=8
            )
            self.assertTrue(r.ok, r.error)
            # Pause a third: only 2 can ack.
            c.fault(c.n - 3, pause=True)
            r2 = c.stub(0).Write(
                node_pb2.WriteRequest(key=key, value=b"qw", modes=md), timeout=8
            )
            self.assertFalse(r2.ok)

    @skip_unless("write_completion")
    def test_ack_one_read_repair_after_unpause(self):
        with cluster() as c:
            md = modes(
                write_completion="ACK_ONE",
                request_routing="FORWARD",
                partitioning="HASH_MOD",
            )
            key = _write_owned_by(c, "n0", "repq", b"seed", md)
            c.fault(c.n - 1, pause=True)
            r = c.stub(0).Write(
                node_pb2.WriteRequest(key=key, value=b"later", modes=md), timeout=4
            )
            self.assertTrue(r.ok, r.error)
            c.fault(c.n - 1, pause=False)
            got = c.stub(c.n - 1).Read(
                node_pb2.ReadRequest(
                    key=key,
                    modes=modes(partitioning="HASH_MOD", request_routing="CLIENT_AWARE"),
                ),
                timeout=4,
            )
            self.assertTrue(got.found, got.error)
            self.assertEqual(got.value, b"later")


class ReplicationTests(unittest.TestCase):
    @skip_unless("replication")
    def test_state_catch_up_after_pause(self):
        with cluster() as c:
            md = modes(replication="STATE", write_completion="ACK_ONE", request_routing="FORWARD", partitioning="HASH_MOD")
            key = _write_owned_by(c, "n0", "rk", b"seed", md)
            c.fault(c.n - 1, pause=True)
            r = c.stub(0).Write(
                node_pb2.WriteRequest(key=key, value=b"one", modes=md), timeout=4
            )
            self.assertTrue(r.ok, r.error)
            c.fault(c.n - 1, pause=False)
            c.stub(0).Rebalance(node_pb2.RebalanceRequest(modes=md), timeout=4)
            got = c.stub(c.n - 1).Read(
                node_pb2.ReadRequest(
                    key=key,
                    modes=modes(partitioning="HASH_MOD", request_routing="CLIENT_AWARE", replication="STATE"),
                ),
                timeout=3,
            )
            self.assertTrue(got.found)
            self.assertEqual(got.value, b"one")

    @skip_unless("replication")
    def test_log_catch_up_applies_in_order(self):
        with cluster() as c:
            md = modes(
                replication="LOG",
                write_completion="ACK_ONE",
                request_routing="FORWARD",
                partitioning="HASH_MOD",
            )
            key = _write_owned_by(c, "n0", "lgk", b"seed", md)
            c.fault(c.n - 1, pause=True)
            self.assertTrue(
                c.stub(0)
                .Write(node_pb2.WriteRequest(key=key, value=b"one", modes=md), timeout=4)
                .ok
            )
            self.assertTrue(
                c.stub(0)
                .Write(node_pb2.WriteRequest(key=key, value=b"two", modes=md), timeout=4)
                .ok
            )
            c.fault(c.n - 1, pause=False)
            c.stub(0).Rebalance(node_pb2.RebalanceRequest(modes=md), timeout=4)
            got = c.stub(c.n - 1).Read(
                node_pb2.ReadRequest(
                    key=key,
                    modes=modes(
                        partitioning="HASH_MOD",
                        request_routing="CLIENT_AWARE",
                        replication="LOG",
                    ),
                ),
                timeout=3,
            )
            self.assertTrue(got.found)
            self.assertEqual(got.value, b"two")


class RoutingTests(unittest.TestCase):
    @skip_unless("request_routing")
    def test_client_aware_rejects_wrong_node(self):
        with cluster() as c:
            md = modes(partitioning="HASH_MOD", request_routing="CLIENT_AWARE", write_completion="ACK_ONE")
            rejected_key = None
            rejected_owner = None
            for i in range(120):
                k = f"rk{i}".encode()
                r = c.stub(0).Write(node_pb2.WriteRequest(key=k, value=b"z", modes=md), timeout=3)
                if (not r.ok) and r.error == "not owner" and r.owner and r.owner != "n0":
                    rejected_key, rejected_owner = k, r.owner
                    break
                if r.ok and r.owner == "n0":
                    continue
            self.assertIsNotNone(rejected_key)
            got = c.stub_named(rejected_owner).Read(
                node_pb2.ReadRequest(
                    key=rejected_key, modes=modes(partitioning="HASH_MOD", request_routing="FORWARD")
                ),
                timeout=3,
            )
            self.assertFalse(got.found)

    @skip_unless("request_routing")
    def test_forward_stores_on_owner(self):
        with cluster() as c:
            md = modes(partitioning="HASH_MOD", request_routing="FORWARD", write_completion="ACK_ONE")
            found_key = None
            found_owner = None
            for i in range(80):
                k = f"fw{i}".encode()
                r = c.stub(0).Write(node_pb2.WriteRequest(key=k, value=b"Z", modes=md), timeout=4)
                self.assertTrue(r.ok, r.error)
                if r.owner and r.owner != "n0":
                    found_key, found_owner = k, r.owner
                    break
            self.assertIsNotNone(found_key)
            got = c.stub_named(found_owner).Read(
                node_pb2.ReadRequest(key=found_key, modes=md), timeout=3
            )
            self.assertTrue(got.found)
            self.assertEqual(got.value, b"Z")

    @skip_unless("request_routing")
    def test_forward_stops_at_hop_limit(self):
        with cluster() as c:
            md = modes(
                partitioning="HASH_MOD",
                request_routing="FORWARD",
                write_completion="ACK_ONE",
            )
            key = None
            for i in range(80):
                k = f"hp{i}".encode()
                probe = c.stub(0).Write(
                    node_pb2.WriteRequest(key=k, value=b"p", modes=md), timeout=4
                )
                if probe.ok and probe.owner and probe.owner != "n0":
                    key = k
                    break
            self.assertIsNotNone(key)
            r = c.stub(0).Write(
                node_pb2.WriteRequest(key=key, value=b"Z", modes=md, hop=8),
                timeout=4,
            )
            self.assertFalse(r.ok)
            self.assertEqual(r.error, "hop limit")


class MergeTests(unittest.TestCase):
    @skip_unless("conflicts")
    def test_op_crdt_union_vs_lww(self):
        with cluster() as c:
            md = modes(conflicts="OP_CRDT", write_completion="ACK_ONE", request_routing="FORWARD", leader_replication="LEADERLESS")
            c.stub(0).Write(
                node_pb2.WriteRequest(key=b"mk", value=b"a,b", modes=md), timeout=4
            )
            r = c.stub(0).Write(
                node_pb2.WriteRequest(key=b"mk", value=b"b,c", modes=md), timeout=4
            )
            self.assertTrue(r.ok, r.error)
            got = c.stub(0).Read(node_pb2.ReadRequest(key=b"mk", modes=md), timeout=3)
            parts = set(got.value.decode().split(","))
            self.assertEqual(parts, {"a", "b", "c"})
            md_lww = modes(conflicts="APP_RECONCILE", write_completion="ACK_ONE")
            c.stub(0).Write(
                node_pb2.WriteRequest(key=b"mk2", value=b"a,b", modes=md_lww), timeout=4
            )
            c.stub(0).Write(
                node_pb2.WriteRequest(key=b"mk2", value=b"b,c", modes=md_lww), timeout=4
            )
            got2 = c.stub(0).Read(node_pb2.ReadRequest(key=b"mk2", modes=md_lww), timeout=3)
            self.assertEqual(got2.value, b"b,c")

    @skip_unless("conflicts")
    def test_op_crdt_heals_after_split(self):
        with cluster() as c:
            c.partition([[0], list(range(1, c.n))])
            md = modes(
                conflicts="OP_CRDT",
                leader_replication="LEADERLESS",
                write_completion="ACK_ONE",
            )
            a = c.stub(0).Write(
                node_pb2.WriteRequest(key=b"splitm", value=b"a,b", modes=md), timeout=4
            )
            b = c.stub(1).Write(
                node_pb2.WriteRequest(key=b"splitm", value=b"b,c", modes=md), timeout=4
            )
            self.assertTrue(a.ok, a.error)
            self.assertTrue(b.ok, b.error)
            c.heal()
            md_rb = modes(conflicts="OP_CRDT")
            c.stub(0).Rebalance(node_pb2.RebalanceRequest(modes=md_rb), timeout=4)
            c.stub(1).Rebalance(node_pb2.RebalanceRequest(modes=md_rb), timeout=4)
            local = modes(conflicts="OP_CRDT", request_routing="CLIENT_AWARE")
            g0 = c.stub(0).Read(node_pb2.ReadRequest(key=b"splitm", modes=local), timeout=3)
            g1 = c.stub(1).Read(node_pb2.ReadRequest(key=b"splitm", modes=local), timeout=3)
            self.assertEqual(set(g0.value.decode().split(",")), {"a", "b", "c"})
            self.assertEqual(set(g1.value.decode().split(",")), {"a", "b", "c"})

    @skip_unless("conflicts")
    def test_app_reconcile_does_not_union_after_split(self):
        with cluster() as c:
            c.partition([[0], list(range(1, c.n))])
            md = modes(
                conflicts="APP_RECONCILE",
                leader_replication="LEADERLESS",
                write_completion="ACK_ONE",
            )
            self.assertTrue(
                c.stub(0)
                .Write(node_pb2.WriteRequest(key=b"lwwk", value=b"a,b", modes=md), timeout=4)
                .ok
            )
            self.assertTrue(
                c.stub(1)
                .Write(node_pb2.WriteRequest(key=b"lwwk", value=b"b,c", modes=md), timeout=4)
                .ok
            )
            c.heal()
            md_rb = modes(conflicts="APP_RECONCILE")
            c.stub(0).Rebalance(node_pb2.RebalanceRequest(modes=md_rb), timeout=4)
            c.stub(1).Rebalance(node_pb2.RebalanceRequest(modes=md_rb), timeout=4)
            local = modes(conflicts="APP_RECONCILE", request_routing="CLIENT_AWARE")
            g0 = c.stub(0).Read(node_pb2.ReadRequest(key=b"lwwk", modes=local), timeout=3)
            self.assertIn(g0.value, (b"a,b", b"b,c"))
            self.assertNotEqual(set(g0.value.decode().split(",")), {"a", "b", "c"})


class AdmissionElectionTests(unittest.TestCase):
    @skip_unless("leader_replication")
    def test_leaderless_split_both_sides_write(self):
        with cluster() as c:
            c.partition([[0], list(range(1, c.n))])
            md = modes(leader_replication="LEADERLESS", write_completion="ACK_ONE", request_routing="FORWARD")
            a = c.stub(0).Write(
                node_pb2.WriteRequest(key=b"splitk", value=b"L", modes=md), timeout=4
            )
            b = c.stub(1).Write(
                node_pb2.WriteRequest(key=b"splitk", value=b"R", modes=md), timeout=4
            )
            self.assertTrue(a.ok, a.error)
            self.assertTrue(b.ok, b.error)

    @skip_unless("leader_replication")
    def test_single_leader_forwards_then_fails_when_isolated(self):
        with cluster() as c:
            md = modes(
                leader_replication="SINGLE_LEADER",
                write_completion="ACK_ONE",
                request_routing="FORWARD",
                partitioning="HASH_MOD",
            )
            key = _write_owned_by(c, "n1", "sld", b"seed", md)
            r = c.stub(1).Write(
                node_pb2.WriteRequest(key=key, value=b"via-leader", modes=md), timeout=4
            )
            self.assertTrue(r.ok, r.error)
            c.partition([[0], list(range(1, c.n))])
            r2 = c.stub(1).Write(
                node_pb2.WriteRequest(key=key, value=b"after-split", modes=md), timeout=4
            )
            self.assertFalse(r2.ok)
            self.assertEqual(r2.error, "not leader")

    @skip_unless("leader_election")
    def test_bully_split_two_leaders_raft_minority_none(self):
        with cluster() as c:
            # 2 vs 3 on five members. Majority is 3.
            c.partition([[0, 1], [2, 3, 4]])
            md_b = modes(leader_election="BULLY")
            e0 = c.stub(0).Elect(node_pb2.ElectRequest(modes=md_b), timeout=3)
            e4 = c.stub(4).Elect(node_pb2.ElectRequest(modes=md_b), timeout=3)
            self.assertEqual(e0.leader, "n1")
            self.assertEqual(e4.leader, "n4")
            md_r = modes(leader_election="RAFT_STYLE")
            r0 = c.stub(0).Elect(node_pb2.ElectRequest(modes=md_r), timeout=3)
            self.assertEqual(r0.leader, "")
            r4 = c.stub(4).Elect(node_pb2.ElectRequest(modes=md_r), timeout=3)
            self.assertIn(r4.leader, ("n2", "n3", "n4"))


class SessionTests(unittest.TestCase):
    @skip_unless("session_models")
    def test_read_own_writes_follows_write(self):
        with cluster() as c:
            md = modes(session_models="READ_OWN_WRITES", write_completion="ACK_ONE", request_routing="FORWARD")
            r = c.stub(0).Write(
                node_pb2.WriteRequest(
                    key=b"sessk", value=b"mine", session_id="s9", modes=md
                ),
                timeout=4,
            )
            self.assertTrue(r.ok, r.error)
            got = c.stub(0).Read(
                node_pb2.ReadRequest(key=b"sessk", session_id="s9", modes=md), timeout=3
            )
            self.assertEqual(got.value, b"mine")

    @skip_unless("session_models")
    def test_read_own_writes_from_another_node(self):
        with cluster() as c:
            md = modes(
                session_models="READ_OWN_WRITES",
                write_completion="ACK_ONE",
                request_routing="FORWARD",
            )
            c.fault(1, pause=True)
            r = c.stub(0).Write(
                node_pb2.WriteRequest(
                    key=b"sessk2", value=b"mine", session_id="s9", modes=md
                ),
                timeout=4,
            )
            self.assertTrue(r.ok, r.error)
            c.fault(1, pause=False)
            got = c.stub(1).Read(
                node_pb2.ReadRequest(key=b"sessk2", session_id="s9", modes=md), timeout=4
            )
            self.assertEqual(got.value, b"mine")


class WorkflowTxnTests(unittest.TestCase):
    @skip_unless("processing_guarantees")
    def test_at_most_once_can_skip(self):
        with cluster() as c:
            md = modes(processing_guarantees="AT_MOST_ONCE", write_completion="ACK_ONE", request_routing="FORWARD")
            r = c.stub(0).RunStart(
                node_pb2.RunStartRequest(
                    run_id="run9",
                    modes=md,
                    steps=[
                        node_pb2.RunStep(key=b"w1", value=b"1"),
                        node_pb2.RunStep(key=b"w2", value=b"2"),
                    ],
                ),
                timeout=8,
            )
            self.assertIn(r.state, ("completed", "uncertain", "running"))

    @skip_unless("processing_guarantees")
    def test_at_most_once_skips_uncertain_write(self):
        with cluster() as c:
            md = modes(
                processing_guarantees="AT_MOST_ONCE",
                write_completion="ACK_ALL",
                request_routing="FORWARD",
            )
            c.fault(c.n - 1, pause=True)
            r = c.stub(0).RunStart(
                node_pb2.RunStartRequest(
                    run_id="run-skip",
                    modes=md,
                    steps=[
                        node_pb2.RunStep(key=b"w1", value=b"1"),
                        node_pb2.RunStep(key=b"w2", value=b"2"),
                    ],
                ),
                timeout=12,
            )
            self.assertEqual(r.state, "completed")
            self.assertNotIn(b"w1".hex(), list(r.applied))

    @skip_unless("processing_guarantees")
    def test_at_least_once_resumes_after_unpause(self):
        with cluster() as c:
            md = modes(
                processing_guarantees="AT_LEAST_ONCE",
                write_completion="ACK_ALL",
                request_routing="FORWARD",
            )
            c.fault(c.n - 1, pause=True)
            r = c.stub(0).RunStart(
                node_pb2.RunStartRequest(
                    run_id="run-retry",
                    modes=md,
                    steps=[
                        node_pb2.RunStep(key=b"w1", value=b"1"),
                        node_pb2.RunStep(key=b"w2", value=b"2"),
                    ],
                ),
                timeout=12,
            )
            self.assertEqual(r.state, "uncertain")
            c.fault(c.n - 1, pause=False)
            r2 = c.stub(0).RunResume(
                node_pb2.RunResumeRequest(run_id="run-retry", modes=md), timeout=12
            )
            self.assertEqual(r2.state, "completed")
            self.assertIn(b"w1".hex(), list(r2.applied))

    @skip_unless("atomic_commit")
    def test_single_key_only_refuses_two_keys(self):
        with cluster() as c:
            md = modes(atomic_commit="SINGLE_KEY_ONLY", write_completion="ACK_ONE")
            r = c.stub(0).Txn(
                node_pb2.TxnRequest(
                    txn_id="t1",
                    key_a=b"aa",
                    value_a=b"1",
                    key_b=b"bb",
                    value_b=b"2",
                    modes=md,
                ),
                timeout=4,
            )
            self.assertFalse(r.ok)
            self.assertEqual(r.error, "two-key refused")

    @skip_unless("atomic_commit")
    def test_two_pc_commits_both(self):
        with cluster() as c:
            md = modes(atomic_commit="TWO_PC", write_completion="ACK_ONE", request_routing="FORWARD")
            r = c.stub(0).Txn(
                node_pb2.TxnRequest(
                    txn_id="t2",
                    key_a=b"ta",
                    value_a=b"A",
                    key_b=b"tb",
                    value_b=b"B",
                    modes=md,
                ),
                timeout=8,
            )
            self.assertTrue(r.ok, r.error)
            ga = c.stub(0).Read(node_pb2.ReadRequest(key=b"ta", modes=md), timeout=3)
            gb = c.stub(0).Read(node_pb2.ReadRequest(key=b"tb", modes=md), timeout=3)
            self.assertEqual(ga.value, b"A")
            self.assertEqual(gb.value, b"B")

    @skip_unless("atomic_commit")
    def test_two_pc_fails_if_participant_paused(self):
        with cluster() as c:
            md = modes(
                atomic_commit="TWO_PC",
                write_completion="ACK_ONE",
                request_routing="FORWARD",
                partitioning="HASH_MOD",
            )
            key_a = _write_owned_by(c, "n0", "tpa", b"x", md)
            key_b = _write_owned_by(c, "n1", "tpb", b"x", md)
            c.fault(1, pause=True)
            r = c.stub(0).Txn(
                node_pb2.TxnRequest(
                    txn_id="t-block",
                    key_a=key_a,
                    value_a=b"A",
                    key_b=key_b,
                    value_b=b"B",
                    modes=md,
                ),
                timeout=8,
            )
            self.assertFalse(r.ok)
            c.fault(1, pause=False)
            local = modes(partitioning="HASH_MOD", request_routing="CLIENT_AWARE")
            ga = c.stub(0).Read(node_pb2.ReadRequest(key=key_a, modes=local), timeout=3)
            self.assertEqual(ga.value, b"x")
