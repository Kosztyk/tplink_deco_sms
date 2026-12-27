"""Router and access-switch fixtures with no live connections."""

from __future__ import annotations

import base64
import json
import unittest
from unittest.mock import Mock, patch

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, clients, native
from custom_components.tplink_deco_sms import router as rt

ADDRESS = "26:50:00:00:00:01"
HOST = "192.168.10.1"
AUTH = HOST, "fixture", "fixture", "a" * 64


def caps(*names):
    return [{"id": name, "ver_code": 1} for name in names]


class Fixture:
    def __init__(self):
        self.reads = []
        self.changes = []
        self.local_ip = "192.168.10.5"
        self.data = {
            tmp.OP_NEGOTIATE: {"component_list": caps("client", "blacklist")},
            rt._WIFI: {
                "band2_4": {
                    "host": {"ssid": "private", "password": "private", "enable": True},
                    "guest": {
                        "enable": True,
                        "encryption_mode": "none",
                        "host_isolation": True,
                        "remain_time": 38,
                        "bandwidth_limit": {
                            "enable": True,
                            "upstream_bandwidth": 5000,
                            "downstream_bandwidth": 20000,
                        },
                    },
                    "radio": {"channel": "7", "htmode": "HT20"},
                },
                "band5_1": {
                    "radio": {"channel": "44", "htmode": "VHT80"},
                    "guest": {"enable": False, "encryption_mode": "wpa2"},
                },
            },
            rt._WIDTH: {
                "band2_4": {"auto_channel": False, "auto_bandwidth": True},
                "band5": {"recommend_bandwidth": 40, "auto_channel": True},
            },
            rt._LED: {
                "enable": True,
                "enable_night_mode": True,
                "time_begin": 1320,
                "time_end": 360,
            },
            rt._QUALITY: {
                "network_quality": {
                    "state": "idle",
                    "detail": [{"type": "channel_quality", "state": "optimizable"}],
                }
            },
            rt._QOS: {
                "enable": False,
                "upstream_bandwidth": 2000,
                "downstream_bandwidth": 7000,
            },
            rt._BLOCKED: {"client_list": [{"mac": ADDRESS, "name": "private"}]},
            clients._GET: {
                "client_list": [
                    {
                        "mac": ADDRESS,
                        "linked_device_info": {"connection_type": ["band5"]},
                        "ip": "192.168.10.14",
                        "name": "VGFibGV0",
                        "client_type": "tablet",
                        "online": True,
                    }
                ]
            },
            rt._RESERVATIONS: {"reservation_list": [{"ip": "private", "mac": ADDRESS}]},
            rt._LEASES: {"client_lease": [{"ip": "private"}, {"ip": "private"}]},
            rt._DHCP: {
                "start_ip": "192.168.10.20",
                "end_ip": "192.168.10.119",
                "ip_amount_in_use": 30,
            },
            rt._WAN_PORT: {
                "fixed_wan_port": 2,
                "linked_port": 1,
                "type": "auto",
                "port_list": [
                    {"port": 1, "ethernet_physical_speed": 1000},
                    {"port": 2, "ethernet_physical_speed": 2500},
                ],
            },
            rt._BEAM: {"enable": True},
            rt._ROAM: {"enable": False},
            rt._SCHEDULE: {"enable": True, "time_begin": "1350", "time_end": "120"},
            rt._SECURITY: {"web_protection": {"enable": True}, "iot_protection": False},
            rt._TM_SECURITY: {
                "modules_status": {
                    "intrusion_prevention_system": "enable",
                    "infected_device_prevention_blocking": "disable",
                },
                "protected_days": 17,
                "db_update": {"is_updating": True},
            },
            rt._TEST: {
                "status": "idle",
                "ever_tested": True,
                "down_speed": 500000,
                "up_speed": 123000,
                "ping_time": 12.5,
                "ping_jitter": 0.21,
                "last_speed_test_time": 1700000000000,
            },
            rt._FIRMWARE: {
                "need_to_upgrade": True,
                "version": "1.1.5 Build 20231227 Rel. 68321",
                "device_id_list": ["private"],
                "release_note": "private",
            },
            rt._FW_V3: {
                "fw_list": [
                    {"need_to_upgrade": False, "version": "1.2.0"},
                    {"need_to_upgrade": True, "version": "1.3.0"},
                ]
            },
            rt._AUTO_UPDATE: {
                "enable_auto_update": False,
                "time_begin": 30,
                "time_end": 120,
            },
            rt._REBOOT: {
                "enable": True,
                "setting": {"day": 3, "mode": "every_week", "time": 135},
            },
        }

    def read(self, opcode):
        self.reads.append(opcode)
        value = self.data[opcode]
        if isinstance(value, Exception):
            raise value
        return value

    def change(self, opcode, params):
        self.changes.append((opcode, params))
        self.data[rt._BLOCKED]["client_list"] = (
            [] if opcode == 0x4019 else params["client_list"]
        )

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class RouterMonitoringTests(unittest.TestCase):
    def setUp(self):
        self.dev = Fixture()
        self.caps = caps(*(names[0] for names in rt._MONITOR.values()))

    def poll(self):
        return rt.monitor(self.dev, api._components({"component_list": self.caps}))

    def test_explicit_read_registry(self):
        self.assertTrue(set(rt._MONITOR) | {rt._FW_V3} <= tmp._READS)
        self.assertTrue(set(rt._MONITOR).isdisjoint(tmp._CHANGES))
        transport = tmp.DecoTransport(Mock())
        for opcode in (0x4011, 0x401D, 0x403D, 0x40C1, 0x42E1, 0x4302, 0x43C3):
            with self.assertRaises(ValueError):
                transport.read(opcode)

    def test_summary_never_exposes_credentials_or_raw_clients(self):
        state = self.poll()
        self.assertEqual(self.dev.changes, [])
        self.assertEqual(set(self.dev.reads), set(rt._MONITOR))
        self.assertEqual(len(set(self.dev.reads)), len(self.dev.reads))
        self.assertEqual(state["router_errors"], 0)
        self.assertIn("router_observed", state)
        self.assertLessEqual(
            state.keys(),
            {*rt.METRICS, *rt.FLAGS, "_blocked_ids", "_firmware_status"},
        )
        for key in state.keys() & set(rt.FLAGS):
            self.assertIs(type(state[key]), bool)
        payload = json.dumps(state)
        for text in (
            "password",
            "private",
            ADDRESS,
            "192.168.",
            "client_list",
            "device_id",
            "ssid",
        ):
            self.assertNotIn(text, payload)
        self.assertEqual(state["_blocked_ids"], [native.client_id(ADDRESS)])

    def test_wifi_and_previous_quality_without_scan(self):
        state = self.poll()
        for key, value in {
            "guest_open": True,
            "guest_wifi": True,
            "main_wifi": True,
            "guest_limit": True,
            "guest_remaining": 38,
            "guest_isolation": True,
            "guest_down": 20000,
            "guest_up": 5000,
            "band2_4_auto_width": True,
            "band2_4_auto_channel": False,
            "band2_4_channel": 7,
            "band2_4_width": 20,
            "band2_4_advice": "use_1_6_11",
            "band5_1_width": 80,
            "band5_1_auto_channel": True,
            "band5_1_advice": "use_router_recommendation",
            "channel_advice": "check_channels",
            "beamforming": True,
            "fast_roaming": False,
            "wifi_window": "22:30–02:00",
            "led_mode": "night",
            "led_window": "22:00–06:00",
            "qos": False,
            "qos_down": 7000,
            "qos_up": 2000,
        }.items():
            self.assertEqual(state[key], value, key)
        self.assertNotIn("band5_auto_channel", state)
        self.assertNotIn(0x4263, self.dev.reads)

    def test_mixed_guest_bands_and_unknown_encryption(self):
        guest = self.dev.data[rt._WIFI]["band2_4"]["guest"]
        guest["encryption_mode"] = "wpa3+wpa2"
        self.assertFalse(self.poll()["guest_open"])
        guest["encryption_mode"] = "unrecognized"
        self.assertNotIn("guest_open", self.poll())
        guest["enable"] = False
        state = self.poll()
        self.assertFalse(state["guest_open"])
        self.assertNotIn("guest_remaining", state)
        guest["enable"] = True
        self.dev.data[rt._WIFI]["band5_1"]["guest"].update(
            enable=True, encryption_mode="owe", host_isolation=False
        )
        state = self.poll()
        self.assertTrue(state["guest_open"])
        self.assertNotIn("guest_isolation", state)
        self.assertNotIn("guest_limit", state)

    def test_guest_credentials_required_for_activation(self):
        guest = {"enable": False, "ssid": "R3Vlc3Q="}
        for mode, allowed in (
            ("owe", False),
            ("none", False),
            ("wpa2+wpa", False),
            ("wpa3+wpa2", True),
        ):
            guest["encryption_mode"] = mode
            info = rt._band("band2_4", {"guest": guest})
            self.assertIs(info["guest_control"], allowed)

    def test_dhcp_port_status_and_maintenance(self):
        state = self.poll()
        for key, value in {
            "dhcp_reservations": 1,
            "dhcp_leases": 2,
            "dhcp_capacity": 100,
            "dhcp_in_use": 30,
            "fixed_wan_port": 2,
            "linked_wan_port": 1,
            "wan_port_speed": 1000,
            "wan_port_mode": "auto",
            "last_test_download": 500000,
            "last_test_upload": 123000,
            "last_test_latency": 12.5,
            "last_test_jitter": 0.21,
            "last_test_time": "2023-11-14T22:13:20+00:00",
            "update_available": True,
            "latest_firmware": "1.1.5 Build 20231227 Rel. 68321",
            "auto_update": False,
            "auto_update_window": "00:30–02:00",
            "reboot_schedule": True,
            "reboot_repeat": "every_week",
            "reboot_time": "02:15",
            "reboot_day": 3,
        }.items():
            self.assertEqual(state[key], value, key)
        self.assertNotIn(0x4011, self.dev.reads)

    def test_firmware_v3_and_absent_flags(self):
        self.caps = [{"id": "firmware", "ver_code": 3}]
        state = self.poll()
        self.assertEqual(self.dev.reads, [rt._FW_V3])
        self.assertTrue(state["update_available"])
        self.assertEqual(state["latest_firmware"], "1.3.0")
        self.dev.data[rt._FW_V3]["fw_list"][1] = {"version": "1.3.0"}
        self.assertNotIn("update_available", self.poll())
        self.caps[0]["ver_code"] = 99
        self.assertEqual(self.poll(), {"_firmware_status": "unsupported_version"})

    def test_v4_parameterless_list_get_decodes_version_and_discards_metadata(self):
        self.caps = [{"id": "firmware", "ver_code": 4, "lock": 0}]
        version = "1.1.5 Build 20231227 Rel. 68321"
        self.dev.data[0x4301] = {
            "fw_list": [
                {"is_deco_device": False, "need_to_upgrade": True, "version": "2.0.0"},
                {"is_deco_device": True, "need_to_upgrade": False, "version": "1.3.0"},
                {
                    "device_model": "X20-4G",
                    "device_id_list": ["private"],
                    "release_note": "private",
                    "is_deco_device": True,
                    "version": base64.b64encode(version.encode()).decode(),
                    "need_to_upgrade": True,
                    "need_to_download": False,
                },
            ],
        }
        state = self.poll()
        self.assertEqual(self.dev.reads, [0x4301])
        self.assertFalse(self.dev.changes)
        self.assertEqual(state["_firmware_status"], "ok")
        self.assertTrue(state["update_available"])
        self.assertEqual(state["latest_firmware"], version)
        self.assertNotIn("private", json.dumps(state))
        self.assertEqual(state["router_errors"], 0)
        self.assertIn("router_observed", state)

    def test_v4_no_false_upgrade_or_single_version_on_mixed_mesh(self):
        self.caps = [{"id": "firmware", "ver_code": "4"}]
        rows = self.dev.data[0x4301]["fw_list"]
        rows.append({"is_deco_device": False, "need_to_upgrade": True})
        for flag in (True, False):
            rows[0]["need_to_upgrade"] = rows[1]["need_to_upgrade"] = flag
            state = self.poll()
            self.assertIs(state["update_available"], flag)
            self.assertNotIn("latest_firmware", state)
        rows[1].pop("need_to_upgrade")
        state = self.poll()
        self.assertEqual(state["_firmware_status"], "incomplete")
        self.assertNotIn("update_available", state)
        rows[0]["need_to_upgrade"] = True
        state = self.poll()
        self.assertTrue(state["update_available"])
        self.assertNotIn("latest_firmware", state)

    def test_v4_incomplete_or_unexpected_responses_never_claim_up_to_date(self):
        self.caps = [{"id": "firmware", "ver_code": 4}]
        row = {"need_to_upgrade": False, "version": "1.0.0"}
        for doc, status in (
            (row, "invalid_response"),
            ({"fw_list": [row], "more": True}, "invalid_response"),
            ({"fw_list": [row], "total": 2}, "invalid_response"),
            ({"fw_list": [row] * 129}, "invalid_response"),
            ({"fw_list": [row, None]}, "invalid_response"),
            ({"fw_list": [dict(row, is_deco_device=1)]}, "invalid_response"),
            ({"fw_list": [dict(row, need_to_upgrade="false")]}, "incomplete"),
            ({"fw_list": [dict(row, is_deco_device=False)]}, "no_data"),
            ({"fw_list": []}, "no_data"),
        ):
            with self.subTest(status=status):
                self.dev.data[0x4301] = doc
                state = self.poll()
                self.assertEqual(state["_firmware_status"], status)
                self.assertNotIn("update_available", state)
                self.assertNotIn("latest_firmware", state)
                self.assertNotIn("router_observed", state)

    def test_v4_rejection_timeout_and_invalid_frames_keep_other_diagnostics(self):
        self.caps = caps("led") + [{"id": "firmware", "ver_code": 4}]
        for response, status in (
            (tmp.RouterError(12), "router_error"),
            (TimeoutError(), "timeout"),
            (EOFError(), "connection_error"),
            (tmp.BadFrame(), "connection_error"),
            (api.ProtocolError(), "invalid_response"),
            (None, "invalid_response"),
        ):
            self.dev.reads.clear()
            self.dev.data[0x4301] = response
            state = self.poll()
            self.assertEqual(self.dev.reads, [rt._LED, 0x4301])
            self.assertEqual(state["_firmware_status"], status)
            self.assertIs(
                state.get("_transport_interrupted", False),
                status in ("timeout", "connection_error"),
            )
            if status == "router_error":
                self.assertEqual(state["_firmware_code"], 12)
            else:
                self.assertNotIn("_firmware_code", state)
            self.assertEqual(state["router_errors"], 1)
            self.assertEqual(state["led_mode"], "night")
            self.assertNotIn("update_available", state)
            self.assertFalse(self.dev.changes)

    def test_v4_no_reads_if_locked_or_ambiguous(self):
        self.caps = [{"id": "firmware", "ver_code": 4, "lock": 1}]
        self.assertEqual(self.poll(), {"_firmware_status": "locked"})
        self.caps = [{"id": "firmware", "ver_code": v} for v in (3, 4)]
        self.assertEqual(self.poll(), {"_firmware_status": "unknown_version"})
        self.assertFalse(self.dev.reads)
        self.assertFalse(self.dev.changes)

    def test_malformed_nested_fields_preserve_other_modules(self):
        for value in (
            None,
            {},
            [],
            ["private"],
            True,
            -999,
            float("inf"),
            "\u0000",
            "0.0.0.0 private",
        ):
            self.dev.data[rt._FIRMWARE]["version"] = value
            self.dev.data[rt._WIFI]["band2_4"]["radio"]["htmode"] = value
            self.dev.data[rt._DHCP]["start_ip"] = value
            self.dev.data[rt._QUALITY]["network_quality"]["detail"] = value
            self.dev.data[rt._TEST]["ping_time"] = value
            self.dev.data[rt._SECURITY]["web_protection"] = value
            self.dev.data[rt._WAN_PORT]["port_list"] = value
            state = self.poll()
            self.assertTrue(state["guest_open"])
            self.assertEqual(state["led_mode"], "night")
            self.assertNotIn("latest_firmware", state)
            self.assertNotIn("last_test_latency", state)
            self.assertNotIn("private", json.dumps(state))

    def test_security_and_unavailable_history(self):
        state = self.poll()
        self.assertTrue(state["web_protection"])
        self.assertTrue(state["intrusion_prevention"])
        self.assertFalse(state["iot_protection"])
        self.assertFalse(state["infected_device_blocking"])
        self.assertTrue(state["security_updating"])
        self.assertEqual(state["protected_days"], 17)
        self.assertNotIn("security_incidents", state)
        self.dev.data[rt._SECURITY].update(
            security_summary={
                "incident_count": 3,
                "last_incident_time": 1700000000,
                "url": "private",
            }
        )
        state = self.poll()
        self.assertEqual(state["security_incidents"], 3)
        self.assertEqual(state["last_incident_time"], "2023-11-14T22:13:20+00:00")
        self.assertNotIn("private", json.dumps(state))
        self.assertNotIn(0x403D, self.dev.reads)

    def test_no_probing_locked_or_unadvertised(self):
        self.caps = caps("led", "blacklist", "client_lease", "qos", "bandwidth")
        self.caps[1]["lock"] = 1
        self.caps[2]["lock"] = 1
        self.caps[-1]["lock"] = 1
        self.assertTrue(self.poll()["night"])
        self.assertEqual(self.dev.reads, [rt._LED])

    def test_rejection_does_not_affect_other_reads(self):
        self.dev.data[rt._WIFI] = tmp.RouterError(12)
        self.dev.data[rt._RESERVATIONS] = None
        self.dev.data[rt._LEASES] = ["private"]
        self.dev.data[rt._WIDTH] = api.ProtocolError()
        state = self.poll()
        self.assertEqual(state["router_errors"], 4)
        self.assertTrue(state["update_available"])
        self.assertNotIn("main_wifi", state)

    def test_timeout_preserves_completed_observations(self):
        self.dev.data[rt._LED] = TimeoutError()
        state = self.poll()
        self.assertEqual(state["router_errors"], 1)
        self.assertTrue(state["_transport_interrupted"])
        self.assertEqual(state["_firmware_status"], "skipped")
        self.assertTrue(state["guest_open"])
        self.assertNotIn("led", state)
        self.assertEqual(self.dev.reads[-1], rt._LED)

    def test_ambiguous_values_never_look_healthy(self):
        self.dev.data[rt._BLOCKED] = {"client_list": [], "more": True}
        self.dev.data[rt._LEASES] = {"client_lease": [], "total": 10}
        self.dev.data[rt._RESERVATIONS] = {"reservation_list": [None]}
        self.dev.data[rt._TEST]["ever_tested"] = False
        self.dev.data[rt._WIFI]["band2_4"]["radio"] = {
            "channel": "9999",
            "htmode": "private",
        }
        for k in (
            "blocked",
            "_blocked_ids",
            "dhcp_leases",
            "dhcp_reservations",
            "last_test_latency",
            "band2_4_width",
            "band2_4_channel",
        ):
            self.assertNotIn(k, self.poll())
        self.dev.data[rt._BLOCKED] = {"client_list": []}
        self.assertEqual(self.poll()["_blocked_ids"], [])


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.dev = Fixture()
        self.dev.data[rt._BLOCKED] = {"client_list": []}
        self.session = self.enterContext(
            patch.object(tmp, "session", return_value=self.dev)
        )
        self.key = native.client_id(ADDRESS)

    def access(self, enabled):
        return clients.set_access(*AUTH, self.key, enabled, port=22)["status"]

    def test_one_session_one_write_and_readback(self):
        self.assertEqual(self.access(False), "verified")
        self.session.assert_called_once()
        self.assertEqual(self.dev.changes[0][0], 0x4017)
        self.assertEqual(self.dev.reads[-1], rt._BLOCKED)
        self.assertEqual(self.access(False), "unchanged")
        self.assertEqual(self.access(True), "verified")
        self.assertEqual(self.access(True), "unchanged")
        self.assertEqual([op for op, _ in self.dev.changes], [0x4017, 0x4019])

    def test_invalid_key_or_type_prevents_login(self):
        for key, flag in [(ADDRESS, False), (self.key, "false"), (self.key, 1)]:
            with self.assertRaises(ValueError):
                clients.set_access(*AUTH, key, flag, port=22)
        self.session.assert_not_called()

    def test_no_changes_on_locked_or_incomplete_list(self):
        self.dev.data[tmp.OP_NEGOTIATE]["component_list"][1]["lock"] = 1
        with self.assertRaises(api.ProtocolError):
            self.access(False)
        self.dev.data[tmp.OP_NEGOTIATE]["component_list"][1]["lock"] = 0
        self.dev.data[rt._BLOCKED]["more"] = True
        with self.assertRaises(api.ProtocolError):
            self.access(False)
        self.assertFalse(self.dev.changes)

    def test_ambiguous_link_or_unsafe_target(self):
        original = self.dev.data[clients._GET]["client_list"][0]
        for update in (
            {"ip": self.dev.local_ip},
            {"ip": HOST},
            {"client_type": "deco"},
            {"linked_device_info": {"connection_type": ["band2_4", "wired"]}},
            {"connection_type": "wired"},
            {"online": False},
            {"mac": "private"},
        ):
            self.dev.data[clients._GET]["client_list"] = [dict(original, **update)]
            with self.assertRaises(api.ProtocolError):
                self.access(False)
        self.dev.data[clients._GET]["client_list"] = [original, original]
        with self.assertRaises(api.ProtocolError):
            self.access(False)
        self.assertFalse(self.dev.changes)

    def test_unknown_result_is_not_retried(self):
        with patch.object(self.dev, "change", side_effect=EOFError()) as send:
            self.assertEqual(self.access(False), "unknown")
            send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
