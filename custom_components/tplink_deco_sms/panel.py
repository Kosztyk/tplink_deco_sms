"""Register the local admin panel once, whenever HA's frontend is available."""

from pathlib import Path

try:
    import probatio as vol
except ImportError:  # Older Home Assistant versions
    import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback

from . import api
from .const import DOMAIN

_PATH = "tplink-deco-sms"
_SCRIPT = "/tplink_deco_sms_static/panel-0.1.4.js"


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/node_addresses",
        vol.Required("entry_id"): str,
    }
)
@websocket_api.require_admin
@callback
def node_addresses(hass, connection, msg):
    """Reveal only fresh MACs of Deco units to an authenticated administrator."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
        or entry.runtime_data.closing
    ):
        connection.send_error(msg["id"], "not_found", "Deco gateway unavailable.")
        return
    connection.send_result(
        msg["id"], {"addresses": entry.runtime_data.node_addresses()}
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_recipient",
        vol.Required("entry_id"): str,
        vol.Required("recipient"): str,
    }
)
@websocket_api.require_admin
@callback
def set_recipient(hass, connection, msg):
    """Update only the recipient of a loaded Deco. Never echo numbers or send SMS."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
        or entry.runtime_data.closing
    ):
        connection.send_error(msg["id"], "not_found", "Deco gateway unavailable.")
        return
    number = msg["recipient"].strip()
    if number:
        try:
            api.validate_sms(number, "OK")
        except ValueError:
            connection.send_error(msg["id"], "invalid_number", "Invalid SMS recipient.")
            return
    if number != entry.options.get("recipient", ""):
        entry.runtime_data.alerts.cancel_all("settings_changed")
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "recipient": number}
        )
    connection.send_result(msg["id"], {"recipient_configured": bool(number)})


async def async_register(hass, _component):
    registry = hass.data[DOMAIN]
    if not registry.get("active") or registry.get("loading_panel"):
        return
    registry["loading_panel"] = True
    try:
        if not registry.get("recipient_command"):
            websocket_api.async_register_command(hass, set_recipient)
            websocket_api.async_register_command(hass, watch)
            websocket_api.async_register_command(hass, node_addresses)
            registry["recipient_command"] = True
        if not registry.get("static"):
            await hass.http.async_register_static_paths(
                [
                    StaticPathConfig(
                        _SCRIPT, str(Path(__file__).with_name("panel.js")), False
                    )
                ]
            )
            registry["static"] = True
        if registry.get("active") and not frontend.async_panel_exists(hass, _PATH):
            # Keep the gear on the built-in options flow. A config panel
            # domain would override that control and open Overview instead.
            await panel_custom.async_register_panel(
                hass,
                _PATH,
                "tplink-deco-sms-panel-v014",
                sidebar_title="Deco SMS",
                sidebar_icon="mdi:message-text-outline",
                module_url=_SCRIPT,
                require_admin=True,
                trust_external=False,
            )
            registry["panel"] = True
    finally:
        registry["loading_panel"] = False


def remove(hass):
    if hass.data[DOMAIN].pop("panel", False):
        frontend.async_remove_panel(hass, _PATH, warn_if_unknown=False)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/watch",
        vol.Required("entry_id"): str,
        vol.Required("client_id"): str,
        vol.Required("enabled"): bool,
    }
)
@websocket_api.require_admin
@callback
def watch(hass, connection, msg):
    """Choose one actual local client. Never trust a browser-supplied name."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
        or entry.runtime_data.closing
    ):
        connection.send_error(msg["id"], "not_found", "Deco gateway unavailable.")
        return
    co = entry.runtime_data
    selected = dict(entry.options.get("watch", {}))
    key = msg["client_id"]
    if msg["enabled"]:
        rows = co.data.get("mesh", {}).get("clients", [])
        row = next((r for r in rows if r["id"] == key), None)
        if not (
            row and co.last_update_success and co.data.get("clients_status") == "ok"
        ) or entry.options.get("pause_mesh"):
            connection.send_error(
                msg["id"], "stale", "Refresh the list and choose a connected device."
            )
            return
        selected[key] = row["name"][:48]
    else:
        selected.pop(key, None)
    if selected != entry.options.get("watch", {}):
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "watch": selected}
        )
        co.monitor.sync_watch()
        co.async_update_listeners()
    connection.send_result(msg["id"], {"monitored": key in selected})
