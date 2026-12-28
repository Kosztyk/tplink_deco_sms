"""Simulate slow X20 web calls and revoked Deco sessions. No external I/O."""

import json
import socket
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from test_native import Fixture, client
from test_web import CERT, CONFIG, HOST, OPTIONS, PIN
from test_web_satellite import SAT_IP, SAT_PIN
from tplink_deco_api import endpoints
from tplink_deco_api.exceptions import ApiError, AuthenticationError

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import native, web

PERFORMANCE = call("admin/network", "performance", {"operation": "read"})
TRAFFIC = call(
    "admin/client",
    "client_list",
    {"operation": "read", "params": {"device_mac": "default"}},
)
METRICS = {"cpu_usage": 0.19, "mem_usage": 0.62}
RATES = {
    "client_list": [
        dict(client(1), down_speed=1, up_speed=1),
        dict(client(2), name="PRIVATE", down_speed=0, up_speed=16),
    ]
}


class SessionRecovery(unittest.TestCase):
    def setUp(self):
        self.clock = 1000
        self.enterContext(patch.object(web, "monotonic", lambda: self.clock))
        self.enterContext(patch.object(web, "time", lambda: self.clock))
        self.connect = self.enterContext(
            patch.object(socket.socket, "connect", side_effect=AssertionError)
        )
        self.reader = web.Reader()
        self.dev = Fixture()
        self.dev.docs[tmp.OP_RESOURCES] = tmp.RouterError(12)
        self.dev.docs[tmp.OP_CLIENT_SPEED]["client_list_speed"].pop()
        self.one, self.two = Mock(), Mock()
        for sdk in (self.one, self.two):
            sdk.is_authenticated.return_value = False
            sdk.login.side_effect = lambda peer=sdk: self.sign_in(peer)
        self.factory = self.enterContext(
            patch("tplink_deco_api.DecoClient", side_effect=[self.one, self.two])
        )

    def sign_in(self, peer):
        self.clock += 0.5
        peer.is_authenticated.return_value = True
        peer._transport.cookie = "sysauth=aaccee"

    def tearDown(self):
        self.reader.cancel()
        self.connect.assert_not_called()
        for sdk in (self.one, self.two):
            self.assertLessEqual(sdk.login.call_count, 1)
            for request in sdk.request.call_args_list:
                self.assertIn(request, (PERFORMANCE, TRAFFIC))

    def poll(self):
        self.clock += 305
        self.mesh = native.read(self.dev, {})
        result = self.reader.read(CONFIG, OPTIONS, self.mesh)
        self.assertEqual(self.mesh["traffic_coverage"]["clients"], 2)
        first = self.mesh["clients"][0]
        self.assertEqual((first["down"], first["up"]), (1000, 10))
        serialized = json.dumps([self.mesh, result])
        for private in (
            CONFIG["password"],
            HOST,
            PIN,
            client(2)["mac"],
            "PRIVATE",
            "sysauth=",
            "private-session",
        ):
            self.assertNotIn(private, serialized)
        return result

    def prime(self):
        self.one.request.side_effect = [METRICS, RATES]
        self.assertEqual(self.poll()["status"], "ok")
        self.one.request.reset_mock()
        self.one.login.assert_called_once()

    def assert_recovery(self, report, phase, outcome="ok"):
        self.assertEqual(report["login"], "reused")
        self.assertEqual(report["recovery_phase"], phase)
        self.assertEqual(report["recovery"], outcome)
        self.assertEqual(report["recovery_trigger_code"], -1)
        self.assertGreaterEqual(report["recovery_ms"], 0)
        self.assertLessEqual(report["recovery_ms"], report[phase + "_ms"])
        self.assertEqual(self.factory.call_count, 2)
        self.one.login.assert_called_once()
        self.two.login.assert_called_once()
        self.assertIsNot(self.one._transport, self.two._transport)
        self.assertEqual(self.two._transport.pin, PIN)

    def test_expired_performance_session_retries_then_reads_clients_once(self):
        self.prime()
        self.one.request.side_effect = [ApiError(-1)]
        self.two.request.side_effect = [
            {"cpu_usage": 0.11, "mem_usage": 0.56},
            RATES,
            METRICS,
            RATES,
        ]
        report = self.poll()
        self.assert_recovery(report, "performance")
        self.assertEqual(
            (report["status"], report["performance"], report["traffic"]),
            ("ok", "ok", "ok"),
        )
        self.assertEqual(self.one.request.call_args_list, [PERFORMANCE])
        self.assertEqual(self.two.request.call_args_list, [PERFORMANCE, TRAFFIC])
        self.assertEqual((self.mesh["cpu"], self.mesh["memory"]), (11, 56))
        self.assertEqual(self.mesh["traffic_coverage"]["both"], 2)
        next_report = self.poll()
        self.assertEqual(
            (next_report["login"], next_report["status"]), ("reused", "ok")
        )
        self.assertEqual(self.factory.call_count, 2)
        self.assertEqual(
            self.two.request.call_args_list,
            [PERFORMANCE, TRAFFIC, PERFORMANCE, TRAFFIC],
        )

    def test_traffic_recovery_does_not_repeat_performance(self):
        self.prime()
        self.one.request.side_effect = [
            {"cpu_usage": 0.24, "mem_usage": 0.63},
            ApiError(-1),
        ]
        self.two.request.side_effect = [RATES]
        report = self.poll()
        self.assert_recovery(report, "traffic")
        self.assertEqual(self.one.request.call_args_list, [PERFORMANCE, TRAFFIC])
        self.assertEqual(self.two.request.call_args_list, [TRAFFIC])
        self.assertEqual(report["status"], "ok")
        self.assertEqual((self.mesh["cpu"], self.mesh["memory"]), (24, 63))
        self.assertEqual(
            (self.mesh["clients"][1]["down"], self.mesh["clients"][1]["up"]), (0, 2)
        )

    def test_traffic_renewal_timeout_is_distinct_from_a_slow_table(self):
        self.prime()
        self.one.request.side_effect = [METRICS, ApiError(-1)]
        self.two.login.side_effect = TimeoutError("private-session")
        report = self.poll()
        self.assert_recovery(report, "traffic", "timeout")
        self.assertEqual(report["traffic_timeout_stage"], "login")
        self.assertEqual(report["performance"], "ok")
        self.assertEqual(self.mesh["traffic_coverage"]["both"], 1)
        self.two.request.assert_not_called()

    def test_repeated_minus_one_cannot_loop_or_invent_fresh_rates(self):
        self.prime()
        self.one.request.side_effect = [METRICS, ApiError(-1)]
        self.two.request.side_effect = [ApiError(-1)]
        report = self.poll()
        self.assert_recovery(report, "traffic", "router_error")
        self.assertEqual(
            (report["status"], report["traffic"], report["traffic_code"]),
            ("partial", "router_error", -1),
        )
        self.assertEqual(self.two.request.call_args_list, [TRAFFIC])
        self.assertEqual((self.mesh["cpu"], self.mesh["memory"]), (19, 62))
        self.assertEqual(self.mesh["traffic_coverage"]["both"], 1)
        self.assertIsNone(self.mesh["clients"][1]["down"])
        self.assertIsNone(self.mesh["clients"][1]["up"])
        self.assertIsNone(self.mesh["down"])

    def test_two_different_failures_share_one_recovery_allowance(self):
        self.prime()
        self.one.request.side_effect = [ApiError(-1)]
        self.two.request.side_effect = [METRICS, ApiError(-1)]
        report = self.poll()
        self.assert_recovery(report, "performance")
        self.assertEqual(self.one.request.call_args_list, [PERFORMANCE])
        self.assertEqual(self.two.request.call_args_list, [PERFORMANCE, TRAFFIC])
        self.assertEqual(
            (report["status"], report["traffic"]), ("partial", "router_error")
        )
        self.assertEqual(self.mesh["traffic_coverage"]["missing"], 1)

    def test_first_login_minus_one_does_not_start_a_relogin_loop(self):
        self.one.request.side_effect = [ApiError(-1), RATES]
        report = self.poll()
        self.assertEqual(report["login"], "ok")
        self.assertEqual(report["performance"], "router_error")
        self.assertEqual(report["traffic"], "ok")
        self.assertEqual(self.mesh["traffic_coverage"]["both"], 2)
        self.assertEqual(self.factory.call_count, 1)
        self.assertEqual(self.one.request.call_args_list, [PERFORMANCE, TRAFFIC])
        self.two.request.side_effect = [METRICS, RATES]
        recovered = self.poll()
        self.assertEqual((recovered["login"], recovered["status"]), ("ok", "ok"))
        self.two.login.assert_called_once()

    def test_other_failures_still_allow_traffic_without_signing_in_again(self):
        self.prime()
        for error, outcome in (
            (ApiError(12), "router_error"),
            (ConnectionResetError("private-session"), "connection_error"),
        ):
            with self.subTest(outcome=outcome):
                self.one.request.reset_mock()
                self.one.request.side_effect = [error, RATES]
                report = self.poll()
                self.assertEqual(report["performance"], outcome)
                self.assertEqual(report["traffic"], "ok")
                self.assertEqual(
                    self.one.request.call_args_list, [PERFORMANCE, TRAFFIC]
                )
                self.factory.assert_called_once()
                self.assertIsNone(self.mesh["cpu"])
                self.assertEqual(self.mesh["traffic_coverage"]["both"], 2)

    def test_recovery_login_does_not_repeat_rejected_credentials(self):
        self.prime()
        self.one.request.side_effect = [ApiError(-1)]
        self.two.login.side_effect = AuthenticationError("private-session")
        report = self.poll()
        self.assert_recovery(report, "performance", "auth_failed")
        self.assertEqual(
            (report["status"], report["traffic"]), ("auth_failed", "skipped")
        )
        self.assertEqual(self.poll()["status"], "auth_failed")
        self.two.request.assert_not_called()
        self.assertEqual(self.factory.call_count, 2)

    def test_recovery_stops_before_reading_after_certificate_change(self):
        self.prime()
        self.one.request.side_effect = [METRICS, ApiError(-1)]
        self.two.login.side_effect = web.CertificateChanged()
        report = self.poll()
        self.assert_recovery(report, "traffic", "certificate_changed")
        self.assertEqual(report["status"], "certificate_changed")
        self.assertEqual(self.poll()["status"], "certificate_changed")
        self.two.request.assert_not_called()
        self.assertEqual(self.factory.call_count, 2)

    def test_initial_login_rejection_never_uses_session_recovery(self):
        self.one.login.side_effect = ApiError(-1)
        for _ in range(2):
            self.assertEqual(self.poll()["status"], "auth_failed")
        self.factory.assert_called_once()
        self.one.request.assert_not_called()

    def test_timeout_during_traffic_is_not_an_expired_session(self):
        self.prime()
        self.one.request.side_effect = [
            METRICS,
            TimeoutError("private-session"),
            METRICS,
            RATES,
        ]
        report = self.poll()
        self.assertEqual((report["status"], report["traffic"]), ("partial", "timeout"))
        self.assertEqual(self.mesh["traffic_coverage"]["both"], 1)
        recovered = self.poll()
        self.assertEqual((recovered["login"], recovered["traffic"]), ("reused", "ok"))
        self.factory.assert_called_once()
        self.assertEqual(
            self.one.request.call_args_list,
            [PERFORMANCE, TRAFFIC, PERFORMANCE, TRAFFIC],
        )

    def test_satellite_recovery_only_reads_its_own_performance(self):
        node = native.read(self.dev, {})["nodes"][1]
        opts = {
            "satellite_id": node["id"],
            "satellite_pin": SAT_PIN,
            "satellite_binding": web.satellite_binding(CONFIG, node["id"], SAT_IP),
        }
        self.one.request.side_effect = [METRICS, ApiError(-1)]
        self.two.request.side_effect = [{"cpu_usage": 0.08, "mem_usage": 0.58}]
        self.assertEqual(
            self.reader.read_satellite(CONFIG, opts, SAT_IP, dict(node))["status"], "ok"
        )
        self.clock += 300
        report = self.reader.read_satellite(CONFIG, opts, SAT_IP, node)
        self.assertEqual(
            (report["login"], report["recovery"], report["recovery_phase"]),
            ("reused", "ok", "performance"),
        )
        self.assertEqual((node["cpu"], node["memory"]), (8, 58))
        summary = web.satellite_report(report)
        self.assertEqual(summary["satellite_recovery"], "ok")
        self.assertEqual(summary["satellite_recovery_phase"], "performance")
        self.assertEqual(summary["satellite_recovery_trigger_code"], -1)
        self.assertEqual(summary["satellites_ms"], 500)
        self.assertEqual(summary["performance_timeout_seconds"], 10)
        self.assertEqual(self.factory.call_count, 2)
        self.assertEqual(self.one.request.call_args_list, [PERFORMANCE, PERFORMANCE])
        self.assertEqual(self.two.request.call_args_list, [PERFORMANCE])
        for sdk in (self.one, self.two):
            self.assertEqual(sdk._transport.pin, SAT_PIN)
            self.assertEqual(sdk._transport.host, SAT_IP)
        for secret in (SAT_IP, SAT_PIN, CONFIG["password"]):
            self.assertNotIn(secret, json.dumps([report, summary]))

    def test_performance_timeout_still_allows_fresh_slow_list_budget(self):
        # Exercise the actual transport against an in-memory clock and socket.
        conn = MagicMock()
        conn.sock.getpeercert.return_value = CERT
        self.enterContext(patch.object(web, "_tls", return_value=conn))
        waits = []

        def wait(delay):
            limit = conn.sock.settimeout.call_args.args[0]
            waits.append(limit)
            self.clock += min(delay, limit)
            if delay > limit:
                raise TimeoutError("private-session")

        def headers():
            if conn.getresponse.call_count == 1:
                wait(11)
            wait(14)
            response = MagicMock()
            response.__enter__.return_value = response
            response.isclosed.return_value = False
            response.status = 200
            response.length = None
            response.headers.get_all.return_value = []

            def body(size):
                if response.read1.call_count > 1:
                    return b""
                wait(3)
                return json.dumps(RATES).encode()

            response.read1.side_effect = body
            return response

        def request(path, form, payload):
            url = endpoints.admin_url(HOST, "private-session", path, form)
            return self.one._transport.post_form(url, "PRIVATE")

        self.one.request.side_effect = request
        conn.getresponse.side_effect = headers
        report = self.poll()
        self.assertEqual(waits, [10, 22, 11])
        self.assertEqual(report["performance_timeout_seconds"], 10)
        self.assertEqual(
            (report["performance_ms"], report["traffic_ms"]), (10000, 17000)
        )
        self.assertEqual(
            (report["status"], report["performance"], report["traffic"]),
            ("partial", "timeout", "ok"),
        )
        self.assertEqual(self.one.request.call_args_list, [PERFORMANCE, TRAFFIC])
        self.factory.assert_called_once()
        self.assertIsNone(self.mesh["cpu"])
        self.assertIsNone(self.mesh["memory"])
        self.assertEqual(self.mesh["traffic_coverage"]["both"], 2)
        self.assertEqual((self.mesh["down"], self.mesh["up"]), (1000, 12))
