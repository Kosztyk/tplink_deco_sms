"""Optional, read-only local web telemetry. Only run on a verified TMP poll."""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import re
import ssl
from threading import Event
from time import monotonic, time

from . import api, native
from .const import CONF_KEY

OPTION_KEYS = ("web_mode", "web_gateway", "web_pin")
SATELLITE_KEYS = ("satellite_id", "satellite_binding", "satellite_pin")
_NORMAL_WAIT = 4
_LOGIN_LIMIT = 12
_PERFORMANCE_WAIT = 10
# A large client table can take longer to assemble than to transfer. Keep
# the old connect/send cap and reserve the longer wait for the response.
_TRAFFIC_CONNECT_WAIT = 15
_TRAFFIC_WAIT = 22
_TRAFFIC_LIMIT = 25
_RETRY_SECONDS = 298
_MAX_BODY = 2 * 1024 * 1024
_PATH = re.compile(
    r"/cgi-bin/luci/;stok=(?:/login\?form=(?:auth|keys|login)|"
    r"[A-Za-z0-9._-]{1,256}/admin/(?:network\?form=performance|client\?form=client_list))"
)


class _HTTPStatus(http.client.HTTPException):
    """Represent a refused request without carrying a private URL or response."""

    def __init__(self, status):
        super().__init__()
        self.status = status


class CertificateChanged(Exception):
    """The peer did not present the certificate accepted in Options."""


def gateway(conf):
    """Keep consent scoped to the original LAN host and pinned SSH key."""
    return hashlib.sha256(f"{conf['host']}|{conf[CONF_KEY]}".encode()).hexdigest()


def mode(conf, options):
    selected = options.get("web_mode")
    if selected not in ("https", "http") or options.get("web_gateway") != gateway(conf):
        return "off"
    if selected == "https" and not re.fullmatch(
        "[0-9a-f]{64}", options.get("web_pin") or ""
    ):
        return "off"
    return selected


def satellite_binding(conf, ident, host):
    """Bind the user's consent to one gateway, satellite identity and LAN address."""
    return hashlib.sha256(f"{gateway(conf)}|{ident}|{host}".encode()).hexdigest()


def _tls(host, timeout):
    # The Deco uses a local certificate. Verify its exact fingerprint on every
    # connection before sending any bytes of the HTTP request.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return http.client.HTTPSConnection(host, 443, timeout=timeout, context=context)


def _fingerprint(conn):
    der = conn.sock.getpeercert(binary_form=True)
    if not der:
        raise CertificateChanged
    return hashlib.sha256(der).hexdigest()


def probe(host):
    """Fetch only the leaf certificate for the user to verify."""
    conn = _tls(api.validate_host(host), 4)
    try:
        conn.connect()
        return _fingerprint(conn)
    finally:
        conn.close()


class _LocalTransport:
    """SDK transport with fixed forms, direct LAN connections and no redirects."""

    def __init__(self, host, selected, pin, cancelled):
        self.host = api.validate_host(host)
        if selected not in ("https", "http"):
            raise ValueError
        self.tls = selected == "https"
        self.pin = pin
        self.cancelled = cancelled
        self.cookie = None
        self.deadline = 0
        self.wait = _NORMAL_WAIT
        self.stage = "prepare"

    def begin(self, phase):
        """Give the list its own time window after authentication and performance."""
        self.wait, limit = {
            "login": (_NORMAL_WAIT, _LOGIN_LIMIT),
            "performance": (_PERFORMANCE_WAIT, _PERFORMANCE_WAIT),
            "traffic": (_TRAFFIC_WAIT, _TRAFFIC_LIMIT),
        }[phase]
        self.deadline = monotonic() + limit
        self.stage = "prepare"

    def _timeout(self):
        remaining = self.deadline - monotonic()
        if self.cancelled.is_set() or remaining <= 0:
            raise TimeoutError
        return min(self.wait, remaining)

    def post_json(self, url, body):
        return self._post(url, json.dumps(body).encode())

    def post_form(self, url, body):
        return self._post(url, body.encode())

    def _post(self, url, data):
        # The pinned SDK constructs https URLs. HTTP is only used when
        # separately chosen and confirmed for an older gateway.
        path = url.removeprefix(f"https://{self.host}")
        if not _PATH.fullmatch(path) or url == path:
            raise ValueError
        self.stage = "connect"
        timeout = min(self._timeout(), _TRAFFIC_CONNECT_WAIT)
        conn = (
            _tls(self.host, timeout)
            if self.tls
            else http.client.HTTPConnection(self.host, 80, timeout=timeout)
        )
        # http.client must not silently open a fresh, unpinned socket.
        conn.auto_open = False
        try:
            conn.connect()
            if self.tls and not hmac.compare_digest(_fingerprint(conn), self.pin):
                raise CertificateChanged
            headers = {"Content-Type": "application/json"}
            if self.cookie:
                headers["Cookie"] = self.cookie
            sock = conn.sock
            self.stage = "send"
            sock.settimeout(min(self._timeout(), _TRAFFIC_CONNECT_WAIT))
            conn.request("POST", path, data, headers)
            self.stage = "headers"
            sock.settimeout(self._timeout())
            with conn.getresponse() as response:
                self._timeout()
                if response.status != 200:
                    raise _HTTPStatus(response.status)
                # Delay cookie changes until the whole response has arrived.
                # A timed-out client list must not invalidate the current login.
                self.stage = "body"
                raw = bytearray()
                # With Connection: close the final read can release the
                # descriptor immediately, before the next socket operation.
                while not response.isclosed():
                    sock.settimeout(self._timeout())
                    chunk = response.read1(65536)
                    self._timeout()
                    if not chunk:
                        break
                    raw.extend(chunk)
                    if len(raw) > _MAX_BODY:
                        raise ValueError
                if response.length:
                    raise http.client.IncompleteRead(b"")
                self.stage = "decode"
                result = json.loads(raw)
                if not isinstance(result, dict):
                    raise TypeError
                self._timeout()
                for header in response.headers.get_all("Set-Cookie", ()):
                    match = re.match(r"(sysauth=[a-fA-F0-9]{1,256})(?:;|$)", header)
                    if match:
                        self.cookie = match[1]
                return result
        finally:
            conn.close()


def _performance(mesh, master, result):
    """LuCI returns fractional utilisation. Never default an absent value to zero."""
    if not isinstance(result, dict):
        return "invalid_response"
    added = False
    for target, key in (("cpu", "cpu_usage"), ("memory", "mem_usage")):
        raw = result.get(key)
        if mesh.get(target) is not None or master.get(target) is not None:
            continue
        if type(raw) not in (str, int, float):
            continue
        try:
            fraction = float(raw)
        except (ValueError, OverflowError):
            continue
        if 0 <= fraction <= 1:
            mesh[target] = master[target] = round(fraction * 100, 2)
            added = True
    if not added:
        return "no_data"
    mesh["resources_source"] = "mixed" if mesh.get("resources_source") else "web"
    return "ok"


def _failure(exc, phase):
    """Convert each exception to a fixed outcome and an optional numeric code."""
    if isinstance(exc, ImportError):
        return "unsupported", None
    if isinstance(exc, CertificateChanged):
        return "certificate_changed", None
    if isinstance(exc, TimeoutError):
        return "timeout", None
    if isinstance(exc, _HTTPStatus):
        return ("auth_failed" if exc.status in (401, 403) else "http_error"), exc.status
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return "connection_error", None
    from tplink_deco_api.exceptions import ApiError, AuthenticationError, TransportError

    if isinstance(exc, AuthenticationError):
        return "auth_failed", None
    if isinstance(exc, ApiError):
        return ("auth_failed" if phase == "login" else "router_error"), exc.error_code
    if isinstance(exc, TransportError):
        if exc.status_code in (401, 403):
            return "auth_failed", exc.status_code
        return (
            "http_error" if exc.status_code else "connection_error"
        ), exc.status_code
    return "invalid_response", None


class Reader:
    """A session for exactly one opted-in device, used in a serialized worker."""

    def __init__(self):
        self.cancelled = Event()
        self._client = None
        self._blocked = False
        self._retry = 0
        self._last = {}
        self._binding = None

    def cancel(self):
        self.cancelled.set()
        self._client = None

    def read(self, conf, options, mesh):
        """Supplement the gateway and missing live traffic, never presence."""
        selected = mode(conf, options)
        if selected == "off" or options.get("pause_mesh") or self.cancelled.is_set():
            return {"status": "off" if selected == "off" else "paused"}
        masters = [
            r
            for r in mesh.get("nodes", ())
            if r.get("master") and r.get("online") is not False
        ]
        if (
            len(masters) != 1
            or mesh.get("nodes_status") != "ok"
            or mesh.get("transport_interrupted")
        ):
            return {"status": "unavailable"}
        perf = any(mesh.get(k) is None for k in ("cpu", "memory"))
        coverage = mesh.get("traffic_coverage") or {}
        rates = mesh.get("clients_status") == "ok" and coverage.get(
            "both", 0
        ) < coverage.get("clients", 0)
        if not perf and not rates:
            return {"status": "skipped"}
        return self._poll(
            conf,
            conf["host"],
            selected,
            options.get("web_pin", ""),
            mesh,
            masters[0] if perf else None,
            rates,
        )

    def read_satellite(self, conf, options, host, node):
        """One confirmed HTTPS peer, separate login and no client-list request."""
        if self.cancelled.is_set() or options.get("pause_mesh"):
            return {"status": "paused"}
        ident = options.get("satellite_id")
        if not ident:
            return {"status": "off"}
        if (
            not host
            or not node
            or node.get("id") != ident
            or node.get("master") is not False
            or node.get("online") is not True
        ):
            return {"status": "unavailable"}
        pin = options.get("satellite_pin") or ""
        if (
            host == conf["host"]
            or satellite_binding(conf, ident, host) != options.get("satellite_binding")
            or not re.fullmatch("[0-9a-f]{64}", pin)
        ):
            return {"status": "address_changed"}
        if all(node.get(k) is not None for k in ("cpu", "memory")):
            return {"status": "skipped"}
        # Never route a satellite's performance result into gateway measurements.
        return self._poll(conf, host, "https", pin, {}, node, False)

    def _login(self, conf, host, selected, pin):
        from tplink_deco_api import DecoClient

        client = self._client
        if client is not None and client.is_authenticated():
            return "reused"
        self._client = None
        client = DecoClient(host, "admin", conf["password"], timeout=_NORMAL_WAIT)
        # This version of the SDK does not expose transport injection. Limit
        # the private instance to a direct, pinned connection before login.
        client._transport = _LocalTransport(host, selected, pin, self.cancelled)
        client._transport.begin("login")
        client.login()
        if self.cancelled.is_set():
            raise TimeoutError
        self._client = client
        return "ok"

    def _request(self, phase, mesh, node):
        client = self._client
        client._transport.begin(phase)
        if phase == "performance":
            result = client.request(
                "admin/network", "performance", {"operation": "read"}
            )
            client._transport._timeout()
            return _performance(mesh, node, result)
        result = client.request(
            "admin/client",
            "client_list",
            {"operation": "read", "params": {"device_mac": "default"}},
        )
        client._transport._timeout()
        return native.supplement_traffic(mesh, result)

    def _poll(self, conf, host, selected, pin, mesh, node, rates):
        binding = (gateway(conf), host, selected, pin)
        if self._binding is not None and self._binding != binding:
            return {"status": "address_changed"}
        self._binding = binding
        if self._blocked or monotonic() < self._retry:
            return dict(self._last)
        report = {
            "checked": int(time()),
            "login": "skipped",
            "performance": "skipped",
            "traffic": "skipped",
            "performance_timeout_seconds": _PERFORMANCE_WAIT,
            "traffic_connect_timeout_seconds": _TRAFFIC_CONNECT_WAIT,
            "traffic_timeout_seconds": _TRAFFIC_WAIT,
            "traffic_limit_seconds": _TRAFFIC_LIMIT,
        }
        phases = ["login"]
        if node is not None:
            phases.append("performance")
        if rates:
            phases.append("traffic")
        failures = []
        for phase in phases:
            if self.cancelled.is_set():
                return {"status": "paused"}
            started = monotonic()
            stage = phase
            try:
                if phase == "login":
                    report[phase] = self._login(conf, host, selected, pin)
                    continue
                try:
                    report[phase] = self._request(phase, mesh, node)
                except Exception as exc:
                    # Only a previously authenticated session gets one renewal.
                    # Never replay a login, a successful read or a write.
                    if (
                        report["login"] != "reused"
                        or "recovery_phase" in report
                        or _failure(exc, phase) != ("router_error", -1)
                    ):
                        raise
                    self._client = None
                    if self.cancelled.is_set():
                        return {"status": "paused"}
                    report["recovery_phase"] = phase
                    report["recovery_trigger_code"] = -1
                    renewal = monotonic()
                    stage = "login"
                    self._login(conf, host, selected, pin)
                    stage = phase
                    report[phase] = self._request(phase, mesh, node)
            except Exception as exc:  # noqa: BLE001 - never emit private URLs or raw exception messages
                reason, code = _failure(exc, stage)
                report[phase] = reason
                if phase == "traffic" and reason == "timeout":
                    # A session renewal can time out before the second read.
                    # Report only a fixed stage, never the URL or exception.
                    transport = getattr(self._client, "_transport", None)
                    if stage == "login":
                        report["traffic_timeout_stage"] = "login"
                    elif isinstance(transport, _LocalTransport):
                        report["traffic_timeout_stage"] = transport.stage
                if type(code) is int and -(2**31) <= code < 2**31:
                    report[phase + "_code"] = code
                failures.append(reason)
                if reason in ("certificate_changed", "unsupported") or (
                    stage == "login" and reason in ("auth_failed", "invalid_response")
                ):
                    self._blocked = True
                if self._blocked or stage == "login" or reason == "auth_failed":
                    self._client = None
                    break
                # Traffic has an independent deadline, even after a timeout
                # or a disconnected performance socket.
            finally:
                report[phase + "_ms"] = round(1000 * (monotonic() - started), 2)
                if report.get("recovery_phase") == phase:
                    report["recovery_ms"] = round(1000 * (monotonic() - renewal), 2)
                    report["recovery"] = report[phase]
        if any(report.get(k + "_code") == -1 for k in phases[1:]):
            # A fresh session also failed. Reconnect at the next normal poll.
            self._client = None
        outcomes = {report[k] for k in phases[1:]}
        if self._blocked or "auth_failed" in failures:
            status = failures[-1]
        elif outcomes == {"ok"}:
            status = "ok"
        elif "ok" in outcomes:
            status = "partial"
        elif failures:
            status = failures[-1]
        else:
            status = "unavailable"
        if status not in ("ok", "partial"):
            self._retry = monotonic() + _RETRY_SECONDS
            # A traffic timeout, server error or invalid table on its own
            # cannot invalidate an authenticated performance session.
            if report["performance"] in ("router_error", "invalid_response") and report[
                "traffic"
            ] in ("router_error", "invalid_response", "skipped"):
                self._client = None
        report["status"] = status
        self._last = dict(report)
        return report


def satellite_report(result):
    """Expose status and timings without satellite identities or credentials."""
    report = {"satellites": result["status"]}
    if "checked" in result:
        report["satellites_checked"] = result["checked"]
    if "performance_timeout_seconds" in result:
        report["performance_timeout_seconds"] = result["performance_timeout_seconds"]
    for field in ("recovery", "recovery_phase", "recovery_ms", "recovery_trigger_code"):
        if field in result:
            report["satellite_" + field] = result[field]
    for phase in ("login", "performance"):
        if phase in result:
            report["satellite_" + phase] = result[phase]
        if phase + "_ms" in result:
            report["satellite_" + phase + "_ms"] = result[phase + "_ms"]
        if phase + "_code" in result:
            report["satellites_code"] = result[phase + "_code"]
    if "login_ms" in result:
        report["satellites_ms"] = round(
            result["login_ms"] + result.get("performance_ms", 0), 2
        )
    return report
