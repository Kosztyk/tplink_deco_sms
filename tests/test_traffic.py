"""Sparse TMP speed tables and read-only web supplements, using synthetic clients."""

import json
import unittest
from copy import deepcopy

from test_native import Fixture, client

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import native


class TrafficTests(unittest.TestCase):
    def setUp(self):
        self.dev = Fixture()
        self.rows = self.dev.docs[tmp.OP_CLIENT_SPEED]["client_list_speed"]

    def poll(self):
        return native.read(self.dev, {})

    def test_sparse_speed_tables_do_not_change_presence_or_replay_traffic(self):
        for node in self.dev.nodes:
            node.pop("client_count")
        self.dev.clients[:] = [client(i) for i in range(1, 92)]
        for size in (38, 0):
            self.rows[:] = [
                {"mac": c["mac"], "down_speed": 0, "up_speed": "8"}
                for c in self.dev.clients[:size]
            ]
            m = self.poll()
            self.assertEqual(m["counts"]["tracked_clients"], 91)
            self.assertIsNone(m["counts"]["reported_clients"])
            self.assertEqual(m["speed_comparison"]["matched"], size)
            coverage = m["traffic_coverage"]
            self.assertEqual(coverage["clients"], 91)
            self.assertEqual(coverage["both"], size)
            self.assertEqual(coverage["missing"], 91 - size)
            self.assertEqual(coverage["speed_table_down"], size)
            self.assertEqual(coverage["speed_table_up"], size)
            self.assertIsNone(m["clients"][size]["up"])
            self.assertIsNone(m["up"])
            self.assertIsNone(m["down"])

    def test_directional_coverage_counts_numeric_samples_not_rows(self):
        self.dev.clients[0].update(down_speed="0", up_speed=640)
        self.rows[0].update(down_speed=-1, up_speed=0)
        self.rows[1].update(down_speed="8.5", up_speed=True)
        m = self.poll()
        self.assertEqual(m["speed_comparison"]["matched"], 2)
        self.assertEqual(
            m["traffic_coverage"],
            {
                "clients": 2,
                "both": 1,
                "partial": 1,
                "missing": 0,
                "down": 2,
                "up": 1,
                "client_list_down": 1,
                "client_list_up": 0,
                "speed_table_down": 1,
                "speed_table_up": 1,
                "web_down": 0,
                "web_up": 0,
            },
        )
        a, b = m["clients"]
        self.assertEqual((a["down"], a["up"]), (0, 0))
        self.assertEqual(
            (a["down_source"], a["up_source"]), ("client_list", "speed_table")
        )
        self.assertIsNone(b["up_source"])
        self.assertEqual((m["down"], m["down_source"]), (1.0625, "client_sum"))
        self.assertEqual((m["up"], m["up_source"]), (None, None))

    def test_primary_rates_survive_failed_speed_poll(self):
        self.dev.docs[tmp.OP_CLIENT_SPEED] = tmp.RouterError(12)
        for row in self.dev.clients:
            row.update(down_speed="0", up_speed=80)
        m = self.poll()
        self.assertNotIn("speed_comparison", m)
        self.assertEqual(m["traffic_coverage"]["client_list_up"], 2)
        self.assertEqual((m["down"], m["up"]), (0, 20))
        self.assertEqual(m["down_source"], "client_sum")

    def test_node_count_discrepancies_prevent_derived_totals(self):
        for a, b in ((2, 1), (2, 0), (2, None)):
            self.dev.nodes[0]["client_count"] = a
            self.dev.nodes[1]["client_count"] = b
            m = self.poll()
            self.assertEqual(m["traffic_coverage"]["both"], 2)
            self.assertEqual((m["down"], m["up"]), (None, None))
            self.assertIsNone(m["nodes"][0]["down"])
            self.assertEqual(m["nodes"][1]["up"], 100)

    def test_partial_node_counts_with_unassigned_client(self):
        self.dev.nodes[1].pop("client_count")
        self.dev.clients[0]["linked_device_info"].pop("device_id")
        self.assertEqual(self.poll()["down"], 1003)
        self.dev.nodes[0]["client_count"] = 2
        m = self.poll()
        self.assertIsNone(m["counts"]["coverage_gap"])
        self.assertEqual(m["traffic_coverage"]["down"], 2)
        self.assertIsNone(m["down"])

    def test_offline_node_rejects_stale_node_list_and_speed_values(self):
        self.dev.nodes[0]["speed_get_support"] = True
        self.dev.nodes[1].update(
            group_status="disconnected", up_speed=2000, down_speed=8000
        )
        m = self.poll()
        self.assertEqual(m["node_speed_status"], "ok")
        self.assertIsNone(m["nodes"][1]["up"])
        self.assertIsNone(m["nodes"][1]["down"])

    def test_no_coverage_after_incomplete_presence_poll(self):
        self.dev.docs[tmp.OP_CLIENTS]["more"] = True
        m = self.poll()
        self.assertNotIn("traffic_coverage", m)
        self.assertEqual(native.supplement_traffic(m, {"client_list": []}), "skipped")
        self.assertEqual((m["down"], m["up"]), (None, None))

    def test_web_fills_only_missing_measurements_and_recomputes_complete_totals(self):
        self.rows[:] = [dict(self.rows[1], down_speed=0)]
        self.dev.clients[0].update(up_speed=0)
        m = self.poll()
        before = deepcopy(m)
        web = [
            {
                "mac": client(1)["mac"].replace(":", "-"),
                "name": "PRIVATE",
                "online": True,
                "down_speed": "48",
                "up_speed": 800,
            },
            dict(client(2), down_speed=8000, up_speed=800),
            dict(client(3), down_speed=8000, up_speed=800),
            dict(client(4), down_speed=8000, up_speed=800),
        ]
        self.assertEqual(native.supplement_traffic(m, {"client_list": web}), "ok")
        self.assertEqual((m["down"], m["up"]), (6, 20))
        self.assertEqual(m["nodes"][0]["down"], 6)
        self.assertEqual(m["nodes"][1]["down"], 5)
        self.assertEqual(m["clients"][0]["down_source"], "web")
        self.assertEqual(m["clients"][0]["up_source"], "client_list")
        self.assertEqual(m["traffic_coverage"]["web_down"], 1)
        self.assertEqual(m["traffic_coverage"]["web_up"], 0)
        self.assertEqual(m["traffic_coverage"]["both"], 2)
        for key in ("counts", "speed_comparison", "clients_status", "reported"):
            self.assertEqual(m[key], before[key])
        self.assertEqual(len(m["clients"]), 2)
        self.assertNotIn("PRIVATE", json.dumps(m))
        self.assertNotIn(web[0]["mac"], json.dumps(m))
        self.assertIsNone(self.poll()["down"])

    def test_web_uses_online_clients_only_and_ignores_non_rates(self):
        self.rows.clear()
        m = self.poll()
        for online in (False, None, "false"):
            row = dict(client(1), online=online, up_speed=0, down_speed=16)
            self.assertEqual(
                native.supplement_traffic(m, {"client_list": [row]}), "no_data"
            )
        row = dict(client(1), tx_rate_mbps=150, rx_rate_mbps=144)
        for invalid in (-1, float("inf"), float("nan"), True, "2Mbps", None):
            row.update(up_speed=invalid)
            self.assertEqual(
                native.supplement_traffic(m, {"client_list": [row]}), "no_data"
            )
        row["up_speed"] = "0"
        self.assertEqual(native.supplement_traffic(m, {"client_list": [row]}), "ok")
        self.assertEqual(m["clients"][0]["up"], 0)
        self.assertEqual(m["traffic_coverage"]["web_up"], 1)
        self.assertEqual(m["traffic_coverage"]["partial"], 1)
        self.assertEqual(m["traffic_coverage"]["missing"], 1)
        self.assertEqual((m["down"], m["up"]), (None, None))

    def test_web_rejects_malformed_or_paged_table_before_mutating(self):
        self.rows.clear()
        m = self.poll()
        before = deepcopy(m)
        row = dict(client(1), down_speed=16, up_speed=8)
        duplicate = dict(row, mac=row["mac"].replace(":", "-"))
        for result, status in (
            (None, "invalid_response"),
            ({"client_list": [row, duplicate]}, "invalid_response"),
            ({"client_list": [row, {"mac": "bad"}]}, "invalid_response"),
            ({"client_list": [row, 0]}, "invalid_response"),
            ({"client_list": [row], "more": True}, "incomplete"),
            ({"client_list": [row], "total": 2}, "incomplete"),
        ):
            self.assertEqual(native.supplement_traffic(m, result), status)
            self.assertEqual(m, before)
