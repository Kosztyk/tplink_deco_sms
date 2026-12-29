"""Report health, capabilities and pseudonymous alert settings from local data."""

import re

from homeassistant.const import CONF_PORT

from . import _transport as tmp
from . import mesh, metrics, router
from .alert_rules import LEVELS
from .const import DEFAULT_PORT

_SOURCES = ("entity", "custom", "discovery", "network", "reminder", "server")


def _rule_report(row, effective):
    """Project allowed facts only. Never copy a rule, label, trigger or pending event."""
    ref = row["diagnostic_ref"]
    source, severity = row["source"], effective["severity"]
    hold, cooldown = effective["hold_seconds"], effective["cooldown_minutes"]
    details = {
        "diagnostic_ref": ref if re.fullmatch(r"[A-F0-9]{16}", ref) else None,
        "source": source if source in _SOURCES else None,
        "severity": severity if severity in LEVELS else None,
        "hold_seconds": hold if type(hold) is int and 0 <= hold <= 86400 else None,
        "cooldown_minutes": cooldown
        if type(cooldown) is int and 1 <= cooldown <= 1440
        else None,
        "enabled": row["enabled"] is True,
        "active": row["active"] is True,
        "missing": row["missing"] is True,
        "pending": row["pending"] is not None,
        "overridden": row["overridden"] is True,
    }
    if "source_missing" in row:
        details["source_missing"] = row["source_missing"] is True
    # A changed alert definition can retain the same identifier. Delivery uses
    # the approved settings until the rule is updated or enabled again.
    if any(
        row[key] != effective[key]
        for key in ("severity", "hold_seconds", "cooldown_minutes")
    ):
        details["definition_changed"] = True
    for flag in (
        "acknowledged",
        "shadowed",
        "waiting",
        "review_required",
        "timing_overridden",
    ):
        if row.get(flag) is True:
            details[flag] = True
    return details


def _alert_report(engine):
    """A download must never take a baseline, review a device or update storage."""
    listing = engine.listing(remember=False)
    rows = listing["rules"]
    catalog = listing["discovery"]
    devices, settings = catalog["devices"], catalog["settings"]
    days = settings["unavailable_days"]
    hidden = {
        reason: catalog["hidden"][reason]
        for reason in ("media", "excluded", "unavailable")
    }
    counts = engine.counts()
    discovered = [row for row in rows if row["source"] == "discovery"]
    active = [row for row in discovered if row["active"]]
    details = [
        _rule_report(row, engine.enabled.get(row["id"], row))
        for row in rows
        if row["enabled"] or row["overridden"] or row["source"] in ("custom", "entity")
    ]
    # Do not expose the original sort order, which depends on private labels.
    details.sort(key=lambda row: row["diagnostic_ref"] or "")
    return {
        "entity_alerts": listing["entity_alerts"],
        "summary": {
            "enabled_entity": listing["entity_alerts"]["enabled"],
            "entity_rules": listing["entity_alerts"]["rules"],
            "entity_by_severity": {
                level: sum(
                    r["source"] == "entity"
                    and not r["missing"]
                    and r["severity"] == level
                    for r in rows
                )
                for level in LEVELS
            },
            "total_rules": len(rows),
            "review_required": sum(bool(row.get("review_required")) for row in details),
            "enabled_alerts": counts["enabled_alerts"],
            "active_alerts": counts["active_alerts"],
            "pending_alerts": sum(row["pending"] for row in details),
            "missing_alerts": counts["missing_alerts"],
            "enabled_by_severity": {
                level: counts["enabled_" + level] for level in LEVELS
            },
        },
        "discovery": {
            "visible_rules": len(discovered),
            "enabled_rules": sum(row["enabled"] for row in discovered),
            "active_conditions": len(active),
            "active_availability": sum(
                row["category"] == "availability" for row in active
            ),
            "devices": len(devices),
            "new_devices": sum(device["new"] for device in devices),
            "linked_devices": sum(
                len(device["integrations"]) > 1 for device in devices
            ),
            "hidden_rules": sum(hidden.values()),
            "hidden": hidden,
            "protected": catalog["protected"],
            "filter_media": settings["filter_media"] is True,
            "hide_unavailable": settings["hide_unavailable"] is True,
            "unavailable_days": days
            if type(days) is int and 1 <= days <= 365
            else None,
            "exclusions": {
                kind: len(settings[kind])
                for kind in ("integrations", "devices", "entities", "areas")
            },
        },
        "rules": details,
    }


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    snapshot = coordinator.data or {}
    engine = getattr(coordinator, "alerts", None)
    try:
        alerts = _alert_report(engine) if engine is not None else None
    except Exception:  # noqa: BLE001 - unrelated sources must not break diagnostics or leak exception data
        alerts = {"status": "unavailable"}
    return {
        "mesh_source": snapshot.get("mesh_source")
        if coordinator.last_update_success
        else "stale",
        "mesh_polling": {k: snapshot.get(k) for k in metrics.POLL_KEYS},
        "mesh_details": {
            k: snapshot.get("mesh", {}).get(k)
            for k in (
                "nodes_code",
                "clients_code",
                "resources_status",
                "resources_code",
                "resources_source",
                "resource_stats_status",
                "resource_stats_code",
                "speed_comparison",
                "traffic_coverage",
                "node_speed_status",
                "client_speed_status",
                "reported_source",
            )
        },
        "web": snapshot.get(
            "web", {"status": "paused" if entry.options.get("pause_mesh") else "off"}
        )
        if coordinator.last_update_success
        else {"status": "unavailable"},
        "mesh_counts": {k: snapshot.get(k) for k in mesh.COUNTS}
        if coordinator.last_update_success
        else {},
        "client_health": snapshot.get("client_health"),
        "master_link": next(
            (
                {
                    key: node.get(key)
                    for key in (
                        "online",
                        "internet",
                        "inet_connection_type",
                        "inet_error_msg",
                    )
                }
                for node in snapshot.get("mesh", {}).get("nodes", ())
                if node.get("master") is True
            ),
            {},
        )
        if coordinator.last_update_success
        else {},
        "client_recovery": {
            "read_timeout_seconds": tmp._CLIENT_WAIT,
            "request_limit_seconds": tmp._CLIENT_REQUEST_SECONDS,
            "session_limit_seconds": tmp._CLIENT_SESSION_SECONDS,
            "recheck_at": coordinator.client_retry_at,
            "rechecks": coordinator.client_rechecks,
            "last_complete": coordinator.monitor.last_counts,
        },
        "telemetry_cache": coordinator.monitor.telemetry.counts(),
        "resource_rejections": coordinator.monitor.resource_rejections,
        "supplemental_wan": coordinator.wan_supplement,
        "router_state": snapshot.get("router_state")
        if coordinator.last_update_success
        else "stale",
        "router_checked": snapshot.get("router_checked"),
        "router_cached_fields": snapshot.get("router_cached_fields", []),
        "firmware": {
            "checked": snapshot.get("firmware_checked"),
            "cached": snapshot.get("firmware_cached", False),
            "status": snapshot.get("_firmware_status"),
            "code": snapshot.get("_firmware_code"),
        },
        "router_read_errors": snapshot.get("router_errors"),
        "watch_count": len(entry.options.get("watch", {})),
        "router_fields": sorted(
            k for k in (*router.METRICS, *router.FLAGS) if snapshot.get(k) is not None
        ),
        "cellular_fields": sorted(
            k for k in (*metrics.MOBILE, *metrics.FLAGS) if snapshot.get(k) is not None
        ),
        "uplink_source": snapshot.get("uplink_source")
        if coordinator.last_update_success
        else None,
        "active_uplink": snapshot.get("active_uplink")
        if coordinator.last_update_success
        else None,
        "enabled_alerts": len(engine.enabled) if engine is not None else 0,
        "custom_alerts": len(engine.custom) if engine is not None else 0,
        "alerts": alerts,
        "inbox_seconds": entry.options.get("inbox_seconds", 0),
        "external_automations": entry.options.get("external_automations") is True,
        "send_enabled": entry.data.get("send_enabled") is True,
        "recipient_configured": bool(entry.options.get("recipient")),
        "router_controls": entry.options.get("router_controls") is True,
        "poll_inbox": entry.data.get("poll_inbox") is True,
        "poll_seconds": entry.data.get("poll_seconds", 300),
        "panel_registered": bool(hass.data.get(entry.domain, {}).get("panel")),
        "port": entry.data.get(CONF_PORT, DEFAULT_PORT),
        "last_update_success": coordinator.last_update_success,
        "primary_component_count": snapshot.get("primary_component_count"),
        "backup": snapshot.get("backup", {}),
        "components": snapshot.get("components", {}),
        "error_codes": snapshot.get("error_codes", {}),
        "read_status": {
            k: snapshot.get(k)
            for k in (
                "sms_status",
                "modem_status",
                "data_status",
                "inbox_status",
                "backup_status",
                "details_read",
                "sim_read",
                "wan_read",
                "wan_link_read",
                "wan_link_status",
                "wan_link_ipv4",
                "wan_link_ipv6",
            )
        },
        "fields_present": [
            key
            for key in (
                "cellular_backup_enabled",
                "cellular_wan",
                "ethernet_wan",
                "unread_messages",
                "network_type",
                "operator",
                "signal_strength",
                "signal_strength_lte",
                "sim_status",
                "roaming_status",
                "data_roaming",
                "data_usage_available",
                "mobile_data",
                "data_usage",
                "data_allowance",
                "uplink_rate",
                "downlink_rate",
            )
            if snapshot.get(key) is not None
        ],
    }
