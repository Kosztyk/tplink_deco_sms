"""Backup WAN status must be read-only, scoped and sanitized."""

import unittest
from contextlib import nullcontext
from unittest.mock import Mock, call, patch

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, cellular, native


class WanTest(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.read.return_value = {
            "ethernet_wan": {"wan_status": "stand_by", "ip": "sensitive"},
            "cellular_wan": {"wan_status": "enabled"},
        }
        self.features = {"cellular_data": {"lock": 0, "version": 1}}
        self.data = {
            "components": self.features,
            "cellular_backup_enabled": True,
            "backup_status": "ok",
            "error_codes": {},
        }

    def test_supplement(self):
        api._wan_status(self.client, self.data)
        self.client.read.assert_not_called()
        api._wan_status(self.client, self.data, True)
        self.client.read.assert_called_once_with(tmp.OP_WAN_STATUS)
        self.assertEqual(self.data["ethernet_wan"], "stand_by")
        self.assertEqual(self.data["cellular_wan"], "enabled")
        self.assertTrue(self.data["_wan_supplement"])
        self.assertNotIn("sensitive", repr(self.data))

    def test_unavailable_or_locked(self):
        self.data["cellular_backup_enabled"] = False
        api._wan_status(self.client, self.data, True)
        self.data["cellular_backup_enabled"] = True
        self.features["cellular_wan_internet"] = {"lock": 1, "version": 1}
        api._wan_status(self.client, self.data, True)
        self.client.read.assert_not_called()

    def test_unknown_status(self):
        self.client.read.return_value = {"cellular_wan": {"wan_status": "unknown"}}
        api._wan_status(self.client, self.data, True)
        self.assertEqual(self.data["wan_read"], "invalid_response")
        self.assertNotIn("cellular_wan", self.data)


class WiredBackupTest(unittest.TestCase):
    """Router-mode X20-4G profile with cellular services under backup_list."""

    def setUp(self):
        self.client = Mock()
        self.profile = {
            "mode": "router",
            "type": "lte",
            "enable": True,
            "backup_component_list": [
                {"id": field, "ver_code": 1, "lock": 0}
                for field in (
                    "mobile_cpe",
                    "cellular_data",
                    "pin",
                    "sms",
                    "offline_detection",
                )
            ],
        }
        self.caps = [
            {"id": name, "ver_code": version, "lock": 0}
            for name, version in (
                ("device", 5),
                ("client", 2),
                ("operation_mode", 2),
                ("cellular_data", 1),
            )
        ]
        self.responses = {
            tmp.OP_NEGOTIATE: {"component_list": self.caps},
            tmp.OP_MODE: {"mode": "router", "backup_list": [self.profile]},
            tmp.OP_DATA: {"data_usage": 128, "data_allowance": 1024},
            tmp.OP_OVERVIEW: {"unread_messages": 0},
            tmp.OP_BRIEF: {
                "sim_status": "ready",
                "network_type": "lte",
                "signal_strength": 100,
            },
            tmp.OP_CPE: {"mobile_data": True, "wan_ip": "private"},
            tmp.OP_SIM_STATUS: {"remaining_unlock_trial": 3},
            tmp.OP_DETECTION: {"detect_mode": "single"},
            tmp.OP_WAN_INTERNET: {
                "link_status": "plugged",
                "ipv4": {
                    "inet_status": "online",
                    "dial_status": "connected",
                    "ip": "private",
                },
                "ipv6": {"inet_status": "offline", "dns": "private"},
                "secret": "private",
            },
        }

        def read(op):
            payload = self.responses[op]
            if isinstance(payload, Exception):
                raise payload
            return payload

        self.client.read.side_effect = read

    def fetch(self, monitor=None, supplement=True):
        self.client.reset_mock()
        with patch.object(api, "_connection", return_value=nullcontext(self.client)):
            data = api.fetch(
                "unused",
                "unused",
                "unused",
                "unused",
                backup_wan=supplement,
                monitor=monitor,
            )
        self.client.submit_sms.assert_not_called()
        self.client.change.assert_not_called()
        self.assertNotIn("private", repr(data))
        return data

    def test_primary_wan_read_after_mesh(self):
        def monitor(client, result):
            self.assertNotIn(call(tmp.OP_WAN_INTERNET), client.read.call_args_list)
            self.assertEqual(result["sms_status"], "ok")
            node = native._node(
                {
                    "role": "master",
                    "group_status": "connected",
                    "inet_status": "online",
                    "inet_error_msg": "well",
                },
                "test-router",
            )
            result["mesh"] = {"available": True, "nodes_status": "ok", "nodes": [node]}

        data = self.fetch(monitor)
        self.assertEqual(self.client.read.call_args, call(0x400C))
        self.assertNotIn(call(0x4099), self.client.read.call_args_list)
        self.assertEqual(data["wan_link_read"], "ok")
        self.assertEqual(data["wan_link_status"], "plugged")
        self.assertEqual(data["wan_link_ipv4"], "online")
        self.assertEqual(data["wan_link_ipv6"], "offline")
        self.assertEqual(data["sim_status"], "ready")
        self.assertTrue(data["_wan_supplement"])
        cellular.track_uplink(data, {}, 10)
        self.assertEqual(data["uplink_source"], "wan_link")
        self.assertEqual(data["active_uplink"], "ethernet")
        self.assertFalse(data["failover_active"])

    def test_optional_read_not_repeated_or_made_on_broken_session(self):
        for section, key in (
            ("mesh", "transport_interrupted"),
            ("router", "_transport_interrupted"),
        ):
            data = self.fetch(
                lambda client, result, k=section, field=key: result.update(
                    {k: {field: True}}
                )
            )
            self.assertNotIn(call(tmp.OP_WAN_INTERNET), self.client.read.call_args_list)
            self.assertNotIn("_wan_supplement", data)
            self.assertNotIn("_transport_interrupted", data.get("router", {}))
        data = self.fetch(supplement=False)
        self.assertNotIn(call(tmp.OP_WAN_INTERNET), self.client.read.call_args_list)
        self.assertNotIn("_wan_supplement", data)

    def test_locked_or_unknown_version(self):
        for cap in (
            {"lock": 1, "ver_code": 1},
            {"ver_code": 0},
            {"ver_code": "private"},
        ):
            self.caps.append({"id": "wan", **cap})
            data = self.fetch()
            self.assertEqual(data["wan_link_read"], "locked")
            self.assertNotIn(call(tmp.OP_WAN_INTERNET), self.client.read.call_args_list)
            self.caps.pop()

    def test_advertised_dual_wan_remains_preferred(self):
        self.caps.append({"id": "cellular_wan_internet", "ver_code": 1})
        self.responses[tmp.OP_WAN_STATUS] = {
            "ethernet_wan": {"wan_status": "enabled"},
            "cellular_wan": {"wan_status": "stand_by"},
        }
        data = self.fetch()
        self.assertNotIn(call(tmp.OP_WAN_INTERNET), self.client.read.call_args_list)
        self.assertNotIn("_wan_supplement", data)
        self.assertEqual(data["ethernet_wan"], "enabled")

    def test_probe_rejection_or_timeout_preserves_core_data(self):
        for payload, outcome in (
            (tmp.RouterError(12), "router_error"),
            (TimeoutError(), "connection_error"),
            (
                {"link_status": "private", "ipv4": {"inet_status": "private"}},
                "invalid_response",
            ),
            (None, "invalid_response"),
        ):
            self.responses[tmp.OP_WAN_INTERNET] = payload
            data = self.fetch()
            self.assertEqual(data["wan_link_read"], outcome)
            self.assertEqual(data["wan_read"], outcome)
            self.assertEqual(data["sms_status"], "ok")
            self.assertEqual(data["modem_status"], "ok")
            self.assertEqual(data["detection_mode"], "dns")
            self.assertEqual(
                data["error_codes"],
                {"wan_link": 12} if outcome == "router_error" else {},
            )
            cellular.track_uplink(data, {}, 20)
            self.assertIsNone(data["active_uplink"])

    def test_stale_ip_during_dial_transition_rejected(self):
        for dial in ("connecting", "disconnecting", "disconnected", "unknown", False):
            self.responses[tmp.OP_WAN_INTERNET]["ipv4"]["dial_status"] = dial
            data = self.fetch()
            self.assertNotIn("wan_link_ipv4", data)
            self.assertEqual(data["wan_link_status"], "plugged")


if __name__ == "__main__":
    unittest.main()
