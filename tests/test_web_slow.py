"""Replay a two-node X20 poll with slow web replies and synthetic clients."""

import asyncio
import json
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

from test_native import Fixture, client
from test_web import CERT, CONFIG, HOST, OPTIONS, PIN
from tplink_deco_api import endpoints

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import (
    api,
    coordinator,
    diagnostics,
    metrics,
    web,
)
from custom_components.tplink_deco_sms.mesh import snapshot


class SlowWebTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = 1000
        self.enterContext(patch.object(web, "monotonic", lambda: self.clock))
        self.enterContext(patch.object(web, "time", lambda: self.clock))
        self.enterContext(patch.object(coordinator, "time", lambda: self.clock))
        self.connect = self.enterContext(
            patch.object(socket.socket, "connect", side_effect=AssertionError)
        )
        self.send_sms = self.enterContext(
            patch.object(api, "send_sms", side_effect=AssertionError)
        )
        self.hass = SimpleNamespace(
            loop=asyncio.get_running_loop(), data={}, is_stopping=False, bus=Mock()
        )
        self.entry = SimpleNamespace(
            entry_id="test",
            domain="tplink_deco_sms",
            data={
                **CONFIG,
                "email": "test@example.invalid",
                "poll_seconds": 300,
                "poll_inbox": True,
            },
            options=dict(OPTIONS),
            async_on_unload=Mock(),
        )
        self.co = coordinator.DecoCoordinator(self.hass, self.entry)
        self.entry.runtime_data = self.co
        self.enterContext(patch.object(coordinator, "run_local", self.worker))

        self.dev = Fixture()
        for node in self.dev.nodes:
            node.pop("client_count")
        self.populate_clients(92, 33)
        self.factory = self.enterContext(patch("tplink_deco_api.DecoClient"))
        self.sdk = self.factory.return_value
        self.sdk.is_authenticated.return_value = False
        self.sdk.login.side_effect = self.login
        self.sdk.request.side_effect = self.request
        self.conn = MagicMock()
        self.conn.sock.getpeercert.return_value = CERT
        self.conn.getresponse.side_effect = self.web_reply
        self.tls = self.enterContext(patch.object(web, "_tls", return_value=self.conn))

    def populate_clients(self, total, primary):
        self.dev.clients[:] = [
            client(
                i,
                node="unit-b" if i <= 15 else "unit-a",
                band="band2_4" if i <= 45 else "band5" if i <= 57 else "wired",
                interface="guest" if i <= 5 else "main",
            )
            for i in range(1, total + 1)
        ]
        for opcode in (tmp.OP_RESOURCES, tmp.OP_RESOURCE_STATS):
            self.dev.docs[opcode] = tmp.RouterError(12)
        self.dev.docs[tmp.OP_CLIENT_SPEED]["client_list_speed"] = [
            {"mac": row["mac"], "down_speed": 8, "up_speed": 80}
            for row in self.dev.clients[:primary]
        ]
        self.raw = {
            "client_list": [
                {
                    "mac": row["mac"],
                    "name": "PRIVATE",
                    "online": True,
                    "down_speed": 0,
                    "up_speed": 16,
                }
                for row in reversed(self.dev.clients)
            ]
        }

    async def asyncTearDown(self):
        await self.co.async_shutdown()
        self.connect.assert_not_called()
        self.send_sms.assert_not_called()

    async def worker(self, hass, host, operation, *args, **kwargs):
        if getattr(operation, "func", None) is api.fetch:
            data = {
                "components": {"device": {"version": 5, "lock": 0}},
                "modem_status": "ok",
                "sim_status": "ready",
                "sms_status": "ok",
                "inbox_status": "ok",
                "inbox": {"messages": [], "sum": 0},
            }
            operation.keywords["monitor"](self.dev, data)
            return data
        return operation(*args)

    def login(self):
        self.clock += 3
        self.sdk.is_authenticated.return_value = True

    def request(self, path, form, payload):
        if form == "performance":
            self.clock += 1.5
            return {"cpu_usage": 0.15, "mem_usage": "0.69"}
        # Exercise the actual transport timeouts without an SDK login or socket.
        url = endpoints.admin_url(HOST, "private-session", path, form)
        return self.sdk._transport.post_form(url, "private-payload")

    def wait_for_socket(self, delay):
        wait = self.conn.sock.settimeout.call_args.args[0]
        self.clock += min(delay, wait)
        if delay > wait:
            raise TimeoutError("private-session")

    def web_reply(self):
        self.wait_for_socket(self.delay)

        def chunk(_size):
            if response.read1.call_count > 1:
                return b""
            self.wait_for_socket(self.body_delay)
            return json.dumps(self.raw).encode()

        response = MagicMock()
        response.__enter__.return_value = response
        response.isclosed.return_value = False
        response.length = None
        response.status = self.http_status
        response.headers.get_all.return_value = []
        response.read1.side_effect = chunk
        return response

    async def poll(self, delay, body_delay=0, http_status=200):
        self.delay = delay
        self.body_delay = body_delay
        self.http_status = http_status
        self.sdk.request.reset_mock()
        data = self.co.data = await self.co._async_update_data()
        self.assertEqual(
            self.sdk.request.call_args_list,
            [
                call("admin/network", "performance", {"operation": "read"}),
                call(
                    "admin/client",
                    "client_list",
                    {"operation": "read", "params": {"device_mac": "default"}},
                ),
            ],
        )
        self.assertEqual((data["cpu"], data["memory"]), (15, 69))
        self.assertEqual(data["mesh"]["resources_source"], "web")
        self.assertEqual(
            (data["nodes_status"], data["clients_status"], data["client_health"]),
            ("ok", "ok", "ok"),
        )
        self.assertEqual(
            (data["sms_status"], data["inbox_status"], data["modem_status"]),
            ("ok", "ok", "ok"),
        )
        self.assertEqual(
            (data["tracked_clients"], data["client_speed_matched"]),
            (
                len(self.dev.clients),
                len(self.dev.docs[tmp.OP_CLIENT_SPEED]["client_list_speed"]),
            ),
        )
        self.assertEqual((data["clients_timeouts"], self.co.client_rechecks), (0, 0))
        self.assertIsNone(self.co.client_retry_at)
        self.hass.bus.async_fire.assert_not_called()
        report = await diagnostics.async_get_config_entry_diagnostics(
            self.hass, self.entry
        )
        serialized = json.dumps([data["mesh"], data["web"], report])
        for secret in (
            HOST,
            PIN,
            CONFIG["password"],
            "PRIVATE",
            "private-session",
            "private-payload",
            self.dev.clients[-1]["mac"],
        ):
            self.assertNotIn(secret, serialized)
        check = report["web"]
        self.assertEqual(check["performance"], "ok")
        self.assertEqual(check["performance_ms"], 1500)
        self.assertEqual(check["performance_timeout_seconds"], 10)
        self.assertEqual(check["traffic_connect_timeout_seconds"], 15)
        self.assertEqual(check["traffic_timeout_seconds"], 22)
        self.assertEqual(check["traffic_limit_seconds"], 25)
        if check["traffic"] != "timeout":
            self.assertNotIn("traffic_timeout_stage", check)
        return check, data["mesh"]

    async def test_slow_list_after_login_preserves_native_rates_and_web_zero(self):
        # Login and performance take 4.5s, then headers take 13s and data 4s.
        check, mesh = await self.poll(13, body_delay=4)
        self.assertEqual(
            (check["login"], check["status"], check["traffic"]), ("ok", "ok", "ok")
        )
        self.assertEqual(check["traffic_ms"], 17000)
        coverage = mesh["traffic_coverage"]
        self.assertEqual(
            (coverage["both"], coverage["web_down"], coverage["web_up"]), (92, 59, 59)
        )
        self.assertEqual((mesh["down"], mesh["up"]), (33, 33 * 10 + 59 * 2))
        self.assertEqual(sum(r["down"] == 0 for r in mesh["clients"]), 59)
        self.assertEqual(sum(r["up"] == 10 for r in mesh["clients"]), 33)

    async def test_97_online_64_native_plus_33_web_with_slow_first_byte(self):
        # The previous 15s socket wait discarded a valid response before
        # reading the headers. Verify both the fresh login and reused session.
        self.populate_clients(97, 64)
        for login, header_delay in (("ok", 18), ("reused", 20)):
            with self.subTest(login=login):
                self.conn.sock.settimeout.reset_mock()
                check, mesh = await self.poll(header_delay, body_delay=2)
                self.tls.assert_called_with(HOST, 15)
                self.assertEqual(
                    self.conn.sock.settimeout.call_args_list[:3],
                    [call(15), call(22), call(25 - header_delay)],
                )
                self.assertEqual(check["login"], login)
                self.assertEqual(check["traffic"], "ok")
                self.assertEqual(check["traffic_ms"], (header_delay + 2) * 1000)
                rates = mesh["traffic_coverage"]
                self.assertEqual((rates["both"], rates["missing"]), (97, 0))
                for direction in ("down", "up"):
                    self.assertEqual(rates["speed_table_" + direction], 64)
                    self.assertEqual(rates["web_" + direction], 33)
                self.assertEqual((mesh["down"], mesh["up"]), (64, 64 * 10 + 33 * 2))
                self.assertEqual(
                    self.co.monitor.telemetry.counts()["cached_clients"], 0
                )
                self.clock += 300
        self.sdk.login.assert_called_once()
        self.assertEqual(self.conn.close.call_count, 2)

    async def test_96_online_67_native_plus_29_web_then_performance_times_out(self):
        self.populate_clients(96, 67)
        self.delay, self.body_delay, self.http_status = 8, 1, 200
        self.co.data = await self.co._async_update_data()
        self.assertEqual(self.co.data["mesh"]["traffic_coverage"]["both"], 96)
        timestamp = self.co.data["_observed"]
        self.clock += 300

        def fail_only_performance(path, form, payload):
            if form == "performance":
                self.clock += 10
                raise TimeoutError
            return self.request(path, form, payload)

        self.sdk.request.side_effect = fail_only_performance
        self.raw["client_list"][0]["down_speed"] = 40
        self.co.data = data = await self.co._async_update_data()
        self.assertEqual(
            (data["web"]["performance"], data["web"]["traffic"]), ("timeout", "ok")
        )
        self.assertIsNone(data["cpu"])
        self.assertIsNone(data["memory"])
        panel = snapshot(self.hass, self.entry)
        rates = panel["traffic_coverage"]
        self.assertEqual(
            (
                rates["both"],
                rates["speed_table_down"],
                rates["web_down"],
                rates["cached_clients"],
            ),
            (96, 67, 29, 0),
        )
        self.assertEqual((panel["down"], panel["up"]), (72, 728))
        self.assertEqual(
            (panel["cached"]["cpu"], panel["cached"]["memory"]), (timestamp, timestamp)
        )
        self.assertEqual(metrics.value(self.co, "gateway", None, "cpu"), 15)
        self.assertEqual(metrics.value(self.co, "gateway", None, "memory"), 69)
        self.assertIsNone(self.co.monitor.active["high_cpu"])
        self.assertIsNone(self.co.monitor.active["high_memory"])
        self.sdk.login.assert_called_once()

    async def test_timeout_keeps_nine_cached_clients_out_of_97_client_coverage(self):
        self.populate_clients(97, 64)
        full_table = self.raw["client_list"]
        # Only nine of the 33 missing pairs were observed in the previous poll.
        self.raw["client_list"] = full_table[-73:]
        _, mesh = await self.poll(8)
        self.assertEqual(mesh["traffic_coverage"]["both"], 73)
        self.raw["client_list"] = full_table
        self.clock += 300
        check, mesh = await self.poll(23)
        self.assertEqual(check["traffic_timeout_stage"], "headers")
        panel = snapshot(self.hass, self.entry)
        self.assertEqual(panel["web"]["traffic_timeout_stage"], "headers")
        rates = panel["traffic_coverage"]
        self.assertEqual(
            (rates["both"], rates["missing"], rates["cached_clients"]), (64, 33, 9)
        )
        self.clock += 300
        recovered, mesh = await self.poll(19, body_delay=2)
        self.assertEqual(recovered["traffic"], "ok")
        self.assertEqual(mesh["traffic_coverage"]["both"], 97)
        self.assertNotIn("traffic_timeout_stage", recovered)
        self.assertEqual(self.co.monitor.telemetry.counts()["cached_clients"], 0)
        self.sdk.login.assert_called_once()

    async def test_response_body_gets_only_remaining_client_budget(self):
        check, mesh = await self.poll(21, body_delay=5)
        self.assertEqual((check["status"], check["traffic"]), ("partial", "timeout"))
        self.assertEqual(check["traffic_timeout_stage"], "body")
        self.assertEqual(check["traffic_ms"], 25000)
        self.assertEqual(mesh["traffic_coverage"]["both"], 33)
        self.assertIsNone(mesh["down"])
        self.conn.close.assert_called_once()

    async def test_stalled_body_times_out_before_total_deadline(self):
        check, mesh = await self.poll(2, body_delay=23)
        self.assertEqual(check["traffic"], "timeout")
        self.assertEqual(check["traffic_timeout_stage"], "body")
        self.assertEqual(check["traffic_ms"], 24000)
        self.assertEqual(mesh["traffic_coverage"]["both"], 33)
        self.conn.close.assert_called_once()

    async def test_stalled_connection_keeps_original_timeout(self):
        def connect():
            self.clock += self.tls.call_args.args[1]
            raise TimeoutError("private-session")

        self.conn.connect.side_effect = connect
        check, mesh = await self.poll(0)
        self.assertEqual(check["traffic"], "timeout")
        self.assertEqual(check["traffic_timeout_stage"], "connect")
        self.assertEqual(check["traffic_ms"], 15000)
        self.assertEqual(mesh["traffic_coverage"]["both"], 33)
        self.conn.request.assert_not_called()
        self.conn.close.assert_called_once()

    async def test_stalled_request_send_keeps_original_timeout(self):
        self.conn.request.side_effect = lambda *_: self.wait_for_socket(16)
        check, mesh = await self.poll(0)
        self.assertEqual(check["traffic"], "timeout")
        self.assertEqual(check["traffic_timeout_stage"], "send")
        self.assertEqual(check["traffic_ms"], 15000)
        self.assertEqual(mesh["traffic_coverage"]["both"], 33)
        self.conn.getresponse.assert_not_called()
        self.conn.close.assert_called_once()

    async def test_traffic_deadline_includes_connection_and_request_send(self):
        def connect():
            self.clock += 4

        self.conn.connect.side_effect = connect
        self.conn.request.side_effect = lambda *_: self.wait_for_socket(3)
        check, mesh = await self.poll(19)
        self.assertEqual(check["traffic"], "timeout")
        self.assertEqual(check["traffic_timeout_stage"], "headers")
        self.assertEqual(check["traffic_ms"], 25000)
        self.assertEqual(mesh["traffic_coverage"]["both"], 33)
        self.conn.close.assert_called_once()

    async def test_late_http_503_is_reported_and_session_survives(self):
        check, mesh = await self.poll(8, http_status=503)
        self.assertEqual((check["status"], check["traffic"]), ("partial", "http_error"))
        self.assertEqual((check["traffic_ms"], check["traffic_code"]), (8000, 503))
        self.assertNotIn("performance_code", check)
        self.assertEqual(mesh["traffic_coverage"]["both"], 33)
        self.conn.close.assert_called_once()
        self.clock += 300
        recovered, mesh = await self.poll(8)
        self.assertEqual((recovered["login"], recovered["traffic"]), ("reused", "ok"))
        self.assertNotIn("traffic_code", recovered)
        self.assertEqual(mesh["traffic_coverage"]["both"], 92)
        self.sdk.login.assert_called_once()

    async def test_traffic_timeout_keeps_session_and_retries_only_next_poll(self):
        self.populate_clients(97, 64)
        check, mesh = await self.poll(23)
        self.assertEqual((check["status"], check["traffic"]), ("partial", "timeout"))
        self.assertEqual(check["traffic_timeout_stage"], "headers")
        self.assertEqual(check["traffic_ms"], 22000)
        coverage = mesh["traffic_coverage"]
        self.assertEqual((coverage["both"], coverage["missing"]), (64, 33))
        self.assertEqual((mesh["down"], mesh["up"]), (None, None))
        self.conn.close.assert_called_once()
        self.clock += 300
        recovered, mesh = await self.poll(9)
        self.assertEqual(
            (recovered["login"], recovered["traffic"], recovered["status"]),
            ("reused", "ok", "ok"),
        )
        self.assertEqual(recovered["traffic_ms"], 9000)
        self.assertEqual(mesh["traffic_coverage"]["both"], 97)
        self.factory.assert_called_once()
        self.sdk.login.assert_called_once()
        self.assertEqual(self.conn.close.call_count, 2)

    async def test_dropped_traffic_response_does_not_repeat_old_measurements(self):
        _, complete = await self.poll(2)
        self.assertEqual(complete["traffic_coverage"]["both"], 92)
        saved = self.co.data["_observed"]
        chosen = next(c["id"] for c in complete["clients"] if c["down"] == 0)
        self.entry.options["watch"] = {chosen: "Laptop"}
        self.clock += 300
        self.conn.getresponse.side_effect = ConnectionResetError("private-session")
        check, mesh = await self.poll(0)
        self.assertEqual(
            (check["status"], check["traffic"]), ("partial", "connection_error")
        )
        self.assertEqual(mesh["traffic_coverage"]["both"], 33)
        self.assertEqual(sum(r["down"] is None for r in mesh["clients"]), 59)
        self.assertIsNone(mesh["down"])
        self.assertIsNone(mesh["up"])
        panel = snapshot(self.hass, self.entry)
        rates = panel["traffic_coverage"]
        self.assertEqual(
            (rates["both"], rates["missing"], rates["cached_clients"]), (33, 59, 59)
        )
        self.assertEqual(panel["cached"], {"down": saved, "up": saved})
        self.assertEqual((panel["down"], panel["up"]), (33, 448))
        self.assertEqual(panel["watched"][chosen]["down"], 0)
        self.assertEqual(panel["watched"][chosen]["cached"], panel["cached"])
        self.assertEqual(metrics.value(self.co, "client", chosen, "down"), 0)
        self.assertEqual(metrics.value(self.co, "gateway", None, "up"), 448)
        self.assertIsNone(self.co.data["watched"][chosen]["down"])
        self.assertNotIn("cached_clients", mesh["traffic_coverage"])
        diagnostic = await diagnostics.async_get_config_entry_diagnostics(
            self.hass, self.entry
        )
        self.assertEqual(diagnostic["telemetry_cache"]["cached_clients"], 59)
        self.assertNotIn(chosen, json.dumps(diagnostic))
        self.clock += 300
        self.conn.getresponse.side_effect = self.web_reply
        recovered, _ = await self.poll(7)
        self.assertIsNone(self.co._cancel_expiry)
        self.assertEqual(snapshot(self.hass, self.entry)["cached"], {})
        self.assertEqual(
            snapshot(self.hass, self.entry)["traffic_coverage"]["cached_clients"], 0
        )
        self.assertEqual((recovered["login"], recovered["status"]), ("reused", "ok"))
        self.sdk.login.assert_called_once()
