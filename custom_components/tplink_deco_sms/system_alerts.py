"""Event-only Home Assistant alerts. Never copy notification or issue content."""

from __future__ import annotations

from homeassistant.components import persistent_notification as pn
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

REPAIRS = "h_repairs"
NOTICES = "h_notifications"


def system_rules():
    """Both event sources work without a matching state or a dashboard."""
    return {
        key: {
            "id": key,
            "source": "discovery",
            "category": "system",
            "entity_id": "",
            "name": label,
            "name_ro": label_ro,
            "condition": "system",
            "value": key[2:],
            "severity": severity,
            "hold_seconds": 0,
            "cooldown_minutes": 15,
            "custom": False,
            "message": label,
            "description": "Home Assistant · New events only",
            "description_ro": "Home Assistant · Doar evenimente noi",
        }
        for key, label, label_ro, severity in (
            (
                REPAIRS,
                "New Home Assistant repair",
                "Reparație nouă în Home Assistant",
                "warning",
            ),
            (
                NOTICES,
                "New Home Assistant persistent notification",
                "Notificare persistentă nouă în Home Assistant",
                "info",
            ),
        )
    }


def _visible(hass, token):
    registry = ir.async_get(hass)
    issue = registry.async_get_issue(*token)
    return bool(
        issue
        and issue.active
        and issue.issue_domain != DOMAIN
        and not issue.dismissed_version
        and not registry.async_is_hidden(issue)
    )


def subscribe(hass, enabled, changed):
    """Listen only while opted in. Updates can invalidate but never start an alert."""
    if REPAIRS in enabled:

        @callback
        def issue_changed(event):
            data = event.data
            token = (data.get("domain"), data.get("issue_id"))
            if (
                not all(isinstance(part, str) and part for part in token)
                or token[0] == DOMAIN
            ):
                return
            if data.get("action") == "remove" or not _visible(hass, token):
                changed(REPAIRS, token, False)
            elif data.get("action") == "create":
                changed(REPAIRS, token, True)

        yield hass.bus.async_listen(
            ir.EVENT_REPAIRS_ISSUE_REGISTRY_UPDATED, issue_changed
        )

    if NOTICES in enabled:

        @callback
        def notification_changed(update, items):
            if update not in (pn.UpdateType.ADDED, pn.UpdateType.REMOVED):
                return
            for key in items:
                # The integration and bundled blueprints post notices on SMS errors.
                if not isinstance(key, str) or key.startswith(
                    ("deco_sms_", "deco_bulk_", DOMAIN)
                ):
                    continue
                changed(NOTICES, key, update == pn.UpdateType.ADDED)

        yield pn.async_register_callback(hass, notification_changed)


def still_active(hass, ticket):
    """Recheck visibility before submission. Dismissals remove notification keys."""
    if ticket.key == REPAIRS:
        return any(_visible(hass, token) for token in ticket.events)
    return ticket.key == NOTICES and bool(ticket.events)
