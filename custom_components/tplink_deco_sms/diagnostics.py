"""Share only allowlisted capability names, outcomes and numeric error codes."""

from homeassistant.const import CONF_PORT

from . import _transport as tmp
from . import mesh, metrics, router
from .const import DEFAULT_PORT


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    snapshot = coordinator.data or {}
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
        "enabled_alerts": len(coordinator.alerts.enabled)
        if hasattr(coordinator, "alerts")
        else 0,
        "custom_alerts": len(coordinator.alerts.custom)
        if hasattr(coordinator, "alerts")
        else 0,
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
