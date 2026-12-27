"""Regression cases for the observed X20 client read and a slow gateway."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, coordinator, diagnostics, mesh


class SimulatedChannel:
    """Hold only the initial response, keeping the real TMP framing code."""

    def __init__(self):
        self.now = 0.0
        self.reads = 0
        self.waits = []
        self.pending = bytearray()

    def settimeout(self, seconds):
        self.waits.append(seconds)

    def sendall(self, frame):
        opcode = int.from_bytes(frame[18:20], "big")
        transaction = int.from_bytes(frame[22:24], "big")
        assert opcode == tmp.OP_CLIENTS
        self.reads += 1
        self.first_packet = True
        doc = {"result": {"client_list": [{"index": i} for i in range(91)]}}
        reply = tmp.DecoTransport._biz(
            opcode, tmp.PT_RESP, json.dumps(doc).encode(), transaction, 0
        )
        self.pending.extend(tmp.DecoTransport._tmp5(reply, 1))

    def recv(self, n):
        if self.first_packet:
            self.first_packet = False
            if self.waits[-1] < self.delay:
                raise TimeoutError
            self.now += self.delay
        block = bytes(self.pending[:n])
        del self.pending[:n]
        return block


class TestSlowGateway(unittest.TestCase):
    def setUp(self):
        self.channel = ch = SimulatedChannel()
        clock = self.enterContext(patch.object(tmp, "time"))
        clock.time.return_value = 100
        clock.monotonic.side_effect = lambda: ch.now
        self.client = tmp.DecoTransport(ch)

    def test_slow_list_succeeds_after_earlier_sms_reads(self):
        self.channel.delay = 10.4
        self.channel.now = 13.0
        response = self.client.read(tmp.OP_CLIENTS)
        self.assertEqual(len(response["client_list"]), 91)
        self.assertEqual(self.channel.reads, 1)
        self.assertGreater(self.channel.now, 20)
        self.client._budget()
        self.assertEqual(self.channel.waits[-1], 8)

    def test_timeout_remains_bounded_no_wire_retry(self):
        self.channel.delay = 16
        with self.assertRaises(TimeoutError):
            self.client.read(tmp.OP_CLIENTS)
        self.assertEqual(self.channel.reads, 1)
        self.assertEqual(max(self.channel.waits), 15)
        self.assertIsNone(self.client._client_deadline)
        self.client._budget()
        self.assertEqual(self.channel.waits[-1], 8)

    def test_expired_session_cannot_be_revived(self):
        self.channel.now = 20
        with self.assertRaises(TimeoutError):
            self.client.read(tmp.OP_CLIENTS)
        self.assertEqual(self.channel.reads, 0)

    def test_keepalive_cannot_renew_client_budget(self):
        def slow(opcode):
            self.channel.now += 17
            self.client._budget()
            self.assertEqual(self.channel.waits[-1], 1)
            self.channel.now += 1
            self.client._budget()

        with (
            patch.object(self.client, "_request", side_effect=slow),
            self.assertRaises(TimeoutError),
        ):
            self.client.read(tmp.OP_CLIENTS)

    def test_second_client_read_has_no_fresh_session_budget(self):
        self.channel.delay = 2
        self.client.read(tmp.OP_CLIENTS)
        self.channel.now = 39
        with self.assertRaises(TimeoutError):
            self.client.read(tmp.OP_CLIENTS)
        self.assertEqual(self.channel.waits[-1], 1)

    def test_invalid_args_and_regular_reads_keep_original_budget(self):
        with self.assertRaises(ValueError):
            self.client.read(tmp.OP_CLIENTS, {"anything": 1})
        self.assertEqual(self.client._deadline, 20)
        self.client._budget()
        self.assertEqual(self.channel.waits[-1], 8)


class TestClientRecovery(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        loop = asyncio.get_running_loop()
        self.hass = SimpleNamespace(loop=loop, bus=Mock(), is_stopping=False, data={})
        self.entry = SimpleNamespace(
            entry_id="local",
            domain="tplink_deco_sms",
            options={},
            data={
                "host": "192.168.10.1",
                "host_key_sha256": "a" * 64,
                "poll_seconds": 300,
            },
            async_on_unload=Mock(),
        )
        self.co = coordinator.DecoCoordinator(self.hass, self.entry)
        self.entry.runtime_data = self.co
        self.co.execute = AsyncMock()
        self.co.async_request_refresh = AsyncMock()
        self.timer = self.enterContext(patch.object(coordinator, "async_call_later"))
        self.co.last_update_success = True

    async def asyncTearDown(self):
        await self.co.async_shutdown()

    async def read(self, status, **options):
        size = 91 if status == "ok" else None
        self.co.execute.return_value = {
            "mesh": {
                "nodes_status": "ok",
                "clients_status": status,
                "nodes": [],
                "clients": [{"id": str(i), "name": "secret"} for i in range(size or 0)],
                "counts": {"reported_clients": None, "tracked_clients": size},
            },
            "sms_status": "ok",
            "sim_status": "ready",
            **options,
        }
        self.co.data = await self.co._async_update_data()
        self.co.execute.assert_awaited_with(api.fetch, False, None)
        return self.co.data

    async def test_timeout_one_early_read_then_regular_until_recovered(self):
        await self.read("ok")
        failure = await self.read("timeout")
        self.assertIsNone(failure["tracked_clients"])
        self.assertEqual(failure["clients_timeouts"], 1)
        self.assertEqual(failure["sms_status"], "ok")
        self.assertEqual(self.timer.call_args.args[1], 30)
        triggered = self.timer.call_args.args[2]
        await triggered(None)
        await triggered(None)
        self.co.async_request_refresh.assert_awaited_once_with()
        self.assertEqual(self.co.client_rechecks, 1)
        await self.read("timeout")
        self.timer.assert_called_once()
        self.assertIsNone(self.co.client_retry_at)
        await self.read("ok")
        await self.read("timeout")
        self.assertEqual(self.timer.call_count, 2)
        self.assertFalse(self.hass.bus.async_fire.called)

    async def test_stale_snapshot_display_is_sanitized_and_time_limited(self):
        await self.read("ok")
        await self.read("timeout")
        report = mesh.snapshot(self.hass, self.entry)
        self.assertEqual(report["last_client_sample"]["total"], 91)
        self.assertNotIn("secret", json.dumps(report))
        self.assertIsNone(report["reported"])
        self.assertEqual(report["clients"], [])
        self.assertTrue(report["retry_at"])
        info = await diagnostics.async_get_config_entry_diagnostics(
            self.hass, self.entry
        )
        self.assertNotIn("secret", json.dumps(info))
        self.assertEqual(info["client_recovery"]["last_complete"]["total"], 91)
        with patch.object(
            mesh, "time", return_value=report["last_client_sample"]["time"] + 661
        ):
            self.assertIsNone(
                mesh.snapshot(self.hass, self.entry)["last_client_sample"]
            )
        self.co.monitor.pause()
        self.assertIsNone(self.co.monitor.last_counts)

    async def test_superseded_timer_cannot_start_a_second_poll(self):
        await self.read("timeout")
        callback = self.timer.call_args.args[2]
        await self.read("ok")
        self.timer.return_value.assert_called_once_with()
        await callback(None)
        self.co.async_request_refresh.assert_not_called()

    async def test_no_retry_for_locked_unsupported_or_short_interval(self):
        for status in (
            "locked",
            "invalid_response",
            "incomplete",
            "router_error",
            "connection_error",
        ):
            await self.read(status)
        self.entry.data["poll_seconds"] = 60
        await self.read("timeout")
        self.timer.assert_not_called()

    async def test_cancel_on_pause_or_shutdown(self):
        await self.read("timeout")
        self.entry.options["pause_mesh"] = True
        await self.timer.call_args.args[2](None)
        self.co.async_request_refresh.assert_not_called()
        self.entry.options.clear()
        await self.read("ok")
        await self.read("timeout")
        cb = self.timer.call_args.args[2]
        await self.co.async_shutdown()
        await cb(None)
        self.co.async_request_refresh.assert_not_called()

    async def test_rejection_remembered_but_timeout_does_not_disable_resources(self):
        await self.read("ok")
        self.co.data["mesh"].update(
            resources_status="router_error",
            resources_code=12,
            resource_stats_status="timeout",
        )
        self.co.monitor.accept(self.co.data, 20000)
        self.assertIn("resources", self.co.monitor.resource_rejections)
        self.assertNotIn("resource_stats", self.co.monitor.resource_rejections)
        self.assertEqual(self.co.monitor.resource_rejections["resources"]["code"], 12)

    async def test_wan_transport_failure_recovers_rejection_stops(self):
        self.co.data = {"cellular_backup_enabled": True}
        for status, enabled in (
            ("connection_error", True),
            ("ok", True),
            ("router_error", False),
        ):
            self.co.execute.return_value = {
                "cellular_backup_enabled": True,
                "_wan_supplement": True,
                "wan_read": status,
                "error_codes": {"wan_link": 12} if not enabled else {},
            }
            self.co.data = await self.co._async_update_data()
            self.co.execute.assert_awaited_with(api.fetch, False, None, True)
            self.assertEqual(self.co._backup_wan, enabled)
            self.assertEqual(self.co.wan_supplement["status"], status)
        self.assertEqual(self.co.wan_supplement["code"], 12)


if __name__ == "__main__":
    unittest.main()
