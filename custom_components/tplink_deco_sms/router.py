"""Allowlisted settings reads and explicit administrator actions only."""

from __future__ import annotations

import ipaddress
import re
from datetime import UTC, datetime

from . import _transport as tmp
from . import api

_WIFI, _LED, _QOS, _SECURITY, _BLOCKED, _QUALITY = (
    0x4009,
    0x401A,
    0x4219,
    0x4267,
    0x4018,
    0x4265,
)
_BANDS = ("band2_4", "band5_1", "band5_2", "band5", "band6", "band6_1", "band6_2")
_SECURITY_FIELDS = ("web_protection", "intrusion_prevention", "iot_protection")
_OPEN_MODES = ("none", "open", "owe")
_ENCRYPTION_MODES = (
    "wpa2",
    "wpa3",
    "wpa2_wpa3",
    "wpa2+wpa3",
    "wpa3+wpa2",
    "wpa2_psk",
    "wpa2+wpa",
    *_OPEN_MODES,
)
_LED_FLAGS = ("enable", "enable_night_mode", "led_individual_control", "schedule")
_LED_TIMES = ("time_begin", "time_end")
_GATES = {
    _WIFI: ("wireless",),
    _LED: ("led", "auto_led", "led_control"),
    _QOS: ("qos", "bandwidth", "avira_bandwidth"),
    _SECURITY: ("avira_antivirus", "antivirus"),
    _BLOCKED: ("blacklist", "blocked_list", "wifi_access_control", "access_control"),
    _QUALITY: ("avira_scan", "network_optimization"),
    tmp.OP_WAN_STATUS: ("cellular_wan_internet",),
}


def _permitted(rows, op):
    """Respect explicit locks. The list is incomplete on backup-capable models."""
    matches = [r for r in rows if isinstance(r, dict) and r.get("id") in _GATES[op]]
    if any(api._integer(r.get("lock", 0)) != 0 for r in matches):
        return False
    if op == _WIFI:
        return bool(matches)
    if op == tmp.OP_WAN_STATUS:
        return bool(
            matches
            or any(
                isinstance(r, dict)
                and r.get("id") in ("cellular_data", "mobile_cpe", "dsl_lte_backup")
                and api._integer(r.get("lock", 0)) == 0
                for r in rows
            )
        )
    return True


def _components(client):
    doc = client.read(tmp.OP_NEGOTIATE)
    api._components(doc)  # Reject an absent or malformed component list.
    return doc["component_list"]


def _obj(value):
    return value if isinstance(value, dict) else {}


def _flag(value):
    return value if type(value) is bool else None


def _ssid(net):
    try:
        name = api._text(net.get("ssid"))
    except api.ProtocolError:
        return None
    return name if name and name.isprintable() and len(name.encode()) <= 32 else None


def _band(key, settings):
    host, guest = _obj(settings.get("host")), _obj(settings.get("guest"))
    enabled = _flag(guest.get("enable"))
    mode = api._label(guest.get("encryption_mode"), _ENCRYPTION_MODES)
    secured = None if mode is None else mode not in _OPEN_MODES
    name = _ssid(guest)
    # A known open network may always be turned off. Never enable it.
    control = enabled is True or (
        enabled is False and secured is True and mode != "wpa2+wpa" and bool(name)
    )
    return {
        "band": key,
        "main": _flag(host.get("enable")),
        "guest": enabled,
        "ssid": _ssid(host),
        "guest_ssid": name,
        "secured": secured,
        "guest_control": control,
    }


def _led_settings(doc):
    """Preserve all known flags and the whole time window or decline the write."""
    if not doc or not set(doc).issubset(_LED_FLAGS + _LED_TIMES):
        return None
    if _flag(doc.get("enable")) is None or doc.get("led_individual_control") is True:
        return None
    if ("time_begin" in doc) != ("time_end" in doc):
        return None
    if doc.get("enable_night_mode") is True and "time_begin" not in doc:
        return None
    values = {k: _flag(doc[k]) for k in _LED_FLAGS if k in doc}
    values.update({k: api._integer(doc[k], 1439) for k in _LED_TIMES if k in doc})
    return values if None not in values.values() else None


def _quality(doc):
    result = _obj(doc.get("network_quality"))
    if result.get("state") == "scanning":
        return "checking"
    if result.get("state") != "idle":
        return None
    details = result.get("detail", [])
    if not isinstance(details, list):
        return None
    channels = [
        r.get("state")
        for r in details
        if isinstance(r, dict) and r.get("type") == "channel_quality"
    ]
    if not channels:
        return "idle"
    if len(channels) == 1:
        return api._label(channels[0], ("optimal", "optimizable", "checking"))
    return None


def inspect_router(host, email, password, fingerprint, *, port):
    """One bounded status pass. Optional failures must not break SMS polling."""
    results = {}
    with api._connection(host, email, password, fingerprint, port) as client:
        rows = _components(client)
        for opcode in _GATES:
            if not _permitted(rows, opcode):
                continue
            try:
                results[opcode] = _obj(client.read(opcode))
            except tmp.RouterError:
                continue
            except api._INTERRUPTED:
                if not results:
                    raise
                break
    wireless, led, qos, security, blocked, quality, wan = (
        results.get(code, {})
        for code in (
            _WIFI,
            _LED,
            _QOS,
            _SECURITY,
            _BLOCKED,
            _QUALITY,
            tmp.OP_WAN_STATUS,
        )
    )
    entries = blocked.get("client_list")
    output = {
        "bands": [
            _band(k, wireless[k]) for k in _BANDS if isinstance(wireless.get(k), dict)
        ],
        "led": _flag(led.get("enable")),
        "night": _flag(led.get("enable_night_mode")),
        "led_control": _led_settings(led) is not None,
        "blocked": len(entries) if isinstance(entries, list) else None,
        "quality": _quality(quality),
        "qos": _flag(qos.get("enable")),
        "qos_down": api._integer(qos.get("downstream_bandwidth")),
        "qos_up": api._integer(qos.get("upstream_bandwidth")),
    }
    for key in _SECURITY_FIELDS:
        flag = security.get(key)
        output[key] = _flag(flag.get("enable") if isinstance(flag, dict) else flag)
    for key in ("cellular_wan", "ethernet_wan"):
        output[key] = api._label(_obj(wan.get(key)).get("wan_status"), api._WAN_STATES)
    return output


def _plan(command, target, doc):
    """Return one fixed opcode and its validated payload or a no-op."""
    desired = command.endswith("_on")
    if command.startswith("guest_"):
        band = _band(target, _obj(doc.get(target)))
        if band["guest"] is desired:
            return None
        if not band["guest_control"]:
            raise api.ProtocolError
        return 0x4008, {target: {"guest": {"enable": desired}}}
    if command.startswith("led_"):
        settings = _led_settings(doc)
        if settings is None:
            raise api.ProtocolError
        if settings["enable"] is desired:
            return None
        return 0x401B, {**settings, "enable": desired}
    status = _quality(doc)
    if command == "scan" and status in ("idle", "optimal", "optimizable"):
        return 0x4263, {"scan_type": ["network_quality"]}
    if command == "optimize" and status == "optimizable":
        return 0x4266, {}
    raise api.ProtocolError


def apply(host, email, password, fingerprint, command, target=None, *, port):
    """Validate a fresh GET, submit once and check immediate readback when possible."""
    if command in ("guest_on", "guest_off") and target in _BANDS:
        opcode = _WIFI
    elif command in ("led_on", "led_off") and target in (None, ""):
        opcode = _LED
    elif command in ("scan", "optimize") and target in (None, ""):
        opcode = _QUALITY
    else:
        raise ValueError("Invalid Deco action or target")
    attempted = acknowledged = False
    try:
        with api._connection(host, email, password, fingerprint, port) as client:
            if not _permitted(_components(client), opcode):
                raise api.ProtocolError
            action = _plan(command, target, _obj(client.read(opcode)))
            if action is None:
                return {"status": "unchanged"}
            operation, params = action
            attempted = True
            client.change(operation, params)
            acknowledged = True
            if opcode == _QUALITY:
                # Acknowledgment only. Scans and channel changes are asynchronous.
                return {"status": "submitted"}
            check = _obj(client.read(opcode))
            if opcode == _LED:
                verified = _led_settings(check) == params
            else:
                verified = _band(target, _obj(check.get(target)))[
                    "guest"
                ] is command.endswith("_on")
            return {"status": "verified" if verified else "unknown"}
    except api.RouterRejected:
        if not acknowledged:
            raise
    except (api.ProtocolError, api.CannotConnect):
        if not attempted:
            raise
    return {"status": "unknown"}


# Optional local GETs confirmed by Deco Android 3.8.145 repository calls.
# The list is deliberately separate from the on-demand router controls. In
# particular 0x4010 reads the last speed test, and 0x4265 only reads quality.
# Security history/URL records, firmware installation, network scans, WPS and
# Wi-Fi credentials are never requested by a monitoring action.
_TEST, _FIRMWARE, _TM_SECURITY, _RESERVATIONS = 0x4010, 0x401C, 0x403B, 0x40C0
_ROAM, _DHCP, _BEAM, _LEASES, _WAN_PORT = 0x4208, 0x4213, 0x421B, 0x423D, 0x4242
_AUTO_UPDATE, _REBOOT, _WIDTH, _FW_V3, _SCHEDULE = (
    0x427E,
    0x42E0,
    0x42F0,
    0x4301,
    0x43C2,
)
_MONITOR = {
    _WIFI: _GATES[_WIFI],
    _BLOCKED: _GATES[_BLOCKED],
    _LED: _GATES[_LED],
    _QOS: _GATES[_QOS],
    _SECURITY: _GATES[_SECURITY],
    _TM_SECURITY: ("security",),
    _QUALITY: _GATES[_QUALITY],
    _RESERVATIONS: ("ip_reservation",),
    _LEASES: ("client_lease",),
    _DHCP: ("dhcp",),
    _WAN_PORT: ("fixed_wan_port",),
    _ROAM: ("11r", "fast_roaming"),
    _BEAM: ("beamforming",),
    _WIDTH: ("bandwidth_switch",),
    _SCHEDULE: ("wifi_schedule",),
    _AUTO_UPDATE: ("firmware_auto",),
    _REBOOT: ("reboot_schedule",),
    _TEST: ("speed_test",),
    _FIRMWARE: ("firmware",),
}

FLAGS = (
    "main_wifi",
    "guest_wifi",
    "guest_open",
    "guest_isolation",
    "guest_limit",
    "iot_wifi",
    "led",
    "night",
    "qos",
    "fast_roaming",
    "beamforming",
    "wifi_schedule",
    *_SECURITY_FIELDS,
    "infected_device_blocking",
    "security_updating",
    "update_available",
    "auto_update",
    "reboot_schedule",
    *(
        f"{band}_{suffix}"
        for band in _BANDS
        for suffix in ("auto_channel", "auto_width")
    ),
)
METRICS = {
    "led_mode": None,
    "led_window": None,
    "quality": None,
    "channel_advice": None,
    "blocked": None,
    "qos_down": "kbit/s",
    "qos_up": "kbit/s",
    "guest_remaining": "s",
    "guest_down": "kbit/s",
    "guest_up": "kbit/s",
    "wifi_window": None,
    "dhcp_reservations": None,
    "dhcp_leases": None,
    "dhcp_capacity": None,
    "dhcp_in_use": None,
    "wan_port_mode": None,
    "fixed_wan_port": None,
    "linked_wan_port": None,
    "wan_port_speed": "Mbit/s",
    "last_test_download": "kbit/s",
    "last_test_upload": "kbit/s",
    "last_test_latency": "ms",
    "last_test_jitter": "ms",
    "last_test_time": None,
    "security_incidents": None,
    "last_incident_time": None,
    "protected_days": "d",
    "latest_firmware": None,
    "auto_update_window": None,
    "reboot_time": None,
    "reboot_repeat": None,
    "reboot_day": None,
    "router_observed": None,
    "router_errors": None,
    **{
        f"{band}_{suffix}": "MHz" if suffix == "width" else None
        for band in _BANDS
        for suffix in ("channel", "width", "advice")
    },
}


def _clock(value):
    minutes = api._integer(value, 1439)
    if minutes is not None:
        return f"{minutes // 60:02}:{minutes % 60:02}"
    return None


def _window(doc):
    start, end = _clock(doc.get("time_begin")), _clock(doc.get("time_end"))
    return f"{start}–{end}" if start and end else None


def _timestamp(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{10,13}", value):
        value = int(value)
    if type(value) is not int:
        return None
    if 946684800000 <= value < 4102444800000:
        value //= 1000
    if 946684800 <= value < 4102444800:
        return datetime.fromtimestamp(value, UTC).isoformat()
    return None


def _any_reported(values):
    """Report false only with complete negative evidence."""
    values = list(values)
    if True in values:
        return True
    if values and all(value is False for value in values):
        return False
    return None


def _consensus(values):
    values = list(values)
    if values and all(value == values[0] for value in values):
        return values[0]
    return None


def _width(value):
    if isinstance(value, str):
        match = re.fullmatch(
            r"(?:[vhe]*ht)?(20|40|80|160|240|320)(?:mhz)?", value.lower()
        )
        value = int(match[1]) if match else None
    return (
        value if type(value) is int and value in (20, 40, 80, 160, 240, 320) else None
    )


def _radios(wifi, extra):
    """Prefer current radio values over preferences. Never guess a channel from a scan."""
    output = {}
    for band in _BANDS:
        settings = _obj(wifi.get(band))
        radio = _obj(settings.get("radio"))
        config = _obj(extra.get(band))
        if (
            band in ("band5_1", "band6_1")
            and settings
            and not config
            and band[:-2] not in wifi
        ):
            config = _obj(extra.get(band[:-2]))
        if not radio and not config:
            continue
        if band in ("band5", "band6") and not settings and f"{band}_1" in wifi:
            continue
        channel = radio.get("channel")
        auto = _flag(config.get("auto_channel"))
        if channel == "auto" and auto is None:
            auto = True
        number = api._integer(channel, 233)
        if not number and auto is not True:
            number = api._integer(config.get("channel"), 233)
        if number and (
            (band == "band2_4" and number > 14)
            or (band.startswith("band5") and number > 196)
        ):
            number = None
        width = _width(radio.get("htmode")) or _width(config.get("bandwidth"))
        suggested = _width(config.get("recommend_bandwidth"))
        advice = None
        if suggested and width:
            advice = (
                "matches_recommendation"
                if width == suggested
                else "use_router_recommendation"
            )
        elif (
            band == "band2_4" and number and auto is False and number not in (1, 6, 11)
        ):
            advice = "use_1_6_11"
        elif band == "band2_4" and width == 40:
            advice = "prefer_20_mhz"
        output.update(
            {
                f"{band}_channel": number or None,
                f"{band}_width": width,
                f"{band}_auto_channel": auto,
                f"{band}_auto_width": _flag(config.get("auto_bandwidth")),
                f"{band}_advice": advice,
            }
        )
    return output


def _wireless(wifi, extra):
    output = _radios(wifi, extra)
    bands = [_obj(wifi[key]) for key in _BANDS if key in wifi]
    for net, key in (
        ("host", "main_wifi"),
        ("guest", "guest_wifi"),
        ("iot", "iot_wifi"),
    ):
        output[key] = _any_reported(
            _flag(_obj(b.get(net)).get("enable")) for b in bands if net in b
        )
    guests = [_obj(b.get("guest")) for b in bands if "guest" in b]
    enabled = [g for g in guests if _flag(g.get("enable")) is True]
    open_flags = []
    for guest in guests:
        active = _flag(guest.get("enable"))
        mode = api._label(guest.get("encryption_mode"), _ENCRYPTION_MODES)
        # Enhanced Open (OWE) encrypts traffic but does not require credentials.
        if active is False:
            open_flags.append(False)
        elif active is True and mode is not None:
            open_flags.append(mode in _OPEN_MODES)
        else:
            open_flags.append(None)
    output["guest_open"] = _any_reported(open_flags)
    # Different per-band policies must not look like a single global setting.
    policies = enabled or guests
    output["guest_isolation"] = _consensus(
        _flag(g.get("host_isolation")) for g in policies
    )
    remaining = [api._integer(g.get("remain_time")) for g in enabled]
    output["guest_remaining"] = min(
        (m for m in remaining if m is not None), default=None
    )
    limits = [_obj(g.get("bandwidth_limit")) for g in policies]
    output["guest_limit"] = _consensus(_flag(b.get("enable")) for b in limits)
    if output["guest_limit"] is True:
        for direction in ("down", "up"):
            output[f"guest_{direction}"] = _consensus(
                api._integer(b.get(f"{direction}stream_bandwidth")) for b in limits
            )
    return output


def _rows(doc, key):
    rows = doc.get(key)
    if (
        isinstance(rows, list)
        and len(rows) <= 4096
        and all(isinstance(row, dict) for row in rows)
        and doc.get("more", False) is False
        and all(api._integer(doc[k]) == len(rows) for k in ("sum", "total") if k in doc)
    ):
        return rows
    return None


def _network(reads):
    from .clients import _identity
    from .native import client_id

    result = {}
    for opcode, key, metric in (
        (_RESERVATIONS, "reservation_list", "dhcp_reservations"),
        (_LEASES, "client_lease", "dhcp_leases"),
        (_BLOCKED, "client_list", "blocked"),
    ):
        rows = _rows(reads.get(opcode, {}), key)
        if rows is None:
            continue
        if opcode == _BLOCKED:
            ids = [client_id(_identity(row)) for row in rows]
            if None in ids or len(ids) != len(set(ids)) or len(ids) > 1024:
                continue
            result["_blocked_ids"] = sorted(ids)
        result[metric] = len(rows)
    dhcp = reads.get(_DHCP, {})
    result["dhcp_in_use"] = api._integer(dhcp.get("ip_amount_in_use"), 65536)
    try:
        start, end = (
            ipaddress.IPv4Address(api.validate_host(dhcp.get(k)))
            for k in ("start_ip", "end_ip")
        )
        size = int(end) - int(start) + 1
        if 1 <= size <= 65536:
            result["dhcp_capacity"] = size
    except ValueError:
        pass
    port = reads.get(_WAN_PORT, {})
    result["wan_port_mode"] = api._label(port.get("type"), ("auto", "fixed"))
    result["fixed_wan_port"] = api._integer(port.get("fixed_wan_port"), 255)
    linked = result["linked_wan_port"] = api._integer(port.get("linked_port"), 255)
    if linked is not None:
        matches = [
            r
            for r in _rows(port, "port_list") or []
            if api._integer(r.get("port"), 255) == linked
        ]
        if len(matches) == 1:
            result["wan_port_speed"] = api._integer(
                matches[0].get("ethernet_physical_speed"), 100000
            )
    return result


def _security(avira, tm):
    result = {}
    for key in _SECURITY_FIELDS:
        flag = avira.get(key)
        result[key] = _flag(flag.get("enable") if isinstance(flag, dict) else flag)
    modules = _obj(tm.get("modules_status"))
    for source, key in (
        ("malicious_sites_blocking", "web_protection"),
        ("intrusion_prevention_system", "intrusion_prevention"),
        ("infected_device_prevention_blocking", "infected_device_blocking"),
    ):
        if result.get(key) is None:
            state = api._label(modules.get(source), ("enable", "disable"))
            result[key] = state == "enable" if state else None
    result["security_updating"] = _flag(_obj(tm.get("db_update")).get("is_updating"))
    result["protected_days"] = api._integer(tm.get("protected_days"), 100000)
    # Some builds put a summary on the settings response. Do not query
    # per-event logs or infer zero incidents from enabled protections.
    for source in (avira, tm):
        for item in (_obj(source.get("security_summary")), source):
            count = api._integer(
                item.get("incident_count", item.get("security_incidents"))
            )
            timestamp = _timestamp(item.get("last_incident_time"))
            if count is not None or timestamp is not None:
                result.update(security_incidents=count, last_incident_time=timestamp)
                return result
    return result


def _speed_test(doc):
    if doc.get("ever_tested") is False or doc.get("status", "idle") != "idle":
        return {}
    stamp = _timestamp(doc.get("last_speed_test_time"))
    if not stamp and doc.get("ever_tested") is not True:
        return {}
    result = {"last_test_time": stamp}
    for key, source in (
        ("download", "down_speed"),
        ("upload", "up_speed"),
        ("latency", "ping_time"),
        ("jitter", "ping_jitter"),
    ):
        value = doc.get(source)
        if type(value) in (int, float) and 0 <= value <= (
            100000 if key in ("latency", "jitter") else 100000000
        ):
            result[f"last_test_{key}"] = value
    return result


def _firmware_version(value):
    """LatestFirmwareBean.version uses the app's Base64TypeAdapter."""
    try:
        version = api._text(value).strip()
    except api.ProtocolError:
        return None
    if re.fullmatch(
        r"\d{1,4}(?:\.\d{1,6}){1,5}(?: Build \d{6,8}(?: Rel\.? ?\d{1,8})?)?",
        version,
        re.ASCII | re.IGNORECASE,
    ):
        return version
    return None


def _firmware(doc, *, listing=False):
    """Only explicit upgrade flags on the mesh's own devices drive alerts."""
    rows = _rows(doc, "fw_list") if listing or "fw_list" in doc else [doc]
    if (
        rows is None
        or len(rows) > 128
        or any(
            "is_deco_device" in r and type(r["is_deco_device"]) is not bool
            for r in rows
        )
    ):
        return {"_firmware_status": "invalid_response"}
    devices = [r for r in rows if r.get("is_deco_device", True)]
    if not devices:
        return {"_firmware_status": "no_data"}
    flags = [_flag(r.get("need_to_upgrade")) for r in devices]
    available = _any_reported(flags)
    if None in flags:
        # A known upgrade is actionable. A partial set of negatives is not.
        return {"_firmware_status": "incomplete", "update_available": available}
    versions = [
        _firmware_version(row.get("version"))
        for row in devices
        if not available or row["need_to_upgrade"]
    ]
    return {
        "_firmware_status": "ok",
        "update_available": available,
        "latest_firmware": _consensus(versions),
    }


def _parse(reads):
    led = reads.get(_LED, {})
    enabled = _flag(led.get("enable"))
    night = _flag(led.get("enable_night_mode"))
    mode = None
    if led.get("led_individual_control") is True:
        mode = "individual"
    elif enabled is False:
        mode = "off"
    elif enabled is True and night is not None:
        mode = "night" if night else "on"
    qos = reads.get(_QOS, {})
    quality = _quality(reads.get(_QUALITY, {}))
    auto = reads.get(_AUTO_UPDATE, {})
    reboot = reads.get(_REBOOT, {})
    schedule = _obj(reboot.get("setting"))
    wifi_timer = reads.get(_SCHEDULE, {})
    return {
        "led": enabled,
        "night": night,
        "led_mode": mode,
        "led_window": _window(led),
        "qos": _flag(qos.get("enable")),
        "qos_down": api._integer(qos.get("downstream_bandwidth")),
        "qos_up": api._integer(qos.get("upstream_bandwidth")),
        "quality": quality,
        "channel_advice": {
            "optimal": "optimal",
            "optimizable": "check_channels",
            "checking": "checking",
        }.get(quality),
        "fast_roaming": _flag(reads.get(_ROAM, {}).get("enable")),
        "beamforming": _flag(reads.get(_BEAM, {}).get("enable")),
        "wifi_schedule": _flag(wifi_timer.get("enable")),
        "wifi_window": _window(wifi_timer),
        "auto_update": _flag(auto.get("enable_auto_update")),
        "auto_update_window": _window(auto),
        "reboot_schedule": _flag(reboot.get("enable")),
        "reboot_time": _clock(schedule.get("time")),
        "reboot_day": api._integer(schedule.get("day"), 7),
        "reboot_repeat": api._label(schedule.get("mode"), ("every_day", "every_week")),
        **_wireless(reads.get(_WIFI, {}), reads.get(_WIDTH, {})),
        **_network(reads),
        **_security(reads.get(_SECURITY, {}), reads.get(_TM_SECURITY, {})),
        **_speed_test(reads.get(_TEST, {})),
    }


def firmware_query(components: dict) -> tuple[int | None, str | None]:
    """Select a supported firmware GET or give the reason it is unavailable."""
    if "firmware" not in components:
        return None, "not_advertised"
    feature = _obj(components["firmware"])
    if not api._readable(feature):
        return None, "locked" if feature.get("lock") else "unknown_version"
    version = api._integer(feature.get("version"), 65535)
    # Deco 3.8.145 selects LatestFirmwareV3Result (GET 0x4301) for
    # firmware >=3. The app advertises versions 1 to 4.
    if version in (3, 4):
        return _FW_V3, None
    if version in (1, 2):
        return _FIRMWARE, None
    return None, "unsupported_version"


def monitor(client, components):
    """Poll optional, advertised settings using the same pinned local session."""
    if isinstance(components, list):
        components = api._components({"component_list": components})
    elif isinstance(components, dict) and "component_list" in components:
        components = api._components(components)
    if not isinstance(components, dict):
        return {}
    reads = {}
    firmware_get, unavailable = firmware_query(components)
    firmware = (
        {"_firmware_status": unavailable or "skipped"}
        if "firmware" in components
        else {}
    )
    interrupted = False
    errors = 0
    for opcode, features in _MONITOR.items():
        advertised = [_obj(components[k]) for k in features if k in components]
        if not advertised:
            continue
        is_firmware = opcode == _FIRMWARE
        if is_firmware:
            if firmware_get is None:
                continue
            opcode = firmware_get
            firmware["_firmware_status"] = "invalid_response"
        elif not all(api._readable(f) for f in advertised):
            continue
        try:
            response = client.read(opcode)
        except (tmp.RouterError, api.ProtocolError) as err:
            if is_firmware and isinstance(err, tmp.RouterError):
                firmware["_firmware_status"] = "router_error"
                if type(err.code) is int:
                    firmware["_firmware_code"] = err.code
            errors += 1
            continue
        except (*api._INTERRUPTED, api.CannotConnect, tmp.ConnectionFailure) as err:
            interrupted = True
            if is_firmware:
                firmware["_firmware_status"] = (
                    "timeout" if isinstance(err, TimeoutError) else "connection_error"
                )
            errors += 1
            break
        if not isinstance(response, dict) or not response:
            errors += 1
            continue
        if is_firmware:
            firmware = _firmware(response, listing=opcode == _FW_V3)
            if firmware["_firmware_status"] == "invalid_response":
                errors += 1
            continue
        reads[opcode] = response
    values = {k: v for k, v in _parse(reads).items() if v is not None}
    for key in ("update_available", "latest_firmware"):
        if (value := firmware.pop(key, None)) is not None:
            values[key] = value
    if values:
        values["router_observed"] = datetime.now(UTC).isoformat(timespec="seconds")
    if reads or errors or values:
        values["router_errors"] = errors
    if interrupted:
        # A later optional GET must not reuse a session with an outstanding reply.
        values["_transport_interrupted"] = True
    values.update(firmware)
    return values
