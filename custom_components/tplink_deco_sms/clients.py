"""One-device changes based on a fresh, admin-requested router listing."""

from __future__ import annotations

import base64
import ipaddress
import re
import secrets

from . import _transport as tmp
from . import api

_GET, _BLOCKED, _QOS = 0x4012, 0x4018, 0x4219
_MAC = re.compile(r"(?:[a-fA-F0-9]{2}[:-]){5}[a-fA-F0-9]{2}")
_RADIOS = (
    "band2_4",
    "band5",
    "band5_1",
    "band5_2",
    "band6",
    "band6_1",
    "band6_2",
    "wireless",
)


def _list(client, op):
    doc = client.read(op)
    rows = doc.get("client_list") if isinstance(doc, dict) else None
    if (
        not isinstance(rows, list)
        or len(rows) > 1024
        or doc.get("more", False) is not False
        or any(api._integer(doc[k]) != len(rows) for k in ("sum", "total") if k in doc)
    ):
        raise api.ProtocolError
    return rows


def _check(client):
    rows = client.read(tmp.OP_NEGOTIATE)
    api._components(rows)
    restricted = {
        r.get("id")
        for r in rows["component_list"]
        if isinstance(r, dict)
        and isinstance(r.get("id"), str)
        and api._integer(r.get("lock", 0)) != 0
    }
    if restricted.intersection(
        {
            "client",
            "client_list",
            "blocked_list",
            "blacklist",
            "access_control",
            "wifi_access_control",
        }
    ):
        raise api.ProtocolError
    return not restricted.intersection({"qos", "bandwidth", "avira_bandwidth"})


def _identity(item):
    if not isinstance(item, dict):
        return None
    mac = item.get("mac")
    if (
        not isinstance(mac, str)
        or not _MAC.fullmatch(mac)
        or int(mac[:2], 16) & 1
        or mac.replace("-", ":") == "00:00:00:00:00:00"
    ):
        return None
    return mac.replace("-", ":").upper()


def _name(row):
    try:
        display = api._text(row.get("name"))
    except api.ProtocolError:
        return None
    return (
        display
        if display and display.isprintable() and len(display.encode()) <= 96
        else None
    )


def _eligible(row, local, host):
    """Only allow normal, currently connected wireless clients with an identifiable address."""
    if row.get("online", True) is not True:
        return False
    # Newer models expose a list under linked_device_info, older ones a
    # single connection_type. Reject contradictory or mixed wired reports.
    linked = row.get("linked_device_info", {})
    if not isinstance(linked, dict):
        return False
    radios = []
    for source in (row, linked):
        if "connection_type" in source:
            links = source["connection_type"]
            links = links if isinstance(links, list) else [links]
            if not links or not all(link in _RADIOS for link in links):
                return False
            radios.extend(links)
    if not radios:
        return False
    infra = ("deco", "router", "ap", "access_point", "gateway", "switch", "extender")
    if (
        any(
            str(row.get(k, "")).lower() in infra for k in ("device_type", "client_type")
        )
        or "master" in row
    ):
        return False
    try:
        address = api.validate_host(str(ipaddress.IPv4Address(str(row.get("ip")))))
    except ValueError:
        return False
    return bool(local and address not in (local, host) and _name(row))


def _priority(client):
    doc = client.read(_QOS)
    return bool(
        doc and doc.get("has_set_bandwidth") is True and doc.get("enable") is not False
    )


def listing(host, email, password, fingerprint, *, port):
    """Keep the one-time reference mapping in memory, never in HA states or traces."""
    choices, lookup = [], {}
    with api._connection(host, email, password, fingerprint, port) as client:
        supports_qos = _check(client)
        try:
            supports_qos = supports_qos and _priority(client)
        except tmp.RouterError:
            supports_qos = False
        for op in (_BLOCKED, _GET):
            try:
                rows = _list(client, op)
            except (api.ProtocolError, tmp.RouterError):
                continue
            for row in rows:
                mac = _identity(row)
                blocked = op == _BLOCKED
                if not mac or (
                    not blocked and not _eligible(row, client.local_ip, host)
                ):
                    continue
                token = secrets.token_urlsafe(16)
                name = _name(row)
                flag = row.get("enable_priority")
                state = (
                    flag
                    if supports_qos and type(flag) is bool and not blocked
                    else None
                )
                lookup[token] = (mac, name, blocked, state)
                choices.append(
                    {
                        "ref": token,
                        "name": name or "Client",
                        "suffix": mac[-5:],
                        "blocked": blocked,
                        "priority": state,
                    }
                )
    return choices, lookup


def set_access(host, email, password, fingerprint, client_id, enabled, *, port):
    """Resolve an opaque watchlist ID against fresh data in the write session."""
    if (
        not isinstance(client_id, str)
        or not re.fullmatch(r"[a-f0-9]{24}", client_id)
        or type(enabled) is not bool
    ):
        raise ValueError("Invalid access switch target")
    return apply(
        host,
        email,
        password,
        fingerprint,
        "unblock" if enabled else "block",
        None,
        port=port,
        switch_id=client_id,
    )


def _resolve_access(client, switch_id, enabled, host):
    """Match exactly one MAC. Never turn a truncated list into a permission."""
    from .native import client_id

    blocked = _list(client, _BLOCKED)
    selected = []
    seen = set()
    for row in blocked:
        mac = _identity(row)
        if not mac or mac in seen:
            raise api.ProtocolError
        seen.add(mac)
        if client_id(mac) == switch_id:
            selected.append(row)
    if not selected:
        selected = [
            row
            for row in _list(client, _GET)
            if (mac := _identity(row)) and client_id(mac) == switch_id
        ]
    if len(selected) != 1:
        raise api.ProtocolError
    row = selected[0]
    mac = _identity(row)
    is_blocked = mac in seen
    if not is_blocked and not _eligible(row, client.local_ip, host):
        raise api.ProtocolError
    if (not is_blocked) == enabled:
        return None
    return mac, _name(row), is_blocked, None


def apply(host, email, password, fingerprint, command, target, *, port, switch_id=None):
    """Resolve the same client again immediately before the single change."""
    is_priority = command in ("prioritize", "unprioritize")
    if command not in ("prioritize", "unprioritize", "block", "unblock"):
        raise ValueError
    if switch_id is None:
        mac, name, blocked, priority = target
        if blocked != (command == "unblock") or (is_priority and priority is None):
            raise ValueError
    elif is_priority or target is not None:
        raise ValueError
    attempted = acknowledged = False
    try:
        with api._connection(host, email, password, fingerprint, port) as client:
            qos = _check(client)
            if switch_id is not None:
                target = _resolve_access(client, switch_id, command == "unblock", host)
                if target is None:
                    return {"status": "unchanged"}
                mac, name, blocked, priority = target
            matches = [
                r
                for r in _list(client, _BLOCKED if blocked else _GET)
                if _identity(r) == mac
            ]
            if len(matches) != 1 or _name(matches[0]) != name:
                raise api.ProtocolError
            row = matches[0]
            if blocked:
                op, payload = 0x4019, row["mac"]
            else:
                if not _eligible(row, client.local_ip, host):
                    raise api.ProtocolError
                kind = row.get("client_type", "other")
                if not isinstance(kind, str) or not re.fullmatch(
                    r"[a-zA-Z0-9_-]{1,48}", kind
                ):
                    raise api.ProtocolError
                payload = {
                    "mac": row["mac"],
                    "name": base64.b64encode(name.encode()).decode(),
                    "client_type": kind,
                }
                op = 0x4017
                if is_priority:
                    if (
                        not qos
                        or not _priority(client)
                        or row.get("enable_priority") is not priority
                    ):
                        raise api.ProtocolError
                    desired = command == "prioritize"
                    if desired == priority:
                        return {"status": "unchanged"}
                    op = 0x4013
                    payload.update(
                        enable_priority=desired,
                        time_period=tmp.PRIORITY_SECONDS if desired else -1,
                        remain_time=tmp.PRIORITY_SECONDS if desired else -1,
                    )
                    if type(row.get("space_id")) in (str, int):
                        payload["space_id"] = row["space_id"]
            attempted = True
            client.change(op, {"client_list": [payload]})
            acknowledged = True
            if is_priority:
                updated = [r for r in _list(client, _GET) if _identity(r) == mac]
                ok = len(updated) == 1 and updated[0].get("enable_priority") is desired
                # Some firmware reports only a flag. A reported duration must
                # agree with one hour. Never retry a conflicting readback.
                if ok and desired and "time_period" in updated[0]:
                    ok = api._integer(updated[0]["time_period"]) == tmp.PRIORITY_SECONDS
            else:
                after = [_identity(r) for r in _list(client, _BLOCKED)]
                ok = (
                    None not in after
                    and len(set(after)) == len(after)
                    and (mac in after) is (command == "block")
                )
            return {"status": "verified" if ok else "unknown"}
    except api.RouterRejected:
        if not acknowledged:
            raise
    except (api.ProtocolError, api.CannotConnect):
        if not attempted:
            raise
    return {"status": "unknown"}
