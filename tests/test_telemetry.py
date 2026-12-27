"""Last-good values must not change presence, live traffic or alert inputs."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from custom_components.tplink_deco_sms import alert_rules, coordinator, mesh, metrics

G, S, A, B, C = (i * 24 for i in "abcde")


class DisplayCache(unittest.TestCase):
    def setUp(self):
        self.entry = SimpleNamespace(
            entry_id="test",
            options={"watch": {A: "Laptop"}, "satellite_id": S},
            data={"poll_seconds": 300},
        )
        self.co = SimpleNamespace(
            config_entry=self.entry,
            hass=Mock(),
            closing=False,
            alerts=Mock(),
            last_update_success=True,
            client_retry_at=None,
        )
        self.entry.runtime_data = self.co
        self.monitor = self.co.monitor = mesh.Monitor(self.co)
        self.cache = self.monitor.telemetry

    def poll(
        self,
        now,
        cpu=None,
        memory=None,
        sat=None,
        down=None,
        up=None,
        ids=(A, B),
        online=True,
        gap=0,
        status="timeout",
        satellite="timeout",
        gateway=G,
    ):
        rows = [
            {"id": ident, "down": down, "up": up, "node_id": gateway} for ident in ids
        ]
        total = None if down is None else down * len(ids)
        data = {
            "mesh": {
                "nodes_status": "ok",
                "clients_status": "ok",
                "nodes": [
                    {
                        "id": gateway,
                        "master": True,
                        "online": True,
                        "cpu": cpu,
                        "memory": memory,
                        "down": total,
                    },
                    {
                        "id": S,
                        "master": False,
                        "online": online,
                        "cpu": sat,
                        "memory": sat,
                    },
                ],
                "clients": rows,
                "counts": {"reported_clients": len(rows) + gap, "coverage_gap": gap},
                "cpu": cpu,
                "memory": memory,
                "down": total,
                "up": None if up is None else up * len(rows),
                "traffic_coverage": {
                    "clients": len(rows),
                    "both": len(rows) if down is not None and up is not None else 0,
                },
            },
            "web": {"status": status, "satellites": satellite},
        }
        self.monitor.accept(data, now)
        self.co.data = data
        return mesh.snapshot(self.co.hass, self.entry)

    def good(self, now=1000):
        return self.poll(
            now, cpu=95, memory=63, sat=2, down=0, up=8, status="ok", satellite="ok"
        )

    def test_exact_expiry_no_extension_and_independent_fields(self):
        self.good()
        panel = self.poll(1300, memory=40, up=12)
        self.assertEqual(
            panel["cached"], {"cpu": 1000, "cpu_average": 1000, "down": 1000}
        )
        self.assertEqual(panel["nodes"][1]["cached"], {"cpu": 1000, "memory": 1000})
        self.assertEqual(panel["clients"][0]["cached"], {"down": 1000})
        self.assertEqual(
            (panel["clients"][0]["down"], panel["clients"][0]["up"]), (0, 12)
        )
        self.assertEqual(metrics.value(self.co, "gateway", None, "memory"), 40)
        self.assertIsNone(self.co.data["cpu"])
        self.assertIsNone(self.monitor.active["high_cpu"])
        self.assertNotIn("high_cpu", self.monitor.triggered)
        self.assertEqual(self.monitor.smooth["cpu"], 95)
        panel = self.poll(1600)
        self.assertEqual(panel["cached"]["cpu"], 1000)
        self.assertEqual(panel["cached"]["memory"], 1300)
        self.assertEqual(self.cache.deadline, 1720)
        panel = self.poll(1720)
        self.assertIsNone(metrics.value(self.co, "gateway", None, "cpu"))
        self.assertIsNone(metrics.value(self.co, "node", S, "memory"))
        self.assertEqual(
            panel["cached"], {"memory": 1300, "memory_average": 1300, "up": 1300}
        )
        self.assertEqual(panel["watched"][A]["cached"], {"up": 1300})
        self.assertEqual(self.cache.deadline, 2020)
        panel = self.poll(2020)
        self.assertEqual(panel["cached"], {})
        self.assertIsNone(self.cache.deadline)
        self.assertFalse(self.cache.held)
        self.assertFalse(self.monitor.events)

    def test_timer_removes_expired_fields_without_another_read(self):
        self.good()
        self.poll(1300, memory=65)
        self.poll(1600)
        co = self.co
        co._cancel_expiry = None
        co.async_update_listeners = Mock()
        co._plan_expiry = lambda: coordinator.DecoCoordinator._plan_expiry(co)
        with (
            patch.object(coordinator, "async_call_later") as later,
            patch.object(coordinator, "time") as clock,
        ):
            clock.return_value = 1600
            co._plan_expiry()
            self.assertEqual(later.call_args.args[1], 120)
            clock.return_value = 1720
            later.call_args.args[2](None)
            co.async_update_listeners.assert_called_once()
            self.assertEqual(later.call_args.args[1], 300)
            self.assertIsNone(metrics.value(co, "gateway", None, "cpu"))
            self.assertEqual(metrics.value(co, "gateway", None, "memory"), 65)
            clock.return_value = 2020
            later.call_args.args[2](None)
            self.assertIsNone(co._cancel_expiry)
            self.assertEqual(later.call_count, 2)
            self.assertEqual(co.async_update_listeners.call_count, 2)
            self.assertFalse(self.cache.held)

    def test_missing_members_and_replacements_cannot_inherit_values(self):
        self.good()
        panel = self.poll(1299, ids=(C, B))
        self.assertEqual(panel["traffic_coverage"]["cached_clients"], 1)
        self.assertNotIn("cached", panel["clients"][0])
        self.assertNotIn("down", panel["cached"])
        self.assertNotIn("down", panel["nodes"][0]["cached"])
        self.assertIsNone(metrics.value(self.co, "client", A, "down"))
        self.assertIsNone(panel["watched"][A]["online"])
        panel = self.poll(1450)
        self.assertNotIn("cached", panel["clients"][0])
        panel = self.poll(1500, gap=1)
        self.assertEqual(panel["traffic_coverage"]["cached_clients"], 0)
        self.assertFalse(panel["watched"])
        self.assertIsNone(panel["down"])
        self.assertEqual(
            [(e["event"], e["client_id"]) for e in self.monitor.events],
            [("first_seen", C)],
        )

    def test_satellite_cache_separate_and_revoked_on_offline_or_certificate_change(
        self,
    ):
        for kwargs in (
            {"online": False},
            {"satellite": "address_changed"},
            {"satellite": "certificate_changed"},
            {"satellite": "auth_failed"},
        ):
            with self.subTest(kwargs=kwargs):
                self.good()
                panel = self.poll(1300, **kwargs)
                self.assertNotIn("cached", panel["nodes"][1])
                self.assertEqual(panel["nodes"][0]["cpu"], 95)
                panel = self.poll(1450)
                self.assertNotIn("cached", panel["nodes"][1])
                self.assertIsNone(metrics.value(self.co, "node", S, "cpu"))

    def test_no_replay_after_invalid_session_pause_rollback_or_gateway_change(self):
        for kwargs in (
            {"gateway": C},
            {"status": "certificate_changed"},
            {"status": "auth_failed"},
        ):
            self.good()
            self.assertEqual(self.poll(1300, **kwargs)["cached"], {})
            self.assertFalse(self.cache.held)
        self.good()
        self.poll(999)
        self.assertFalse(self.cache.held)
        for reset in (self.monitor.pause, self.monitor.invalidate):
            self.good()
            self.poll(1300)
            self.assertTrue(self.cache.held)
            reset()
            self.assertFalse(self.cache.held)
            self.assertEqual(self.poll(1350)["cached"], {})

    def test_zero_is_fresh_and_cache_cannot_fire_an_sms_rule(self):
        self.good()
        self.poll(1300)
        rule = {"source": "custom", "condition": "equals", "value": "95"}
        state = SimpleNamespace(
            state="95",
            attributes={"cached": True, "cached_until": "2026-12-27T23:00:00+00:00"},
        )
        self.assertFalse(alert_rules.match(rule, state))
        state.attributes = {"cached": False}
        self.assertTrue(alert_rules.match(rule, state))
        panel = self.poll(
            1400, cpu=0, memory=0, sat=0, down=0, up=0, status="ok", satellite="ok"
        )
        self.assertFalse(self.cache.held)
        self.assertEqual(metrics.value(self.co, "gateway", None, "cpu"), 0)
        self.assertEqual(metrics.value(self.co, "node", S, "memory"), 0)
        self.assertEqual(panel["traffic_coverage"]["both"], 2)
        self.assertEqual(panel["traffic_coverage"]["cached_clients"], 0)
        self.assertNotIn("cached", panel["watched"][A])
        self.assertNotIn("telemetry", self.monitor.export())
