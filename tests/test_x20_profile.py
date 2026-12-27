"""Two-node X20 profile, using only synthetic device IDs, clients and replies."""

import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, mesh


class SyntheticGateway:
    def __init__(self):
        self.opcodes = []
        self.timeouts = 0
        self.kind = None
        self.disconnected = False

    def read(self, op, params=None):
        self.opcodes.append(op)
        if op == tmp.OP_RESOURCES:
            assert params == {"device_list": [{"device_id": "test1"}]}
            raise tmp.RouterError(12)
        if op == tmp.OP_CLIENTS and self.timeouts:
            self.timeouts -= 1
            raise TimeoutError
        caps = {
            "device": 5,
            "client": 2,
            "operation_mode": 2,
            "client_speed": 1,
            "firmware": 4,
            "cellular_data": 1,
        }
        backup = {
            "mode": "router",
            "type": "lte",
            "enable": True,
            "backup_component_list": [
                {"id": k, "ver_code": 1, "lock": 0}
                for k in (
                    "sms",
                    "mobile_cpe",
                    "pin",
                    "offline_detection",
                    "cellular_data",
                )
            ],
        }
        nodes = [
            {
                "device_id": "test1",
                "role": "master",
                "device_model": "X20-4G",
                "group_status": "connected",
                "inet_status": "online",
                "inet_error_msg": "lte_backup_online" if self.disconnected else "well",
            },
            {
                "device_id": "test2",
                "role": "slave",
                "device_model": "X20",
                "group_status": "connected",
                "parent_device_id": "test1",
                "connection_type": ["wired"],
            },
        ]
        if self.kind is not None:
            nodes[0]["inet_connection_type"] = self.kind
        rows = [
            {
                "mac": f"02:10:20:30:40:{i:02X}",
                "online": True,
                "interface": "guest" if i < 5 else "main",
                "linked_device_info": {
                    "device_id": "test2" if i < 15 else "test1",
                    "connection_type": [
                        "band2_4" if i < 45 else "band5" if i < 57 else "wired"
                    ],
                },
            }
            for i in range(91)
        ]
        replies = {
            tmp.OP_NEGOTIATE: {
                "component_list": [
                    {"id": k, "ver_code": v, "lock": 0} for k, v in caps.items()
                ]
            },
            tmp.OP_MODE: {"mode": "router", "backup_list": [backup]},
            tmp.OP_DATA: {"data_usage": 1113588, "data_allowance": 78643200},
            tmp.OP_OVERVIEW: {"unread_messages": 0},
            tmp.OP_BRIEF: {
                "sim_status": "ready",
                "network_type": "lte",
                "signal_strength": 100,
            },
            tmp.OP_CPE: {"mobile_data": True},
            tmp.OP_SIM_STATUS: {"remaining_unlock_trial": 3},
            tmp.OP_DETECTION: {"detect_mode": "single"},
            tmp.OP_NODES: {"device_list": nodes},
            tmp.OP_CLIENTS: {"client_list": rows, "sum": 91},
            tmp.OP_CLIENT_SPEED: {
                "client_list_speed": [
                    {"mac": r["mac"], "down_speed": 40, "up_speed": 16}
                    for r in rows[:-2]
                ]
            },
            tmp.OP_RESOURCE_STATS: {
                "device_resource_list": [
                    {
                        "device_id": "test1",
                        "cpu_idle_percentage": 82,
                        "free_memory": 300,
                        "total_memory": 1000,
                    }
                ]
            },
            0x4301: {
                "fw_list": [
                    {
                        "is_deco_device": True,
                        "need_to_upgrade": False,
                        "version": "1.0.0",
                    }
                ]
            },
            tmp.OP_WAN_INTERNET: {
                "link_status": "unplugged" if self.disconnected else "plugged",
                "ipv4": {"inet_status": "offline" if self.disconnected else "online"},
            },
        }
        return replies[op]


class TestX20Profile(unittest.TestCase):
    def setUp(self):
        self.gateway = SyntheticGateway()
        entry = SimpleNamespace(data={"poll_seconds": 300}, options={}, entry_id="test")
        self.co = SimpleNamespace(config_entry=entry, hass=Mock(), closing=False)
        self.mon = mesh.Monitor(self.co)

    def poll(self, now):
        self.gateway.opcodes.clear()

        def monitor(client, result):
            mesh.read(
                client,
                result,
                skip_resources="resources" in self.mon.resource_rejections,
            )

        with patch.object(api, "_connection", return_value=nullcontext(self.gateway)):
            data = api.fetch(
                "unused", "unused", "unused", "unused", backup_wan=True, monitor=monitor
            )
        self.assertNotIn(tmp.OP_WAN_STATUS, self.gateway.opcodes)
        self.assertTrue(
            set(self.gateway.opcodes).isdisjoint(tmp._CHANGES.keys() | {tmp.OP_SEND})
        )
        self.assertEqual(self.gateway.opcodes.count(tmp.OP_CLIENTS), 1)
        self.assertEqual(data["sms_status"], "ok")
        self.assertEqual(data["sim_status"], "ready")
        self.assertEqual(data["mesh"]["nodes_status"], "ok")
        self.mon.accept(data, now)
        return data

    def test_slow_mesh_and_two_failures_do_not_cause_offline_or_replay(self):
        first = self.poll(1000)
        self.assertIn(tmp.OP_RESOURCES, self.gateway.opcodes)
        self.assertEqual((first["cpu"], first["memory"]), (18, 70))
        self.assertEqual(first["online_nodes"], 2)
        self.assertEqual(first["tracked_clients"], 91)
        self.assertEqual(
            (first["band2_4_clients"], first["band5_clients"], first["wired_clients"]),
            (45, 12, 34),
        )
        self.assertEqual([x["clients"] for x in first["mesh"]["nodes"]], [76, 15])
        self.assertIsNone(first["reported_clients"])
        self.assertIsNone(first["coverage_gap"])
        self.assertEqual(first["client_speed_matched"], 89)
        self.assertEqual(first["client_speed_missing"], 2)
        self.assertEqual(first["_firmware_status"], "ok")
        self.assertFalse(first["update_available"])
        self.assertEqual(first["uplink_source"], "wan_link")
        self.assertEqual(first["active_uplink"], "ethernet")
        key = first["mesh"]["clients"][0]["id"]
        self.co.config_entry.options["watch"] = {key: "Test"}
        self.assertTrue(self.poll(1300)["watched"][key]["online"])
        self.gateway.timeouts = 2
        for now in (1600, 1648):
            timed = self.poll(now)
            self.assertEqual(timed["clients_status"], "timeout")
            self.assertEqual(timed["watched"], {})
            self.assertIsNone(timed["tracked_clients"])
            self.assertEqual(self.mon.last_counts["total"], 91)
            self.assertEqual(self.gateway.opcodes[-1], tmp.OP_CLIENTS)
            self.assertFalse(self.mon.triggered)
        recovered = self.poll(1948)
        self.assertTrue(recovered["watched"][key]["online"])
        self.assertEqual(recovered["clients_timeouts"], 2)
        self.assertEqual(recovered["active_uplink"], "ethernet")
        self.assertNotIn(tmp.OP_RESOURCES, self.gateway.opcodes)
        self.assertIn(tmp.OP_RESOURCE_STATS, self.gateway.opcodes)
        self.assertEqual(self.mon.events, [])
        self.assertFalse(self.mon.triggered)
        self.gateway.disconnected = True
        failover = self.poll(2248)
        self.assertEqual(failover["active_uplink"], "cellular")
        self.assertTrue(failover["failover_active"])
        self.assertIn("failover_active", self.mon.triggered)
        self.gateway.disconnected = False
        self.assertEqual(self.poll(2548)["uplink_event"], "recovery")
        self.assertIn("wired_restored", self.mon.triggered)

    def test_an_explicit_unrecognized_route_is_not_silently_treated_as_ethernet(self):
        self.gateway.kind = "unknown_medium"
        data = self.poll(2000)
        self.assertIsNone(data["active_uplink"])
        self.assertIsNone(data["failover_active"])
        self.assertNotIn(self.gateway.kind, repr(data))


if __name__ == "__main__":
    unittest.main()
