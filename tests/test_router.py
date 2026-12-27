"""Router API fixtures. No gateway, credentials or other external services."""

import json
import unittest
from unittest.mock import patch

from custom_components.tplink_deco_sms import router as rt


class Router:
    def __init__(self):
        self.data = {
            0x4001: {
                "component_list": [
                    {"id": "wireless", "ver_code": 3},
                    {"id": "cellular_data", "ver_code": 1},
                ]
            },
            0x4009: {
                "band2_4": {
                    "host": {
                        "enable": True,
                        "ssid": "SG9tZQ==",
                        "password": "private-host",
                    },
                    "guest": {
                        "enable": False,
                        "ssid": "R3Vlc3Q=",
                        "encryption_mode": "wpa2",
                        "password": "private-guest",
                    },
                }
            },
            0x401A: {
                "enable": True,
                "enable_night_mode": True,
                "time_begin": "1280",
                "time_end": "380",
                "led_individual_control": False,
            },
            0x4219: {
                "enable": False,
                "upstream_bandwidth": "123",
                "downstream_bandwidth": 444,
            },
            0x4267: {"web_protection": {"enable": True}, "iot_protection": False},
            0x4018: {"client_list": [{"mac": "private-mac"}]},
            0x4265: {
                "network_quality": {
                    "state": "idle",
                    "detail": [{"type": "channel_quality", "state": "optimizable"}],
                }
            },
            0x4099: {
                "cellular_wan": {"wan_status": "stand_by", "address": "private-ip"},
                "ethernet_wan": {"wan_status": "enabled"},
            },
        }
        self.reads, self.changes = [], []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, opcode):
        self.reads.append(opcode)
        value = self.data[opcode]
        if isinstance(value, Exception):
            raise value
        return value

    def change(self, opcode, params):
        self.changes.append((opcode, params))
        if opcode == 0x4008:
            for band in params:
                self.data[0x4009][band]["guest"].update(params[band]["guest"])
        if opcode == 0x401B:
            self.data[0x401A] = params.copy()


class TestRouter(unittest.TestCase):
    def setUp(self):
        self.device = Router()
        self.session = self.enterContext(
            patch.object(rt.tmp, "session", return_value=self.device)
        )
        self.conn = ("192.168.1.1", "fixture", "fixture", "0" * 64)

    def inspect(self):
        return rt.inspect_router(*self.conn, port=22)

    def change(self, command, target=None):
        return rt.apply(*self.conn, command, target, port=22)["status"]

    def test_sanitized_bounded_snapshot(self):
        view = self.inspect()
        self.assertNotIn("private", json.dumps(view))
        self.assertEqual(self.device.changes, [])
        self.assertEqual(len(self.device.reads), 8)
        self.assertEqual(len(set(self.device.reads)), 8)
        self.assertEqual(
            view["bands"],
            [
                {
                    "band": "band2_4",
                    "main": True,
                    "guest": False,
                    "ssid": "Home",
                    "guest_ssid": "Guest",
                    "secured": True,
                    "guest_control": True,
                }
            ],
        )
        self.assertTrue(view["led_control"])
        self.assertFalse(view["qos"])
        self.assertEqual((view["qos_up"], view["qos_down"]), (123, 444))
        self.assertIsNone(view["intrusion_prevention"])
        self.assertTrue(view["web_protection"])
        self.assertFalse(view["iot_protection"])
        self.assertEqual(view["cellular_wan"], "stand_by")
        self.assertEqual(view["ethernet_wan"], "enabled")
        self.assertEqual(view["quality"], "optimizable")
        self.assertEqual(view["blocked"], 1)

    def test_lock_or_no_feature(self):
        self.device.data[0x4001]["component_list"] = [{"id": "wireless", "lock": 1}]
        view = self.inspect()
        self.assertNotIn(0x4099, self.device.reads)
        self.assertNotIn(0x4009, self.device.reads)
        self.assertEqual(view["bands"], [])
        with self.assertRaises(rt.api.ProtocolError):
            self.change("guest_on", "band2_4")
        self.assertFalse(self.device.changes)

    def test_missing_and_rejected_fields_are_unknown(self):
        self.device.data.update(
            {
                0x4018: rt.tmp.RouterError(17),
                0x4219: [],
                0x401A: "private",
                0x4267: {"web_protection": {"enable": 0}},
                0x4265: None,
                0x4099: {"ethernet_wan": {"wan_status": "private"}},
            }
        )
        view = self.inspect()
        for key in (
            "qos_up",
            "blocked",
            "led",
            "web_protection",
            "quality",
            "ethernet_wan",
        ):
            self.assertIsNone(view[key])
        self.assertFalse(view["led_control"])

    def test_guest_minimal_payload_and_idempotence(self):
        self.assertEqual(self.change("guest_on", "band2_4"), "verified")
        self.assertEqual(self.device.reads, [0x4001, 0x4009, 0x4009])
        self.assertEqual(self.change("guest_on", "band2_4"), "unchanged")
        self.assertEqual(
            self.device.changes, [(0x4008, {"band2_4": {"guest": {"enable": True}}})]
        )

    def test_guest_open_unknown_and_missing(self):
        guest = self.device.data[0x4009]["band2_4"]["guest"]
        for mode in ("none", "open", "", None, 1, "wep", "unknown"):
            guest["encryption_mode"] = mode
            with self.assertRaises(rt.api.ProtocolError):
                self.change("guest_on", "band2_4")
        with self.assertRaises(rt.api.ProtocolError):
            self.change("guest_on", "band6")
        self.assertFalse(self.device.changes)
        guest["enable"] = True
        self.assertEqual(self.change("guest_off", "band2_4"), "verified")

    def test_reject_unsupported_command_and_target(self):
        for cmd, target in [
            ("guest_on", "host"),
            ("guest_off", None),
            ("led_on", "all"),
            ("scan", "abc"),
            ("reboot", None),
            ("optimize", {"key": "other"}),
        ]:
            with self.assertRaises(ValueError):
                self.change(cmd, target)
        self.session.assert_not_called()

    def test_led_preserves_schedule(self):
        self.assertEqual(self.change("led_off"), "verified")
        self.assertEqual(
            self.device.changes,
            [
                (
                    0x401B,
                    {
                        "enable": False,
                        "enable_night_mode": True,
                        "time_begin": 1280,
                        "time_end": 380,
                        "led_individual_control": False,
                    },
                )
            ],
        )
        self.assertEqual(self.change("led_off"), "unchanged")
        self.assertEqual(len(self.device.changes), 1)

    def test_led_unknown_shape_does_not_change_anything(self):
        original = self.device.data[0x401A]
        for extra in (
            {"schedule": {}},
            {"extra": "native"},
            {"led_individual_control": True},
            {"time_begin": -1},
            {"time_end": "1440"},
            {"enable": "yes"},
        ):
            self.device.data[0x401A] = {**original, **extra}
            with self.assertRaises(rt.api.ProtocolError):
                self.change("led_off")
        self.assertFalse(self.device.changes)

    def test_quality_actions_recheck_eligibility(self):
        self.assertEqual(self.change("scan"), "submitted")
        self.assertEqual(self.change("optimize"), "submitted")
        self.assertEqual(
            self.device.changes,
            [(0x4263, {"scan_type": ["network_quality"]}), (0x4266, {})],
        )
        report = self.device.data[0x4265]["network_quality"]
        report["detail"][0]["state"] = "optimal"
        with self.assertRaises(rt.api.ProtocolError):
            self.change("optimize")
        report["state"] = "scanning"
        with self.assertRaises(rt.api.ProtocolError):
            self.change("scan")
        self.assertEqual(len(self.device.changes), 2)

    def test_rejected_send_or_interrupted_ack_no_retry(self):
        with patch.object(
            self.device, "change", side_effect=rt.tmp.RouterError(55)
        ) as rejected:
            with self.assertRaises(rt.api.RouterRejected):
                self.change("led_off")
            rejected.assert_called_once()
        with patch.object(self.device, "change", side_effect=EOFError) as disconnected:
            self.assertEqual(self.change("led_off"), "unknown")
            disconnected.assert_called_once()
        with patch.object(self.device, "change", return_value=None) as missing:
            self.assertEqual(self.change("led_off"), "unknown")
            missing.assert_called_once()
        with patch.object(
            self.device,
            "change",
            side_effect=lambda *a: self.device.data.update(
                {0x401A: rt.tmp.RouterError(17)}
            ),
        ) as failed_check:
            self.assertEqual(self.change("led_off"), "unknown")
            failed_check.assert_called_once()


if __name__ == "__main__":
    unittest.main()
