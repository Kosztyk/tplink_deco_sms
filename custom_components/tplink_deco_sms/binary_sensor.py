"""Only expose boolean flags explicitly supplied by the device."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory

from . import metrics
from .entity import DecoEntity

PARALLEL_UPDATES = 0
_FLAGS = {
    "roaming_status": "signal-roaming",
    "cellular_backup_enabled": "access-point",
    "mobile_data": "cellphone-arrow-down",
    "data_roaming": "earth",
    "data_usage_available": "chart-box-outline",
}


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    added = set()

    def add_new():
        entities = []
        for key, icon in _FLAGS.items():
            if key not in added and coordinator.data.get(key) is not None:
                entities.append(DecoFlag(coordinator, key, icon))
                added.add(key)
        if entities:
            async_add_entities(entities)

    entry.async_on_unload(coordinator.async_add_listener(add_new))
    add_new()
    metrics.discover(entry, async_add_entities, flags=True)


class DecoFlag(DecoEntity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self):
        return self.coordinator.data.get(self._key)
