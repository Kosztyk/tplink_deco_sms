"""Offline opt-in, read-only endpoint and privacy tests using synthetic replies."""

import hashlib
import http.client
import json
import socket
import unittest
from copy import deepcopy
from threading import Event
from unittest.mock import MagicMock, call, patch

from test_native import Fixture, client
from tplink_deco_api import endpoints
from tplink_deco_api.exceptions import ApiError, AuthenticationError

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import native, web

HOST = "192.168.10.1"
CERT = b"fixture-certificate"
PIN = hashlib.sha256(CERT).hexdigest()
CONFIG = {"host": HOST, "host_key_sha256": "a" * 64, "password": "fixture-password"}
OPTIONS = {"web_mode": "https", "web_pin": PIN, "web_gateway": web.gateway(CONFIG)}


class LocalTransportTests(unittest.TestCase):
    def setUp(self):
        self.conn = MagicMock()
        self.tls = self.enterContext(patch.object(web, "_tls", return_value=self.conn))
        self.conn.sock.getpeercert.return_value = CERT
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.isclosed.return_value = False
        self.response.length = None
        self.response.headers.get_all.return_value = ["sysauth=a01bcd; Path=/"]
        self.response.read1.side_effect = [b'{"result":{}}', b"", b"{}", b""]
        self.transport = web._LocalTransport(HOST, "https", PIN, Event())
        self.transport.deadline = web.monotonic() + 12
        self.auth = endpoints.login_url(HOST, "auth")

    def test_probe_sends_no_request_and_checks_only_private_ip(self):
        for bad in ("example.invalid", "127.0.0.1", "https://192.168.1.1", "8.8.8.8"):
            with self.assertRaises(ValueError):
                web.probe(bad)
        self.tls.assert_not_called()
        self.assertEqual(web.probe(HOST), PIN)
        self.conn.request.assert_not_called()
        self.conn.close.assert_called_once()

    def test_login_forms_and_admin_read_are_pinned_and_direct(self):
        read = {"operation": "read"}
        self.assertEqual(self.transport.post_json(self.auth, read), {"result": {}})
        url = endpoints.admin_url(HOST, "test-session", "admin/network", "performance")
        self.assertEqual(self.transport.post_form(url, "fixture"), {})
        self.assertEqual(self.conn.sock.getpeercert.call_count, 2)
        first, second = [c.args for c in self.conn.request.call_args_list]
        self.assertEqual(first[:2], ("POST", "/cgi-bin/luci/;stok=/login?form=auth"))
        self.assertNotIn("Cookie", first[3])
        self.assertEqual(second[3]["Cookie"], "sysauth=a01bcd")
        self.assertEqual(self.conn.close.call_count, 2)
        self.assertFalse(self.conn.auto_open)

    def test_changed_certificate_is_rejected_before_credentials(self):
        self.conn.sock.getpeercert.return_value = b"different"
        with self.assertRaises(web.CertificateChanged):
            self.transport.post_form(endpoints.login_url(HOST, "login"), "fixture")
        self.conn.request.assert_not_called()
        self.conn.close.assert_called_once()

    def test_no_downgrade_redirects_unlisted_forms_or_oversized_replies(self):
        for bad in (
            self.auth.replace(HOST, HOST + "0"),
            self.auth.replace("https", "http"),
            self.auth + "#foo",
            self.auth + "\n",
            endpoints.admin_url(HOST, "test", "admin/device", "reboot"),
            self.auth.replace("auth", "other"),
        ):
            with self.assertRaises(ValueError):
                self.transport.post_json(bad, {})
        self.tls.assert_not_called()
        self.response.status = 302
        with self.assertRaises(http.client.HTTPException):
            self.transport.post_json(self.auth, {})
        self.conn.request.assert_called_once()
        self.response.status = 200
        with patch.object(web, "_MAX_BODY", 4), self.assertRaises(ValueError):
            self.transport.post_json(self.auth, {})
        self.assertEqual(self.conn.close.call_count, 2)

    def test_http_only_via_explicit_mode_on_local_port(self):
        transport = web._LocalTransport(HOST, "http", "", Event())
        transport.deadline = web.monotonic() + 12
        with patch.object(
            http.client, "HTTPConnection", return_value=self.conn
        ) as create:
            transport.post_json(
                endpoints.login_url(HOST, "keys"), {"operation": "read"}
            )
        create.assert_called_once_with(HOST, 80, timeout=4)
        self.tls.assert_not_called()
        self.conn.sock.getpeercert.assert_not_called()

    def test_cancelled_and_expired_operations_do_not_start(self):
        self.transport.deadline = web.monotonic() - 1
        with self.assertRaises(TimeoutError):
            self.transport.post_json(self.auth, {})
        self.transport.deadline = web.monotonic() + 10
        self.transport.cancelled.set()
        with self.assertRaises(TimeoutError):
            self.transport.post_json(self.auth, {})
        self.tls.assert_not_called()

    def test_close_after_complete_http_body_and_chunked_response(self):
        for headers, body in (
            (b"Content-Length: 2", b"{}"),
            (b"Transfer-Encoding: chunked", b"2\r\n{}\r\n0\r\n\r\n"),
            (b"Content-Type: application/json", b"{}"),
        ):
            with self.subTest(headers=headers):
                self.assertEqual(self.local_exchange(headers, body), {})

    def test_truncated_body_with_valid_json_cannot_replace_cookie(self):
        with self.assertRaises(http.client.IncompleteRead):
            self.local_exchange(b"Content-Length: 7", b"{}")

    def local_exchange(self, headers, body):
        # A local socket pair exercises real HTTPResponse framing without
        # opening a port or sending any bytes to a router.
        t = web._LocalTransport(HOST, "http", "", Event())
        t.begin("traffic")
        a, b = socket.socketpair()
        with (
            a,
            b,
            patch.object(
                http.client.HTTPConnection,
                "connect",
                lambda conn: setattr(conn, "sock", a),
            ),
            patch("socket.create_connection", side_effect=AssertionError),
        ):
            b.sendall(
                b"HTTP/1.1 200 OK\r\nConnection: close\r\n"
                + headers
                + b"\r\n\r\n"
                + body
            )
            b.shutdown(socket.SHUT_WR)
            return t.post_form(
                endpoints.admin_url(HOST, "mock", "admin/client", "client_list"), "abc"
            )

    def test_no_cookie_change_on_body_timeout(self):
        self.transport.cookie = "sysauth=aa"
        self.response.read1.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.transport.post_form(
                endpoints.admin_url(HOST, "mock", "admin/client", "client_list"), "abc"
            )
        self.assertEqual(self.transport.cookie, "sysauth=aa")

    def test_expired_response_during_decode_cannot_replace_cookie(self):
        self.transport.cookie = "sysauth=aa"
        with patch.object(web, "monotonic", return_value=1000) as clock:
            self.transport.begin("traffic")

            def decode(raw):
                clock.return_value += 25
                return {"result": {}}

            with (
                patch.object(web.json, "loads", side_effect=decode),
                self.assertRaises(TimeoutError),
            ):
                self.transport.post_form(
                    endpoints.admin_url(HOST, "mock", "admin/client", "client_list"),
                    "abc",
                )
        self.assertEqual(self.transport.stage, "decode")
        self.assertEqual(self.transport.cookie, "sysauth=aa")
        self.conn.close.assert_called_once()

    def test_real_sdk_uses_pinned_adapter_before_login(self):
        self.conn.sock.getpeercert.return_value = b"changed"
        reader = web.Reader()
        mesh = {"nodes_status": "ok", "nodes": [{"master": True}]}
        with patch(
            "tplink_deco_api.auth.transport.HttpTransport.post_json"
        ) as upstream:
            for _ in range(2):
                self.assertEqual(
                    reader.read(CONFIG, OPTIONS, mesh)["status"], "certificate_changed"
                )
        upstream.assert_not_called()
        self.tls.assert_called_once()
        self.conn.request.assert_not_called()


class WebPollTests(unittest.TestCase):
    def setUp(self):
        self.reader = web.Reader()
        self.factory = self.enterContext(patch("tplink_deco_api.DecoClient"))
        self.sdk = self.factory.return_value
        self.sdk.is_authenticated.return_value = False
        dev = Fixture()
        dev.docs[tmp.OP_RESOURCES] = tmp.RouterError(12)
        dev.docs[tmp.OP_CLIENT_SPEED]["client_list_speed"].pop()
        self.mesh = native.read(dev, {})
        self.assertIsNone(self.mesh["cpu"])
        self.reply = {
            "client_list": [dict(client(2), name="PRIVATE", up_speed=80, down_speed=0)]
        }

    def poll(self):
        return self.reader.read(CONFIG, OPTIONS, self.mesh)

    def test_opt_in_and_gateway_binding(self):
        for conf, opts in (
            (CONFIG, {}),
            (CONFIG, {"web_mode": "http"}),
            (dict(CONFIG, host="192.168.10.2"), OPTIONS),
            (dict(CONFIG, host_key_sha256="b" * 64), OPTIONS),
            (CONFIG, dict(OPTIONS, web_pin="")),
            (CONFIG, dict(OPTIONS, pause_mesh=True)),
        ):
            self.assertIn(
                self.reader.read(conf, opts, self.mesh)["status"], ("paused", "off")
            )
        self.factory.assert_not_called()

    def test_skips_completed_or_untrusted_polls(self):
        self.assertEqual(
            self.reader.read(CONFIG, OPTIONS, native.read(Fixture(), {}))["status"],
            "skipped",
        )
        for extra in (
            {"nodes": []},
            {"transport_interrupted": True},
            {"nodes_status": "incomplete"},
            {"nodes": [{"master": True}, {"master": True}]},
            {"nodes": [{"master": True, "online": False}]},
        ):
            self.assertEqual(
                self.reader.read(CONFIG, OPTIONS, {**self.mesh, **extra})["status"],
                "unavailable",
            )
        self.factory.assert_not_called()

    def test_read_only_performance_and_traffic_session_reuse(self):
        second = deepcopy(self.mesh)
        self.sdk.request.side_effect = [
            {"cpu_usage": "0.207", "mem_usage": 0.61},
            self.reply,
            {"cpu_usage": 0, "mem_usage": 1},
            {"client_list": []},
        ]
        report = self.poll()
        self.assertEqual(report["status"], "ok")
        self.factory.assert_called_once_with(
            HOST, "admin", CONFIG["password"], timeout=4
        )
        self.assertIsInstance(self.sdk._transport, web._LocalTransport)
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
        self.assertEqual((self.mesh["cpu"], self.mesh["memory"]), (20.7, 61))
        self.assertEqual(self.mesh["nodes"][0]["cpu"], 20.7)
        self.assertIsNone(self.mesh["nodes"][1]["cpu"])
        self.assertEqual(self.mesh["traffic_coverage"]["both"], 2)
        self.assertEqual(self.mesh["down"], 1000)
        self.assertEqual(self.mesh["clients"][1]["down"], 0)
        self.assertEqual(self.mesh["clients"][1]["up"], 10)
        self.assertEqual(self.mesh["resources_source"], "web")
        for value in (HOST, PIN, CONFIG["password"], "PRIVATE", client(2)["mac"]):
            self.assertNotIn(value, json.dumps([report, self.mesh]))
        self.sdk.is_authenticated.return_value = True
        self.assertEqual(self.reader.read(CONFIG, OPTIONS, second)["status"], "partial")
        self.assertEqual((second["cpu"], second["memory"]), (0, 100))
        self.assertIsNone(second["clients"][1]["down"])
        self.sdk.login.assert_called_once()
        self.reader.cancel()
        self.assertIsNone(self.reader._client)
        self.assertEqual(self.poll()["status"], "paused")

    def test_absence_and_bad_values_stay_unknown(self):
        for bad in (
            None,
            False,
            True,
            "",
            float("inf"),
            float("nan"),
            -0.01,
            2,
            "100%",
            [],
            {},
        ):
            self.assertEqual(
                web._performance(self.mesh, self.mesh["nodes"][0], {"cpu_usage": bad}),
                "no_data",
            )
            self.assertIsNone(self.mesh["cpu"])
            self.assertIsNone(self.mesh["memory"])
        self.mesh.update(cpu=0, resources_source="resources")
        self.mesh["nodes"][0]["cpu"] = 0
        self.mesh["clients_status"] = "timeout"
        self.sdk.request.return_value = {"cpu_usage": 0.5, "mem_usage": 0.6}
        self.assertEqual(self.poll()["traffic"], "skipped")
        self.sdk.request.assert_called_once()
        self.assertEqual((self.mesh["cpu"], self.mesh["memory"]), (0, 60))
        self.assertEqual(self.mesh["resources_source"], "mixed")

    def test_login_rejection_stops_and_keeps_native_data_private(self):
        before = deepcopy(self.mesh)
        self.sdk.login.side_effect = AuthenticationError("secret token")
        for _ in range(2):
            result = self.poll()
            self.assertEqual(result["status"], "auth_failed")
            self.assertNotIn("secret", json.dumps(result))
        self.sdk.login.assert_called_once()
        self.sdk.request.assert_not_called()
        self.assertEqual(self.mesh, before)

    def test_timeout_keeps_main_readings_and_backs_off(self):
        self.sdk.request.side_effect = TimeoutError("secret")
        before = deepcopy(self.mesh)
        for _ in range(2):
            self.assertEqual(self.poll()["status"], "timeout")
        self.sdk.login.assert_called_once()
        self.assertEqual(
            [c.args[1] for c in self.sdk.request.call_args_list],
            ["performance", "client_list"],
        )
        self.assertEqual(self.mesh, before)

    def test_unsupported_performance_can_still_recover_rates(self):
        self.sdk.request.side_effect = [ApiError(12), self.reply]
        report = self.poll()
        self.assertEqual(
            (report["status"], report["performance"], report["traffic"]),
            ("partial", "router_error", "ok"),
        )
        self.assertEqual(report["performance_code"], 12)
        self.assertIsNone(self.mesh["cpu"])
        self.assertEqual(self.mesh["traffic_coverage"]["web_up"], 1)

    def test_no_empty_traffic_read_or_speed_changes_on_native_success(self):
        self.mesh["traffic_coverage"].update(both=2)
        self.sdk.request.return_value = {"cpu_usage": 0.39, "mem_usage": "0.75"}
        self.assertEqual(self.poll()["traffic"], "skipped")
        self.sdk.request.assert_called_once_with(
            "admin/network", "performance", {"operation": "read"}
        )

    def test_traffic_rejection_invalidates_expired_login(self):
        self.sdk.request.side_effect = [
            {"cpu_usage": 0.1, "mem_usage": 0.6},
            web._HTTPStatus(401),
        ]
        report = self.poll()
        self.assertEqual(report["traffic"], "auth_failed")
        self.assertEqual(report["traffic_code"], 401)
        self.assertEqual(report["performance"], "ok")
        self.assertIsNone(self.reader._client)
        self.assertEqual(self.mesh["cpu"], 10)
        self.assertEqual(self.mesh["memory"], 60)
        self.sdk.login.assert_called_once()

    def test_pin_mismatch_during_traffic_blocks_further_use(self):
        self.sdk.request.side_effect = [
            {"cpu_usage": 0.15, "mem_usage": 0.69},
            web.CertificateChanged(),
        ]
        report = self.poll()
        self.assertEqual(report["traffic"], "certificate_changed")
        self.assertEqual(report["status"], "certificate_changed")
        self.assertIsNone(self.reader._client)
        self.assertEqual(self.poll(), report)
        self.assertEqual(self.sdk.request.call_count, 2)

    def test_session_reused_if_only_traffic_was_needed(self):
        self.mesh.update(cpu=9, memory=71)
        self.sdk.request.side_effect = [TimeoutError(), self.reply]
        report = self.poll()
        self.assertEqual(
            (report["performance"], report["traffic"]), ("skipped", "timeout")
        )
        self.assertIs(self.reader._client, self.sdk)
        self.sdk.is_authenticated.return_value = True
        with patch.object(web, "monotonic", return_value=web.monotonic() + 305):
            report = self.poll()
        self.assertEqual((report["login"], report["traffic"]), ("reused", "ok"))
        self.sdk.login.assert_called_once()

    def test_unavailable_sdk_does_not_break_native_data(self):
        with patch.dict("sys.modules", {"tplink_deco_api": None}):
            report = self.poll()
        self.assertEqual(report["login"], "unsupported")
        self.assertEqual(report["traffic"], "skipped")
        self.assertEqual(report["status"], "unsupported")
        self.assertEqual(self.mesh["traffic_coverage"]["both"], 1)
