"""Administrative control of this gateway's local SMS sending permission."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from . import clients, services
from .coordinator import AdminGuard, direct_admin
from .entity import DecoEntity
from .metrics import Measurement

PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    """Expose the existing saved choice, without changing its value on setup."""
    async_add_entities(
        [SendingPermission(entry.runtime_data, "send_enabled", "message-lock")]
    )

    co = entry.runtime_data
    added = set()

    @callback
    def refresh():
        if not _permitted(entry) or "_blocked_ids" not in co.data:
            return
        new = []
        for key, name in entry.options.get("watch", {}).items():
            if key not in added:
                entity = InternetAccess(co, "client", key, "internet_access", name)
                if entity.available:
                    new.append(entity)
                    added.add(key)
        if new:
            async_add_entities(new)

    entry.async_on_unload(co.async_add_listener(refresh))
    refresh()


class SendingPermission(DecoEntity, SwitchEntity):
    """Allow a signed-in administrator to enable or revoke sending locally."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def available(self) -> bool:
        # Revocation must still work when the gateway is unreachable.
        return not self.coordinator.closing

    @property
    def is_on(self) -> bool:
        return self.coordinator.config_entry.data.get("send_enabled") is True

    async def _set_permission(self, enabled: bool) -> None:
        context = self._context
        await direct_admin(self.hass, context)
        if not self.available:
            raise ServiceValidationError("The Deco gateway is unloading.")
        if self.is_on is enabled:
            return

        if not enabled and hasattr(self.coordinator, "alerts"):
            self.coordinator.alerts.cancel_all()
        entry = self.coordinator.config_entry
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, "send_enabled": enabled}
        )

        # Update both entities immediately without resetting the inbox baseline.
        self.coordinator.async_update_listeners()

    async def async_turn_on(self, **kwargs) -> None:
        await self._set_permission(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set_permission(False)


def _permitted(entry):
    return (
        entry.options.get("router_controls") is True
        and entry.options.get("access_switches") is True
        and not entry.options.get("pause_mesh")
    )


class InternetAccess(Measurement, SwitchEntity):
    """Double opt-in. A write also requires a directly signed-in administrator."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:access-point-network"

    @property
    def available(self):
        co = self.coordinator
        entry = co.config_entry
        if not (
            _permitted(entry)
            and self.ident in entry.options.get("watch", {})
            and co.last_update_success
            and not co.closing
        ):
            return False
        ids = co.data.get("_blocked_ids")
        if not isinstance(ids, list):
            return False
        device = co.data.get("watched", {}).get(self.ident, {})
        return self.ident in ids or (
            device.get("online") is True and device.get("link") in clients._RADIOS
        )

    @property
    def is_on(self):
        return self.ident not in self.coordinator.data.get("_blocked_ids", ())

    async def _change(self, enabled):
        co = self.coordinator
        ctx = self._context
        user = await direct_admin(self.hass, ctx)

        def guard():
            if not self.available or not user.is_admin or not user.is_active:
                raise ServiceValidationError("Client access controls are unavailable.")

        guard()
        with services._translate_errors():
            outcome = await co.execute(
                clients.set_access, self.ident, enabled, guard=AdminGuard(ctx, guard)
            )
        co.monitor.clear_router()
        co.data.pop("_blocked_ids", None)
        co.async_update_listeners()
        await co.async_request_refresh()
        if outcome["status"] not in ("unchanged", "verified"):
            raise HomeAssistantError(
                "Client access could not be verified. Check the Deco app."
            )

    async def async_turn_on(self, **kwargs):
        await self._change(True)

    async def async_turn_off(self, **kwargs):
        await self._change(False)
