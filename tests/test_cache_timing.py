"""Use a controlled poll clock and read-only TMP fixtures. No sockets or sleeps."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from custom_components.tplink_deco_sms import api, coordinator, mesh, router


class PollTiming(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        hass = SimpleNamespace(
            loop=asyncio.get_running_loop(), data={}, is_stopping=False, bus=Mock()
        )
        self.entry = SimpleNamespace(
            entry_id="test",
            domain="tplink_deco_sms",
            data={
                "host": "192.0.2.1",
                "host_key_sha256": "a" * 64,
                "email": "test@example.invalid",
                "password": "test-only",
                "poll_seconds": 300,
            },
            options={},
            async_on_unload=Mock(),
        )
        self.co = coordinator.DecoCoordinator(hass, self.entry)
        self.entry.runtime_data = self.co
        self.clock = 1000
        self.calls = []
        self.features = {
            name: {"version": version, "lock": 0}
            for name, version in (
                ("firmware", 4),
                ("wireless", 3),
                ("led", 3),
                ("client_lease", 1),
                ("blacklist", 1),
            )
        }
        self.replies = {
            router._WIFI: {"band2_4": {"host": {"enable": True}}},
            router._LED: {"enable": True, "enable_night_mode": True},
            router._LEASES: {"client_lease": [{} for _ in range(63)]},
            router._BLOCKED: {"client_list": [{"mac": "02:22:33:44:55:66"}]},
            router._FW_V3: self.firmware(False),
        }
        self.enterContext(patch.object(coordinator, "run_local", self.worker))
        for module in (coordinator, mesh):
            self.enterContext(patch.object(module, "time", lambda: self.clock))

    async def asyncTearDown(self):
        await self.co.async_shutdown()

    @staticmethod
    def firmware(available):
        return {"fw_list": [{"need_to_upgrade": available, "version": "1.2.3"}]}

    def read(self, opcode):
        self.calls.append(opcode)
        value = self.replies[opcode]
        if isinstance(value, Exception):
            raise value
        return value

    async def worker(self, hass, host, operation, *args, **kwargs):
        # Exercise the actual diagnostic scheduling, worker callback, router
        # parser and Monitor.accept. Only the transport and mesh data are fake.
        self.assertIs(operation.func, api.fetch)
        result = {
            "components": self.features,
            "sms_status": "ok",
            "sim_status": "ready",
            "modem_status": "ok",
        }
        local = {
            "nodes_status": "ok",
            "clients_status": "ok",
            "nodes": [],
            "clients": [],
            "transport_interrupted": self.interrupted,
        }
        with patch.object(mesh.native, "read", return_value=local):
            operation.keywords["monitor"](self, result)
        # Match the late supplementary read logic at the end of api.fetch.
        result.get("router", {}).pop("_transport_interrupted", None)
        self.clock = self.end
        return result

    async def poll(self, start, end, *, interrupted=False):
        self.calls.clear()
        self.clock, self.end, self.interrupted = start, end, interrupted
        self.co.data = await self.co._async_update_data()
        self.assertEqual(self.co.data["sms_status"], "ok")
        self.assertEqual(self.co.data["sim_status"], "ready")
        self.assertEqual(self.co.data["modem_status"], "ok")
        return self.co.data

    def assert_router_fields(self, data, leases=63):
        self.assertIs(data["main_wifi"], True)
        self.assertEqual(data["led_mode"], "night")
        self.assertEqual(data["dhcp_leases"], leases)

    async def test_fractionally_early_five_minute_poll_refreshes_values(self):
        first = await self.poll(1000, 1016)
        self.assert_router_fields(first)
        self.assertIs(first["update_available"], False)
        self.assertEqual(first["latest_firmware"], "1.2.3")
        self.replies[router._LEASES] = {"client_lease": []}
        # HA rounds the scheduled time. b12 skipped the read at 299.85 s
        # and discarded all four readings on completion at 312 s.
        second = await self.poll(1315.85, 1328)
        self.assertIn(router._FW_V3, self.calls)
        self.assert_router_fields(second, 0)
        self.assertIs(second["update_available"], False)
        self.assertEqual(second["router_state"], "fresh")
        self.assertEqual(second["firmware_checked"], 1328)
        self.assertFalse(self.co.monitor.triggered)

    async def test_short_polls_do_not_extend_or_duplicate_diagnostics(self):
        self.entry.data["poll_seconds"] = 60
        await self.poll(1000, 1016)
        for age in (60, 122, 184, 246):
            d = await self.poll(1016 + age, 1018 + age)
            self.assertEqual(self.calls, [])
            self.assert_router_fields(d)
            self.assertIs(d["update_available"], False)
            self.assertTrue(d["firmware_cached"])
            self.assertEqual(d["firmware_checked"], 1016)
        await self.poll(1324, 1326)
        self.assertEqual(self.calls.count(router._FW_V3), 1)

    async def test_dispatch_jitter_is_limited_to_two_seconds(self):
        await self.poll(1000, 1016)
        await self.poll(1313.9, 1313.95)
        self.assertEqual(self.calls, [])
        await self.poll(1314, 1328)
        self.assertEqual(self.calls.count(router._FW_V3), 1)

    async def test_undue_at_dispatch_can_cross_expiry_before_completion(self):
        await self.poll(1000, 1016)
        retained = await self.poll(1307, 1325)
        self.assertEqual(self.calls, [])
        self.assert_router_fields(retained)
        self.assertIs(retained["update_available"], False)
        self.assertEqual(retained["router_state"], "cached")
        self.assertEqual(retained["firmware_checked"], 1016)
        refreshed = await self.poll(1330, 1338)
        self.assertIn(router._FW_V3, self.calls)
        self.assertEqual(refreshed["firmware_checked"], 1338)

    async def test_interrupted_transport_keeps_display_but_never_access_targets(self):
        first = await self.poll(1000, 1016)
        self.assertTrue(first["_blocked_ids"])
        held = await self.poll(1316, 1328, interrupted=True)
        self.assertEqual(self.calls, [])
        self.assert_router_fields(held)
        self.assertIsNone(held.get("_blocked_ids"))
        self.assertIs(held["update_available"], False)
        self.assertEqual(held["latest_firmware"], "1.2.3")
        self.assertTrue(held["firmware_cached"])
        self.assertEqual(held["firmware_checked"], 1016)
        # Another failure must not make old observations fresh again.
        within_grace = await self.poll(1370, 1376, interrupted=True)
        self.assert_router_fields(within_grace)
        beyond_grace = await self.poll(1377, 1378, interrupted=True)
        self.assertIsNone(beyond_grace.get("dhcp_leases"))
        older = await self.poll(1628, 1640, interrupted=True)
        self.assertIsNone(older.get("main_wifi"))
        self.assertIsNone(older.get("dhcp_leases"))
        self.assertIs(older["update_available"], False)
        final_grace = await self.poll(1670, 1676, interrupted=True)
        self.assertIs(final_grace["update_available"], False)
        expired = await self.poll(1677, 1678, interrupted=True)
        self.assertIsNone(expired.get("update_available"))
        self.assertIsNone(expired.get("latest_firmware"))
        self.assertEqual(expired["router_state"], "stale")
        self.assertFalse(self.co.monitor.triggered)

    async def test_long_interval_and_failed_get_do_not_renew_field_ages(self):
        self.entry.data["poll_seconds"] = 600
        await self.poll(1000, 1016)
        self.replies[router._BLOCKED] = TimeoutError()
        self.replies[router._WIFI] = {"band2_4": {"host": {"enable": False}}}
        # A fresh Wi-Fi read must coexist with older display fields. The
        # access list can never survive the failed GET for that list.
        partial = await self.poll(1616, 1628)
        self.assertEqual(self.calls, [router._WIFI, router._BLOCKED])
        self.assertEqual(partial["router_state"], "partial")
        self.assertIs(partial["main_wifi"], False)
        self.assertNotIn("main_wifi", partial["router_cached_fields"])
        self.assertIn("dhcp_leases", partial["router_cached_fields"])
        self.assertEqual(partial["dhcp_leases"], 63)
        self.assertIsNone(partial.get("_blocked_ids"))
        self.assertEqual(partial["firmware_checked"], 1016)
        self.assertTrue(partial["firmware_cached"])
        older = await self.poll(2228, 2240)
        self.assertIsNone(older.get("dhcp_leases"))
        self.assertIsNone(older.get("led_mode"))
        self.assertIs(older["update_available"], False)
        self.assertEqual(older["firmware_checked"], 1016)
        expired = await self.poll(2840, 2852)
        self.assertIsNone(expired.get("update_available"))
        self.assertIsNone(expired.get("latest_firmware"))
        self.assertIs(expired["main_wifi"], False)

    async def test_clock_rollback_never_reuses_future_readings(self):
        await self.poll(1000, 1016)
        self.replies[router._WIFI] = TimeoutError()
        rolled_back = await self.poll(800, 816)
        self.assertEqual(self.calls, [router._WIFI])
        self.assertIsNone(rolled_back.get("main_wifi"))
        self.assertIsNone(rolled_back.get("_blocked_ids"))
        self.assertIsNone(rolled_back.get("update_available"))
        self.assertEqual(rolled_back["router_state"], "unavailable")

    async def test_clock_rollback_restarts_the_alert_baseline(self):
        await self.poll(1000, 1016)
        self.replies[router._FW_V3] = self.firmware(True)
        new_baseline = await self.poll(800, 816)
        self.assertTrue(new_baseline["update_available"])
        self.assertFalse(self.co.monitor.triggered)

    async def test_expired_firmware_cannot_trigger_a_transition_on_recovery(self):
        await self.poll(1000, 1016)
        self.replies[router._FW_V3] = TimeoutError()
        await self.poll(1316, 1328)
        await self.poll(1628, 1640)
        self.replies[router._FW_V3] = self.firmware(True)
        recovered = await self.poll(1940, 1952)
        self.assertTrue(recovered["update_available"])
        self.assertFalse(self.co.monitor.triggered)

    async def test_partial_firmware_failure_and_recovery_without_replay(self):
        await self.poll(1000, 1016)
        self.replies[router._FW_V3] = self.firmware(True)
        updated = await self.poll(1316, 1328)
        self.assertTrue(updated["update_available"])
        self.assertIn("update_available", self.co.monitor.triggered)
        self.replies[router._FW_V3] = TimeoutError()
        self.replies[router._LEASES] = {"client_lease": [{}]}
        partial = await self.poll(1628, 1640)
        self.assertEqual(partial["dhcp_leases"], 1)
        self.assertEqual(partial["_firmware_status"], "timeout")
        self.assertEqual(partial["router_state"], "partial")
        self.assertEqual(partial["firmware_checked"], 1328)
        self.assertEqual(partial["latest_firmware"], "1.2.3")
        self.assertTrue(partial["firmware_cached"])
        self.assertTrue(partial["update_available"])
        self.assertFalse(self.co.monitor.triggered)
        self.replies[router._FW_V3] = self.firmware(True)
        restored = await self.poll(1940, 1952)
        self.assertEqual(restored["_firmware_status"], "ok")
        self.assertEqual(restored["firmware_checked"], 1952)
        self.assertTrue(restored["update_available"])
        self.assertFalse(self.co.monitor.triggered)
        self.replies[router._FW_V3] = self.firmware(False)
        self.assertIs((await self.poll(2252, 2264))["update_available"], False)

    async def test_revoked_or_absent_firmware_capability_clears_history(self):
        await self.check_revocation(wifi_timeout=False)

    async def test_firmware_revocation_wins_when_an_earlier_get_times_out(self):
        await self.check_revocation(wifi_timeout=True)

    async def test_lock_on_skipped_poll_drops_cached_firmware(self):
        await self.poll(1000, 1016)
        self.features["firmware"] = {"version": 4, "lock": 1}
        skipped = await self.poll(1076, 1082)
        self.assertEqual(self.calls, [])
        self.assert_router_fields(skipped)
        self.assertIsNone(skipped.get("update_available"))
        self.assertIsNone(skipped.get("latest_firmware"))
        self.assertEqual(skipped["_firmware_status"], "locked")

    async def check_revocation(self, *, wifi_timeout):
        wireless = self.replies[router._WIFI]
        for cap, status in (
            ({"version": 4, "lock": 1}, "locked"),
            ({"version": 99, "lock": 0}, "unsupported_version"),
            ({"version": None, "lock": 0}, "unknown_version"),
            (None, None),
        ):
            with self.subTest(capability=cap):
                self.co.monitor.invalidate()
                self.features["firmware"] = {"version": 4, "lock": 0}
                self.replies[router._WIFI] = wireless
                self.replies[router._FW_V3] = self.firmware(True)
                self.assertTrue((await self.poll(1000, 1016))["update_available"])
                if cap is None:
                    del self.features["firmware"]
                else:
                    self.features["firmware"] = cap
                if wifi_timeout:
                    self.replies[router._WIFI] = TimeoutError()
                current = await self.poll(1316, 1328)
                if wifi_timeout:
                    self.assertEqual(self.calls, [router._WIFI])
                self.assertNotIn(router._FW_V3, self.calls)
                self.assert_router_fields(current)
                self.assertEqual(current.get("_firmware_status"), status)
                self.assertIsNone(current.get("update_available"))
                self.assertIsNone(current.get("latest_firmware"))
                self.assertIsNone(current.get("firmware_checked"))
                self.assertIsNone((await self.poll(1330, 1338)).get("update_available"))

    async def test_pause_and_gateway_invalidation_discard_cached_readings(self):
        await self.poll(1000, 1016)
        self.entry.options["pause_mesh"] = True
        self.co.monitor.pause()
        paused = await self.poll(1020, 1024)
        self.assertEqual(self.calls, [])
        self.assertEqual(paused["mesh_source"], "paused")
        self.assertEqual(paused["router_state"], "paused")
        self.assertIsNone(paused.get("update_available"))
        self.assertIsNone(paused.get("main_wifi"))
        self.entry.options.clear()
        resumed = await self.poll(1030, 1040)
        self.assertIn(router._FW_V3, self.calls)
        self.assert_router_fields(resumed)
        self.co.monitor.invalidate()
        failed = await self.poll(1044, 1048, interrupted=True)
        self.assertIsNone(failed.get("update_available"))
        self.assertIsNone(failed.get("main_wifi"))
        self.assertIsNone(failed.get("_blocked_ids"))


if __name__ == "__main__":
    unittest.main()
