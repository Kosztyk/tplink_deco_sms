"""Satellite discovery uses the authenticated TMP list and publishes no hosts."""

import json
import unittest

from test_native import Fixture

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import native


class SatelliteDiscovery(unittest.TestCase):
    def setUp(self):
        self.dev = Fixture()
        self.main, self.sat = self.dev.nodes
        self.main.update(ip="192.168.10.1")
        self.sat.update(ip="192.168.10.9", mac="02:00:00:00:00:09")
        self.targets = {}

    def poll(self):
        return native.read(self.dev, {}, satellite_targets=self.targets)

    def test_only_opaque_id_and_current_endpoint_in_private_mapping(self):
        self.dev.nodes.reverse()
        self.sat["ip"] = " 192.168.10.9 "
        data = self.poll()
        satellite = next(n for n in data["nodes"] if not n["master"])
        self.assertEqual(self.targets, {satellite["id"]: "192.168.10.9"})
        self.assertRegex(satellite["id"], r"^[0-9a-f]{24}$")
        for value in (
            "192.168.10.",
            self.sat["mac"],
            self.sat["device_id"],
            self.main["device_id"],
        ):
            self.assertNotIn(value, json.dumps(data))
        before = list(self.dev.reads)
        self.dev.reads.clear()
        without_discovery = native.read(self.dev, {})
        self.assertEqual(without_discovery["nodes"], data["nodes"])
        self.assertEqual(self.dev.reads, before)
        self.sat["ip"] = "192.168.10.11"
        self.poll()
        self.assertEqual(self.targets, {satellite["id"]: "192.168.10.11"})

    def test_no_implicit_satellites_or_offline_nodes(self):
        for node, values in (
            (self.main, {"role": "unknown"}),
            (self.main, {"master": False}),
            (self.main, {"group_status": "disconnected"}),
            (self.main, {"ip": None}),
            (self.sat, {"group_status": None}),
            (self.sat, {"group_status": "disconnected"}),
            (self.sat, {"online": False}),
            (self.sat, {"role": None}),
            (self.sat, {"role": "router"}),
            (self.sat, {"role": "master"}),
            (self.sat, {"master": True}),
            (self.sat, {"device_id": None}),
            (self.sat, {"device_id": self.main["device_id"]}),
            (self.sat, {"device_id": self.main["device_id"].upper()}),
        ):
            with self.subTest(values=values):
                original = node.copy()
                node.update(values)
                self.poll()
                self.assertEqual(self.targets, {})
                node.clear()
                node.update(original)

    def test_no_hostnames_public_or_conflicting_addresses(self):
        for bad in (
            None,
            {},
            "satellite.local",
            "https://192.168.10.9",
            "192.168.10.9:443",
            "127.0.0.1",
            "169.254.1.1",
            "::1",
            "0.0.0.0",
            "203.0.113.1",
            self.main["ip"],
        ):
            with self.subTest(bad=bad):
                self.sat["ip"] = bad
                self.poll()
                self.assertEqual(self.targets, {})
        self.sat.update(ip="192.168.10.9", device_ip="192.168.10.8")
        self.poll()
        self.assertEqual(self.targets, {})

    def test_duplicate_address_rejected_even_when_peer_is_offline(self):
        self.dev.nodes.append(
            dict(self.sat, device_id="unit-c", group_status="disconnected")
        )
        self.dev.nodes.append(dict(self.sat, device_id="unit-d", ip="192.168.10.10"))
        self.poll()
        self.assertEqual(
            self.targets, {native._digest("node", "unit-d"): "192.168.10.10"}
        )

    def test_no_reuse_after_incomplete_or_interrupted_read(self):
        self.poll()
        self.assertTrue(self.targets)
        self.dev.docs[tmp.OP_NODES]["more"] = True
        self.assertEqual(self.poll()["nodes_status"], "incomplete")
        self.assertEqual(self.targets, {})
        self.dev.docs[tmp.OP_NODES].pop("more")
        self.poll()
        self.assertTrue(self.targets)
        self.dev.docs[tmp.OP_CLIENTS] = TimeoutError()
        self.assertTrue(self.poll()["transport_interrupted"])
        self.assertEqual(self.targets, {})
