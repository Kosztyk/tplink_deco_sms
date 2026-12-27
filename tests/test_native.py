"""Offline v1 transport, privacy, mesh completeness and counter fixtures."""

from __future__ import annotations

import json
import unittest
from functools import partial
from unittest.mock import Mock, patch

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, cellular, mesh, native


def client(index, node="unit-a", band="band2_4", interface="main"):
    return {
        "mac": f"02:12:34:56:78:{index:02X}",
        "name": "UmFkaW8=",
        "online": True,
        "interface": interface,
        "linked_device_info": {"device_id": node, "connection_type": [band]},
    }


class Fixture:
    def __init__(self):
        self.nodes = [
            {
                "device_id": "unit-a",
                "device_model": "X20-4G",
                "nickname": "lab",
                "role": "master",
                "group_status": "connected",
                "inet_status": "online",
                "inet_connection_type": "ewan",
                "software_ver": "1.1.5 Build 20231227 Rel. 68321",
                "hardware_ver": "1.0",
                "client_count": 1,
                "resource_support": True,
                "default_password": "unsafe password",
                "imei": "987654321123456",
                "ip": "192.168.10.18",
            },
            {
                "device_id": "unit-b",
                "device_model": "X20",
                "custom_nickname": "T2ZmaWNl",
                "role": "slave",
                "group_status": "connected",
                "inet_status": "offline",
                "connection_type": ["wired"],
                "parent_device_id": "unit-a",
                "client_count": 1,
                "resource_support": True,
                "speed_get_support": True,
            },
        ]
        self.clients = [
            client(1),
            client(2, "unit-b", "wired", "guest"),
            dict(client(3), online=False),
        ]
        self.docs = {
            tmp.OP_NODES: {"device_list": self.nodes},
            tmp.OP_CLIENTS: {"client_list": self.clients, "max_count": 1000},
            tmp.OP_RESOURCES: {
                "device_list": [
                    {
                        "device_id": "unit-a",
                        "cpu_usage": 15.8,
                        "memory_total": 1000,
                        "memory_usage": 683,
                    },
                    {
                        "device_id": "unit-b",
                        "cpu_usage": 22,
                        "memory_total": 7,
                        "memory_usage": 1,
                    },
                ]
            },
            tmp.OP_NODE_SPEED: {
                "device_list_speed": [
                    {"device_id": "unit-b", "up_speed": 800, "down_speed": 40}
                ]
            },
            tmp.OP_CLIENT_SPEED: {
                "client_list_speed": [
                    {"mac": self.clients[0]["mac"], "up_speed": 80, "down_speed": 8000},
                    {
                        "mac": self.clients[1]["mac"].replace(":", "-"),
                        "up_speed": 160,
                        "down_speed": 24,
                    },
                ]
            },
        }
        self.reads = []

    def read(self, opcode, params=None):
        self.reads.append((opcode, params))
        doc = self.docs[opcode]
        if isinstance(doc, Exception):
            raise doc
        return doc


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.dev = Fixture()

    def poll(self, features=None):
        return native.read(self.dev, features or {})

    def test_mobile_and_native_poll_share_one_session(self):
        self.dev.docs.update(
            {
                tmp.OP_NEGOTIATE: {
                    "operation_mode": "router",
                    "component_list": [
                        {"id": name, "ver_code": 1}
                        for name in (
                            "operation_mode",
                            "device",
                            "client",
                            "device_resource",
                            "client_speed",
                        )
                    ],
                },
                tmp.OP_MODE: {
                    "mode": "router",
                    "backup_list": [
                        {
                            "mode": "router",
                            "type": "lte",
                            "enable": True,
                            "backup_component_list": [
                                {"id": name}
                                for name in ("sms", "mobile_cpe", "cellular_data")
                            ],
                        }
                    ],
                },
                tmp.OP_OVERVIEW: {"unread_messages": 0},
                tmp.OP_BRIEF: {
                    "sim_status": "ready",
                    "network_type": "lte",
                    "signal_strength": 100,
                },
                tmp.OP_CPE: {"mobile_data": True},
                tmp.OP_DATA: {"data_usage": 1113588, "data_allowance": 78643200},
                tmp.OP_WAN_INTERNET: tmp.RouterError(12),
            }
        )

        def fetch(paused=False):
            with patch.object(tmp, "session") as session:
                session.return_value.__enter__.return_value = self.dev
                self.dev.reads.clear()
                data = api.fetch(
                    "192.168.10.1",
                    "test@example.invalid",
                    "test-only",
                    "a" * 64,
                    backup_wan=True,
                    monitor=partial(mesh.read, paused=paused),
                )
                session.assert_called_once()
                self.assertEqual(data["sms_status"], "ok")
                self.assertEqual(data["sim_status"], "ready")
                self.assertNotIn((tmp.OP_WAN_STATUS, None), self.dev.reads)
                if data["mesh"].get("transport_interrupted"):
                    self.assertNotIn((tmp.OP_WAN_INTERNET, None), self.dev.reads)
                else:
                    self.assertEqual(data["error_codes"]["wan_link"], 12)
                self.assertAlmostEqual(data["data_used_percent"], 1.416, places=2)
                self.assertNotIn((tmp.OP_SEND, None), self.dev.reads)
                self.assertNotIn("unsafe password", json.dumps(data))
                return data

        first = fetch()
        self.assertEqual(first["mesh"]["counts"]["tracked_clients"], 2)
        cellular.track_uplink(first, {}, 1)
        self.assertEqual(first["active_uplink"], "ethernet")
        self.dev.nodes[0]["inet_connection_type"] = "lte_backup"
        second = fetch()
        cellular.track_uplink(second, first, 30)
        self.assertEqual(second["uplink_event"], "failover")
        self.dev.docs[tmp.OP_NODES] = TimeoutError()
        self.assertEqual(fetch()["mesh"]["nodes_status"], "timeout")
        self.assertEqual(fetch(True)["mesh"]["source"], "paused")
        self.assertNotIn((tmp.OP_NODES, None), self.dev.reads)

    def test_nodes_resources_and_traffic(self):
        m = self.poll()
        self.assertTrue(m["available"])
        self.assertEqual((m["nodes_status"], m["clients_status"]), ("ok", "ok"))
        self.assertEqual(m["counts"]["online_nodes"], 2)
        a, b = m["nodes"]
        self.assertTrue(a["master"])
        self.assertEqual(a["inet_connection_type"], "ewan")
        self.assertEqual(a["firmware"], "1.1.5 Build 20231227 Rel. 68321")
        self.assertEqual((a["name"], b["name"], b["parent"]), ("Lab", "Office", "Lab"))
        self.assertEqual(
            (b["internet"], b["online"], b["wired"], b["backhaul"]),
            (False, True, True, "Ethernet"),
        )
        self.assertEqual(
            (m["cpu"], m["memory"], b["cpu"], b["memory"]), (15.8, 68.3, 22, 14.29)
        )
        self.assertEqual(
            (m["down"], m["up"], a["down"], b["up"]), (1003, 30, 1000, 100)
        )
        self.assertEqual(m["counts"]["coverage_gap"], 0)
        self.assertEqual(m["reported_source"], "node_counts")
        self.assertEqual(m["resources_source"], "resource_info")
        self.assertEqual(
            m["speed_comparison"], {"rows": 2, "matched": 2, "missing": 0, "extra": 0}
        )
        self.assertEqual(b["counts"]["guest_clients"], 1)
        self.assertIn(
            (tmp.OP_NODE_SPEED, {"device_list": [{"device_id": "unit-b"}]}),
            self.dev.reads,
        )
        self.assertIn(
            (
                tmp.OP_RESOURCES,
                {"device_list": [{"device_id": "unit-a"}, {"device_id": "unit-b"}]},
            ),
            self.dev.reads,
        )
        self.assertEqual(len(self.dev.reads), 5)
        self.assertTrue(
            all(
                m[n + "_ms"] >= 0
                for n in ("nodes", "clients", "resources", "node_speed", "client_speed")
            )
        )

    def test_original_network_breakdown_without_companion(self):
        a, b = self.dev.nodes
        a.pop("client_count")
        b.pop("client_count")
        self.dev.clients[:] = [
            client(
                i,
                "unit-a" if i < 77 else "unit-b",
                "band2_4" if i < 45 else "band5_1" if i < 57 else "wired",
                "guest" if i < 5 else "main",
            )
            for i in range(92)
        ]
        m = self.poll()
        c = m["counts"]
        self.assertEqual(
            (c["tracked_clients"], c["reported_clients"], c["coverage_gap"]),
            (92, None, None),
        )
        self.assertEqual(
            (c["band2_4_clients"], c["band5_clients"], c["wired_clients"]), (45, 12, 35)
        )
        self.assertEqual((c["guest_clients"], c["main_clients"]), (5, 87))
        self.assertEqual([n["clients"] for n in m["nodes"]], [77, 15])
        self.assertTrue(all(n["clients_source"] == "client_list" for n in m["nodes"]))
        self.assertEqual(m["reported_source"], "unavailable")
        self.assertIsNone(m["reported"])
        self.assertNotIn("coverage", m)
        self.assertIsNone(m["down"])

    def test_partial_node_counts_and_independent_speed_table(self):
        self.dev.nodes[1].pop("client_count")
        self.dev.docs[tmp.OP_CLIENT_SPEED]["client_list_speed"][1]["mac"] = client(4)[
            "mac"
        ]
        m = self.poll()
        self.assertEqual(
            m["speed_comparison"], {"rows": 2, "matched": 1, "missing": 1, "extra": 1}
        )
        self.assertEqual(m["counts"]["tracked_clients"], 2)
        self.assertIsNone(m["counts"]["reported_clients"])
        self.assertIsNone(m["counts"]["coverage_gap"])
        self.assertEqual(
            [n["clients_source"] for n in m["nodes"]], ["node_counts", "client_list"]
        )
        self.assertIsNone(m["up"])
        self.assertNotIn(client(4)["mac"], json.dumps(m))

    def test_invalid_or_partial_speed_table_cannot_claim_coverage(self):
        speeds = self.dev.docs[tmp.OP_CLIENT_SPEED]
        for doc in (
            dict(speeds, more=True),
            {"client_list_speed": [{}, {}]},
            {"client_list_speed": speeds["client_list_speed"] * 2},
            tmp.RouterError(12),
        ):
            self.dev.docs[tmp.OP_CLIENT_SPEED] = doc
            m = self.poll()
            self.assertNotIn("speed_comparison", m)
            self.assertEqual(m["clients_status"], "ok")
            self.assertEqual(m["counts"]["tracked_clients"], 2)
            self.assertIsNone(m["up"])

    def legacy_profile(self):
        for n in self.dev.nodes:
            n.pop("resource_support", None)
            n.pop("client_count", None)
        self.dev.docs[tmp.OP_RESOURCES]["device_list"] = self.dev.docs[
            tmp.OP_RESOURCES
        ]["device_list"][:1]
        self.dev.docs[tmp.OP_RESOURCE_STATS] = {
            "device_resource_list": [
                {
                    "device_id": "unit-b",
                    "cpu_idle_percentage": 0,
                    "total_memory": 1000,
                    "free_memory": 0,
                },
                {
                    "device_id": "unit-a",
                    "cpu_idle_percentage": 87,
                    "total_memory": 1000,
                    "free_memory": 317,
                },
            ]
        }
        return api._components(
            {
                "component_list": [
                    {"id": "device", "ver_code": 5, "lock": 0},
                    {"id": "client", "ver_code": 2, "lock": 0},
                ]
            }
        )

    def test_x20_unadvertised_filtered_resources(self):
        cap = self.legacy_profile()
        m = self.poll(cap)
        self.assertEqual((m["cpu"], m["memory"]), (15.8, 68.3))
        self.assertEqual(m["resources_source"], "resource_info")
        self.assertIn(
            (tmp.OP_RESOURCES, {"device_list": [{"device_id": "unit-a"}]}),
            self.dev.reads,
        )
        self.assertNotIn((tmp.OP_RESOURCE_STATS, None), self.dev.reads)
        self.assertIsNone(m["nodes"][1]["cpu"])

    def test_x20_legacy_fallback_binds_only_by_id(self):
        cap = self.legacy_profile()
        self.dev.docs[tmp.OP_RESOURCES] = tmp.RouterError(12)
        m = self.poll(cap)
        self.assertEqual(
            (m["resources_status"], m["resources_code"]), ("router_error", 12)
        )
        self.assertEqual(
            (m["resource_stats_status"], m["resources_source"]),
            ("ok", "resource_stats"),
        )
        self.assertEqual((m["cpu"], m["memory"]), (13, 68.3))
        self.assertEqual((m["nodes"][1]["cpu"], m["nodes"][1]["memory"]), (100, 100))
        self.assertEqual(self.dev.reads.count((tmp.OP_RESOURCE_STATS, None)), 1)
        self.assertNotIn("unit-b", json.dumps(m))
        self.assertEqual(m["clients_status"], "ok")

    def test_x20_explicitly_unsupported_primary_uses_independent_read(self):
        cap = self.legacy_profile()
        self.dev.nodes[0].update(device_model="Deco X20-4G", resource_support=False)
        m = self.poll(cap)
        self.assertFalse(any(op == tmp.OP_RESOURCES for op, _ in self.dev.reads))
        self.assertEqual(m["resources_status"], "skipped")
        self.assertEqual(m["resources_source"], "resource_stats")
        self.assertEqual((m["cpu"], m["memory"]), (13, 68.3))

    def test_x20_stats_complement_but_do_not_overwrite(self):
        cap = self.legacy_profile()
        self.dev.docs[tmp.OP_RESOURCES]["device_list"][0].pop("memory_total")
        m = self.poll(cap)
        self.assertEqual(m["resources_source"], "mixed")
        self.assertEqual((m["cpu"], m["memory"]), (15.8, 68.3))
        self.dev.nodes[0].update(cpu_usage=20, memory_percent=30)
        self.dev.reads.clear()
        m = self.poll(cap)
        self.assertEqual(m["resources_source"], "node_list")
        self.assertEqual((m["cpu"], m["memory"]), (20, 30))
        self.assertFalse(
            any(
                op in (tmp.OP_RESOURCES, tmp.OP_RESOURCE_STATS)
                for op, _ in self.dev.reads
            )
        )

    def test_x20_rejections_and_suppression_keep_monitoring(self):
        cap = self.legacy_profile()
        self.dev.docs[tmp.OP_RESOURCES] = tmp.RouterError(12)
        self.dev.docs[tmp.OP_RESOURCE_STATS] = tmp.RouterError(-42)
        m = self.poll(cap)
        self.assertEqual(m["resource_stats_code"], -42)
        self.assertEqual(m["client_speed_status"], "ok")
        self.dev.reads.clear()
        m = native.read(self.dev, cap, skip_resources=True, skip_resource_stats=True)
        self.assertEqual(
            (m["resources_status"], m["resource_stats_status"]),
            ("suppressed", "suppressed"),
        )
        self.assertFalse(
            any(
                op in (tmp.OP_RESOURCES, tmp.OP_RESOURCE_STATS)
                for op, _ in self.dev.reads
            )
        )
        self.assertIsNone(m["resources_source"])
        self.assertEqual((m["cpu"], m["memory"]), (None, None))
        self.assertEqual(m["counts"]["tracked_clients"], 2)

    def test_x20_legacy_fallback_bounds_and_malformed_stats(self):
        cap = self.legacy_profile()
        self.dev.docs[tmp.OP_RESOURCES] = {"device_list": []}
        good = self.dev.docs[tmp.OP_RESOURCE_STATS]["device_resource_list"][1]
        for rows, expected in (
            ([], "no_data"),
            ([good, good], "invalid_response"),
            ([dict(good, device_id="unknown")], "invalid_response"),
            ([dict(good, cpu_idle_percentage=True, total_memory=0)], "no_data"),
            ([dict(good, cpu_idle_percentage=-5, free_memory=1001)], "no_data"),
            ([dict(good, device_id={})], "invalid_response"),
        ):
            self.dev.docs[tmp.OP_RESOURCE_STATS] = {"device_resource_list": rows}
            m = self.poll(cap)
            self.assertEqual(m["resources_status"], "no_data")
            self.assertEqual(m["resource_stats_status"], expected)
            self.assertIsNone(m["resources_source"])
            self.assertEqual((m["cpu"], m["memory"]), (None, None))

    def test_x20_legacy_fallback_scope_and_locks(self):
        cap = self.legacy_profile()
        self.dev.docs[tmp.OP_RESOURCES] = tmp.RouterError(12)
        for feature in ("device_resource", "device_resource_info", "ga"):
            self.dev.reads.clear()
            caps = api._components(
                {
                    "component_list": [
                        {"id": "device", "ver_code": 5},
                        {"id": feature, "ver_code": 1, "lock": 1},
                    ]
                }
            )
            m = self.poll(caps)
            self.assertEqual(m["resource_stats_status"], "locked")
            self.assertNotIn((tmp.OP_RESOURCE_STATS, None), self.dev.reads)
            if feature != "ga":
                self.assertEqual(m["resources_status"], "locked")
        for model, version, status in (
            ("X20-4G", 4, "connected"),
            ("X200", 5, "connected"),
            ("X20", 5, "disconnected"),
        ):
            self.dev.reads.clear()
            self.dev.nodes[0].update(device_model=model, group_status=status)
            cap["device"]["version"] = version
            self.assertIsNone(self.poll(cap)["resources_source"])
            self.assertFalse(
                any(
                    op in (tmp.OP_RESOURCES, tmp.OP_RESOURCE_STATS)
                    for op, _ in self.dev.reads
                )
            )

    def test_x20_no_stats_after_fatal_primary_read(self):
        cap = self.legacy_profile()
        self.dev.docs[tmp.OP_RESOURCES] = TimeoutError()
        m = self.poll(cap)
        self.assertEqual(m["resources_status"], "timeout")
        self.assertEqual(m["resource_stats_status"], "skipped")
        self.assertNotIn((tmp.OP_RESOURCE_STATS, None), self.dev.reads)
        self.assertTrue(m["transport_interrupted"])
        self.assertEqual(m["clients_status"], "ok")

    def test_private_identity(self):
        row = self.dev.clients[0]
        row.update(ip="192.168.10.30", name="192.168.10.30", owner_id="secret profile")
        m = self.poll()
        self.assertEqual(m["clients"][0]["name"], "Client")
        opaque = m["clients"][0]["id"]
        self.assertRegex(opaque, r"^[0-9a-f]{24}$")
        self.assertEqual(opaque, native.client_id(row["mac"].replace(":", "-").lower()))
        data = json.dumps(m)
        for word in (
            "unit-a",
            "unit-b",
            "secret profile",
            "192.168",
            "unsafe password",
            "987654321123456",
            "02:12:34",
            "02-12-34",
        ):
            self.assertNotIn(word, data)
        for invalid in ("ff:ff:ff:ff:ff:ff", "000000000000", ["abc"], False, "broken"):
            self.assertIsNone(native.client_id(invalid))

    def test_advisory_client_fields_and_units(self):
        row = self.dev.clients[0]
        row.update(
            enable_priority=True,
            remain_time=35,
            enable_isolation=True,
            client_mesh=False,
            link_priority={"device_id": "unit-b", "band": ["band5_2"]},
            speed_limit={
                "enable": True,
                "download": {"speed": 25},
                "upload": {"speed": 10},
            },
        )
        linked = row["linked_device_info"]
        linked.update(
            connection_type=["band2+band5", "band5_1"],
            rx_rate=600,
            tx_rate_kbps=866000,
            signal_strength=90,
        )
        m = self.poll()
        p = m["clients"][0]
        self.assertEqual(
            (p["name"], p["node"], p["node_id"]),
            ("Radio", "Lab", m["nodes"][0]["id"]),
        )
        self.assertEqual(
            (p["tx_rate"], p["rx_rate"], p["signal_dbm"]), (866, None, None)
        )
        self.assertEqual(
            (p["preferred_node"], p["preferred_band"], p["priority_remaining"]),
            ("Office", "5 GHz", 35),
        )
        self.assertEqual(
            (p["priority"], p["isolation"], p["mesh"]), (True, True, False)
        )
        self.assertEqual(
            (p["speed_limit"], p["download_limit"], p["upload_limit"]), (True, 25, 10)
        )
        self.assertEqual(
            (m["counts"]["band2_4_clients"], m["counts"]["band5_clients"]), (1, 1)
        )
        linked.update(rate_unit="Mbps", signal_dbm=-69)
        p = self.poll()["clients"][0]
        self.assertEqual((p["rx_rate"], p["signal_dbm"]), (600, -69))

    def test_priority_seconds_and_unlimited_rates(self):
        row = self.dev.clients[0]
        row.update(
            enable_priority=True,
            remain_time=3600,
            speed_limit={
                "enable": True,
                "download": {"speed": 0},
                "upload": {"speed": -1},
            },
        )
        p = self.poll()["clients"][0]
        self.assertEqual(p["priority_remaining"], 3600)
        self.assertIsNone(p["download_limit"])
        self.assertIsNone(p["upload_limit"])
        row["remain_time"] = -1
        self.assertIsNone(self.poll()["clients"][0]["priority_remaining"])

    def test_unavailable_values_do_not_look_like_zero(self):
        row = self.dev.clients[0]
        row["interface"] = {}
        row["linked_device_info"] = {"connection_type": ["unknown"]}
        self.dev.nodes[1].pop("group_status")
        self.dev.docs[tmp.OP_RESOURCES]["device_list"][0].update(
            cpu_usage=True, memory_total=0
        )
        m = self.poll()
        self.assertIsNone(m["cpu"])
        self.assertIsNone(m["memory"])
        for key in (
            "online_nodes",
            "main_clients",
            "guest_clients",
            "wired_clients",
            "band5_clients",
        ):
            self.assertIsNone(m["counts"][key])

    def test_client_failure_does_not_invalidate_nodes(self):
        self.dev.docs[tmp.OP_CLIENTS] = tmp.RouterError(12)
        m = self.poll()
        self.assertEqual((m["clients_status"], m["clients_code"]), ("router_error", 12))
        self.assertEqual(m["counts"]["reported_clients"], 2)
        self.assertIsNone(m["counts"]["tracked_clients"])
        self.assertEqual(m["cpu"], 15.8)
        self.assertNotIn((tmp.OP_CLIENT_SPEED, None), self.dev.reads)

    def test_nodes_rejected_clients_independent(self):
        self.dev.docs[tmp.OP_NODES] = tmp.RouterError(-42)
        m = self.poll()
        self.assertIsNone(m["counts"]["node_count"])
        self.assertIsNone(m["clients"][0]["node"])
        self.assertEqual(m["counts"]["tracked_clients"], 2)
        self.assertEqual(m["nodes_code"], -42)
        self.assertIsNone(m["cpu"])

    def test_missing_unsupported_and_locked_features(self):
        m = self.poll({"device": {"lock": 1}, "client": {"lock": None}})
        self.assertEqual(self.dev.reads, [])
        self.assertFalse(m["available"])
        self.assertTrue(all(v is None for v in m["counts"].values()))
        m = self.poll({"client_speed": {"lock": 1}, "device_resource": {"lock": 1}})
        self.assertEqual(
            (m["client_speed_status"], m["resources_status"]), ("locked", "locked")
        )
        self.assertIsNone(m["up"])
        self.assertIsNone(m["memory"])
        self.assertEqual(m["counts"]["tracked_clients"], 2)

    def test_fatal_read_does_not_continue(self):
        for exc, status in (
            (TimeoutError(), "timeout"),
            (tmp.BadFrame(), "invalid_response"),
            (EOFError(), "connection_error"),
        ):
            self.dev.reads.clear()
            self.dev.docs[tmp.OP_NODES] = exc
            m = self.poll()
            self.assertEqual(
                (m["nodes_status"], m["clients_status"]), (status, "skipped")
            )
            self.assertEqual(self.dev.reads, [(tmp.OP_NODES, None)])
            self.assertTrue(m["transport_interrupted"])

    def test_optional_timeout_keeps_both_complete_lists(self):
        self.dev.docs[tmp.OP_RESOURCES] = TimeoutError()
        m = self.poll()
        self.assertTrue(m["transport_interrupted"])
        self.assertEqual(m["resources_status"], "timeout")
        self.assertEqual(m["node_speed_status"], "skipped")
        self.assertEqual(m["client_speed_status"], "skipped")
        self.assertEqual(m["counts"]["online_nodes"], 2)
        self.assertEqual(m["counts"]["tracked_clients"], 2)

    def test_plc_or_missing_evidence_does_not_make_a_wifi_change(self):
        for links in ([], ["plc"], None):
            self.dev.nodes[1].update(connection_type=links, is_wired=False)
            self.assertIsNone(self.poll()["nodes"][1]["wired"])

    def test_missing_and_duplicate_rows_never_count_as_offline(self):
        for invalid in (
            client(1),
            dict(client(4), online="false"),
            dict(client(4), mac=None),
        ):
            self.dev.clients.append(invalid)
            m = self.poll()
            self.assertEqual(m["clients_status"], "incomplete")
            self.assertEqual(m["clients"], [])
            self.assertIsNone(m["counts"]["tracked_clients"])
            self.dev.clients.pop()
        self.dev.clients.clear()
        m = self.poll()
        self.assertEqual(m["counts"]["coverage_gap"], 2)
        self.assertEqual(m["counts"]["tracked_clients"], 0)
        self.assertIsNone(m["up"])

    def test_paged_short_or_malformed_lists_fail_closed(self):
        for doc in (
            {"client_list": [], "total": 12},
            {"client_list": [], "sum": 12},
            {"client_list": [], "has_more": True},
            {"client_list": [], "next_cursor": 1},
            {"client_list": [], "offset": 8},
            {"client_list": [None]},
            None,
            {"client_list": [{}] * 4097},
        ):
            self.dev.docs[tmp.OP_CLIENTS] = doc
            m = self.poll()
            self.assertIn(m["clients_status"], ("incomplete", "invalid_response"))
            self.assertIsNone(m["counts"]["tracked_clients"])

    def test_unknown_node_is_not_wrongly_assigned(self):
        self.dev.clients[0]["linked_device_info"]["device_id"] = "wrong"
        self.dev.nodes[0].pop("client_count")
        m = self.poll()
        self.assertIsNone(m["clients"][0]["node"])
        self.assertIsNone(m["nodes"][0]["clients"])
        self.assertEqual(m["counts"]["tracked_clients"], 2)

    def test_master_failover_and_satellite_backhaul(self):
        a, b = self.dev.nodes
        a.update(inet_connection_type="lte_backup", inet_error_msg="lte_backup_online")
        b.update(connection_type=["band2_4", "band5_1"])
        a, b = self.poll()["nodes"]
        self.assertEqual(
            (a["inet_error_msg"], a["inet_connection_type"]),
            ("lte_backup_online", "lte_backup"),
        )
        self.assertEqual((b["wired"], b["backhaul"]), (False, "2.4 GHz + 5 GHz"))
        self.dev.nodes[0].update(
            inet_connection_type="unrecognized", inet_error_msg="secret"
        )
        a = self.poll()["nodes"][0]
        self.assertIsNone(a["inet_error_msg"])
        self.assertEqual(a["inet_connection_type"], "unknown")


class TransportTests(unittest.TestCase):
    def test_allowlisted_node_reads_and_segmented_client_list(self):
        transport = tmp.DecoTransport(Mock())
        transport._send = Mock()
        body = b'{"result":{"client_list":[{"online":true}]}}'

        def respond():
            op, _, _, txid, *offsets = transport._send.call_args.args
            offset = offsets[0] if offsets else 0
            return (
                tmp._BUSINESS.pack(1, 2, op, tmp.PT_RESP, 0, txid, 0, len(body), offset)
                + body[offset : offset + 7]
            )

        transport._read_tmp5 = respond
        self.assertEqual(
            transport.read(tmp.OP_CLIENTS), {"client_list": [{"online": True}]}
        )
        self.assertGreater(transport._send.call_count, 1)
        self.assertTrue(
            all(c.args[1] == tmp.PT_PULL for c in transport._send.call_args_list[1:])
        )
        transport._send.reset_mock()
        self.assertEqual(tmp.OP_RESOURCE_STATS, 0x431A)
        body = b'{"result":{"device_resource_list":[]}}'
        self.assertEqual(
            transport.read(tmp.OP_RESOURCE_STATS), {"device_resource_list": []}
        )
        request = json.loads(transport._send.call_args_list[0].args[2])
        self.assertEqual(set(request), {"config_version"})
        self.assertFalse(transport._submitted)
        for op in (tmp.OP_NODE_SPEED, tmp.OP_RESOURCES):
            transport._send.reset_mock()
            selection = {"device_list": [{"device_id": "unit-a"}]}
            transport.read(op, selection)
            request = json.loads(transport._send.call_args_list[0].args[2])
            self.assertEqual(request["params"], selection)
            self.assertNotIn("operation", request)
            self.assertFalse(transport._submitted)

    def test_no_extra_parameters_or_unbounded_filters(self):
        transport = tmp.DecoTransport(Mock())
        transport._send = Mock()
        for op in (tmp.OP_RESOURCES, tmp.OP_NODE_SPEED):
            for bad in (
                None,
                [],
                {},
                {"device_list": []},
                {"device_list": [{"device_id": "a", "enable": True}]},
                {"device_list": [{"device_id": "a"}], "other": 1},
                {"device_list": [{"device_id": "a"}] * 2},
                {"device_list": [{"device_id": str(i)} for i in range(65)]},
                {"device_list": [{"device_id": "a/b"}]},
            ):
                with self.assertRaises(ValueError):
                    transport.read(op, bad)
        for op in (
            tmp.OP_NODES,
            tmp.OP_CLIENT_SPEED,
            tmp.OP_CLIENTS,
            tmp.OP_RESOURCE_STATS,
        ):
            with self.assertRaises(ValueError):
                transport.read(op, {"device_list": []})
        transport._send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
