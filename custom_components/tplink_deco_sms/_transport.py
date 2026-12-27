"""SMS adaptation of mthsg/pydeco's SSH and TMP transport.

Source: https://github.com/mthsg/pydeco/blob/1e187b68befbc0dfc8f30b19fa5e229cc91388f9/src/pydeco/transport.py
Copyright (c) 2026 mthsg. MIT license reproduced in LICENSE.pydeco.
Changes: pinning is mandatory, requests are allowlisted, and response size
and timing are bounded. Each session permits a single, narrowly scoped write.
The router's session token is never retained.
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import re
import socket
import struct
import time
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import paramiko

from .const import DEFAULT_PORT as TMP_PORT
from .const import SUPPORTED_PORTS

TMP_LOCAL = ("127.0.0.1", 20002)
TMP_ORIGIN = ("127.0.0.1", 54321)
CRC_PLACEHOLDER = 0x5A6B7C8D
PT_PUSH, PT_RESP, PT_PULL = 2, 5, 4
OP_ALLOC = 0x0001
OP_NEGOTIATE = 0x4001
OP_MODE = 0x40A0
OP_DETECTION = 0x40A3
OP_WAN_STATUS = 0x4099
OP_WAN_INTERNET = 0x400C
OP_OVERVIEW = 0x42CA
OP_BRIEF = 0x4290
OP_DATA = 0x42C0
OP_SIM_STATUS = 0x42C2
OP_CPE = 0x4254
OP_LIST = 0x42CB
OP_SEND = 0x42CC
OP_DELETE_SMS = 0x42CD
OP_MARK_READ = 0x42CE
MAX_MARK_IDS = 128
OP_RESULT = 0x42CF
OP_NODES = 0x400F
OP_CLIENTS = 0x4012
OP_CLIENT_SPEED = 0x4014
OP_NODE_SPEED = 0x422F
OP_RESOURCES = 0x4317
OP_RESOURCE_STATS = 0x431A
# ClientDetailActivity uses seconds for both client priority fields.
PRIORITY_SECONDS = 3600
_NODE_FILTERS = frozenset((OP_NODE_SPEED, OP_RESOURCES))
NODE_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")
_READS = frozenset(
    (
        OP_NEGOTIATE,
        OP_MODE,
        OP_DETECTION,
        OP_WAN_STATUS,
        OP_WAN_INTERNET,
        OP_RESOURCE_STATS,
        OP_OVERVIEW,
        OP_BRIEF,
        OP_DATA,
        OP_CPE,
        OP_SIM_STATUS,
        # Optional settings reads. These GETs never issue a speed test, scan,
        # firmware installation, DHCP edit, reboot or channel change.
        0x4010,
        0x401C,
        0x403B,
        0x40C0,
        0x4208,
        0x4213,
        0x421B,
        0x423D,
        0x4242,
        0x427E,
        0x42E0,
        0x42F0,
        0x4301,
        0x43C2,
        0x4009,
        0x401A,
        0x4219,
        0x4267,
        0x4018,
        0x4265,
        OP_CLIENTS,
        OP_NODES,
        OP_CLIENT_SPEED,
    )
)
_CHANGES = {
    # SMS v1 uses the same params-only envelope as OP_SEND.
    OP_MARK_READ: None,
    OP_DELETE_SMS: None,
    0x4008: "set",
    0x401B: "set",
    0x4263: None,
    0x4266: None,
    0x4017: "block",
    0x4019: "unblock",
    0x4013: "set",
}
_TIMEOUT = 8
_SESSION_SECONDS = 20
# Client lists can be much larger than other replies. Allow one longer
# wait without extending logins, mailbox commands or the timeout on writes.
_CLIENT_WAIT = 15
_CLIENT_REQUEST_SECONDS = 18
_CLIENT_SESSION_SECONDS = 40
_NEGOTIATION_TIMEOUT = 16
_MAX_RESPONSE = 1024 * 1024
_BUSINESS = struct.Struct(">BBHBBHIII")

# Avoid printing arbitrary peer banners and exception text in Home Assistant.
# This dedicated logger is only for our Transport, never for other SSH clients.
_WIRE_LOG = logging.getLogger(__name__ + ".wire")
_WIRE_LOG.propagate = False
_WIRE_LOG.addHandler(logging.NullHandler())


class ConnectionFailure(Exception):
    """Local error code only. Never return the peer's message to the UI."""

    def __init__(self, reason: str = "cannot_connect") -> None:
        self.reason = reason
        super().__init__(reason)


class PinMismatch(Exception):
    """The authenticated session must stop before sending a password."""


class BadFrame(Exception):
    """The router returned an unexpected protocol frame."""


class RouterError(Exception):
    """Numeric router rejection, without raw router payloads."""

    def __init__(self, code: int) -> None:
        super().__init__()
        self.code = code


def _connect(host: str, port: int) -> socket.socket:
    """Distinguish failures before a TCP connection exists."""
    if type(port) is not int or port not in SUPPORTED_PORTS:
        raise ValueError("Unsupported Deco management port")
    try:
        return socket.create_connection((host, port), timeout=_TIMEOUT)
    except ConnectionRefusedError:
        raise ConnectionFailure("tcp_refused") from None
    except TimeoutError:
        raise ConnectionFailure("tcp_timeout") from None
    except PermissionError:
        raise ConnectionFailure("tcp_denied") from None
    except OSError as err:
        if err.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN):
            raise ConnectionFailure("tcp_unreachable") from None
        raise ConnectionFailure("tcp_error") from None


def _negotiate(ssh: paramiko.Transport) -> None:
    """Bound the whole handshake, including the greeting and host key."""
    ssh.set_log_channel(_WIRE_LOG.name)
    ssh.banner_timeout = ssh.auth_timeout = _TIMEOUT
    ssh.handshake_timeout = _NEGOTIATION_TIMEOUT
    try:
        ssh.start_client(timeout=_NEGOTIATION_TIMEOUT)
    except paramiko.ssh_exception.IncompatiblePeer:
        raise ConnectionFailure("ssh_incompatible") from None
    except TimeoutError:
        raise ConnectionFailure("ssh_timeout") from None
    except (OSError, EOFError, paramiko.SSHException) as err:
        if not ssh.remote_version or (
            isinstance(err, paramiko.SSHException)
            and str(err).startswith(
                ("Error reading SSH protocol banner", "Invalid SSH banner")
            )
        ):
            raise ConnectionFailure("ssh_banner") from None
        if isinstance(err, (EOFError, OSError)):
            raise ConnectionFailure("ssh_closed") from None
        raise ConnectionFailure("ssh_negotiation") from None
    # Paramiko can return normally on timeout before a host key is available.
    if not ssh.initial_kex_done:
        raise ConnectionFailure("ssh_timeout" if ssh.remote_version else "ssh_banner")
    if not ssh.is_active():
        raise ConnectionFailure("ssh_closed")


@contextmanager
def _ssh(host: str, port: int = TMP_PORT) -> Iterator[paramiko.Transport]:
    """Close TCP and SSH even if host verification or authentication fails."""
    with _connect(host, port) as sock, paramiko.Transport(sock) as ssh:
        _negotiate(ssh)
        yield ssh


def _digest(ssh: paramiko.Transport) -> str:
    try:
        return hashlib.sha256(ssh.get_remote_server_key().asbytes()).hexdigest()
    except (EOFError, OSError, paramiko.SSHException):
        raise ConnectionFailure("ssh_key") from None


def read_key(host: str, port: int = TMP_PORT) -> str:
    """Get the host key without sending any credentials."""
    with _ssh(host, port) as ssh:
        return _digest(ssh)


@contextmanager
def session(
    host: str, email: str, password: str, pin: str, port: int = TMP_PORT
) -> Iterator[DecoTransport]:
    """Verify the key in this session before the single password attempt."""
    with _ssh(host, port) as ssh:
        if _digest(ssh) != pin:
            raise PinMismatch
        # The official app derives its SSH username from the owner's TP-Link ID.
        username = hashlib.sha1(email.encode(), usedforsecurity=False).hexdigest()
        ssh.auth_password(username, password, fallback=False)
        if not ssh.is_authenticated():
            raise paramiko.AuthenticationException()
        try:
            tunnel = ssh.open_channel(
                "direct-tcpip", TMP_LOCAL, TMP_ORIGIN, timeout=_TIMEOUT
            )
        except (OSError, EOFError, paramiko.SSHException):
            raise ConnectionFailure("tmp_tunnel") from None
        with tunnel as channel:
            client = DecoTransport(channel)
            client.local_ip = ssh.sock.getsockname()[0]
            try:
                client.allocate()
            except (OSError, EOFError, paramiko.SSHException):
                raise ConnectionFailure("tmp_session") from None
            yield client


class DecoTransport:
    """Serialize fixed reads and at most one change in an authenticated session."""

    def __init__(self, channel: paramiko.Channel) -> None:
        self._chan = channel
        self.local_ip = None
        self._seq = 1
        self._txid = 0
        self._started = time.monotonic()
        self._deadline = self._started + _SESSION_SECONDS
        self._client_deadline = None
        self._submitted = False

    def _budget(self) -> None:
        deadline, timeout = self._deadline, _TIMEOUT
        if self._client_deadline is not None:
            deadline = min(deadline, self._client_deadline)
            timeout = _CLIENT_WAIT
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        self._chan.settimeout(min(timeout, remaining))

    @staticmethod
    def _tmp5(payload: bytes, seq: int) -> bytes:
        base = struct.pack(">BBBBHBBI", 1, 1, 5, 0, len(payload), 0, 0, seq)
        crc = zlib.crc32(base + struct.pack(">I", CRC_PLACEHOLDER) + payload)
        return base + struct.pack(">I", crc) + payload

    @staticmethod
    def _biz(opcode: int, ptype: int, body: bytes, txid: int, offset: int) -> bytes:
        return (
            _BUSINESS.pack(
                1, 2, opcode, ptype, 0, txid, zlib.crc32(body), len(body), offset
            )
            + body
        )

    def _send(
        self, opcode: int, kind: int, body: bytes, txid: int, offset: int = 0
    ) -> None:
        self._budget()
        frame = self._biz(opcode, kind, body, txid, offset)
        self._chan.sendall(self._tmp5(frame, self._seq))
        self._seq += 1

    def _recvn(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            self._budget()
            chunk = self._chan.recv(n - len(buf))
            if not chunk:
                raise EOFError
            buf.extend(chunk)
        return bytes(buf)

    def _read_tmp5(self) -> bytes:
        """Handle keep-alives and stray connection ACKs before a data packet."""
        while True:
            typ = self._recvn(4)[2]
            if typ == 4:
                self._budget()
                self._chan.sendall(bytes((1, 1, 4, 0)))
            elif typ == 5:
                length = struct.unpack_from(">H", self._recvn(12))[0]
                if length < _BUSINESS.size:
                    raise BadFrame
                return self._recvn(length)
            elif typ != 2:
                raise BadFrame

    def allocate(self) -> None:
        self._request(OP_ALLOC)

    def _request(self, opcode: int, params: dict | None = None) -> bytes:
        """Only the fixed request types can reach the gateway."""
        txid = self._txid
        self._txid = (txid + 1) & 0xFFFF
        if opcode == OP_ALLOC:
            body = b""
        elif (
            opcode in _READS
            or opcode in _NODE_FILTERS
            or opcode in _CHANGES
            or opcode in (OP_LIST, OP_RESULT, OP_SEND)
        ):
            payload: dict[str, Any] = {"config_version": int(time.time() * 1000)}
            if opcode == OP_NEGOTIATE:
                payload["params"] = {"role": "owner"}
            elif opcode == 0x4265:
                payload["params"] = {"scan_type": ["network_quality"]}
            elif opcode in _NODE_FILTERS:
                # Both reads accept only the node IDs from DEVICE_LIST_GET.
                rows = params.get("device_list") if isinstance(params, dict) else None
                if (
                    not isinstance(rows, list)
                    or not 1 <= len(rows) <= 64
                    or set(params) != {"device_list"}
                    or any(
                        not isinstance(item, dict)
                        or set(item) != {"device_id"}
                        or not isinstance(item["device_id"], str)
                        or not NODE_ID.fullmatch(item["device_id"])
                        for item in rows
                    )
                    or len({item["device_id"] for item in rows}) != len(rows)
                ):
                    raise ValueError("Invalid node selection")
                payload["params"] = params
            elif opcode in _CHANGES:
                if self._submitted or not isinstance(params, dict):
                    raise ValueError("Invalid or duplicate change")
                self._submitted = True
                if _CHANGES[opcode]:
                    payload["operation"] = _CHANGES[opcode]
                if params:
                    payload["params"] = params
            elif opcode in (OP_LIST, OP_RESULT, OP_SEND):
                if not params:
                    raise ValueError("Missing SMS parameters")
                if opcode == OP_SEND:
                    if self._submitted:
                        raise ValueError("SMS already submitted")
                    self._submitted = True
                # SmsBoxBean starts with -1. Keep this sentinel internal so
                # public cursors are still restricted to non-negative IDs.
                if (
                    opcode == OP_LIST
                    and "start_id" not in params
                    and "from_id" not in params
                ):
                    params = {**params, "start_id": -1}
                payload["params"] = params
            body = json.dumps(payload, separators=(",", ":")).encode()
        else:
            raise ValueError("Unsupported read")
        limit = {OP_LIST: 65536, OP_SEND: 4096, OP_RESULT: 4096}.get(
            opcode, _MAX_RESPONSE
        )
        self._send(opcode, PT_PUSH, body, txid)
        data = bytearray()
        while True:
            packet = self._read_tmp5()
            _, _, reply, kind, err, incoming, _, total, _ = _BUSINESS.unpack_from(
                packet
            )
            if incoming != txid:
                # The Deco can also send unrelated asynchronous notifications.
                continue
            if reply != opcode:
                raise BadFrame
            if err:
                raise RouterError(err)
            if kind != PT_RESP or total > limit:
                raise BadFrame
            part = packet[_BUSINESS.size :]
            data.extend(part)
            if len(data) > limit or (total and len(data) > total):
                raise BadFrame
            if total == 0 or len(data) == total:
                return bytes(data)
            # An ambiguous write response must never produce a second OP_SEND.
            if not part or opcode == OP_SEND or opcode in _CHANGES:
                raise BadFrame
            self._send(opcode, PT_PULL, b"", txid, len(data))

    def read(self, opcode: int, params: dict | None = None) -> dict | None:
        """Allow only diagnostic and mailbox reads with their declared fields."""
        if opcode == OP_CLIENTS and params is None:
            now = time.monotonic()
            if now >= self._deadline:
                raise TimeoutError
            # Fixed relative to session start. Repeated reads, ACKs and pull
            # frames cannot continually renew the session or request budget.
            self._deadline = self._started + _CLIENT_SESSION_SECONDS
            self._client_deadline = now + _CLIENT_REQUEST_SECONDS
            try:
                return self._decode(self._request(opcode))
            finally:
                self._client_deadline = None
        if opcode in _NODE_FILTERS:
            return self._decode(self._request(opcode, params))
        if opcode in _READS and params is None:
            doc = self._decode(self._request(opcode))
            if opcode == OP_SIM_STATUS and doc is not None:
                # The SIM settings response can include private fields.
                return {
                    key: doc[key]
                    for key in (
                        "sim_status",
                        "pin_lock",
                        "auto_unlock",
                        "remaining_unlock_trial",
                    )
                    if key in doc
                }
            return doc
        if (
            opcode == OP_LIST
            and isinstance(params, dict)
            and set(params) <= {"box", "amount", "start_id", "from_id"}
            and params.get("box") in ("inbox", "outbox")
            and type(params.get("amount")) is int
            and 1 <= params["amount"] <= 8
            and not ("start_id" in params and "from_id" in params)
            and all(
                type(params[k]) is int and 0 <= params[k] <= 0x7FFFFFFF
                for k in ("start_id", "from_id")
                if k in params
            )
        ):
            return self._decode(self._request(opcode, params))
        if (
            opcode == OP_RESULT
            and isinstance(params, dict)
            and set(params) == {"id"}
            and type(params["id"]) is int
            and 0 <= params["id"] <= 0x7FFFFFFF
        ):
            return self._decode(self._request(opcode, params))
        raise ValueError("Unsupported read")

    def change(self, opcode, params):
        """One typed operation per verified session. No raw action is exposed to HA."""
        if opcode not in _CHANGES or not isinstance(params, dict):
            raise ValueError("Unsupported change")
        if opcode in (OP_MARK_READ, OP_DELETE_SMS):
            deleting = opcode == OP_DELETE_SMS
            key = "delete_messages" if deleting else "mark_read_messages"
            ids = params.get(key)
            if (
                set(params) != ({key, "box"} if deleting else {key})
                or (deleting and params["box"] not in ("inbox", "outbox"))
                or not isinstance(ids, list)
                or not 1 <= len(ids) <= (1 if deleting else MAX_MARK_IDS)
                or any(type(i) is not int or not 0 <= i <= 0x7FFFFFFF for i in ids)
                or len(set(ids)) != len(ids)
            ):
                raise ValueError("Invalid SMS selection")
        elif opcode == 0x4008:
            if (
                len(params) != 1
                or next(iter(params))
                not in (
                    "band2_4",
                    "band5",
                    "band5_1",
                    "band5_2",
                    "band6",
                    "band6_1",
                    "band6_2",
                )
                or next(iter(params.values()))
                not in ({"guest": {"enable": True}}, {"guest": {"enable": False}})
            ):
                raise ValueError("Invalid guest network change")
            if type(next(iter(params.values()))["guest"]["enable"]) is not bool:
                raise ValueError("Invalid guest toggle")
        elif opcode == 0x401B:
            if type(params.get("enable")) is not bool or not set(params) <= {
                "enable",
                "enable_night_mode",
                "led_individual_control",
                "schedule",
                "time_begin",
                "time_end",
            }:
                raise ValueError("Invalid LED change")
            for key, value in params.items():
                if key in ("time_begin", "time_end"):
                    if type(value) is not int or not 0 <= value < 1440:
                        raise ValueError("Invalid LED time")
                elif type(value) is not bool:
                    raise ValueError("Invalid LED flag")
        elif opcode == 0x4263 and params != {"scan_type": ["network_quality"]}:
            raise ValueError("Invalid scan")
        elif opcode == 0x4266 and params:
            raise ValueError("Invalid optimisation")
        elif opcode in (0x4017, 0x4019, 0x4013):
            if (
                set(params) != {"client_list"}
                or not isinstance(params["client_list"], list)
                or len(params["client_list"]) != 1
            ):
                raise ValueError("Choose one client")
            item = params["client_list"][0]
            if opcode == 0x4019:
                mac = item
            else:
                required = {"mac", "name", "client_type"}
                if opcode == 0x4013:
                    required.update(("enable_priority", "time_period", "remain_time"))
                allowed = required | ({"space_id"} if opcode == 0x4013 else set())
                if (
                    not isinstance(item, dict)
                    or not required <= set(item) <= allowed
                    or not isinstance(item["name"], str)
                    or not isinstance(item["client_type"], str)
                    or type(item.get("space_id", 0)) not in (str, int)
                ):
                    raise ValueError("Invalid client operation")
                if opcode == 0x4013:
                    priority = item["enable_priority"]
                    if (
                        type(priority) is not bool
                        or type(item["time_period"]) is not int
                        or type(item["remain_time"]) is not int
                        or item["time_period"] != item["remain_time"]
                        or item["time_period"] != (PRIORITY_SECONDS if priority else -1)
                    ):
                        raise ValueError("Invalid client priority")
                mac = item["mac"]
            if not isinstance(mac, str) or not re.fullmatch(
                r"(?:[a-fA-F0-9]{2}[:-]){5}[a-fA-F0-9]{2}", mac
            ):
                raise ValueError("Invalid client")
        raw = self._request(opcode, params)
        result = self._decode(
            raw, allow_boolean=opcode in (OP_MARK_READ, OP_DELETE_SMS)
        )
        if result is None:
            raise BadFrame

    def submit_sms(self, params: dict) -> dict | None:
        """Make exactly one submission. Use read(OP_RESULT, ...) for status."""
        if (
            set(params) != {"to", "content", "time"}
            or type(params["time"]) is not int
            or not isinstance(params["to"], str)
            or not 3 <= len(params["to"]) <= 16
            or not isinstance(params["content"], str)
            or not 1 <= len(params["content"]) <= 1024
        ):
            raise ValueError("Invalid SMS parameters")
        return self._decode(self._request(OP_SEND, params))

    @staticmethod
    def _decode(raw: bytes, *, allow_boolean: bool = False) -> dict | None:
        """Return a parsed object or None for a malformed module response."""
        try:
            doc = json.loads(raw)
        except (UnicodeError, ValueError, RecursionError):
            return None
        if not isinstance(doc, dict):
            return None
        err = doc.get("error_code", 0)
        if type(err) is not int or not -(2**31) <= err < 2**31:
            return None
        if err:
            raise RouterError(err)
        result = doc.get("result", doc)
        # SmsMarkParams and SmsDeleteParams have Boolean results in Deco 3.8.
        # Always verify the mailbox itself after a positive acknowledgement.
        if allow_boolean and result is True:
            return {}
        return result if isinstance(result, dict) else None
