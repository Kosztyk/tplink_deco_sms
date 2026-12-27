"""Private, read-only Deco cellular metadata and confirmed uplink transitions.

The field and enum names here correspond to the Deco v1 mobile APIs. Only
recognized scalar values leave these parsers. Never retain a profile, SIM
identifier, location-specific global cell ID, phone number or DNS target.
"""

from __future__ import annotations

import calendar
import math
import re
from datetime import date

# SmsReasonCode is scoped to SmsSendResult. Never use these for router errors.
_SMS_REASONS = {
    1: "Unknown modem error",
    2: "General modem error",
    3: "Modem busy",
    4: "Insufficient message memory",
    5: "SMS unsupported",
    6: "SIM error",
    7: "No SIM card",
    8: "SIM locked",
    9: "Mobile network error",
    10: "No mobile network",
    11: "No mobile service",
    12: "Mobile network timeout",
    13: "Mobile network unavailable",
    14: "Temporary modem error",
    15: "Message capacity limit reached",
}
_MODES = ("only_5g", "only_lte", "only_wcdma", "prefer_5g", "prefer_lte")
_LTE = ("lte", "lte_plus", "4g", "4g+")
_BOUNDS = {
    "rsrp": (-160, -20),
    "rsrq": (-50, 10),
    "rssi": (-160, -1),
    "snr": (-50, 60),
    "tx_power": (-70, 50),
}
_BACKUPS = ("lte_backup", "nr_backup", "re_lte_backup", "re_nr_backup")
_BACKUP_ONLINE = (
    "lte_backup_online",
    "5g_backup_online",
    "re_lte_backup_online",
    "re_nr_backup_online",
)
_IDLE = ("offline", "stand_by", "disabled")


def sms_reason(status: str, reason: int | None) -> str | None:
    """Explain a failed submission without interpreting receipt as delivery."""
    if status == "failed":
        return _SMS_REASONS.get(reason, "Modem did not specify a known failure reason")
    if status == "unknown":
        return "Submission unconfirmed. Check Sent before retrying."
    return None


def _integer(value, minimum, maximum):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,8}", value):
        value = int(value)
    return value if type(value) is int and minimum <= value <= maximum else None


def _number(value, minimum, maximum):
    if isinstance(value, str) and re.fullmatch(
        r"[+-]?[0-9]{1,3}(?:\.[0-9]{1,8})?", value
    ):
        value = float(value)
    if type(value) in (float, int) and minimum <= value <= maximum:
        return value
    return None


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _flags(result, doc, fields):
    for raw, key in fields.items():
        if type(doc.get(raw)) is bool:
            result[key] = doc[raw]


def data_settings(doc: dict) -> dict:
    """Read the allowance metadata, deliberately excluding alert.phone."""
    result = {}
    mode = doc.get("limit_mode")
    if mode in ("monthly", "data_flow"):
        result["data_limit_mode"] = "monthly" if mode == "monthly" else "total"
    if mode == "monthly" and (day := _integer(doc.get("date_start"), 1, 31)):
        result["billing_day"] = day
    alert = _mapping(doc.get("alert"))
    _flags(result, doc, {"enable": "data_limit_enabled"})
    _flags(result, alert, {"notification": "data_push_alert", "sms": "data_sms_alert"})
    if (threshold := _integer(alert.get("threshold"), 0, 100)) is not None:
        result["data_warning_percent"] = threshold
    return result


def allowance(snapshot: dict) -> None:
    """Calculate from the same KiB sample. A quota is distinct from a cutoff."""
    used, limit = snapshot.get("data_usage"), snapshot.get("data_allowance")
    snapshot.pop("data_remaining", None)
    snapshot.pop("data_used_percent", None)
    if (
        type(used) in (float, int)
        and type(limit) in (float, int)
        and 0 <= used < 2**53
        and 0 < limit < 2**53
        and math.isfinite(percent := used * 100.0 / limit)
    ):
        snapshot.update(data_remaining=max(0, limit - used), data_used_percent=percent)


def billing(snapshot: dict, today: date) -> None:
    """Estimate cycle boundaries on the HA local calendar, never reset data."""
    snapshot.pop("billing_cycle_start", None)
    snapshot.pop("billing_reset_date", None)
    if snapshot.get("data_limit_mode") != "monthly":
        return
    day = _integer(snapshot.get("billing_day"), 1, 31)
    if not day:
        return

    def boundary(offset):
        carry, month = divmod(today.month - 1 + offset, 12)
        year = today.year + carry
        month += 1
        return date(year, month, min(day, calendar.monthrange(year, month)[1]))

    offset = 0 if today >= boundary(0) else -1
    snapshot["billing_cycle_start"] = boundary(offset).isoformat()
    snapshot["billing_reset_date"] = boundary(offset + 1).isoformat()


def pin_settings(doc: dict) -> dict:
    result = {}
    _flags(result, doc, {"auto_unlock": "auto_unlock", "pin_lock": "pin_lock"})
    if (attempts := _integer(doc.get("remaining_unlock_trial"), 0, 10)) is not None:
        result["pin_attempts"] = attempts
    return result


def detection(doc: dict) -> dict:
    mode = doc.get("detect_mode")
    if mode in ("single", "dual"):
        return {"detection_mode": "dns" if mode == "single" else "dns_and_ping"}
    return {}


def _bands(values, *, lte_only=False):
    """Render bounded band names only. Do not copy arbitrary modem strings."""
    if not isinstance(values, list) or not 1 <= len(values) <= 32:
        return None
    bands = []
    for value in values:
        if not isinstance(value, str) or not re.fullmatch(
            r"(?i)(?:lte[-_ ]?)?[bn]?[1-9][0-9]{0,2}", value
        ):
            continue
        band = re.sub(r"(?i)^lte[-_ ]?", "", value).upper()
        if band.startswith("N") and lte_only:
            continue
        if band.isdecimal() and lte_only:
            band = f"B{band}"
        if band not in bands:
            bands.append(band)
    return ", ".join(bands) or None


def radio(doc: dict) -> dict:
    """Parse CpeInternetInfoBean and, if present, its primary LTE indicator."""
    result = {}
    if doc.get("network_mode") in _MODES:
        result["network_mode"] = doc["network_mode"]
    for raw, key in (
        ("band_selection", "band_selection"),
        ("network_selection", "carrier_selection"),
    ):
        auto = _mapping(doc.get(raw)).get("auto")
        if type(auto) is bool:
            result[key] = "automatic" if auto else "manual"
    if selected := _bands(_mapping(doc.get("band_selection")).get("selected_list")):
        result["selected_bands"] = selected
    cell = _mapping(doc.get("cell_info_lte"))
    if (pci := _integer(cell.get("pci"), 0, 503)) is not None:
        result["lte_pci"] = pci
    if (earfcn := _integer(cell.get("earfcn"), 0, 262143)) is not None:
        result["lte_earfcn"] = earfcn
    entries = doc.get("signal_indicator_list")
    indicators = (
        [
            row
            for row in entries
            if isinstance(row, dict)
            and row.get("network_type", doc.get("network_type")) in _LTE
        ]
        if isinstance(entries, list) and len(entries) <= 32
        else []
    )
    # Never choose a carrier by array order under carrier aggregation.
    primary = [row for row in indicators if row.get("is_primary_cell") is True]
    radio = primary[0] if len(primary) == 1 else {}
    if primary_band := _bands([radio.get("band")], lte_only=True):
        result["primary_cell"] = primary_band
    bands = doc.get("band") if doc.get("network_type") in _LTE else None
    if active := _bands(
        [row.get("band") for row in indicators], lte_only=True
    ) or _bands(bands, lte_only=True):
        result["lte_band"] = active
    for key, bounds in _BOUNDS.items():
        value = _number(radio.get(key), *bounds)
        # A top-level field is already a physical measurement. Do not
        # substitute percentages or mix NR data into the LTE primary.
        if value is None and (not radio or doc.get("network_type") in _LTE):
            value = _number(doc.get(key), *bounds)
        if value is not None:
            result[key] = value
    return result


def _master(snapshot):
    """Only trust a single master from this poll."""
    mesh = _mapping(snapshot.get("mesh"))
    if mesh.get("available") is not True or mesh.get("nodes_status", "ok") != "ok":
        return {}
    rows = mesh.get("nodes")
    if not isinstance(rows, list):
        return {}
    masters = [
        row for row in rows if isinstance(row, dict) and row.get("master") is True
    ]
    return masters[0] if len(masters) == 1 else {}


def _mesh_path(snapshot, node):
    """Require an explicit path or a backup-online report from the master."""
    if node.get("online") is False or node.get("internet") is False:
        return None, True
    kind = node.get("inet_connection_type")
    backup = node.get("inet_error_msg") in _BACKUP_ONLINE
    if kind == "hotspot_backup" or (backup and kind not in (None, *_BACKUPS)):
        return "conflicting", False
    if backup:
        return "cellular", False
    if node.get("internet") is True:
        if kind == "ewan":
            return "ethernet", False
        if kind in _BACKUPS:
            return "cellular", False
        if snapshot.get("ethernet_wan") == snapshot.get("cellular_wan") == "offline":
            return "conflicting", False
    return None, False


def _router_link(snapshot, node):
    """Cross-check a wired primary against the current router's IP status.

    On older X20-4G firmware the master can omit inet_connection_type.
    TMPDeviceBean distinguishes INTERNET_WELL from LTE_BACKUP_ONLINE.
    Require the actual "well" field, a connected master, a plugged cable
    and at least one online IP family. Never use an app-side default.
    """
    if not (
        snapshot.get("wan_link_read") == "ok"
        and snapshot.get("operation_mode") == "router"
        and snapshot.get("backup_status") == "ok"
        and snapshot.get("cellular_backup_enabled") is True
    ):
        return None
    link = snapshot.get("wan_link_status")
    families = (snapshot.get("wan_link_ipv4"), snapshot.get("wan_link_ipv6"))
    if link == "unplugged":
        if node.get("internet") is True and node.get("inet_error_msg") == "well":
            return "conflicting"
        # A family may remain online over a confirmed backup connection.
        if "online" in families:
            return None
        return "unplugged"
    if (
        link == "plugged"
        and "online" in families
        and node.get("online") is True
        and node.get("internet") is True
        and node.get("inet_error_msg") == "well"
        and node.get("inet_connection_type") is None
    ):
        return "ethernet"
    return None


def track_uplink(snapshot: dict, previous: dict, now: int) -> None:
    """Track only adjacent confirmed observations. Unknown gaps reset duration."""
    eth, cell = snapshot.get("ethernet_wan"), snapshot.get("cellular_wan")
    wan = None
    if eth == "enabled" and cell in _IDLE:
        wan = "ethernet"
    elif cell == "enabled" and eth in _IDLE:
        wan = "cellular"
    node = _master(snapshot)
    mesh, incompatible = _mesh_path(snapshot, node)
    link = _router_link(snapshot, node)
    path = wan or mesh or ("ethernet" if link == "ethernet" else None)
    conflict = (
        mesh == "conflicting"
        or link == "conflicting"
        or (link == "unplugged" and path == "ethernet")
        or (link == "ethernet" and (eth in _IDLE or cell == "enabled"))
        or (wan and incompatible)
        or (eth == cell == "enabled")
        or (mesh == "cellular" and snapshot.get("cellular_backup_enabled") is False)
        or (mesh == "ethernet" and (eth in _IDLE or cell == "enabled"))
        or (mesh == "cellular" and (cell in _IDLE or eth == "enabled"))
    )
    source = None
    if conflict:
        path, source = None, "conflict"
    elif path is not None and not (wan or mesh):
        source = "wan_link"
    elif path is not None:
        source = "mesh_and_wan" if wan and mesh else "mesh" if mesh else "wan"
    configured = snapshot.get("cellular_backup_enabled") is True
    failover = wired_lost = failed = None
    if not conflict:
        if path is not None:
            # Cellular WAN may be the primary connection on other models.
            if path == "ethernet" or mesh == "cellular" or configured:
                failover = path == "cellular"
                # A disabled or standby interface is not a reported outage.
                if path == "ethernet":
                    wired_lost = False
                elif eth == "offline" or (eth is None and mesh == "cellular"):
                    wired_lost = True
                failed = False
        elif eth == "offline" or link == "unplugged":
            wired_lost = True
            if configured and cell == "offline":
                failover, failed = False, True
    old = previous.get("active_uplink")
    last_switch = previous.get("last_switch_time")
    event = since = duration = None
    if path:
        since = previous.get("uplink_since") if path == old else None
        if type(since) not in (int, float) or not 0 <= since <= now:
            since = now
        if old in ("ethernet", "cellular") and old != path:
            last_switch = now
            if failover is True:
                event = "failover"
            elif previous.get("failover_active") is True and path == "ethernet":
                event = "recovery"
        duration = int(now - since) if path == "cellular" else 0
    snapshot.update(
        active_uplink=path,
        uplink_source=source,
        failover_active=failover,
        wired_lost=wired_lost,
        backup_failed=failed,
        uplink_since=since,
        last_switch_time=last_switch,
        cellular_seconds=duration,
        uplink_event=event,
    )
