"""Synchronous Deco mobile diagnostics and opt-in SMS. Run in an executor."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import logging
import math
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import paramiko

from . import _transport as tmp
from . import cellular

_LAN = tuple(
    ipaddress.ip_network(cidr)
    for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
_COMPONENTS = frozenset(
    (
        "sms",
        "mobile_cpe",
        "cellular_data",
        "hy_sms",
        "hy_mobile_cpe",
        "hy_cellular_data",
        "internet_backup",
        "wireless",
        "operation_mode",
        "wan",
        "cellular_wan_internet",
        "pin",
        "dsl_lte_backup",
        "hy_pin",
        "offline_detection",
        "device",
        "device_list",
        "client",
        "client_list",
        "device_resource_info",
        "device_resource",
        "ga",
        "device_list_speed",
        "client_list_speed",
        "client_speed",
        "led",
        "auto_led",
        "led_control",
        "qos",
        "bandwidth",
        "avira_bandwidth",
        "avira_antivirus",
        "antivirus",
        "avira_scan",
        "network_optimization",
        "blacklist",
        "blocked_list",
        "access_control",
        "wifi_access_control",
        "11r",
        "fast_roaming",
        "beamforming",
        "wifi_schedule",
        "bandwidth_switch",
        "ip_reservation",
        "client_lease",
        "dhcp",
        "fixed_wan_port",
        "speed_test",
        "firmware",
        "firmware_auto",
        "reboot_schedule",
        "security",
    )
)
_MODES = (
    "router",
    "ap",
    "3g4g_router",
    "dsl_modem",
    "lte",
    "mobile_5g",
    "mobile_bridge",
    "repeater",
)
_BACKUP_TYPES = ("lte", "mobile_5g")
_WAN_STATES = ("disabled", "enabled", "offline", "stand_by")
_SIM = ("ready", "no_sim", "pin_lock", "pin_verified", "puk_lock", "blocked", "unknown")
_NETWORK = (
    "gsm",
    "wcdma",
    "lte",
    "lte_plus",
    "nr",
    "none",
    "2g",
    "3g",
    "4g",
    "4g+",
    "5g",
)


CannotConnect = tmp.ConnectionFailure
_LOGGER = logging.getLogger(__name__)


class InvalidAuth(Exception):
    """The Deco rejected the TP-Link owner credentials."""


class HostKeyChanged(Exception):
    """The SSH key differs from the previously confirmed fingerprint."""


class ProtocolError(Exception):
    """The response does not match the advertised Deco protocol."""


class UnsupportedSMS(ProtocolError):
    """The ordinary, unlocked SMS v1 mailbox is unavailable."""


class RouterRejected(ProtocolError):
    """The Deco returned a definite rejection before any status polling."""

    def __init__(self, code: int) -> None:
        super().__init__()
        self.code = code


def validate_host(value: str) -> str:
    """Return a canonical RFC 1918 IPv4 address, never a URL or DNS name."""
    if isinstance(value, str):
        try:
            address = ipaddress.IPv4Address(value.strip())
        except ipaddress.AddressValueError:
            pass
        else:
            if any(address in network for network in _LAN):
                return str(address)
    raise ValueError("A private IPv4 address is required")


def fingerprint(host: str, port: int = tmp.TMP_PORT) -> str:
    """Obtain the key shown in the confirmation step, without logging in."""
    try:
        return tmp.read_key(validate_host(host), port)
    except CannotConnect:
        raise
    except Exception as err:  # noqa: BLE001 - shield setup from third-party error data
        _LOGGER.warning("Local key check failed (%s)", type(err).__name__)
        raise CannotConnect("ssh_client") from None


def _integer(value: Any, maximum: int = 2**31 - 1) -> int | None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,10}", value):
        value = int(value)
    return value if type(value) is int and 0 <= value <= maximum else None


def _label(value: Any, choices: tuple[str, ...]) -> str | None:
    if isinstance(value, str) and value.lower() in choices:
        return value.lower()
    return None


def _carrier(value: Any) -> str | None:
    """Keep only an operator display name, never a numeric subscriber identifier."""
    if isinstance(value, dict):
        value = value.get("alpha_short")
    if not isinstance(value, str) or not 1 <= len(value) <= 48:
        return None
    if not any(ch.isalpha() for ch in value) or re.search(r"\d{6}", value):
        return None
    if all(ch.isalnum() or ch in " .'+_&()-" for ch in value):
        return value.strip()
    return None


def _feature_list(records: list, *, backup: bool = False) -> dict:
    """Parse only known names. Never retain device metadata or group credentials."""
    selected = {}
    has_valid_id = False
    for item in records:
        name = item.get("id") if isinstance(item, dict) else None
        if not isinstance(name, str) or not name:
            continue
        has_valid_id = True
        if name not in _COMPONENTS:
            continue
        version = _integer(item.get("ver_code"), 65535)
        lock = 0 if item.get("lock") is None else _integer(item.get("lock"))
        if name in selected:
            previous = selected[name]
            # Multiple versions of the working-mode GET can be listed.
            # Don't resolve any ambiguous SMS permissions in favor of a write.
            if (
                name == "operation_mode"
                and previous["lock"] == lock == 0
                and previous["version"]
                and version
            ):
                selected[name]["version"] = max(previous["version"], version)
            else:
                selected[name] = {"version": None, "lock": None}
            continue
        feature = {"version": version, "lock": lock}
        # BackupBean checks membership by ID. With no global SMS v2 the
        # Android app presents the original Inbox/Sent interface.
        if (
            backup
            and "ver_code" not in item
            and name
            in (
                "sms",
                "mobile_cpe",
                "cellular_data",
                "pin",
                "cellular_wan_internet",
                "offline_detection",
            )
        ):
            feature["id_only"] = True
        selected[name] = feature
    if not has_valid_id:
        raise ProtocolError
    return selected


def _components(response: dict | None) -> dict:
    records = response.get("component_list") if isinstance(response, dict) else None
    if not isinstance(records, list) or not records:
        raise ProtocolError
    return _feature_list(records)


def _readable(feature: dict | None) -> bool:
    return bool(
        feature
        and feature.get("lock") == 0
        and (feature.get("version") or feature.get("id_only"))
    )


def _needs_mode(primary: dict) -> bool:
    """Read the normal working-mode GET on gateways with cellular support."""
    if "sms" in primary and "mobile_cpe" in primary:
        return False
    if "operation_mode" in primary:
        return _readable(primary["operation_mode"])
    # On a cellular gateway with missing metadata, permit a mode read only.
    # The cellular usage feature alone never grants SMS or modem access.
    return _readable(primary.get("cellular_data")) and not any(
        k in primary for k in ("sms", "mobile_cpe", "hy_sms", "hy_mobile_cpe")
    )


def _parse_backup(reply: dict | None) -> dict:
    """Match the current mode to one enabled cellular profile, as the app does."""
    info = {"status": "invalid_response", "components": {}, "used": []}
    if not isinstance(reply, dict):
        return info
    mode = _label(reply.get("mode"), _MODES)
    if mode is None:
        return info
    info["mode"] = mode
    profiles = reply.get("backup_list")
    if profiles is None:
        info["status"] = "no_list"
        return info
    if not isinstance(profiles, list):
        return info
    matches = [
        p
        for p in profiles
        if isinstance(p, dict)
        and _label(p.get("mode"), _MODES) == mode
        and _label(p.get("type"), _BACKUP_TYPES) is not None
    ]
    if not matches:
        info["status"] = "no_profile"
        return info
    if len(matches) != 1:
        info["status"] = "ambiguous"
        return info
    profile = matches[0]
    info["type"] = _label(profile["type"], _BACKUP_TYPES)
    enabled = profile.get("enable")
    if type(enabled) is not bool:
        return info
    info["enabled"] = enabled
    if not enabled:
        info["status"] = "disabled"
        return info
    rows = profile.get("backup_component_list")
    if rows is None or rows == []:
        info["status"] = "no_components"
        return info
    if not isinstance(rows, list):
        return info
    info["component_count"] = len(rows)
    try:
        info["components"] = _feature_list(rows, backup=True)
    except ProtocolError:
        return info
    info["status"] = "ok" if info["components"] else "no_components"
    return info


def _discover_backup(client: tmp.DecoTransport, features: dict) -> dict:
    """Supplement missing features, never override a lock or version."""
    info = _parse_backup(client.read(tmp.OP_MODE))
    for name in (
        "sms",
        "mobile_cpe",
        "cellular_data",
        "cellular_wan_internet",
        "pin",
        "offline_detection",
    ):
        if name not in features and name in info["components"]:
            features[name] = info["components"][name]
            info["used"].append(name)
    return info


def _mailbox_features(client: tmp.DecoTransport) -> dict:
    """Resolve permissions afresh in the same session as each mailbox action."""
    features = _components(client.read(tmp.OP_NEGOTIATE))
    if "sms" not in features and _needs_mode(features):
        _discover_backup(client, features)
    _check_sms(features)
    return features


def _modem(response: dict) -> dict:
    return {
        "sim_status": _label(response.get("sim_status"), _SIM),
        "network_type": _label(response.get("network_type"), _NETWORK),
        "operator": _carrier(response.get("operator")),
        "signal_strength": _integer(response.get("signal_strength"), 100),
        "signal_strength_lte": _integer(response.get("signal_strength_lte"), 100),
        "roaming_status": response.get("roaming_status")
        if type(response.get("roaming_status")) is bool
        else None,
        "data_roaming": response.get("data_roaming")
        if type(response.get("data_roaming")) is bool
        else None,
    }


def _usage(response: dict) -> bool | None:
    """Presence is distinct from a zero reading."""
    if "data_usage" not in response:
        if any(
            key in response
            for key in (
                "date_start",
                "data_allowance",
                "limit_mode",
                "downlink_rate",
                "uplink_rate",
            )
        ):
            return False
        return None
    value = response["data_usage"]
    if value is None:
        return False
    if type(value) not in (int, float, str):
        return None
    try:
        numeric = float(value)
    except (ValueError, OverflowError):
        return None
    return True if math.isfinite(numeric) and numeric >= 0 else None


def _kib(value):
    """The Deco app converts KiB to MiB/GiB using 1024-based divisors."""
    if type(value) not in (int, float, str):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and 0 <= number < 2**53 else None


_READS = (
    ("sms", tmp.OP_OVERVIEW, "sms_status"),
    ("mobile_cpe", tmp.OP_BRIEF, "modem_status"),
    ("cellular_data", tmp.OP_DATA, "data_status"),
)
_INTERRUPTED = (OSError, EOFError, tmp.BadFrame, paramiko.SSHException)


def _read_feature(client, result, name, op, status):
    feature = result["components"].get(name)
    if not feature:
        result[status] = "not_advertised"
        return
    if not feature["version"] and not feature.get("id_only"):
        result[status] = "unknown_version"
        return
    if not _readable(feature):
        result[status] = "locked"
        return
    try:
        response = client.read(op)
    except tmp.RouterError as err:
        result["error_codes"][name] = err.code
        result[status] = "router_error"
        return
    result[status] = "invalid_response"
    if not isinstance(response, dict) or not response:
        return
    if name == "sms":
        values = {"unread_messages": _integer(response.get("unread_messages"))}
    elif name == "mobile_cpe":
        values = {**_modem(response), **cellular.radio(response)}
    else:
        values = {
            "data_usage_available": _usage(response),
            "data_usage": _kib(response.get("data_usage")),
            "data_allowance": _kib(response.get("data_allowance")),
            "uplink_rate": _integer(response.get("uplink_rate")),
            "downlink_rate": _integer(response.get("downlink_rate")),
            **cellular.data_settings(response),
        }
        cellular.allowance(values)
    if any(value is not None for value in values.values()):
        result.update(values)
        result[status] = "ok"


def _snapshot(client: tmp.DecoTransport) -> dict[str, Any]:
    negotiation = client.read(tmp.OP_NEGOTIATE)
    features = _components(negotiation)
    result: dict[str, Any] = {
        "components": features,
        "primary_component_count": len(negotiation["component_list"]),
        "operation_mode": _label(negotiation.get("operation_mode"), _MODES),
        "error_codes": {},
        "unread_messages": None,
        "data_usage_available": None,
        **_modem({}),
    }
    # Read working sensors before optional backup queries so a failed mode
    # read cannot erase successful cellular usage, allowance or transfer rates.
    for name, op, status in _READS:
        _read_feature(client, result, name, op, status)
    if not _needs_mode(features):
        return result
    try:
        backup = _discover_backup(client, features)
    except tmp.RouterError as err:
        result["error_codes"]["operation_mode"] = err.code
        result["backup_status"] = "router_error"
        return result
    except _INTERRUPTED:
        result["backup_status"] = "connection_error"
        result["_interrupted"] = True
        return result
    result["backup"] = backup
    result["backup_status"] = backup["status"]
    if "mode" in backup:
        result["operation_mode"] = backup["mode"]
    if "enabled" in backup:
        result["cellular_backup_enabled"] = backup["enabled"]
    for name, op, status in _READS:
        if name in backup["used"]:
            try:
                _read_feature(client, result, name, op, status)
            except _INTERRUPTED:
                result[status] = "connection_error"
                result["_interrupted"] = True
                break
    return result


def _wan_link(client, result):
    """Router-mode WAN GET. The v1 app's WanInternetStatusResult is not a route."""
    feature = result["components"].get("wan")
    if "wan" in result["components"] and not _readable(feature):
        result["wan_read"] = result["wan_link_read"] = "locked"
        return
    try:
        response = client.read(tmp.OP_WAN_INTERNET)
    except tmp.RouterError as err:
        result["error_codes"]["wan_link"] = err.code
        result["wan_read"] = result["wan_link_read"] = "router_error"
        return
    except (*_INTERRUPTED, CannotConnect):
        result["wan_read"] = result["wan_link_read"] = "connection_error"
        return
    values = {}
    if isinstance(response, dict):
        link = _label(response.get("link_status"), ("plugged", "unplugged"))
        if link:
            values["wan_link_status"] = link
        for family in ("ipv4", "ipv6"):
            part = response.get(family)
            if not isinstance(part, dict):
                continue
            state = _label(part.get("inet_status"), ("online", "offline"))
            # A stale "online" during PPP disconnect or a new connection
            # cannot establish that a wired path is currently working.
            if (
                state == "online"
                and "dial_status" in part
                and _label(part["dial_status"], ("connected",)) is None
            ):
                continue
            if state:
                values["wan_link_" + family] = state
    result["wan_read"] = result["wan_link_read"] = (
        "ok" if values else "invalid_response"
    )
    result.update(values)


def _wan_status(client, result, backup_wan=False):
    """Keep only the app's two WAN state enums, never the WAN addresses."""
    features = result["components"]
    # Reuse the read-only router panel operation on active backup profiles.
    # An explicit lock, malformed profile or unknown version never opens this path.
    if "cellular_wan_internet" in features:
        if not _readable(features["cellular_wan_internet"]):
            return
    elif (
        backup_wan
        and result.get("cellular_backup_enabled") is True
        and result.get("backup_status") == "ok"
        and any(
            _readable(features.get(k))
            for k in ("mobile_cpe", "cellular_data", "dsl_lte_backup")
        )
    ):
        result["_wan_supplement"] = True
        # A wired router with LTE backup can support the standard WAN
        # operation (0x400C) but reject CellularWanBean (0x4099). Use the
        # router's own link/IP status instead of repeating that rejected call.
        if result.get("operation_mode") == "router":
            backup = result.get("backup") or {}
            if (
                not isinstance(backup, dict)
                or backup.get("mode") != "router"
                or backup.get("type") not in _BACKUP_TYPES
                or backup.get("enabled") is not True
            ):
                result["wan_read"] = "invalid_response"
                return
            _wan_link(client, result)
            return
    else:
        return
    try:
        response = client.read(tmp.OP_WAN_STATUS)
    except tmp.RouterError as err:
        result["error_codes"]["wan_status"] = err.code
        result["wan_read"] = "router_error"
        return
    except _INTERRUPTED:
        result["wan_read"] = "connection_error"
        return
    result["wan_read"] = "invalid_response"
    if isinstance(response, dict):
        for key in ("cellular_wan", "ethernet_wan"):
            wan = response.get(key)
            if isinstance(wan, dict):
                state = _label(wan.get("wan_status"), _WAN_STATES)
                if state is not None:
                    result[key] = state
                    result["wan_read"] = "ok"


def _details(client, result, backup_wan=False):
    # Discard addresses, profiles and SIM identifiers.
    cpe = result["components"].get("mobile_cpe", {})
    if _readable(cpe):
        try:
            details = client.read(tmp.OP_CPE) or {}
        except tmp.RouterError as err:
            result["error_codes"]["cpe_details"] = err.code
        except _INTERRUPTED:
            result["details_read"] = "connection_error"
            return
        else:
            if isinstance(details, dict):
                result["details_read"] = "ok" if details else "invalid_response"
                radio = cellular.radio(details)
                result.update(radio)
                if type(details.get("mobile_data")) is bool:
                    result["mobile_data"] = details["mobile_data"]
                details_modem = _modem(details)
                for key, value in details_modem.items():
                    if result.get(key) is None and value is not None:
                        result[key] = value
                if radio or any(
                    result.get(key) is not None
                    for key in ("mobile_data", *details_modem)
                ):
                    result["modem_status"] = "ok"
    # PIN protection is independent of the current SIM state. Never request
    # PIN changes or return the PIN, even if the device includes it.
    if _readable(result["components"].get("pin")):
        try:
            status = client.read(tmp.OP_SIM_STATUS) or {}
        except tmp.RouterError as err:
            result["error_codes"]["sim_status"] = err.code
        except _INTERRUPTED:
            result["sim_read"] = "connection_error"
            return
        else:
            result["sim_read"] = "invalid_response"
            if isinstance(status, dict):
                settings = cellular.pin_settings(status)
                if sim := _label(status.get("sim_status"), _SIM):
                    settings["sim_status"] = sim
                if settings:
                    result.update(settings)
                    result["sim_read"] = "ok"
    _wan_status(client, result, backup_wan)
    if result.get("wan_read") == "connection_error":
        return
    if _readable(result["components"].get("offline_detection")):
        try:
            response = client.read(tmp.OP_DETECTION)
        except tmp.RouterError as err:
            result["error_codes"]["offline_detection"] = err.code
        except _INTERRUPTED:
            result["detection_read"] = "connection_error"
        else:
            mode = cellular.detection(response) if isinstance(response, dict) else {}
            result.update(mode)
            result["detection_read"] = "ok" if mode else "invalid_response"


@contextmanager
def _connection(
    host: str, email: str, password: str, fingerprint: str, port: int
) -> Iterator[tmp.DecoTransport]:
    """Start one verified local session, sanitizing transport exceptions."""
    if not isinstance(fingerprint, str) or not re.fullmatch(
        r"[0-9a-fA-F]{64}", fingerprint
    ):
        raise HostKeyChanged
    if (
        not isinstance(email, str)
        or not email.strip()
        or not isinstance(password, str)
        or not password
    ):
        raise InvalidAuth
    try:
        host = validate_host(host)
        with tmp.session(
            host, email.strip(), password, fingerprint.lower(), port
        ) as client:
            yield client
    except (ProtocolError, CannotConnect):
        raise
    except tmp.RouterError as err:
        raise RouterRejected(err.code) from None
    except tmp.PinMismatch:
        raise HostKeyChanged from None
    except paramiko.AuthenticationException:
        raise InvalidAuth from None
    except (EOFError, OSError, paramiko.SSHException):
        raise CannotConnect from None
    except Exception:  # noqa: BLE001 - sanitize transport exceptions at the boundary
        # Never pass through JSON, library errors or authentication details.
        raise ProtocolError from None


def _check_sms(components: dict) -> None:
    sms = components.get("sms")
    if not _readable(sms) or (sms["version"] != 1 and not sms.get("id_only")):
        raise UnsupportedSMS


def _mailbox_params(
    box: str, amount: int, start_id: int | None, from_id: int | None
) -> dict:
    if (
        box not in ("inbox", "outbox")
        or type(amount) is not int
        or not 1 <= amount <= 8
    ):
        raise ValueError("Invalid mailbox or page size")
    if start_id is not None and from_id is not None:
        raise ValueError("Choose only one cursor")
    params = {"box": box, "amount": amount}
    for key, value in (("start_id", start_id), ("from_id", from_id)):
        if value is not None:
            if type(value) is not int or _integer(value) is None:
                raise ValueError("Invalid cursor")
            params[key] = value
    return params


def _contact(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > 80 or not value.isprintable():
        raise ProtocolError
    return value


def _text(value: Any) -> str:
    """Decode the app's Base64 string adapter, permitting plain-text firmware."""
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > 8192:
        raise ProtocolError
    try:
        # Some builds wrap encoded payloads on CR/LF boundaries.
        compact = value.replace("\r", "").replace("\n", "")
        decoded = base64.b64decode(compact, validate=True).decode("utf-8")
    except (UnicodeError, ValueError, binascii.Error):
        decoded = value
    if len(decoded) > 4096 or "\x00" in decoded:
        raise ProtocolError
    try:
        decoded.encode("utf-8")
    except UnicodeError:
        raise ProtocolError from None
    return decoded


def _page(client: tmp.DecoTransport, params: dict) -> dict:
    response = client.read(tmp.OP_LIST, params)
    if not isinstance(response, dict):
        raise ProtocolError
    total = _integer(response.get("sum"))
    rows = response.get("message_list")
    if rows is None and total == 0:
        rows = []
    if not isinstance(rows, list) or len(rows) > params["amount"]:
        raise ProtocolError
    more = response.get("more", total is not None and total > len(rows))
    if type(more) is not bool:
        raise ProtocolError
    # Some releases omit a total or return the size of the page as "sum".
    # Do not publish a folder count inconsistent with the observed window.
    first = "start_id" not in params and "from_id" not in params
    if total is not None and (
        total < len(rows)
        or (more and (not rows or total <= len(rows)))
        or (first and not more and total != len(rows))
        or ("amount" in response and _integer(response["amount"]) != len(rows))
    ):
        total = None
    messages = []
    for row in rows:
        if not isinstance(row, dict):
            raise ProtocolError
        mid = _integer(row.get("id"))
        timestamp = _integer(row.get("time"), 0xFFFFFFFF)
        unread = row.get("unread", False)
        if mid is None or timestamp is None or type(unread) is not bool:
            raise ProtocolError
        messages.append(
            {
                "id": mid,
                "time": timestamp,
                "from": _contact(row.get("from")),
                "to": _contact(row.get("to")),
                "unread": unread,
                "content": _text(row.get("content")),
            }
        )
    if len({msg["id"] for msg in messages}) != len(messages):
        total = None
    return {
        "box": params["box"],
        "messages": messages,
        "sum": total,
        "amount": len(messages),
        "more": more,
    }


def list_messages(
    host: str,
    email: str,
    password: str,
    fingerprint: str,
    box: str = "inbox",
    amount: int = 8,
    start_id: int | None = None,
    from_id: int | None = None,
    *,
    port: int = tmp.TMP_PORT,
) -> dict:
    """Retrieve one inbox or outbox page without acknowledging or deleting SMS."""
    params = _mailbox_params(box, amount, start_id, from_id)
    with _connection(host, email, password, fingerprint, port) as client:
        _mailbox_features(client)
        return _page(client, params)


def _recent(client: tmp.DecoTransport, anchor: tuple[int, int] | None) -> dict:
    """Read up to four pages, stopping on an anchor or repeated firmware cursor."""
    params = {"box": "inbox", "amount": 8}
    seen: set[tuple[int, int]] = set()
    merged = []
    total = None
    for page_index in range(4):
        page = _page(client, params)
        if page_index == 0:
            total = page["sum"]
        elif total != page["sum"]:
            total = None
        before = len(seen)
        rows = page["messages"]
        for row in rows:
            key = row["id"], row["time"]
            if key not in seen:
                merged.append(row)
                seen.add(key)
        more = page["more"]
        if total is not None and (
            len(seen) != before + len(rows)
            or len(seen) > total
            or more != (len(seen) < total)
        ):
            total = None
        if not more or len(seen) == before or anchor in seen:
            break
        if total is not None and len(seen) >= total:
            more = False
            break
        params = {"box": "inbox", "amount": 8, "from_id": rows[-1]["id"]}
    return {
        "box": "inbox",
        "messages": merged,
        "amount": len(merged),
        "sum": total,
        "more": more,
    }


def fetch_inbox(
    host: str,
    email: str,
    password: str,
    fingerprint: str,
    inbox_anchor: tuple[int, int] | None = None,
    *,
    port: int = tmp.TMP_PORT,
) -> dict:
    """Refresh only SMS counts and recent rows in one verified, read-only session."""
    with _connection(host, email, password, fingerprint, port) as client:
        features = _mailbox_features(client)
        result = {"components": features, "error_codes": {}}
        _read_feature(client, result, "sms", tmp.OP_OVERVIEW, "sms_status")
        try:
            result["inbox"] = _recent(client, inbox_anchor)
        except _INTERRUPTED:
            result["inbox_status"] = "connection_error"
        except tmp.RouterError as err:
            result["inbox_status"] = "router_error"
            result["error_codes"]["inbox"] = err.code
        except ProtocolError:
            result["inbox_status"] = "invalid_response"
        else:
            result["inbox_status"] = "ok"
        return result


def fetch(
    host: str,
    email: str,
    password: str,
    fingerprint: str,
    poll_inbox: bool = False,
    inbox_anchor: tuple[int, int] | None = None,
    backup_wan: bool = False,
    *,
    port: int = tmp.TMP_PORT,
    monitor=None,
) -> dict[str, Any]:
    """Read diagnostics and, only on explicit opt-in, a transient inbox window."""
    with _connection(host, email, password, fingerprint, port) as client:
        result = _snapshot(client)
        if result.pop("_interrupted", False):
            if poll_inbox:
                result["inbox_status"] = "connection_error"
            return result
        if poll_inbox is True:
            result["inbox"] = None
            try:
                _check_sms(result["components"])
                result["inbox"] = _recent(client, inbox_anchor)
            except UnsupportedSMS:
                reason = result["sms_status"]
                if reason == "not_advertised" and result.get("backup_status") in (
                    "invalid_response",
                    "router_error",
                    "connection_error",
                ):
                    reason = result["backup_status"]
                result["inbox_status"] = (
                    reason
                    if reason
                    in (
                        "locked",
                        "unknown_version",
                        "invalid_response",
                        "router_error",
                        "connection_error",
                    )
                    else "unsupported"
                )
            except _INTERRUPTED:
                result["inbox_status"] = "connection_error"
                return result
            except tmp.RouterError as err:
                result["inbox_status"] = "router_error"
                result["error_codes"]["inbox"] = err.code
            except ProtocolError:
                result["inbox_status"] = "invalid_response"
            else:
                result["inbox_status"] = "ok"
        # A non-advertised optional probe must not preempt the SMS, modem,
        # node or client reads. Never reuse a broken channel for a late GET.
        supplemental = (
            backup_wan and "cellular_wan_internet" not in result["components"]
        )
        _details(client, result)
        if any(
            result.get(k) == "connection_error"
            for k in ("details_read", "sim_read", "wan_read", "detection_read")
        ):
            return result
        if monitor is not None:
            monitor(client, result)
        interrupted = result.get("router", {}).pop("_transport_interrupted", False)
        if (
            supplemental
            and not interrupted
            and not result.get("mesh", {}).get("transport_interrupted")
        ):
            _wan_status(client, result, True)
        return result


# The GSM default alphabet and extension characters count as one and two
# septets respectively. All other characters switch the whole SMS to UTF-16.
_GSM = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
_EXT = frozenset("\f^{}\\[~]|€")


def validate_sms(to: str, message: str) -> None:
    """Apply the single-recipient, single-segment limits before any connection."""
    if not isinstance(to, str) or not re.fullmatch(r"\+?[0-9]{3,15}", to):
        raise ValueError("Invalid SMS recipient")
    if not isinstance(message, str) or not message.strip() or "\x00" in message:
        raise ValueError("Invalid SMS text")
    if len(message) > 160:
        raise ValueError("Multipart SMS is unsupported")
    if all(ch in _GSM or ch in _EXT for ch in message):
        if len(message) + sum(ch in _EXT for ch in message) > 160:
            raise ValueError("Multipart SMS is unsupported")
    else:
        try:
            units = len(message.encode("utf-16-be")) // 2
        except UnicodeError:
            raise ValueError("Invalid SMS text") from None
        if units > 70:
            raise ValueError("Multipart SMS is unsupported")


def _outcome(
    mid: int | None, state: int | None = None, reason: int | None = None
) -> dict:
    status = {0: "sent", 1: "sent", 2: "failed", 3: "failed", 4: "sending"}.get(
        state, "unknown"
    )
    return {
        "id": mid,
        "status": status,
        "state_code": state,
        "reason_code": reason,
        "reason": cellular.sms_reason(status, reason),
        "saved": {0: True, 1: False, 2: True, 3: False}.get(state),
    }


def _status(client: tmp.DecoTransport, mid: int) -> dict:
    response = client.read(tmp.OP_RESULT, {"id": mid})
    if not response or ("id" in response and _integer(response["id"]) != mid):
        return _outcome(mid)
    return _outcome(
        mid,
        _integer(response.get("state_code"), 4),
        _integer(response.get("reason_code"), 65535),
    )


def send_status(
    host: str,
    email: str,
    password: str,
    fingerprint: str,
    message_id: int,
    *,
    port: int = tmp.TMP_PORT,
) -> dict:
    """Check a prior submission by ID. This is always a read."""
    if type(message_id) is not int or _integer(message_id) is None:
        raise ValueError("Invalid SMS ID")
    with _connection(host, email, password, fingerprint, port) as client:
        _mailbox_features(client)
        return _status(client, message_id)


def send_sms(
    host: str,
    email: str,
    password: str,
    fingerprint: str,
    to: str,
    message: str,
    *,
    port: int = tmp.TMP_PORT,
) -> dict:
    """Submit once. A missing acknowledgment is ambiguous and never retried."""
    validate_sms(to, message)
    attempted = False
    mid = None
    result = _outcome(None)
    try:
        with _connection(host, email, password, fingerprint, port) as client:
            features = _mailbox_features(client)
            if features["sms"].get("id_only"):
                # The app selected the legacy mailbox by ID only. Require a
                # valid legacy Sent page in this session before the one write.
                _page(client, {"box": "outbox", "amount": 1})
            params = {
                "to": to,
                "content": base64.b64encode(message.encode()).decode("ascii"),
                "time": int(time.time()),
            }
            attempted = True
            response = client.submit_sms(params)
            if isinstance(response, dict):
                mid = _integer(response.get("id"))
            if mid is None:
                return result
            # The original app polls every 1.5 s. A late response can still
            # be checked by the separate status action using the returned ID.
            for _ in range(3):
                time.sleep(1.5)
                result = _status(client, mid)
                if result["status"] != "sending":
                    break
    except RouterRejected:
        if mid is None:
            raise
        return _outcome(mid)
    except (CannotConnect, HostKeyChanged, InvalidAuth, ProtocolError):
        if not attempted:
            raise
        return result if result["status"] in ("sent", "failed") else _outcome(mid)
    return result
