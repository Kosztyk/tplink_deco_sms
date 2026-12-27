"""Presence for explicitly watched clients without persisting network addresses."""

from homeassistant.components.device_tracker import BaseScannerEntity, SourceType
from homeassistant.core import callback

from .metrics import Measurement

PARALLEL_UPDATES = 0


class Presence(Measurement, BaseScannerEntity):
    _attr_source_type = SourceType.ROUTER
    _attr_entity_registry_enabled_default = True

    def __init__(self, co, ident, name):
        super().__init__(co, "client", ident, "online", name)
        self._attr_translation_key = None
        self._attr_name = None
        self._attr_unique_id = f"{co.config_entry.entry_id}_client_{ident}_presence"

    @property
    def is_connected(self):
        return self.read()


async def async_setup_entry(hass, entry, async_add_entities):
    added = set()

    @callback
    def refresh():
        new = []
        for key, name in entry.options.get("watch", {}).items():
            if key not in added:
                new.append(Presence(entry.runtime_data, key, name))
                added.add(key)
        if new:
            async_add_entities(new)

    entry.async_on_unload(entry.runtime_data.async_add_listener(refresh))
    refresh()
