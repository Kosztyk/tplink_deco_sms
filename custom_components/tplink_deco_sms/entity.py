"""One device per gateway. No client list or mailbox data."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, NAME


class DecoEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key, icon):
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._key = key
        self._attr_translation_key = key
        self._attr_icon = f"mdi:{icon}"
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=NAME,
            manufacturer="TP-Link",
            model="Deco cellular gateway",
        )

    @property
    def available(self):
        return super().available and self.coordinator.data.get(self._key) is not None
