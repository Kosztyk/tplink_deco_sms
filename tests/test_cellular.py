"""Standalone, offline mobile and failover tests. No network or SMS writes."""

import json
import math
import unittest
from contextlib import nullcontext
from datetime import date
from unittest.mock import Mock, patch

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, cellular


class RadioTests(unittest.TestCase):
    def test_primary_radio_units_and_selections(self):
        radio = cellular.radio(
            {
                "network_mode": "prefer_lte",
                "network_type": "lte_plus",
                "network_selection": {"auto": True, "operator": "private"},
                "band_selection": {
                    "auto": False,
                    "selected_list": ["B3", "B20", "private"],
                },
                "cell_info_lte": {"earfcn": 6300, "pci": 28, "cell_id": "private"},
                "signal_indicator_list": [
                    {
                        "network_type": "lte",
                        "is_primary_cell": False,
                        "band": "B3",
                        "rsrp": -60,
                    },
                    {
                        "network_type": "lte",
                        "is_primary_cell": True,
                        "band": "B20",
                        "rsrp": -102.5,
                        "rsrq": "-12.5",
                        "snr": 9.15,
                        "rssi": -71,
                        "tx_power": 4,
                    },
                    {
                        "network_type": "nr",
                        "is_primary_cell": True,
                        "band": "N78",
                        "rsrp": -74,
                    },
                ],
                "imsi": "private",
                "iccid": "private",
                "local_phone_number": "private",
                "dial_setting": {"password": "private"},
            }
        )
        self.assertEqual(
            radio,
            {
                "rsrp": -102.5,
                "rsrq": -12.5,
                "snr": 9.15,
                "rssi": -71,
                "tx_power": 4,
                "lte_band": "B3, B20",
                "primary_cell": "B20",
                "network_mode": "prefer_lte",
                "band_selection": "manual",
                "selected_bands": "B3, B20",
                "carrier_selection": "automatic",
                "lte_earfcn": 6300,
                "lte_pci": 28,
            },
        )
        self.assertNotIn("private", repr(radio))

    def test_no_percent_to_physical_conversion_or_order_guess(self):
        self.assertEqual(
            cellular.radio(
                {
                    "signal_strength": 99,
                    "rsrp": 99,
                    "rssi": -999,
                    "rsrq": math.inf,
                    "snr": True,
                    "tx_power": "nan",
                    "band_selection": {"auto": "0"},
                    "network_mode": "private",
                    "cell_info_lte": {"pci": 504, "earfcn": -1},
                    "network_type": "lte",
                    "band": ["314159265359", "private"],
                    "signal_indicator_list": [
                        {"network_type": "lte", "is_primary_cell": True, "rsrp": -60},
                        {"network_type": "lte", "is_primary_cell": True, "rsrp": -90},
                    ],
                }
            ),
            {},
        )
        self.assertEqual(
            cellular.radio({"network_type": "lte", "band": ["3", "B8"], "snr": "0.4"}),
            {"lte_band": "B3, B8", "snr": 0.4},
        )

    def test_quota_sample_boundaries(self):
        for used, limit, remaining, percent in (
            (1.062, 75, 73.938, 1.416),
            (0, 75, 75, 0),
            (60, 75, 15, 80),
            (71.25, 75, 3.75, 95),
            (75, 75, 0, 100),
            (93.75, 75, 0, 125),
        ):
            data = {"data_usage": used * 1024**2, "data_allowance": limit * 1024**2}
            cellular.allowance(data)
            self.assertAlmostEqual(data["data_remaining"] / 1024**2, remaining)
            self.assertAlmostEqual(data["data_used_percent"], percent)
        for used, limit in (
            (None, 1),
            (1, None),
            (1, 0),
            (1, -1),
            (-1, 1),
            (True, 1),
            (1, math.inf),
            (1, 5e-324),
            (math.nan, 5),
        ):
            data = {"data_usage": used, "data_allowance": limit, "data_remaining": 100}
            cellular.allowance(data)
            self.assertNotIn("data_remaining", data)
            self.assertNotIn("data_used_percent", data)

    def test_local_billing_dates_and_settings_privacy(self):
        data = cellular.data_settings(
            {
                "limit_mode": "monthly",
                "date_start": 31,
                "enable": False,
                "alert": {
                    "phone": "private",
                    "threshold": 80,
                    "notification": False,
                    "sms": True,
                },
            }
        )
        self.assertEqual(
            data,
            {
                "billing_day": 31,
                "data_limit_enabled": False,
                "data_sms_alert": True,
                "data_push_alert": False,
                "data_warning_percent": 80,
                "data_limit_mode": "monthly",
            },
        )
        for today, cycle, reset in (
            ("2028-02-28", "2028-01-31", "2028-02-29"),
            ("2028-02-29", "2028-02-29", "2028-03-31"),
            ("2027-01-01", "2026-12-31", "2027-01-31"),
            ("2026-12-31", "2026-12-31", "2027-01-31"),
        ):
            cellular.billing(data, date.fromisoformat(today))
            self.assertEqual(
                (data["billing_cycle_start"], data["billing_reset_date"]),
                (cycle, reset),
            )
        total = cellular.data_settings({"date_start": 1, "limit_mode": "data_flow"})
        cellular.billing(total, date(2027, 1, 1))
        self.assertEqual(total, {"data_limit_mode": "total"})
        self.assertEqual(
            cellular.data_settings(
                {
                    "enable": 0,
                    "alert": {"threshold": 500},
                    "limit_mode": "monthly",
                    "date_start": 0,
                }
            ),
            {"data_limit_mode": "monthly"},
        )

    def test_transport_filters_pin_and_detection(self):
        transport = tmp.DecoTransport(Mock())
        doc = {
            "sim_status": "ready",
            "pin_lock": True,
            "auto_unlock": False,
            "pin_code": "private",
            "remaining_unlock_trial": 0,
            "other": "private",
        }
        with patch.object(transport, "_request", return_value=json.dumps(doc).encode()):
            status = transport.read(tmp.OP_SIM_STATUS)
        self.assertNotIn("private", repr(status))
        self.assertEqual(
            cellular.pin_settings(status),
            {"pin_lock": True, "auto_unlock": False, "pin_attempts": 0},
        )
        self.assertEqual(
            cellular.detection({"detect_mode": "single", "dns": "private"}),
            {"detection_mode": "dns"},
        )
        self.assertEqual(
            cellular.detection({"detect_mode": "dual", "ping": {"ipv4": "private"}}),
            {"detection_mode": "dns_and_ping"},
        )
        self.assertEqual(cellular.detection({"detect_mode": None, "ping": {}}), {})

    def test_combined_read_with_backup_profile(self):
        client = Mock()
        features = [
            "sms",
            "mobile_cpe",
            "cellular_data",
            "pin",
            "offline_detection",
            "cellular_wan_internet",
        ]
        answers = {
            tmp.OP_NEGOTIATE: {
                "component_list": [
                    {"id": "operation_mode", "ver_code": 1},
                    {"id": "client", "ver_code": 1, "lock": 1},
                ]
            },
            tmp.OP_MODE: {
                "mode": "router",
                "backup_list": [
                    {
                        "type": "lte",
                        "mode": "router",
                        "enable": True,
                        "backup_component_list": [
                            {"id": key, "ver_code": 1} for key in features
                        ],
                    }
                ],
            },
            tmp.OP_OVERVIEW: {"unread_messages": 0},
            tmp.OP_BRIEF: {"signal_strength": 100, "sim_status": "ready"},
            tmp.OP_DATA: {
                "data_allowance": 1000,
                "data_usage": 1125,
                "alert": {"phone": "private", "sms": True},
            },
            tmp.OP_CPE: {
                "network_type": "lte",
                "band": ["3"],
                "rsrp": -91,
                "imei": "private",
            },
            tmp.OP_SIM_STATUS: {"remaining_unlock_trial": 3, "pin_code": "private"},
            tmp.OP_WAN_STATUS: {
                "cellular_wan": {"wan_status": "stand_by", "ip": "private"},
                "ethernet_wan": {"wan_status": "enabled"},
            },
            tmp.OP_DETECTION: {"detect_mode": "dual", "dns": "private"},
        }
        client.read.side_effect = lambda op: answers[op]
        monitor = Mock()
        with patch.object(api, "_connection", return_value=nullcontext(client)):
            data = api.fetch("unused", "unused", "unused", "unused", monitor=monitor)
        monitor.assert_called_once_with(client, data)
        self.assertNotIn("private", repr(data))
        self.assertEqual(data["components"]["client"]["lock"], 1)
        self.assertEqual(data["operation_mode"], "router")
        self.assertEqual(data["pin_attempts"], 3)
        self.assertEqual(data["sim_status"], "ready")
        self.assertEqual(data["detection_mode"], "dns_and_ping")
        self.assertEqual(data["data_remaining"], 0)
        self.assertEqual(data["data_used_percent"], 112.5)
        self.assertEqual(data["lte_band"], "B3")
        self.assertEqual(data["rsrp"], -91)
        self.assertEqual(data["ethernet_wan"], "enabled")
        client.submit_sms.assert_not_called()
        client.change.assert_not_called()

    def test_locked_features_never_read(self):
        client = Mock()
        data = {
            "components": {
                k: {"version": 1, "lock": 1}
                for k in (
                    "pin",
                    "mobile_cpe",
                    "cellular_wan_internet",
                    "offline_detection",
                )
            },
            "error_codes": {},
        }
        api._details(client, data, True)
        client.read.assert_not_called()

    def test_router_error_is_not_an_sms_code(self):
        client = Mock()
        client.read.side_effect = tmp.RouterError(12)
        data = {
            "components": {"cellular_wan_internet": {"version": 1, "lock": 0}},
            "error_codes": {},
        }
        api._details(client, data)
        self.assertEqual(data["error_codes"], {"wan_status": 12})
        self.assertNotIn("timeout", repr(data))


class UplinkTests(unittest.TestCase):
    def sample(
        self, previous=None, now=10, *, kind=None, internet=True, msg=None, **data
    ):
        if kind or msg:
            data["mesh"] = {
                "available": True,
                "nodes_status": "ok",
                "nodes": [
                    {
                        "master": True,
                        "online": True,
                        "internet": internet,
                        "inet_connection_type": kind,
                        "inet_error_msg": msg,
                    }
                ],
            }
        cellular.track_uplink(data, previous or {}, now)
        return data

    def test_does_not_infer_backup_from_signal_or_traffic(self):
        data = self.sample(
            cellular_backup_enabled=True,
            sim_status="ready",
            signal_strength=100,
            network_type="lte",
            mobile_data=True,
            downlink_rate=1000,
        )
        self.assertIsNone(data["active_uplink"])
        self.assertIsNone(data["failover_active"])
        self.assertIsNone(data["backup_failed"])

    def test_router_link_requires_fresh_agreeing_master_and_ip(self):
        baseline = {
            "operation_mode": "router",
            "backup_status": "ok",
            "cellular_backup_enabled": True,
            "wan_link_read": "ok",
            "wan_link_status": "plugged",
            "wan_link_ipv4": "online",
            "msg": "well",
        }
        for absent in baseline:
            data = self.sample(**{k: v for k, v in baseline.items() if k != absent})
            self.assertIsNone(data["active_uplink"], absent)
        for override in (
            {"wan_link_status": "unplugged"},
            {"operation_mode": "ap"},
            {"wan_link_read": "connection_error"},
            {"wan_link_ipv4": "offline"},
            {"msg": "unknown"},
            {"internet": False},
            {"cellular_wan": "enabled"},
        ):
            data = self.sample(**{**baseline, **override})
            self.assertIsNone(data["active_uplink"], override)
            self.assertIsNone(data["failover_active"], override)
        wired = self.sample(**baseline)
        self.assertEqual(wired["active_uplink"], "ethernet")
        self.assertEqual(wired["uplink_source"], "wan_link")
        fail = self.sample(
            wired,
            20,
            **{**baseline, "msg": "lte_backup_online", "wan_link_ipv4": "offline"},
        )
        self.assertEqual(fail["active_uplink"], "cellular")
        self.assertEqual(fail["uplink_event"], "failover")
        back = self.sample(
            fail,
            33,
            **{**baseline, "wan_link_ipv4": "offline", "wan_link_ipv6": "online"},
        )
        self.assertEqual(back["uplink_event"], "recovery")

    def test_unplugged_is_wired_loss_only(self):
        data = self.sample(
            operation_mode="router",
            backup_status="ok",
            cellular_backup_enabled=True,
            wan_link_read="ok",
            wan_link_status="unplugged",
            wan_link_ipv4="offline",
            sim_status="ready",
            network_type="lte",
            signal_strength=100,
        )
        self.assertTrue(data["wired_lost"])
        self.assertIsNone(data["active_uplink"])
        self.assertIsNone(data["failover_active"])
        self.assertIsNone(data["backup_failed"])

    def test_confirmed_switch_and_recovery(self):
        first = self.sample(kind="ewan")
        self.assertEqual(first["active_uplink"], "ethernet")
        self.assertIsNone(first["last_switch_time"])
        fail = self.sample(first, 20, kind="lte_backup")
        self.assertTrue(fail["wired_lost"])
        self.assertTrue(fail["failover_active"])
        self.assertEqual(fail["uplink_event"], "failover")
        self.assertEqual(fail["last_switch_time"], 20)
        stay = self.sample(fail, 55, msg="lte_backup_online", internet=None)
        self.assertEqual(stay["cellular_seconds"], 35)
        self.assertIsNone(stay["uplink_event"])
        back = self.sample(
            stay, 75, kind="ewan", ethernet_wan="enabled", cellular_wan="stand_by"
        )
        self.assertEqual(back["uplink_source"], "mesh_and_wan")
        self.assertEqual(back["uplink_event"], "recovery")
        self.assertEqual(back["cellular_seconds"], 0)
        self.assertFalse(back["wired_lost"])

    def test_invalid_stale_and_conflicting_evidence(self):
        first = self.sample(kind="ewan")
        for kwargs in (
            {
                "mesh": {
                    "available": False,
                    "nodes": [
                        {
                            "master": True,
                            "internet": True,
                            "inet_connection_type": "lte_backup",
                        }
                    ],
                }
            },
            {"kind": "ewan", "msg": "lte_backup_online"},
            {"kind": "hotspot_backup"},
            {"kind": "lte_backup", "internet": False},
            {"kind": "lte_backup", "internet": None},
            {"kind": "lte_backup", "cellular_backup_enabled": False},
            {"ethernet_wan": "enabled", "cellular_wan": "enabled"},
            {"ethernet_wan": "offline", "cellular_wan": "enabled", "kind": "ewan"},
            {
                "ethernet_wan": "enabled",
                "cellular_wan": "stand_by",
                "kind": "lte_backup",
            },
            {"cellular_wan": "enabled"},
        ):
            missing = self.sample(first, 30, **kwargs)
            self.assertIsNone(missing["active_uplink"], kwargs)
            self.assertIsNone(missing["uplink_event"])
            next_sample = self.sample(missing, 40, kind="lte_backup")
            self.assertIsNone(next_sample["uplink_event"])
            self.assertEqual(next_sample["cellular_seconds"], 0)

    def test_positive_wan_failure_and_cellular_primary(self):
        both = self.sample(
            ethernet_wan="offline", cellular_wan="offline", cellular_backup_enabled=True
        )
        self.assertTrue(both["backup_failed"])
        self.assertTrue(both["wired_lost"])
        self.assertIsNone(both["active_uplink"])
        self.assertIsNone(self.sample(ethernet_wan="offline")["backup_failed"])
        active = self.sample(
            ethernet_wan="offline", cellular_wan="enabled", cellular_backup_enabled=True
        )
        self.assertTrue(active["failover_active"])
        standby = self.sample(
            ethernet_wan="stand_by",
            cellular_wan="enabled",
            cellular_backup_enabled=True,
        )
        self.assertTrue(standby["failover_active"])
        self.assertIsNone(standby["wired_lost"])
        primary = self.sample(ethernet_wan="disabled", cellular_wan="enabled")
        self.assertEqual(primary["active_uplink"], "cellular")
        self.assertIsNone(primary["failover_active"])


class SmsTests(unittest.TestCase):
    def test_submission_result_only(self):
        for code, term in (
            (3, "busy"),
            (4, "memory"),
            (7, "SIM"),
            (8, "locked"),
            (11, "service"),
            (12, "timeout"),
            (15, "capacity"),
        ):
            self.assertIn(term, api._outcome(1, 2, code)["reason"])
        self.assertTrue(api._outcome(1, 2, 8)["saved"])
        self.assertFalse(api._outcome(1, 3, 8)["saved"])
        self.assertIsNone(api._outcome(1, 1, 0)["reason"])
        self.assertIsNone(api._outcome(1, 4, 0)["reason"])
        self.assertIn("unconfirmed", api._outcome(None)["reason"])
        self.assertIn("known", api._outcome(1, 2, 65000)["reason"])

    def test_folder_totals_require_consistent_pages(self):
        row = {"id": 5, "time": 35}

        def page(**doc):
            client = Mock()
            client.read.return_value = doc
            return api._page(client, {"box": "outbox", "amount": 8})

        self.assertEqual(page(sum=0)["sum"], 0)
        self.assertEqual(page(sum=1, message_list=[row])["sum"], 1)
        self.assertEqual(page(sum=12, message_list=[row], more=True)["sum"], 12)
        self.assertIsNone(page(sum=1, message_list=[row], more=True)["sum"])
        self.assertIsNone(page(sum=12, message_list=[row], more=False)["sum"])
        self.assertIsNone(page(sum=0, message_list=[row])["sum"])
        self.assertIsNone(page(sum=2, message_list=[row, row])["sum"])
        self.assertIsNone(page(sum=1, message_list=[row], amount=2)["sum"])
        client = Mock()
        client.read.side_effect = [
            {"sum": 2, "message_list": [row], "more": True},
            {"sum": 3, "message_list": [{"id": 4, "time": 30}], "more": False},
        ]
        self.assertIsNone(api._recent(client, None)["sum"])
        client.change.assert_not_called()


if __name__ == "__main__":
    unittest.main()
