"""Native Home Assistant notifications for one privately configured recipient."""

from homeassistant.components.notify import NotifyEntity
from homeassistant.exceptions import ServiceValidationError, Unauthorized

from . import services
from .entity import DecoEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    """Register a stable entity even when the recipient is not yet configured."""
    async_add_entities(
        [SmsNotifications(entry.runtime_data, "sms", "message-text-outline")]
    )


class SmsNotifications(DecoEntity, NotifyEntity):
    """Send only to the number stored in this entry's options."""

    @property
    def available(self) -> bool:
        if self.coordinator.closing:
            return False
        gateway = services._gateway(self.coordinator.config_entry)
        return (
            gateway["can_send"]
            and gateway["recipient_configured"]
            and gateway["external_automations"]
        )

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        """Use the same SMS limits, cooldown and outcome handling as the panel."""
        # Match the custom admin action. HA automations have no user ID.
        context = self._context
        if context is None:
            raise Unauthorized()
        if context.user_id:
            user = await self.hass.auth.async_get_user(context.user_id)
            if user is None or not user.is_active or not user.is_admin:
                raise Unauthorized(context=context)
        if not self.available:
            raise ServiceValidationError(
                "Check the Deco SMS interface, sending permission and alert recipient."
            )
        # No title or per-call destination. The native action sends the body only.
        engine = getattr(self.coordinator, "alerts", None)
        name = engine.initiator(context) if engine else None
        await services.submit(
            self.coordinator.config_entry, message, to=None, source="notify", name=name
        )
