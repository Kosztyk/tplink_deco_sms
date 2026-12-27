"""Presence and rule tests. No network connections or calls to real SMS."""

import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from custom_components.tplink_deco_sms import mesh

A, B, C = "a" * 24, "b" * 24, "c" * 24
X, Y = "d" * 24, "e" * 24


class TestMonitor(unittest.TestCase):
    def setUp(self):
        self.entry = SimpleNamespace(
            entry_id="gateway",
            options={"watch": {A: "Laptop"}, "offline_delay": 180},
            data={},
        )
        self.co = SimpleNamespace(
            config_entry=self.entry, hass=Mock(), closing=False, alerts=Mock()
        )
        self.mon = mesh.Monitor(self.co)
        self.co.monitor = self.mon
        self.entry.runtime_data = self.co

    def poll(
        self,
        now=2000,
        ids=(A, B),
        gap=0,
        status="ok",
        wired=True,
        owner=X,
        node=True,
        cpu=12,
        memory=44,
        **kw,
    ):
        items = [
            {"id": key, "node_id": owner, "name": "Router-provided label", "down": 34}
            for key in ids
        ]
        data = {
            "mesh": {
                "available": True,
                "nodes_status": "ok",
                "clients_status": status,
                "clients": items,
                "cpu": cpu,
                "memory": memory,
                "counts": {"coverage_gap": gap, "reported_clients": len(ids) + gap},
                "nodes": [
                    {"id": X, "online": True, "name": "Hub", "master": True},
                    {"id": Y, "name": "Office", "online": node, "wired": wired},
                ],
            },
            **kw,
        }
        self.mon.accept(data, now)
        self.co.data = data
        return data

    def test_watch_and_first_seen(self):
        self.poll()
        self.assertFalse(self.mon.triggered)
        self.assertFalse(self.mon.events)
        self.poll(2010, ids=(A, B, C), owner=Y)
        self.assertEqual(self.mon.triggered, {"new_client", "roam_" + A})
        self.assertEqual(
            [x["event"] for x in self.mon.events], ["roamed", "first_seen"]
        )
        self.assertNotIn("Router-provided label", repr(self.mon.export()))
        self.assertNotIn("Router-provided label", repr(self.mon.events))
        self.poll(2030, ids=(A, B, C), owner=Y)
        self.assertFalse(self.mon.triggered)

    def test_two_fresh_polls_and_delay(self):
        self.poll()
        self.assertIsNone(self.poll(2010, ids=(B,))["watched"][A]["online"])
        self.assertIsNone(self.poll(2170, ids=(B,))["watched"][A]["online"])
        d = self.poll(2190, ids=(B,))
        self.assertIs(d["watched"][A]["online"], False)
        self.assertNotIn("down", d["watched"][A])
        self.assertEqual(d["watched"][A]["last_seen"], 2000)
        self.assertEqual(self.mon.triggered, {"away_" + A})
        self.poll(2250, ids=(B,))
        self.assertFalse(self.mon.triggered)
        self.poll(2310)
        self.assertEqual(self.mon.triggered, {"return_" + A})
        self.assertEqual(
            [e["event"] for e in self.mon.events], ["connected", "disconnected"]
        )

    def test_zero_delay_still_needs_two(self):
        self.entry.options["offline_delay"] = 0
        self.poll()
        self.poll(2010, ids=(B,))
        self.assertFalse(self.mon.triggered)
        self.poll(2020, ids=(B,))
        self.assertEqual(self.mon.triggered, {"away_" + A})

    def test_gap_timeout_and_stale(self):
        self.poll()
        self.poll(2100, ids=(B,))
        bad = self.poll(2350, ids=(B,), gap=1)
        self.assertEqual(bad["watched"], {})
        self.assertNotIn("away_" + A, self.mon.triggered)
        self.poll(2500, ids=(B,))
        self.poll(2900, ids=(B,))
        self.assertFalse(self.mon.triggered)
        bad = self.poll(3000, ids=(), status="timeout")
        self.assertEqual(bad["clients_timeouts"], 1)
        self.assertEqual(bad["clients_success"], 2900)
        self.assertEqual(bad["nodes_success"], 3000)
        self.mon.invalidate()
        self.poll(3200, ids=(A, B, C))
        self.assertFalse(self.mon.events)

    def test_mass_loss(self):
        self.poll(ids=(A, B, C))
        self.assertEqual(self.poll(2100, ids=())["client_health"], "bulk_change")
        self.poll(2350, ids=())
        self.poll(2800, ids=())
        self.assertFalse(self.mon.triggered)
        self.assertFalse(self.mon.events)

    def test_pause_no_false_changes(self):
        self.poll()
        self.mon.pause()
        self.entry.options["pause_mesh"] = True
        data = self.poll(2300, ids=(), data_usage=200, data_allowance=500)
        self.assertEqual(data["mesh_source"], "paused")
        self.assertEqual(data["data_used_percent"], 40)
        self.assertIsNone(data["tracked_clients"])
        self.assertFalse(self.mon.triggered)

    def test_resources_backhaul_and_firmware(self):
        self.poll(router={"update_available": False, "guest_open": False})
        self.poll(
            2400,
            wired=False,
            cpu=90,
            memory=98,
            router={"update_available": True, "guest_open": True},
        )
        self.assertEqual(
            self.mon.triggered,
            {
                "high_cpu",
                "high_memory",
                "update_available",
                "guest_open",
                "backhaul_" + Y,
            },
        )
        self.poll(2450, node=False, wired=False)
        self.assertEqual(self.mon.triggered, {"node_" + Y})
        self.poll(2500, node=False, wired=False)
        self.assertFalse(self.mon.triggered)

    def test_quota_hysteresis_and_rearming(self):
        self.poll(data_usage=30, data_allowance=100)
        self.poll(2300, data_usage=80, data_allowance=100)
        self.assertEqual(self.mon.triggered, {"data_80"})
        self.poll(2600, data_usage=45, data_allowance=100)
        self.poll(2900, data_usage=99, data_allowance=100)
        self.assertEqual(self.mon.triggered, {"data_95"})
        self.poll(3200, data_usage=200, data_allowance=100)
        self.assertFalse(self.mon.triggered)
        self.poll(3400, data_usage=40, data_allowance=100)
        self.poll(3700, data_usage=97, data_allowance=100)
        self.assertFalse(self.mon.triggered)

    def test_cycle_change_needs_usage_reset(self):
        def read(month, used):
            with patch.object(
                mesh.dt_util, "now", return_value=datetime(2026, month, 6)
            ):
                self.poll(
                    data_limit_mode="monthly",
                    billing_day=5,
                    data_usage=used,
                    data_allowance=100,
                )

        read(2, 81)
        read(3, 83)
        self.assertTrue(self.mon.limits["data_80"])
        read(3, 1)
        self.assertNotIn("data_80", self.mon.limits)
        read(3, 80)
        self.assertIn("data_80", self.mon.triggered)

    def test_uplink_and_sim_change(self):
        self.poll(
            2000,
            ethernet_wan="enabled",
            cellular_wan="stand_by",
            cellular_backup_enabled=True,
            sim_status="ready",
        )
        self.poll(
            2300,
            ethernet_wan="offline",
            cellular_wan="enabled",
            cellular_backup_enabled=True,
            sim_status="ready",
        )
        self.assertEqual(self.mon.triggered, {"failover_active", "wired_lost"})
        self.poll(
            2600,
            ethernet_wan="offline",
            cellular_wan="offline",
            cellular_backup_enabled=True,
            sim_status="no_sim",
        )
        self.assertEqual(self.mon.triggered, {"backup_failed", "sim_problem"})
        self.poll(
            2900,
            ethernet_wan="enabled",
            cellular_wan="stand_by",
            cellular_backup_enabled=True,
            sim_status="ready",
        )
        self.assertIn("wired_restored", self.mon.triggered)

    def test_ready_scoped_to_sms(self):
        self.entry.data["send_enabled"] = True
        self.entry.options["recipient"] = "123"
        d = {
            "sim_status": "ready",
            "sms_status": "ok",
            "components": {"sms": {"version": 1, "lock": 0}},
        }
        self.assertTrue(mesh.ready(self.entry, d, True))
        self.assertFalse(mesh.ready(self.entry, d, False))
        self.assertFalse(mesh.ready(self.entry, {**d, "sim_status": None}, True))
        self.assertFalse(
            mesh.ready(self.entry, {**d, "sms_status": "invalid_response"}, True)
        )

    def test_no_message_content_or_invalidated_totals(self):
        self.mon.mailbox("inbox", {"sum": 12, "messages": [{"content": "private"}]})
        self.assertEqual(self.mon.meta["inbox_total"], 12)
        self.assertNotIn("private", repr(self.mon.export()))
        self.mon.mailbox("inbox", {"sum": None})
        self.assertNotIn("inbox_total", self.mon.meta)


if __name__ == "__main__":
    unittest.main()
