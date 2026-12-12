"""Contract: empty plugins still boot and Write/Read locally, for any cluster size."""
from __future__ import annotations

import os
import unittest

from harness import Cluster
from platform import node_pb2

WEEK06 = os.environ["CSC36000_WEEK06"]


class BootTests(unittest.TestCase):
    def _health_and_local_write(self, n: int) -> None:
        with Cluster(WEEK06, n=n) as c:
            for i in range(n):
                r = c.stub(i).Health(node_pb2.HealthRequest(), timeout=1)
                self.assertTrue(r.ok)
                self.assertEqual(r.node_id, f"n{i}")
            write = c.stub(0).Write(
                node_pb2.WriteRequest(key=b"bootk", value=b"bootv"),
                timeout=3,
            )
            self.assertTrue(write.ok, write.error)
            got = c.stub(0).Read(node_pb2.ReadRequest(key=b"bootk"), timeout=3)
            self.assertTrue(got.found)
            self.assertEqual(got.value, b"bootv")

    def test_two_nodes_health_and_local_write(self):
        self._health_and_local_write(2)

    def test_five_nodes_health_and_local_write(self):
        self._health_and_local_write(5)

    def test_fault_pause_status(self):
        with Cluster(WEEK06, n=2) as c:
            st = c.fault(1, pause=True)
            self.assertTrue(st.faults.pause)
            c.fault(1, pause=False)
            st = c.stub(1).Status(node_pb2.StatusRequest(), timeout=2)
            self.assertFalse(st.faults.pause)
            self.assertTrue(st.ok)
