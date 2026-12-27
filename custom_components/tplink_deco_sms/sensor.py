"""Unread count, SIM and radio measurements when provided by the gateway."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfDataRate,
    UnitOfInformation,
)

from . import metrics
from .entity import DecoEntity

PARALLEL_UPDATES = 0

_ICONS = {
    "unread_messages": "message-badge-outline",
    "sim_status": "sim",
    "network_type": "access-point-network",
    "operator": "radio-tower",
    "signal_strength": "signal",
    "signal_strength_lte": "signal-cellular-3",
    "sms_status": "message-cog-outline",
    "modem_status": "router-wireless",
    "data_status": "database-cog-outline",
    "inbox_status": "inbox-outline",
    "backup_status": "access-point-network",
    "cellular_wan": "signal-cellular-3",
    "ethernet_wan": "ethernet",
    "data_usage": "chart-line",
    "uplink_rate": "upload",
    "downlink_rate": "download",
    "data_allowance": "gauge",
}
_STATUS = {"sms_status", "modem_status", "data_status", "inbox_status"}


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    added = set()

    def add_new():
        entities = []
        for key, icon in _ICONS.items():
            if key not in added and (
                key in _STATUS or coordinator.data.get(key) is not None
            ):
                entities.append(DecoSensor(coordinator, key, icon))
                added.add(key)
        if entities:
            async_add_entities(entities)

    entry.async_on_unload(coordinator.async_add_listener(add_new))
    add_new()
    metrics.discover(entry, async_add_entities)


class DecoSensor(DecoEntity, SensorEntity):
    def __init__(self, coordinator, key, icon):
        super().__init__(coordinator, key, icon)
        if key in _STATUS:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = [
                "ok",
                "not_advertised",
                "locked",
                "unknown_version",
                "router_error",
                "invalid_response",
                "connection_error",
            ]
            if key == "inbox_status":
                self._attr_options.extend(["unsupported", "disabled", "pending"])
        elif key == "backup_status":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = [
                "ok",
                "disabled",
                "no_list",
                "no_profile",
                "no_components",
                "ambiguous",
                "invalid_response",
                "router_error",
                "connection_error",
            ]
        elif key in ("cellular_wan", "ethernet_wan"):
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["disabled", "enabled", "offline", "stand_by"]
        elif key in ("signal_strength", "signal_strength_lte"):
            self._attr_native_unit_of_measurement = PERCENTAGE
        elif key in ("data_usage", "data_allowance"):
            self._attr_device_class = SensorDeviceClass.DATA_SIZE
            self._attr_native_unit_of_measurement = UnitOfInformation.KIBIBYTES
            self._attr_suggested_unit_of_measurement = UnitOfInformation.GIBIBYTES
            self._attr_suggested_display_precision = 3
        elif key in ("uplink_rate", "downlink_rate"):
            self._attr_device_class = SensorDeviceClass.DATA_RATE
            self._attr_native_unit_of_measurement = UnitOfDataRate.KILOBITS_PER_SECOND
        elif key == "sim_status":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = [
                "ready",
                "no_sim",
                "pin_lock",
                "pin_verified",
                "puk_lock",
                "blocked",
                "unknown",
            ]

    @property
    def native_value(self):
        return self.coordinator.data.get(self._key)
