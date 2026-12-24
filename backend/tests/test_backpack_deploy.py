import unittest
from unittest.mock import patch

from app import backpack_client as bc
from app import backpack_deploy as dp


class FakeNodes:
    """Two nodes answering node.exec; `connects` decides whether the tunnel comes up."""

    def __init__(self, connects=True, existing=()):
        self.connects, self.tunnels = connects, {1: list(existing), 2: []}
        self.applied = []

    def call(self, node_id, op, body=None):
        if op == "list":
            return [{"name": n, "active": True, "connected": self.connects} for n in self.tunnels[node_id]]
        if op == "apply":
            self.applied.append((node_id, body["tunnel"]))
            self.tunnels[node_id].append(body["tunnel"]["name"])
        if op == "delete":
            self.tunnels[node_id].remove(body["name"])
        return {"text": "log"}


def run(nodes, **kw):
    with patch.object(bc, "call_node_sync", nodes.call), \
         patch.object(bc, "ensure_backpack_sync", lambda n: {"installed_now": False}), \
         patch.object(bc, "run_remote_sync", lambda *a, **k: ""), \
         patch.object(dp, "CONNECT_WAIT", 0), patch.object(dp.time, "sleep", lambda s: None), \
         patch.object(dp.time, "monotonic", iter(range(0, 1000, 1)).__next__), \
         patch.object(dp.wait_connected, "__defaults__", (5, 0)):
        return dp.deploy(1, 2, "main", "tcp", 3080, ["443=1195"], "203.0.113.5", **kw)


class DeployTests(unittest.TestCase):
    def test_builds_both_ends_with_one_token_and_udp(self):
        nodes = FakeNodes()
        run(nodes, carry_udp=True)
        (_, server), (_, client) = nodes.applied
        self.assertEqual(server["token"], client["token"])
        self.assertEqual(server["tune"], {"acceptUDP": True})
        self.assertEqual(client["serverAddr"], "203.0.113.5")

    def test_tunnel_that_never_connects_is_removed(self):
        nodes = FakeNodes(connects=False)
        with self.assertRaises(dp.DeployError):
            run(nodes)
        self.assertEqual(nodes.tunnels, {1: [], 2: []})

    def test_existing_tunnel_is_never_overwritten(self):
        nodes = FakeNodes(existing=["main-ir"])
        with self.assertRaises(dp.DeployError):
            run(nodes)
        self.assertEqual(nodes.applied, [])
        self.assertEqual(nodes.tunnels[1], ["main-ir"])

    def test_port_validation(self):
        self.assertEqual(dp.parse_ports("443، 8443=1195,2000-2010"), ["443", "8443=1195", "2000-2010"])
        for bad in ("", "0", "70000", "443,443", "20-10", "443;rm"):
            with self.subTest(bad=bad), self.assertRaises(dp.DeployError):
                dp.parse_ports(bad)


if __name__ == "__main__":
    unittest.main()
