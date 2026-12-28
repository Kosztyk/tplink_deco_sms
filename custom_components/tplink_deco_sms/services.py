"""HA admin actions and the common SMS submission path."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from time import monotonic, time

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_admin_service

from . import api, clients, mailbox, mesh, metrics, router
from .const import CONF_INTERVAL, DEFAULT_INTERVAL, DOMAIN
from .coordinator import AdminGuard, direct_admin

_TARGET = {vol.Optional("entry_id"): str}
_CURSOR = vol.All(vol.Coerce(int), vol.Range(min=0, max=2147483647))
_CLIENT_ACTIONS = ("block", "unblock", "prioritize", "unprioritize")
_COMMANDS = (
    "guest_on",
    "guest_off",
    "led_on",
    "led_off",
    "scan",
    "optimize",
    *_CLIENT_ACTIONS,
)
_SCHEMAS = {
    "list_gateways": vol.Schema({}),
    "get_overview": vol.Schema(_TARGET),
    "list_alerts": vol.Schema({vol.Required("entry_id"): str}),
    "set_alert": vol.Schema(
        {
            vol.Required("entry_id"): str,
            vol.Required("operation"): vol.In(
                ("toggle", "save", "delete", "timing", "configure", "filters", "review")
            ),
            vol.Optional("id"): str,
            vol.Optional("enabled"): bool,
            vol.Optional("preview"): str,
            vol.Optional("rule"): dict,
        }
    ),
    "mailbox_action": vol.Schema(
        {
            vol.Required("entry_id"): str,
            vol.Required("command"): vol.In(("read", "read_all", "delete")),
            vol.Required("confirm"): bool,
            vol.Optional("box", default="inbox"): vol.In(("inbox", "outbox")),
            vol.Optional("message_id"): int,
            vol.Optional("timestamp"): int,
            vol.Optional("from_id"): int,
        }
    ),
    "router_info": vol.Schema(_TARGET),
    "client_controls": vol.Schema({vol.Required("entry_id"): str}),
    "router_command": vol.Schema(
        {
            vol.Required("entry_id"): str,
            vol.Required("command"): vol.In(_COMMANDS),
            vol.Required("confirm"): bool,
            vol.Optional("target"): str,
        }
    ),
    "get_sms": vol.Schema(
        {
            **_TARGET,
            vol.Optional("box", default="inbox"): vol.In(["inbox", "outbox"]),
            vol.Optional("amount", default=8): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=8)
            ),
            vol.Optional("from_id"): _CURSOR,
            vol.Optional("start_id"): _CURSOR,
        }
    ),
    "send_sms": vol.Schema(
        {
            **_TARGET,
            vol.Required("to"): str,
            vol.Required("message"): str,
            vol.Optional("manual", default=False): bool,
        }
    ),
    "send_status": vol.Schema({**_TARGET, vol.Required("message_id"): _CURSOR}),
}


def _gateways(hass):
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and not entry.runtime_data.closing
    ]


def _target(hass, requested):
    entries = _gateways(hass)
    if requested is not None:
        entries = [e for e in entries if e.entry_id == requested]
    elif len(hass.config_entries.async_entries(DOMAIN)) != 1:
        raise ServiceValidationError("Select exactly one TP-Link Deco SMS gateway.")
    if len(entries) != 1:
        raise ServiceValidationError("The selected Deco is unavailable.")
    return entries[0]


def _gateway(entry):
    coordinator = entry.runtime_data
    reading = coordinator.data or {}
    live = coordinator.last_update_success
    try:
        api._check_sms(reading.get("components", {}))
        legacy = True
    except api.UnsupportedSMS:
        legacy = False
    enabled = entry.data.get("send_enabled") is True
    return {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "send_enabled": enabled,
        "unread_messages": reading.get("unread_messages") if live else None,
        "online": live,
        "mailbox": legacy and live,
        "mailbox_actions": legacy
        and live
        and reading.get("components", {}).get("sms", {}).get("version") == 1,
        "external_automations": entry.options.get("external_automations") is True,
        "inbox_seconds": (
            entry.options.get("inbox_seconds")
            or entry.data.get(CONF_INTERVAL, DEFAULT_INTERVAL)
        )
        if entry.data.get("poll_inbox")
        else 0,
        "sms_ready": mesh.ready(entry, reading, live),
        "can_send": enabled
        and live
        and legacy
        and reading.get("sim_status") in (None, "ready"),
        "recipient_configured": bool(entry.options.get("recipient")),
        "router_controls": entry.options.get("router_controls") is True,
        "poll_inbox": entry.data.get("poll_inbox") is True,
        "interval": entry.data.get(CONF_INTERVAL, DEFAULT_INTERVAL),
    }


def _overview(hass, entry):
    attributes = (
        "cellular_backup_enabled",
        "cellular_wan",
        "ethernet_wan",
        "wan_link_status",
        "wan_link_read",
        "wan_link_ipv4",
        "wan_link_ipv6",
        "unread_messages",
        "network_type",
        "operator",
        "signal_strength",
        "signal_strength_lte",
        "sim_status",
        "roaming_status",
        "data_roaming",
        "data_usage_available",
        "mobile_data",
        "data_usage",
        "data_allowance",
        "uplink_rate",
        "downlink_rate",
        "sms_status",
        "modem_status",
        "data_status",
        "inbox_status",
        "backup_status",
    )
    coordinator = entry.runtime_data
    data = coordinator.data if coordinator.last_update_success else {}
    ids = {
        k: er.async_get(hass).async_get_entity_id(
            platform, DOMAIN, f"{entry.entry_id}_{k}"
        )
        for k, platform in (
            ("send_enabled", "switch"),
            ("sms", "notify"),
            ("refresh", "button"),
            ("signal_strength", "sensor"),
            ("data_usage", "sensor"),
            ("downlink_rate", "sensor"),
            *(
                (key, "sensor")
                for key in (
                    "cpu",
                    "memory",
                    "down",
                    "up",
                    "active_alerts",
                    "last_sms_time",
                    "tracked_clients",
                    "security_incidents",
                    "data_used_percent",
                    "rsrp",
                    "rsrq",
                    "snr",
                    "uplink_rate",
                    "band2_4_clients",
                    "band5_clients",
                    "wired_clients",
                    "guest_clients",
                )
            ),
        )
    }
    return {
        "gateway": _gateway(entry),
        "client_entities": {
            ident: {
                k: er.async_get(hass).async_get_entity_id(
                    "sensor", DOMAIN, f"{entry.entry_id}_client_{ident}_{k}"
                )
                for k in ("down", "up", "signal_dbm")
            }
            for ident in entry.options.get("watch", {})
        },
        "entities": ids,
        "mobile": {
            **{k: data.get(k) for k in (*attributes, *metrics.MOBILE, *metrics.FLAGS)},
            **coordinator.monitor.meta,
        },
        "router": {
            key: data[key]
            for key in (*router.METRICS, *router.FLAGS)
            if data.get(key) is not None
        },
        "router_health": {key: data.get(key) for key in mesh.ROUTER_META},
        "router_units": {
            k: u for k, u in router.METRICS.items() if u and data.get(k) is not None
        },
        "network": {
            k: metrics.value(coordinator, "gateway", None, k) if data else None
            for k in metrics.NETWORK
        },
        "alerts": coordinator.alerts.counts(),
        "mesh": mesh.snapshot(hass, entry),
    }


@contextmanager
def _translate_errors():
    try:
        yield
    except api.UnsupportedSMS:
        raise ServiceValidationError(
            "The original Inbox/Sent interface is unavailable."
        ) from None
    except api.RouterRejected as err:
        raise HomeAssistantError(
            f"The Deco rejected the request (code {err.code})."
        ) from None
    except (api.InvalidAuth, api.HostKeyChanged):
        raise HomeAssistantError(
            "Check the gateway key and owner sign-in in Devices & services."
        ) from None
    except (api.CannotConnect, api.ProtocolError):
        raise HomeAssistantError(
            "No verified Deco response. Check the current state before retrying."
        ) from None
    except ValueError:
        raise ServiceValidationError(
            "Invalid SMS, mailbox cursor or unsupported router request."
        ) from None


async def submit(
    entry, message, to=None, *, source="action", name=None, guard=None, ticket=None
):
    """Use one gateway lock, one permission and one cooldown for every send path."""
    coordinator = entry.runtime_data
    triggered_at = ticket.triggered_at if ticket is not None else time()
    submitted_at = None
    engine = getattr(coordinator, "alerts", None)
    destination = entry.options.get("recipient") if to is None else to
    if to is None and not destination:
        raise ServiceValidationError("Set the SMS alert recipient in Configure first.")

    def check():
        if guard:
            guard()
        if source == "alert" and not _gateway(entry)["can_send"]:
            raise ServiceValidationError("SMS interface or SIM unavailable.")
        if (
            source in ("action", "automation", "notify")
            and entry.options.get("external_automations") is not True
        ):
            raise ServiceValidationError(
                "External SMS automations are disabled in Configure."
            )
        if coordinator.closing or entry.data.get("send_enabled") is not True:
            raise ServiceValidationError(
                "SMS sending is off. Enable Allow sending SMS first."
            )
        if to is None and entry.options.get("recipient") != destination:
            raise ServiceValidationError(
                "The default recipient changed. Check your alert."
            )

    def reserve():
        nonlocal submitted_at
        check()
        if (
            coordinator.last_send is not None
            and monotonic() - coordinator.last_send < 10
        ):
            raise ServiceValidationError(
                "Wait at least 10 seconds between SMS submissions."
            )
        coordinator.last_send = monotonic()
        submitted_at = time()
        if ticket is not None:
            engine.submitted(ticket, submitted_at)

    try:
        check()
        with _translate_errors():
            api.validate_sms(destination, message)
            result = await coordinator.execute(
                api.send_sms, destination, message, guard=reserve
            )
    except HomeAssistantError as exc:
        if not isinstance(exc, ServiceValidationError) and hasattr(
            coordinator, "record_result"
        ):
            coordinator.record_result(
                {
                    "status": "error",
                    "reason": "SMS request failed. Check gateway status and Sent before retrying.",
                }
            )
        if engine and not (ticket is not None and ticket.cancelled):
            engine.remember(
                source,
                "blocked" if isinstance(exc, ServiceValidationError) else "error",
                name,
                triggered_at=triggered_at,
                submitted_at=submitted_at,
            )
        raise
    if hasattr(coordinator, "record_result"):
        coordinator.record_result(result)
    if engine:
        engine.remember(
            source,
            result["status"],
            name,
            result.get("id"),
            triggered_at=triggered_at,
            submitted_at=submitted_at,
        )
    coordinator.hass.bus.async_fire(
        "tplink_deco_sms_send_result", {"entry_id": entry.entry_id, **result}
    )
    if source == "notify" and result["status"] != "sent":
        raise HomeAssistantError(
            "The modem did not confirm sending. Check Sent before retrying."
        )
    return result


async def _router(call, entry):
    coordinator = entry.runtime_data
    if call.service == "router_info":
        result = await coordinator.execute(router.inspect_router)
        return result

    user = await direct_admin(call.hass, call.context)

    def check_admin():
        if not user.is_active or not user.is_admin:
            raise Unauthorized(context=call.context)
        if coordinator.closing or entry.options.get("router_controls") is not True:
            raise ServiceValidationError("Router controls are off.")

    check_admin()
    if call.service == "client_controls":
        choices, refs = await coordinator.execute(
            clients.listing, guard=AdminGuard(call.context, check_admin)
        )
        await direct_admin(call.hass, call.context)
        check_admin()
        coordinator.client_choices = (monotonic(), call.context.user_id, refs)
        asyncio.get_running_loop().call_later(120, refs.clear)
        return {"clients": choices}

    if call.data["confirm"] is not True:
        raise ServiceValidationError("An administrator must confirm router changes.")
    command, target = call.data["command"], call.data.get("target")
    fn = router.apply
    guard = check_admin
    if command in _CLIENT_ACTIONS:
        selection = getattr(coordinator, "client_choices", (0, None, {}))
        started, owner, refs = selection
        if owner != user.id or target not in refs:
            raise ServiceValidationError(
                "Reload the client list before selecting a client."
            )

        def check_selection():
            check_admin()
            if (
                coordinator.client_choices is not selection
                or not 0 <= monotonic() - started < 120
            ):
                raise ServiceValidationError(
                    "Reload the client list before trying again."
                )

        check_selection()
        guard = check_selection
        target = refs.pop(target)
        fn = clients.apply
    result = await coordinator.execute(
        fn, command, target, guard=AdminGuard(call.context, guard)
    )
    if hasattr(coordinator, "monitor"):
        coordinator.monitor.clear_router()
        coordinator.data.pop("_blocked_ids", None)
        await coordinator.async_request_refresh()
    return result


async def handle(call):
    hass, data = call.hass, call.data
    if call.service == "list_gateways":
        return {"gateways": [_gateway(e) for e in _gateways(hass)]}
    entry = _target(hass, data.get("entry_id"))
    coordinator = entry.runtime_data
    if call.service == "get_overview":
        return _overview(hass, entry)
    if call.service in ("list_alerts", "set_alert", "mailbox_action"):
        await direct_admin(call.hass, call.context)
        if call.service == "list_alerts":
            return coordinator.alerts.listing()
        if call.service == "set_alert":
            return await coordinator.alerts.change(data)

        def guard():
            if (
                coordinator.closing
                or data["confirm"] is not True
                or not _gateway(entry)["mailbox_actions"]
            ):
                raise ServiceValidationError(
                    "An unlocked SMS v1 mailbox and confirmation are required."
                )

        guard()
        with _translate_errors():
            outcome = await coordinator.execute(
                mailbox.apply,
                data["command"],
                data["box"],
                data.get("message_id"),
                data.get("timestamp"),
                data.get("from_id"),
                guard=guard,
            )
        if data["command"] == "delete" and hasattr(coordinator, "monitor"):
            total = data["box"] + "_total"
            coordinator.monitor.meta.pop(total, None)
            coordinator.data.pop(total, None)
            coordinator.monitor.save()
            coordinator.async_update_listeners()
        if type(outcome.get("unread_messages")) is int and not coordinator.closing:
            coordinator.data = {
                **coordinator.data,
                "unread_messages": outcome["unread_messages"],
            }
            coordinator.async_update_listeners()
        return outcome
    if call.service == "send_sms":
        name = coordinator.alerts.initiator(call.context)
        if data.get("manual"):
            await direct_admin(call.hass, call.context)
            if name:
                raise Unauthorized(context=call.context)
            source = "manual"
        else:
            source = (
                "automation"
                if name or not call.context.user_id or call.context.parent_id
                else "action"
            )
        result = await submit(
            entry, data["message"], data["to"], source=source, name=name
        )
        if not call.return_response:
            if result["status"] in ("failed", "unknown"):
                raise HomeAssistantError(
                    "SMS submission failed or could not be confirmed. Check Sent before retrying."
                )
            return None
        return result
    with _translate_errors():
        if call.service in ("router_info", "client_controls", "router_command"):
            return await _router(call, entry)
        if call.service == "get_sms":
            if "from_id" in data and "start_id" in data:
                raise ServiceValidationError("Use a single page cursor.")
            page = await coordinator.execute(
                api.list_messages,
                data["box"],
                data["amount"],
                data.get("start_id"),
                data.get("from_id"),
            )
            if (
                "from_id" not in data
                and "start_id" not in data
                and not coordinator.closing
            ):
                coordinator.monitor.mailbox(data["box"], page)
                coordinator.data.pop(data["box"] + "_total", None)
                coordinator.data = {**coordinator.data, **coordinator.monitor.meta}
                coordinator.async_update_listeners()
            return page
        if call.service == "send_status":
            result = await coordinator.execute(api.send_status, data["message_id"])
            coordinator.alerts.reconcile(result)
            coordinator.record_result(result, reconcile=True)
            hass.bus.async_fire(
                "tplink_deco_sms_send_result", {"entry_id": entry.entry_id, **result}
            )
            return result
    raise ServiceValidationError("Unknown Deco SMS action.")


def register(hass):
    for action, schema in _SCHEMAS.items():
        async_register_admin_service(
            hass,
            DOMAIN,
            action,
            handle,
            schema,
            supports_response=SupportsResponse.OPTIONAL
            if action == "send_sms"
            else SupportsResponse.ONLY,
        )


def unregister(hass):
    for action in _SCHEMAS:
        hass.services.async_remove(DOMAIN, action)
