"""Public measurement catalogue. Do not copy arbitrary router keys into entities."""

from __future__ import annotations

from datetime import UTC, date, datetime

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import mesh, router, telemetry
from .const import DOMAIN

POLL_KEYS = {
    prefix + "_" + suffix: unit
    for prefix in mesh.POLL_GROUPS
    for suffix, unit in (
        ("ms", "ms"),
        ("status", None),
        ("success", None),
        ("timeouts", None),
        ("error", None),
    )
}
COUNTERS = {"enabled_alerts", "active_alerts", "missing_alerts"} | {
    prefix + "_" + level
    for prefix in ("enabled", "active")
    for level in ("critical", "warning", "unavailable", "info")
}
MOBILE = {
    "data_remaining": "KiB",
    "data_used_percent": "%",
    "data_limit_mode": None,
    "billing_day": None,
    "billing_reset_date": None,
    "data_warning_percent": "%",
    "lte_band": None,
    "primary_cell": None,
    "lte_pci": None,
    "lte_earfcn": None,
    "rsrp": "dBm",
    "rsrq": "dB",
    "rssi": "dBm",
    "snr": "dB",
    "tx_power": "dBm",
    "network_mode": None,
    "band_selection": None,
    "selected_bands": None,
    "carrier_selection": None,
    "pin_attempts": None,
    "detection_mode": None,
    "active_uplink": None,
    "uplink_source": None,
    "uplink_since": None,
    "last_switch_time": None,
    "cellular_seconds": "s",
    **dict.fromkeys(mesh.META),
}
FLAGS = (
    "data_limit_enabled",
    "data_push_alert",
    "data_sms_alert",
    "pin_lock",
    "auto_unlock",
    "failover_active",
    "backup_failed",
    "wired_lost",
    "sms_ready",
)
TRAFFIC = {"down": "kB/s", "up": "kB/s"}
RESOURCES = {"cpu": "%", "memory": "%"}
RATES = {"tx_rate": "Mbit/s", "rx_rate": "Mbit/s"}
SPEED_COUNTS = {
    "client_speed_" + label for label in ("rows", "matched", "missing", "extra")
}
NETWORK = {
    **dict.fromkeys(sorted(SPEED_COUNTS)),
    "operation_mode": None,
    "client_health": None,
    **dict.fromkeys(mesh.COUNTS),
    **POLL_KEYS,
    **TRAFFIC,
    **RESOURCES,
    "mesh_source": None,
    "cpu_average": "%",
    "memory_average": "%",
}
NODE = {
    **TRAFFIC,
    **RESOURCES,
    **RATES,
    "clients": None,
    "backhaul": None,
    "firmware": None,
    "hardware": None,
    "parent": None,
    "uptime": "s",
    **dict.fromkeys(
        k for k in mesh.COUNTS if k.endswith("_clients") and k != "reported_clients"
    ),
}
CLIENT = {
    **TRAFFIC,
    **RATES,
    "network": None,
    "link": None,
    "node": None,
    "last_seen": None,
    "signal_dbm": "dBm",
    "preferred_node": None,
    "preferred_band": None,
    "priority_remaining": "s",
    "download_limit": "kbit/s",
    "upload_limit": "kbit/s",
}
TIME_KEYS = {
    "last_seen",
    "uplink_since",
    "last_switch_time",
    "last_inbox_check",
    "last_sms_time",
    "nodes_success",
    "clients_success",
    "last_test_time",
    "last_incident_time",
    "router_observed",
}
ALWAYS = (
    set(mesh.COUNTS)
    | {
        "sms_ready",
        "active_uplink",
        "failover_active",
        "last_sms_result",
        "last_sms_time",
        "last_sms_reason",
        "last_inbox_check",
        "inbox_total",
        "outbox_total",
        "mesh_source",
    }
    | set(POLL_KEYS)
    | COUNTERS
)


def _cached(co, group, ident, key):
    if (
        key not in telemetry.FIELDS
        or not co.last_update_success
        or co.config_entry.options.get("pause_mesh")
    ):
        return None
    if group == "client" and ident not in co.config_entry.options.get("watch", {}):
        return None
    return co.monitor.telemetry.held.get((group, ident), {}).get(key)


def value(co, group, ident, key):
    if sample := _cached(co, group, ident, key):
        return sample.value
    d = co.data or {}
    if group == "node":
        row = d.get("node_rows", {}).get(ident, {})
        return row.get(key, row.get("counts", {}).get(key))
    if group == "client":
        if ident not in co.config_entry.options.get("watch", {}):
            return None
        return d.get("watched", {}).get(ident, {}).get(key)
    if key in COUNTERS:
        return co.alerts.counts()[key]
    if key == "sms_ready":
        return mesh.ready(co.config_entry, d, co.last_update_success)
    if key == "mesh_source" and not co.last_update_success:
        return "stale"
    if key in POLL_KEYS and not co.last_update_success and key.endswith("_status"):
        return "connection_error"
    return d.get(key)


class Measurement(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, co, group, ident, key, name):
        super().__init__(co)
        self._scope, self.ident, self.key = group, ident, key
        entry_id = co.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = (
            f"{entry_id}_{group}_{ident}_{key}" if ident else f"{entry_id}_{key}"
        )
        if ident:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry_id}_{group}_{ident}")},
                name=name,
                via_device_id=co.gateway_id,
            )
        else:
            self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})
        if (
            key in POLL_KEYS
            or key in COUNTERS
            or key in router.METRICS
            or key in router.FLAGS
        ):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if key in SPEED_COUNTS:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_entity_registry_enabled_default = False
        if key in router.METRICS or key in router.FLAGS:
            self._attr_entity_registry_enabled_default = key in (
                "main_wifi",
                "guest_wifi",
                "update_available",
                "guest_open",
                "led_mode",
                "dhcp_reservations",
                "dhcp_leases",
                "security_incidents",
            )

    def read(self):
        return value(self.coordinator, self._scope, self.ident, self.key)

    @property
    def available(self):
        return (
            super().available
            or self.key in COUNTERS
            or self.key in mesh.META
            or self.key in {"sms_ready", "mesh_source"}
            or (self.key in POLL_KEYS and not self.key.endswith("_ms"))
        ) and self.read() is not None


class Reading(Measurement, SensorEntity):
    def __init__(self, co, group, ident, key, name, unit):
        super().__init__(co, group, ident, key, name)
        self._attr_icon = "mdi:chart-line" if unit else "mdi:router-network"
        if key in TIME_KEYS:
            self._attr_icon = "mdi:clock-outline"
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif key == "billing_reset_date":
            self._attr_device_class = SensorDeviceClass.DATE
        elif key == "data_remaining":
            self._attr_device_class = SensorDeviceClass.DATA_SIZE
            self._attr_native_unit_of_measurement = UnitOfInformation.KIBIBYTES
            self._attr_suggested_unit_of_measurement = UnitOfInformation.GIBIBYTES
            self._attr_suggested_display_precision = 2
        elif unit:
            self._attr_native_unit_of_measurement = unit
            self._attr_suggested_display_precision = 2
        if (
            unit
            or key in mesh.COUNTS
            or key in SPEED_COUNTS
            or key in COUNTERS
            or key == "clients"
        ) and key not in ("billing_reset_date", *TIME_KEYS):
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def extra_state_attributes(self):
        if self.key not in telemetry.FIELDS:
            return None
        sample = _cached(self.coordinator, self._scope, self.ident, self.key)
        if sample is None:
            return {"cached": False}
        return {
            "cached": True,
            "last_valid": datetime.fromtimestamp(sample.observed, UTC).isoformat(),
            "cached_until": datetime.fromtimestamp(sample.expires, UTC).isoformat(),
        }

    @property
    def native_value(self):
        v = self.read()
        if v is not None:
            if self.key in TIME_KEYS:
                return (
                    datetime.fromisoformat(v)
                    if isinstance(v, str)
                    else datetime.fromtimestamp(v, UTC)
                )
            if self.key == "billing_reset_date":
                return date.fromisoformat(v)
        return v


class Flag(Measurement, BinarySensorEntity):
    def __init__(self, co, group, ident, key, name, unit):
        super().__init__(co, group, ident, key, name)
        if key in ("online", "internet"):
            self._attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
        elif key in ("backup_failed", "guest_open", "wired_lost"):
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self):
        return self.read()


def discover(entry, add, *, flags=False):
    co = entry.runtime_data
    added = set()
    sections = (
        {
            "gateway": dict.fromkeys((*FLAGS, *router.FLAGS)),
            "node": dict.fromkeys(("online", "internet", "wired")),
            "client": dict.fromkeys(
                ("isolation", "mesh", "priority", "speed_limit", "online")
            ),
        }
        if flags
        else {
            "gateway": {
                **MOBILE,
                **NETWORK,
                **dict.fromkeys(sorted(COUNTERS)),
                **router.METRICS,
            },
            "node": NODE,
            "client": CLIENT,
        }
    )

    @callback
    def update():
        pending = []

        def include(group, ident, name):
            for key, unit in sections[group].items():
                unique = (group, ident, key)
                if unique in added:
                    continue
                if not (
                    (group == "gateway" and key in ALWAYS)
                    or (group == "client" and key in ("online", "last_seen"))
                    or value(co, group, ident, key) is not None
                ):
                    continue
                pending.append(
                    (Flag if flags else Reading)(co, group, ident, key, name, unit)
                )
                added.add(unique)

        include("gateway", None, None)
        for key, row in co.data.get("node_rows", {}).items():
            include("node", key, row["name"] + " Deco")
        for key, name in entry.options.get("watch", {}).items():
            include("client", key, name)
        if pending:
            add(pending)

    entry.async_on_unload(co.async_add_listener(update))
    update()
