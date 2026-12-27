"""Request a debounced refresh honoring the configured inbox option."""

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import Unauthorized

from .entity import DecoEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            RefreshButton(entry.runtime_data, "refresh", "refresh"),
            ResetWarnings(entry.runtime_data, "reset_warnings", "bell-refresh-outline"),
        ]
    )


class RefreshButton(DecoEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self):
        return self.coordinator.last_update_success

    async def async_press(self):
        await self.coordinator.async_request_refresh()


class ResetWarnings(DecoEntity, ButtonEntity):
    """Clear the local threshold memory only. Never change the router allowance."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def available(self):
        return not self.coordinator.closing

    async def async_press(self):
        ctx = self._context
        if not ctx or not ctx.user_id or ctx.parent_id:
            raise Unauthorized(context=ctx)
        user = await self.hass.auth.async_get_user(ctx.user_id)
        if not user or not user.is_active or not user.is_admin:
            raise Unauthorized(context=ctx)
        if self.available:
            for threshold in ("data_80", "data_95"):
                self.coordinator.monitor.limits.pop(threshold, None)
                self.coordinator.alerts.cancel("d_" + threshold)
            self.coordinator.monitor.save()
