"""SMS and mobile status for a TP-Link Deco gateway."""

from time import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_when_setup

from . import alerts, cellular, mesh, metrics, panel, router, services, web
from .const import DOMAIN, NAME
from .coordinator import DecoCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [
    Platform.SENSOR,
    Platform.DEVICE_TRACKER,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SWITCH,
    Platform.NOTIFY,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Load the filtered snapshot before setting up entities."""
    coordinator = DecoCoordinator(hass, entry)
    await coordinator.monitor.load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    coordinator.gateway_id = (
        dr.async_get(hass)
        .async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, entry.entry_id)},
            name=NAME,
            manufacturer="TP-Link",
            model="Deco cellular gateway",
        )
        .id
    )

    coordinator.alerts = alerts.AlertEngine(hass, entry, services.submit)
    await coordinator.alerts.start()
    coordinator.setup_inbox_timer()
    last_options = dict(entry.options)

    async def options_changed(_hass, _entry):
        nonlocal last_options
        # Recipient and permission updates must not reset inbox tracking.
        if not coordinator.closing and _entry.options != last_options:
            if last_options.get("recipient") != _entry.options.get("recipient"):
                coordinator.alerts.cancel_all("settings_changed")
            paused_changed = last_options.get("pause_mesh") != _entry.options.get(
                "pause_mesh"
            )
            gateway_changed = any(
                last_options.get(k) != _entry.options.get(k) for k in web.OPTION_KEYS
            )
            satellite_changed = any(
                last_options.get(k) != _entry.options.get(k) for k in web.SATELLITE_KEYS
            )
            if paused_changed or gateway_changed:
                coordinator.web.cancel()
                coordinator.web = web.Reader()
            if paused_changed or satellite_changed:
                coordinator.satellite.cancel()
                coordinator.satellite = web.Reader()
            if paused_changed or gateway_changed or satellite_changed:
                coordinator.clear_telemetry()
                coordinator.data.pop("web", None)
                if not paused_changed and not _entry.options.get("pause_mesh"):
                    hass.async_create_task(coordinator.async_request_refresh())
            if paused_changed:
                coordinator._satellite_targets.clear()
                coordinator.clear_node_addresses()
                coordinator.cancel_client_retry()
                coordinator.monitor.pause()
                coordinator.alerts.observe()
                for key in (
                    *metrics.NETWORK,
                    *router.METRICS,
                    *router.FLAGS,
                    *mesh.ROUTER_META,
                    "mesh",
                    "watched",
                    "node_rows",
                    "_blocked_ids",
                    "_firmware_status",
                    "_firmware_code",
                    "_transport_interrupted",
                ):
                    if key != "operation_mode":
                        coordinator.data.pop(key, None)
                if coordinator.data.get("uplink_source") in (
                    "mesh",
                    "mesh_and_wan",
                    "wan_link",
                    "conflict",
                ):
                    cellular.track_uplink(coordinator.data, {}, int(time()))
                coordinator.data.update(coordinator.monitor.health)
                coordinator.data["mesh_source"] = (
                    "paused" if _entry.options.get("pause_mesh") else "unavailable"
                )
                if not _entry.options.get("pause_mesh"):
                    hass.async_create_task(coordinator.async_request_refresh())
            removed = (
                last_options.get("watch", {}).keys()
                - _entry.options.get("watch", {}).keys()
            )
            if last_options.get("watch") != _entry.options.get("watch"):
                coordinator.monitor.sync_watch()
            last_options = dict(_entry.options)
            coordinator.setup_inbox_timer()
            coordinator.client_choices = (0, None, {})
            coordinator.async_update_listeners()
            if removed:
                await coordinator.alerts.retire_clients(removed)

    entry.async_on_unload(entry.add_update_listener(options_changed))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    registry = hass.data.setdefault(DOMAIN, {})
    entries = registry.setdefault("active", set())
    if not entries:
        services.register(hass)
        entries.add(entry.entry_id)
        async_when_setup(hass, "frontend", panel.async_register)
    else:
        entries.add(entry.entry_id)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Release every platform and its coordinator listener."""
    entry.runtime_data.closing = True
    entry.runtime_data.clear_node_addresses()
    entry.runtime_data.cancel_client_retry()
    entry.runtime_data.setup_inbox_timer()
    entry.runtime_data.alerts.cancel_all()
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        entry.runtime_data.closing = False
        entry.runtime_data.setup_inbox_timer()
        return False
    await entry.runtime_data.alerts.stop()
    await entry.runtime_data.monitor.store.async_save(
        entry.runtime_data.monitor.export()
    )
    entries = hass.data[DOMAIN]["active"]
    entries.discard(entry.entry_id)
    if not entries:
        services.unregister(hass)
        panel.remove(hass)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove only this gateway's local rules, cooldowns and delivery history."""
    await alerts.store_for(hass, entry).async_remove()
    await mesh.store_for(hass, entry).async_remove()
