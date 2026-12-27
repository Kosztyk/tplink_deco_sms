"""Private per-satellite web reads with synthetic LAN addresses and no network."""

import asyncio
import json
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from test_native import Fixture
from test_web import CONFIG, HOST, OPTIONS, PIN
from tplink_deco_api.exceptions import AuthenticationError

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, coordinator, diagnostics, native, web

SAT_IP = "192.168.10.11"
SAT_PIN = "b" * 64


class SatelliteSession(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.socket_connect = self.enterContext(
            patch.object(socket.socket, "connect", side_effect=AssertionError)
        )
        self.dev = Fixture()
        self.dev.nodes[0].update(ip=HOST)
        self.dev.nodes[1].update(ip=SAT_IP)
        self.dev.docs[tmp.OP_RESOURCES] = tmp.RouterError(12)
        self.key = native.read(self.dev, {})["nodes"][1]["id"]
        self.opts = {
            **OPTIONS,
            "satellite_id": self.key,
            "satellite_pin": SAT_PIN,
            "satellite_binding": web.satellite_binding(CONFIG, self.key, SAT_IP),
        }
        self.hass = SimpleNamespace(
            loop=asyncio.get_running_loop(), data={}, is_stopping=False, bus=Mock()
        )
        self.entry = SimpleNamespace(
            entry_id="fixture",
            domain="tplink_deco_sms",
            data={**CONFIG, "email": "test@example.invalid", "poll_seconds": 300},
            options=self.opts,
            async_on_unload=Mock(),
        )
        self.co = coordinator.DecoCoordinator(self.hass, self.entry)
        self.entry.runtime_data = self.co
        self.web_calls = []
        self.enterContext(patch.object(coordinator, "run_local", self.local))
        self.factory = self.enterContext(
            patch("tplink_deco_api.DecoClient", side_effect=self.create)
        )
        self.peers = {}
        for address, values in ((HOST, (0.15, 0.69)), (SAT_IP, (0.20, 0.58))):
            client = self.peers[address] = Mock()
            client.is_authenticated.return_value = False
            client.login.side_effect = lambda peer=client: setattr(
                peer.is_authenticated, "return_value", True
            )
            client.request.return_value = {
                "cpu_usage": values[0],
                "mem_usage": values[1],
            }

    def create(self, host, user, password, timeout):
        self.assertIn(host, self.peers)
        return self.peers[host]

    async def local(self, hass, host, fn, *args, **kwargs):
        if getattr(fn, "func", None) is api.fetch:
            data = {"components": {}, "sms_status": "ok", "sim_status": "ready"}
            fn.keywords["monitor"](self.dev, data)
            return data
        # A synchronous fake would conceal concurrent dispatch to both hosts.
        self.web_calls.append(("start", host))
        try:
            await asyncio.sleep(0)
            return fn(*args)
        finally:
            self.web_calls.append(("end", host))

    async def poll(self):
        self.co.data = data = await self.co._async_update_data()
        self.assertEqual(data["sms_status"], "ok")
        self.assertEqual(data["clients_status"], "ok")
        self.assertEqual(data["nodes_status"], "ok")
        self.assertEqual(data["tracked_clients"], 2)
        return data

    async def asyncTearDown(self):
        await self.co.async_shutdown()
        self.assertIsNone(self.co.satellite._client)
        self.socket_connect.assert_not_called()

    async def test_gateway_finishes_performance_and_traffic_before_satellite(self):
        self.dev.docs[tmp.OP_CLIENT_SPEED]["client_list_speed"].clear()
        gateway = self.peers[HOST]
        gateway.request.side_effect = [
            gateway.request.return_value,
            {
                "client_list": [
                    dict(row, down_speed=8, up_speed=16) for row in self.dev.clients
                ]
            },
        ]
        data = await self.poll()
        self.assertEqual(
            self.web_calls,
            [("start", HOST), ("end", HOST), ("start", SAT_IP), ("end", SAT_IP)],
        )
        self.assertEqual(data["web"]["performance"], "ok")
        self.assertEqual(data["web"]["traffic"], "ok")
        self.assertEqual(data["web"]["satellites"], "ok")
        self.assertEqual(data["node_rows"][self.key]["cpu"], 20)
        self.assertEqual(gateway.request.call_count, 2)
        self.peers[SAT_IP].request.assert_called_once()

    async def test_gateway_timeout_does_not_skip_satellite(self):
        self.peers[HOST].request.side_effect = TimeoutError("private-session")
        data = await self.poll()
        self.assertEqual(
            self.web_calls,
            [("start", HOST), ("end", HOST), ("start", SAT_IP), ("end", SAT_IP)],
        )
        self.assertEqual(data["web"]["status"], "timeout")
        self.assertEqual(data["web"]["satellites"], "ok")
        self.assertIsNone(data["cpu"])
        sat = data["node_rows"][self.key]
        self.assertEqual((sat["cpu"], sat["memory"]), (20, 58))
        self.assertNotIn("private-session", json.dumps(data))

    async def test_revocation_during_gateway_read_prevents_satellite_dispatch(self):
        await self.poll()
        self.web_calls.clear()
        self.peers[SAT_IP].request.reset_mock()
        previous = self.co.satellite

        def revoke(*args):
            self.entry.options = dict(OPTIONS)
            previous.cancel()
            self.co.satellite = web.Reader()
            return {"cpu_usage": 0.18, "mem_usage": 0.51}

        self.peers[HOST].request.side_effect = revoke
        data = await self.poll()
        self.assertEqual(self.web_calls, [("start", HOST), ("end", HOST)])
        self.peers[SAT_IP].request.assert_not_called()
        self.assertIsNone(previous._client)
        self.assertNotIn("satellites", data["web"])
        self.assertIsNone(data["node_rows"][self.key]["cpu"])
        self.assertEqual(data["cpu"], 18)

    async def test_independent_credentials_target_separate_sessions_and_redaction(self):
        for login in ("ok", "reused"):
            result = await self.poll()
            self.assertEqual((result["cpu"], result["memory"]), (15, 69))
            sat = result["node_rows"][self.key]
            self.assertEqual((sat["cpu"], sat["memory"]), (20, 58))
            self.assertEqual(result["web"]["satellites"], "ok")
            self.assertEqual(result["web"]["satellite_login"], login)
            self.assertEqual(result["web"]["login"], login)
        for host, pin in ((HOST, PIN), (SAT_IP, SAT_PIN)):
            peer = self.peers[host]
            peer.login.assert_called_once()
            self.assertEqual(peer._transport.host, host)
            self.assertEqual(peer._transport.pin, pin)
            self.assertTrue(peer._transport.tls)
            self.assertEqual(
                peer.request.call_args_list,
                2 * [call("admin/network", "performance", {"operation": "read"})],
            )
        self.assertIsNot(self.co.web._client, self.co.satellite._client)
        report = await diagnostics.async_get_config_entry_diagnostics(
            self.hass, self.entry
        )
        for secret in (
            HOST,
            SAT_IP,
            PIN,
            SAT_PIN,
            self.opts["satellite_binding"],
            CONFIG["password"],
        ):
            self.assertNotIn(secret, json.dumps([report, result]))

    async def test_changed_ip_never_receives_credentials(self):
        await self.poll()
        self.dev.nodes[1]["ip"] = "192.168.10.17"
        result = await self.poll()
        self.assertEqual(result["web"]["satellites"], "address_changed")
        self.assertEqual(self.factory.call_count, 2)
        self.peers[SAT_IP].request.assert_called_once()
        self.assertIsNone(result["node_rows"][self.key]["cpu"])
        self.assertEqual(result["cpu"], 15)

    async def test_disappearance_and_untrusted_id_cannot_reuse_old_host(self):
        await self.poll()
        self.dev.nodes[1].pop("ip")
        self.assertEqual((await self.poll())["web"]["satellites"], "unavailable")
        self.assertEqual(self.co.satellite_choices(), {})
        self.dev.nodes[1].update(ip=SAT_IP, device_id="other")
        self.assertEqual((await self.poll())["web"]["satellites"], "unavailable")
        self.peers[SAT_IP].request.assert_called_once()

    async def test_gateways_and_satellites_never_share_pin_or_mode(self):
        self.opts["web_mode"] = "http"
        self.opts["web_pin"] = ""
        await self.poll()
        self.assertFalse(self.peers[HOST]._transport.tls)
        self.assertTrue(self.peers[SAT_IP]._transport.tls)
        self.assertEqual(self.peers[SAT_IP]._transport.pin, SAT_PIN)

    async def test_rejection_pauses_only_satellite_and_never_uses_gateway_values(self):
        self.peers[SAT_IP].login.side_effect = AuthenticationError("hidden")
        for _ in range(2):
            data = await self.poll()
            self.assertEqual(data["web"]["satellites"], "auth_failed")
            self.assertEqual(data["web"]["status"], "ok")
            self.assertNotIn("hidden", json.dumps(data))
            self.assertIsNone(data["node_rows"][self.key]["cpu"])
            self.assertEqual(data["cpu"], 15)
        self.peers[SAT_IP].login.assert_called_once()
        self.peers[SAT_IP].request.assert_not_called()

    async def test_pinned_satellite_no_duplicate_traffic_and_zero_valid(self):
        self.opts["web_mode"] = "off"
        self.dev.docs[tmp.OP_CLIENT_SPEED]["client_list_speed"].clear()
        self.peers[SAT_IP].request.return_value = {"cpu_usage": 0, "mem_usage": 0.5}
        data = await self.poll()
        self.assertIsNone(data["cpu"])
        self.assertEqual(data["node_rows"][self.key]["cpu"], 0)
        self.assertEqual(data["node_rows"][self.key]["memory"], 50)
        self.assertEqual(data["web"]["status"], "off")
        self.peers[HOST].login.assert_not_called()
        self.peers[SAT_IP].request.assert_called_once_with(
            "admin/network", "performance", {"operation": "read"}
        )

    async def test_offline_or_invalid_certificate_no_session(self):
        self.dev.nodes[1].update(group_status="disconnected")
        self.assertEqual((await self.poll())["web"]["satellites"], "unavailable")
        self.dev.nodes[1].update(group_status="connected")
        self.opts["satellite_pin"] = ""
        self.assertEqual((await self.poll())["web"]["satellites"], "address_changed")
        self.peers[SAT_IP].login.assert_not_called()

    async def test_stale_selection_needs_new_discovery(self):
        await self.poll()
        self.assertEqual(self.co.satellite_choices()[self.key][1], SAT_IP)
        with patch.object(
            coordinator, "monotonic", return_value=self.co._satellite_observed + 361
        ):
            self.assertEqual(self.co.satellite_choices(), {})
        self.co.last_update_success = False
        self.assertEqual(self.co.satellite_choices(), {})

    async def test_late_satellite_does_not_restore_revoked_readings(self):
        prior = self.co.satellite

        def disable(*args):
            prior.cancel()
            self.co.satellite = web.Reader()
            return {"cpu_usage": 1, "mem_usage": 1}

        self.peers[SAT_IP].request.side_effect = disable
        result = await self.poll()
        self.assertNotIn("satellites", result["web"])
        self.assertIsNone(result["node_rows"][self.key]["cpu"])
        self.assertEqual(result["cpu"], 15)
