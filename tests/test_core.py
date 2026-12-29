"""Isolated test with real Home Assistant Core 2026.12.3, frontend and Paramiko.

Run python3 -B tests/test_core.py [path-to-extracted-package]
No existing configuration is read. Socket connections are denied and Deco
transport responses are synthetic. Pip resolution stays disabled.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import shutil
import socket
import sys
import tempfile
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

from homeassistant import bootstrap, loader
from homeassistant.components import frontend
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import __version__
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

DOMAIN = "tplink_deco_sms"
ROUTE = "tplink-deco-sms"
ROOT = Path(__file__).resolve().parents[1]
PHONE = "+12025550144"


def entry_b4():
    return ConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=1,
        unique_id=None,
        source="user",
        title="TP-Link Deco SMS (192.0.2.1)",
        options={},
        subentries_data=(),
        discovery_keys=MappingProxyType({}),
        data={
            "host": "192.0.2.1",
            "port": 22,
            "host_key_sha256": "a" * 64,
            "poll_seconds": 300,
            "email": "owner@example.invalid",
            "password": "mock-only",
            "send_enabled": False,
            "poll_inbox": True,
            "event_content": False,
        },
    )


def mock_fetch(*args, **kwargs):
    assert kwargs["port"] == 22
    return {
        "mesh": {
            "nodes_status": "ok",
            "clients_status": "ok",
            "available": True,
            "nodes": [
                {
                    "id": "a" * 24,
                    "master": True,
                    "name": "Hall",
                    "online": True,
                    "internet": True,
                    "inet_connection_type": "ewan",
                    "cpu": 15.8,
                    "memory": 68.3,
                },
                {
                    "id": "b" * 24,
                    "name": "Patio",
                    "master": False,
                    "online": True,
                    "wired": True,
                },
            ],
            "cpu": 15.8,
            "memory": 68.3,
            "down": 12.5,
            "up": 3,
            "clients": [
                {
                    "name": "Laptop",
                    "id": "d" * 24,
                    "link": "band5",
                    "network": "guest",
                    "up": 3.0,
                },
                {
                    "name": "Tablet",
                    "id": "e" * 24,
                    "link": "band2_4",
                    "network": "main",
                },
            ],
            "counts": {
                "reported_clients": 2,
                "tracked_clients": 2,
                "node_count": 2,
                "online_nodes": 2,
                "main_clients": 1,
                "guest_clients": 1,
                "band5_clients": 1,
                "band2_4_clients": 1,
                "wired_clients": 0,
            },
        },
        "router": {
            "guest_open": False,
            "_blocked_ids": [],
            "dhcp_leases": 2,
            "main_wifi": True,
            "band2_4_width": 20,
            "router_observed": "2026-12-27T00:00:00+00:00",
            "update_available": False,
        },
        "sms_status": "ok",
        "inbox_status": "ok",
        "modem_status": "ok",
        "data_status": "ok",
        "backup_status": "ok",
        "unread_messages": 0,
        "components": {
            "sms": {"version": 1, "lock": 0},
            "mobile_cpe": {"version": 1, "lock": 0},
        },
        "backup": {"type": "lte", "enabled": True, "status": "ok", "mode": "router"},
        "cellular_backup_enabled": True,
        "sim_status": "ready",
        "network_type": "lte",
        "operator": "Test LTE",
        "signal_strength": 100,
        "roaming_status": False,
        "data_roaming": True,
        "mobile_data": True,
        "data_usage_available": True,
        "data_usage": 1500,
        "data_allowance": 2000000,
        "downlink_rate": 0,
        "uplink_rate": 0,
        "error_codes": {},
        "inbox": {"messages": []},
    }


def panel(hass, version):
    p = hass.data[frontend.DATA_PANELS][ROUTE]
    assert p.require_admin and p.show_in_sidebar and p.sidebar_title
    assert version in json.dumps(p.config), p.config
    if version != "0.1.0b4":
        assert p.config_panel_domain is None, (
            "The gear must open options instead of the sidebar"
        )
    return p


async def standalone_test(hass, entry, action, owner, user):
    from unittest.mock import Mock

    from homeassistant.exceptions import Unauthorized

    from custom_components.tplink_deco_sms import api, diagnostics

    assert not hass.config_entries.async_entries("tplink_deco")
    registry = er.async_get(hass)

    def state(key, kind="sensor"):
        eid = registry.async_get_entity_id(kind, DOMAIN, f"{entry.entry_id}_{key}")
        assert eid, key
        return hass.states.get(eid).state

    assert state("node_count") == "2"
    assert state("online_nodes") == "2"
    assert state("guest_clients") == "1"
    assert state("reported_clients") == "2"
    assert state("tracked_clients") == "2"
    assert state("cpu") == "15.8"
    assert state("active_uplink") == "ethernet"
    assert state("mesh_source") == "standalone"
    assert state("sms_ready", "binary_sensor") == "off"
    assert state("dhcp_leases") == "2"
    assert state("node_" + "b" * 24 + "_online", "binary_sensor") == "on"
    co = entry.runtime_data
    addresses = {"a" * 24: "02:11:22:33:44:A0", "b" * 24: "02:11:22:33:44:B0"}
    original = api.fetch

    def addressed_fetch(*args, **kwargs):
        result = original(*args, **kwargs)
        kwargs["monitor"].keywords["node_addresses"].update(addresses)
        return result

    with patch.object(api, "fetch", addressed_fetch):
        await co.async_refresh()

    handler, schema = hass.data["websocket_api"][DOMAIN + "/node_addresses"]
    message = {"id": 91, "type": DOMAIN + "/node_addresses", "entry_id": entry.entry_id}
    with patch.object(co, "execute", side_effect=AssertionError("Extra router read")):
        con = Mock(user=user)
        try:
            handler(hass, con, schema(message))
        except Unauthorized:
            pass
        con.send_result.assert_not_called()
        con = Mock(user=owner)
        handler(hass, con, schema({**message, "entry_id": "missing"}))
        con.send_error.assert_called_once()
        con.send_result.assert_not_called()
        handler(hass, con, schema(message))
        con.send_result.assert_called_once_with(91, {"addresses": addresses})

    info = await action(DOMAIN, "get_overview", {"entry_id": entry.entry_id})
    assert info["mesh"]["available"]
    assert info["mesh"]["clients"][0]["link"] == "band5"
    assert "_blocked_ids" not in json.dumps(info)
    handler, schema = hass.data["websocket_api"][DOMAIN + "/watch"]
    ident = "d" * 24
    message = {
        "id": 90,
        "type": DOMAIN + "/watch",
        "entry_id": entry.entry_id,
        "enabled": True,
        "client_id": ident,
    }
    con = Mock(user=user)
    try:
        handler(hass, con, schema(message))
    except Unauthorized:
        pass
    assert not entry.options.get("watch")
    con = Mock(user=owner)
    handler(hass, con, schema({**message, "client_id": "z" * 24}))
    assert not entry.options.get("watch")
    handler(hass, con, schema(message))
    await hass.async_block_till_done()
    assert entry.options["watch"] == {ident: "Laptop"}
    assert state("client_" + ident + "_presence", "device_tracker") == "home"
    assert state("client_" + ident + "_link") == "band5"
    assert state("client_" + ident + "_up") == "3.0"
    assert state("client_" + ident + "_online", "binary_sensor") == "on"
    opts = dict(entry.options)
    hass.config_entries.async_update_entry(
        entry, options={**opts, "access_switches": True, "router_controls": True}
    )
    await hass.async_block_till_done()
    assert state("client_" + ident + "_internet_access", "switch") == "on"
    switch = registry.async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_client_{ident}_internet_access"
    )
    try:
        await action(
            "switch", "turn_off", {"entity_id": switch}, who=user, response=False
        )
    except HomeAssistantError:
        pass
    else:
        raise AssertionError("Non-admin access change")
    hass.states.async_set("vacuum.existing_robot", "docked")
    rules = await action(DOMAIN, "list_alerts", {"entry_id": entry.entry_id})
    # First discovery sets a baseline without labelling the whole home as new.
    assert rules["discovery"]["devices"]
    assert not any(d["new"] for d in rules["discovery"]["devices"])
    local = [r for r in rules["rules"] if r["condition"] == "local"]
    assert len(local) >= 18 and not any(r["enabled"] for r in local)
    assert any(r["id"] == "d_away_" + ident for r in local)
    persisted = json.dumps(
        [
            info,
            rules,
            await diagnostics.async_get_config_entry_diagnostics(hass, entry),
            co.data,
            co.monitor.export(),
            entry.options,
            [(s.state, dict(s.attributes)) for s in hass.states.async_all()],
        ],
        default=str,
    )
    assert all(value not in persisted for value in addresses.values())
    assert co.node_addresses() == addresses
    hass.config_entries.async_update_entry(entry, options={**opts, "pause_mesh": True})
    await hass.async_block_till_done()
    assert not co._node_addresses and not co.node_addresses()
    assert state("mesh_source") == "paused"
    assert state("reported_clients") == "unavailable"
    assert state("client_" + ident + "_presence", "device_tracker") == "unavailable"
    assert state("data_used_percent") != "unavailable"
    hass.config_entries.async_update_entry(entry, options=opts)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert not co.node_addresses()
    assert state("mesh_source") == "standalone"
    assert state("client_" + ident + "_presence", "device_tracker") == "home"
    for prefix in ("away", "return", "roam"):
        await entry.runtime_data.alerts.change(
            {"operation": "toggle", "enabled": True, "id": f"d_{prefix}_{ident}"}
        )
    handler(hass, con, schema({**message, "enabled": False}))
    await hass.async_block_till_done()
    assert state("client_" + ident + "_presence", "device_tracker") == "unavailable"
    assert not any(key.endswith(ident) for key in entry.runtime_data.alerts.enabled)
    handler(hass, con, schema(message))
    await hass.async_block_till_done()
    assert not any(
        r["enabled"]
        for r in entry.runtime_data.alerts.listing()["rules"]
        if r["id"].endswith(ident)
    )
    handler(hass, con, schema({**message, "enabled": False}))
    await hass.async_block_till_done()
    print(
        "Standalone mesh, client alert disarming on removal and re-selection, router telemetry, admin watchlist, access guard, paused state and alert defaults OK"
    )


async def validate_blueprints(hass, entry):
    from homeassistant.components.automation.config import async_validate_config_item

    for name, inputs in [
        (
            "entity_state",
            {"watch_entity": "binary_sensor.offline_node", "message": "Example"},
        ),
        (
            "persistent_notification",
            {"notification_id": "test_id", "message": "Example"},
        ),
        ("incoming", {}),
    ]:
        result = await async_validate_config_item(
            hass,
            "automation",
            {
                "alias": "Offline fixture",
                "use_blueprint": {
                    "path": f"{DOMAIN}/{name}.yaml",
                    "input": {
                        "gateway": entry.entry_id,
                        **inputs,
                    },
                },
            },
        )
        assert result
    print("All three alert blueprints validated with real automation schemas")


async def verify_router_guards(hass, entry, action, owner, user):
    """Exercise all action checks. Never perform a router operation."""
    router = await hass.async_add_executor_job(
        importlib.import_module, f"custom_components.{DOMAIN}.router"
    )
    clients = await hass.async_add_executor_job(
        importlib.import_module, f"custom_components.{DOMAIN}.clients"
    )
    base = {"entry_id": entry.entry_id}
    command = {**base, "command": "led_on", "confirm": True}

    async def denied(name, data, who):
        try:
            await action(DOMAIN, name, data, who=who)
        except HomeAssistantError:
            return
        raise AssertionError(f"Unexpected success calling {name}")

    mock_client = ("00:11:22:33:44:55", "Demo", False, False)
    with (
        patch.object(router, "apply", return_value={"status": "verified"}) as change,
        patch.object(
            clients, "listing", return_value=([{"ref": "once"}], {"once": mock_client})
        ) as listing,
        patch.object(
            clients, "apply", return_value={"status": "verified"}
        ) as changed_client,
    ):
        await denied("router_command", command, owner)
        await denied("client_controls", base, owner)
        assert not listing.called and not change.called
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "router_controls": True}
        )
        await denied("router_command", {**command, "confirm": False}, owner)
        await denied("router_command", command, user)
        await denied("router_command", command, None)
        assert not change.called
        assert (await action(DOMAIN, "router_command", command))["status"] == "verified"
        assert change.call_count == 1
        choices = await action(DOMAIN, "client_controls", base)
        assert mock_client[0] not in json.dumps(choices)
        target = {**command, "command": "block", "target": choices["clients"][0]["ref"]}
        await action(DOMAIN, "router_command", target)
        await denied("router_command", target, owner)
        assert changed_client.call_count == 1
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "router_controls": False}
        )
    print("Mocked router opt-in, confirmation, administrator and one-use checks OK")


async def verify_offline_timing(hass, entry, action, calls, user):
    """Run a simulated Robot incident through the real HA services and timers."""
    gateway = {"entry_id": entry.entry_id}
    vacuum = "vacuum.robot_fixture"
    hass.states.async_set(vacuum, "docked")
    definition = {
        "entity_id": vacuum,
        "condition": "equals",
        "value": "unavailable",
        "severity": "unavailable",
        "name": "Robot offline",
        "message": "Robot offline",
        "cooldown_minutes": 15,
    }
    await action(
        DOMAIN, "set_alert", {**gateway, "operation": "save", "rule": definition}
    )

    def offline(listing):
        return next(
            r for r in listing["rules"] if r["entity_id"] == vacuum and r["custom"]
        )

    async def listing():
        return await action(DOMAIN, "list_alerts", gateway)

    async def finished():
        async with asyncio.timeout(5):
            while offline(result := await listing())["pending"] is not None:
                await asyncio.sleep(0.05)
        return result

    async def disconnect():
        hass.states.async_set(vacuum, "unavailable")
        await hass.async_block_till_done()

    async def recover():
        hass.states.async_set(vacuum, "docked")
        await hass.async_block_till_done()

    initial = offline(await listing())
    assert not initial["enabled"] and not initial["timing_overridden"]
    assert (initial["hold_seconds"], initial["cooldown_minutes"]) == (15, 15)
    target = {**gateway, "id": initial["id"]}
    edit = {
        **target,
        "operation": "timing",
        "rule": {"hold_seconds": 1, "cooldown_minutes": 3},
    }
    try:
        await action(DOMAIN, "set_alert", edit, who=user)
    except HomeAssistantError:
        pass
    else:
        raise AssertionError("A non-admin edited alert timing")

    await action(
        DOMAIN, "set_alert", {**target, "operation": "toggle", "enabled": True}
    )
    entry.runtime_data.last_send = None
    before = len(calls)
    await disconnect()
    waiting = await listing()
    timer = offline(waiting)["pending"]
    assert timer["stage"] == "waiting"
    assert timer["due_at"] - timer["triggered_at"] == 15
    assert 0 < timer["due_at"] - waiting["server_time"] <= 15
    assert len(calls) == before

    await recover()
    cleared = await listing()
    assert offline(cleared)["pending"] is None
    cancelled = cleared["history"][0]
    assert cancelled["name"] == definition["name"]
    assert (cancelled["status"], cancelled["reason"]) == ("cancelled", "recovered")
    assert cancelled["triggered_at"] == timer["triggered_at"]
    assert cancelled.get("submitted_at") is None
    assert not entry.runtime_data.alerts.handles and len(calls) == before

    edited = offline(await action(DOMAIN, "set_alert", edit))
    assert edited["enabled"] and edited["custom"]
    assert (edited["hold_seconds"], edited["cooldown_minutes"]) == (1, 3)
    # A second recovery also cancels the shortened timer before dispatch.
    await disconnect()
    assert offline(await listing())["pending"]
    hass.states.async_set(vacuum, "docked")
    stale_history = (await finished())["history"]
    assert len(stale_history) == len(cleared["history"]) + 1
    stale = stale_history[0]
    assert (stale["status"], stale["reason"]) == ("cancelled", "recovered")
    assert stale.get("submitted_at") is None and len(calls) == before

    await disconnect()
    pending = offline(await listing())["pending"]
    assert pending["due_at"] - pending["triggered_at"] == 1
    assert len(calls) == before
    result = await finished()
    submitted = result["history"][0]
    assert len(calls) == before + 1 and calls[-1][0][-2] == PHONE
    assert "Robot offline" in calls[-1][0][-1]
    assert submitted["name"] == definition["name"]
    assert (submitted["source"], submitted["status"]) == ("alert", "sent")
    assert submitted["triggered_at"] == pending["triggered_at"]
    assert pending["due_at"] <= submitted["submitted_at"] <= submitted["time"]
    assert PHONE not in json.dumps(result["history"])
    await recover()
    await disconnect()
    skipped = (await listing())["history"][0]
    assert (skipped["status"], skipped["reason"]) == ("skipped", "cooldown")
    assert skipped.get("submitted_at") is None
    assert len(calls) == before + 1
    await recover()
    print(
        "Robot offline countdown, recovery, timing permission, mock send timestamps and cooldown OK"
    )


async def start_alerts(hass, entry):
    """Deliver Core's start event when testing a fresh setup or a reload."""
    from homeassistant.core import CoreState

    if hass.state is not CoreState.running:
        # bootstrap.async_from_config_dict prepares HA, then normal Core emits this event.
        hass.bus.async_fire("homeassistant_started")
        await hass.async_block_till_done()
    assert entry.runtime_data.alerts._active


async def verify_alerts(hass, entry, action, calls, owner, user, entities):
    """Exercise direct entity alerts through real HA service and state dispatch."""
    await start_alerts(hass, entry)
    alerts = entry.runtime_data.alerts
    gateway = {"entry_id": entry.entry_id}
    smoke = "binary_sensor.unit_smoke"
    fault = "binary_sensor.other"
    temp = "sensor.fixture_temperature"
    hass.states.async_set(temp, "30")
    hass.states.async_set(smoke, "off")
    hass.states.async_set(fault, "off")

    async def publish(entity, state, **attrs):
        hass.states.async_set(entity, state, attrs)
        await asyncio.sleep(0.035)
        await hass.async_block_till_done()

    async def change(operation, **kw):
        return await action(
            DOMAIN, "set_alert", {**gateway, "operation": operation, **kw}
        )

    async def deny(service, payload, who):
        try:
            await action(DOMAIN, service, payload, who=who)
        except HomeAssistantError:
            return
        raise AssertionError("Unexpected permission for " + service)

    # Disable outside callers even though the SIM and a destination are configured.
    hass.config_entries.async_update_entry(
        entry,
        options={**entry.options, "external_automations": False, "inbox_seconds": 60},
    )
    await hass.async_block_till_done()
    assert entry.runtime_data._inbox_seconds == 60
    assert hass.states.get(entities["sms"]).state == "unavailable"
    entry.runtime_data.last_send = None
    start = len(calls)
    for who in [user, None]:
        await deny("list_alerts", gateway, who)
        await deny(
            "set_alert",
            {**gateway, "operation": "toggle", "id": "abc", "enabled": True},
            who,
        )
        await deny(
            "send_sms", {**gateway, "manual": True, "to": PHONE, "message": "test"}, who
        )
    await deny("send_sms", {**gateway, "to": PHONE, "message": "test"}, None)
    await deny("send_sms", {**gateway, "to": PHONE, "message": "test"}, owner)
    await publish(smoke, "on")
    settings = await change(
        "save",
        rule={
            "entity_id": smoke,
            "severity": "critical",
            "condition": "equals",
            "value": "on",
            "name": "Unit smoke",
            "message": "Critical - Unit smoke",
            "cooldown_minutes": 5,
        },
    )
    items = settings["rules"]
    assert not any(r["enabled"] for r in items)
    critical = next(r for r in items if r["name"] == "Unit smoke")
    assert critical["active"]
    assert critical["hold_seconds"] == 0
    key = critical["id"]
    await change("toggle", id=key, enabled=True)
    await publish(fault, "on")
    await publish(smoke, "on", battery=83)
    await publish(smoke, "on", battery=82)
    assert len(calls) == start
    await publish(smoke, "off")
    await publish(fault, "off")
    assert len(calls) == start
    await publish(smoke, "on")
    assert len(calls) == start + 1, alerts.history
    assert calls[-1][0][-1] == "Critical - Unit smoke" and calls[-1][0][-2] == PHONE
    await publish(smoke, "off")
    await publish(smoke, "on")
    assert len(calls) == start + 1
    assert alerts.history[0]["status"] == "skipped"
    await change("toggle", id=key, enabled=False)
    await publish(smoke, "off")
    await publish(smoke, "on")
    assert len(calls) == start + 1
    print(
        "All rules off by default, activation only, attribute updates, cooldown and permissions OK"
    )
    body = {
        "entity_id": temp,
        "condition": "above",
        "value": "25",
        "severity": "warning",
        "name": "Warm",
        "hold_seconds": 0,
        "cooldown_minutes": 2,
        "message": "A very private alert",
    }
    for invalid in [
        {"value": "NaN"},
        {"hold_seconds": -1},
        {"message": "x" * 161},
        {"entity_id": "sensor.absent"},
        {"severity": "unknown"},
        {"enabled": True},
        {"cooldown_minutes": 0},
    ]:
        await deny(
            "set_alert",
            {**gateway, "operation": "save", "rule": {**body, **invalid}},
            owner,
        )
    settings = await change("save", rule=body)
    manual = next(
        r for r in settings["rules"] if r["custom"] and r["entity_id"] == temp
    )
    assert not manual["enabled"]
    uid = manual["id"]
    await change("toggle", id=uid, enabled=True)
    entry.runtime_data.last_send = None

    async def temperature(value):
        hass.states.async_set(temp, str(value))
        await asyncio.sleep(0.035)
        await hass.async_block_till_done()

    await temperature(31)
    assert len(calls) == start + 1
    await temperature(20)
    await temperature(29)
    assert len(calls) == start + 2 and calls[-1][0][-1] == body["message"]
    assert not any(s in json.dumps(alerts.history) for s in (PHONE, body["message"]))
    updated = await change("save", id=uid, rule={**body, "hold_seconds": 2})
    assert not next(r for r in updated["rules"] if r["id"] == uid)["enabled"]
    await change("toggle", id=uid, enabled=True)
    alerts.last.clear()
    entry.runtime_data.last_send = None
    await temperature(20)
    await temperature(30)
    assert uid in alerts.pending
    await temperature(19)
    assert uid not in alerts.pending
    await temperature(30)
    assert uid in alerts.pending
    await change("toggle", id=uid, enabled=False)
    assert not alerts.pending and not alerts.handles
    await change("delete", id=uid)
    assert set(alerts.custom) == {key}
    print(
        "Custom create, edit, numeric crossing, fixed text, clear/disable while pending, delete OK"
    )
    result = await action(
        DOMAIN,
        "send_sms",
        {**gateway, "manual": True, "to": PHONE, "message": "manual"},
    )
    assert result["status"] == "sent" and alerts.history[0]["source"] == "manual"
    mailbox = await hass.async_add_executor_job(
        importlib.import_module, "custom_components.tplink_deco_sms.mailbox"
    )
    with patch.object(
        mailbox,
        "apply",
        return_value={"status": "verified", "affected": 1, "unread_messages": 0},
    ) as update:
        args = {
            **gateway,
            "command": "read",
            "message_id": 88,
            "timestamp": 1234,
            "confirm": True,
        }
        await deny("mailbox_action", args, None)
        await deny("mailbox_action", args, user)
        await deny("mailbox_action", {**args, "confirm": False}, owner)
        update.assert_not_called()
        entry.runtime_data.data["unread_messages"] = 1
        await action(DOMAIN, "mailbox_action", args)
        update.assert_called_once()
        assert entry.runtime_data.data["unread_messages"] == 0
    assert len(calls) == start + 3
    await change("toggle", id=key, enabled=True)
    print(
        "Separate manual send, mailbox permission, acknowledgement and unread refresh OK"
    )
    from datetime import UTC, datetime, timedelta

    event_entity = "automation.notificare_exemplu"

    async def run_reminder(state, stamp, **extra):
        hass.states.async_set(
            event_entity,
            state,
            {"friendly_name": "Notificare exemplu", "last_triggered": stamp, **extra},
        )
        await asyncio.sleep(0.035)
        await hass.async_block_till_done()

    await run_reminder("on", None)
    reminder = next(r for r in alerts.listing()["rules"] if r["source"] == "reminder")
    assert (
        not reminder["active"]
        and not reminder["enabled"]
        and reminder["severity"] == "info"
    )
    await run_reminder("on", datetime.now(UTC))
    await change("toggle", id=reminder["id"], enabled=True)
    entry.runtime_data.last_send = None
    await run_reminder("off", None)
    await run_reminder("on", datetime.now(UTC))
    await run_reminder("on", datetime.now(UTC) - timedelta(days=1))
    assert len(calls) == start + 3
    stamp = datetime.now(UTC)
    await run_reminder("on", stamp)
    assert len(calls) == start + 4 and calls[-1][0][-1] == "Info - Notificare exemplu"
    await run_reminder("on", stamp, current=1)
    await change("toggle", id=reminder["id"], enabled=False)
    await run_reminder("on", datetime.now(UTC))
    assert len(calls) == start + 4
    print(
        "Selected reminder runs once, off/on, stale timestamps and disabled reminders ignored OK"
    )
    co = entry.runtime_data
    api = importlib.import_module("custom_components.tplink_deco_sms.api")
    fetch = api.fetch
    usage = [750]

    def quota(*args, **kw):
        data = fetch(*args, **kw)
        data.update(data_usage=usage[0], data_allowance=1000)
        return data

    with patch.object(api, "fetch", quota):
        await co.async_refresh()
        await change("toggle", id="d_data_80", enabled=True)
        assert not co.alerts.pending
        co.last_send = None
        usage[0] = 810
        await co.async_refresh()
        await asyncio.sleep(0.075)
        await hass.async_block_till_done()
        assert len(calls) == start + 5, co.alerts.history
        assert calls[-1][0][-1] == "Warning - Mobile data at 80%"
        assert co.data["last_sms_result"] == "sent"
        assert co.alerts.counts()["active_warning"] == 1
        await co.async_refresh()
        await change("toggle", id="d_data_80", enabled=False)
        await co.async_refresh()
        assert len(calls) == start + 5
        assert co.alerts.counts()["active_warning"] == 0
        assert not co.alerts.pending
        from homeassistant.components import persistent_notification

        with patch.object(persistent_notification, "async_create") as local_notice:
            co.record_result({"id": 992, "status": "failed", "reason": "Modem busy"})
            local_notice.assert_called_once()
            assert co.data["last_sms_reason"] == "Modem busy"
            assert len(calls) == start + 5
    print(
        "New independent alert, one simulated threshold submission, HA failure notice, counts and no retry OK"
    )
    await verify_offline_timing(hass, entry, action, calls, user)
    return key, len(calls)


async def verify_discovered_alerts(hass, entry, action, calls, user):
    """Use Core's event dispatchers, states, registry and services with a mock modem."""
    from homeassistant.components import persistent_notification as pn
    from homeassistant.helpers import issue_registry as ir

    gateway = {"entry_id": entry.entry_id}
    engine = entry.runtime_data.alerts
    prior = dict(engine.enabled)
    count = len(calls)
    smoke = "binary_sensor.discovery_smoke"
    temp = "sensor.discovery_temperature"

    async def settle():
        await hass.async_block_till_done()
        await asyncio.sleep(0.04)
        await hass.async_block_till_done()

    async def read():
        return (await action(DOMAIN, "list_alerts", gateway))["rules"]

    async def edit(key, operation, **kwargs):
        return (
            await action(
                DOMAIN,
                "set_alert",
                {**gateway, "id": key, "operation": operation, **kwargs},
            )
        )["rules"]

    async def toggle(key, on=True):
        return await edit(key, "toggle", enabled=on)

    # New suggestions never arm themselves or change existing rules.
    hass.states.async_set(
        smoke, "off", {"device_class": "smoke", "friendly_name": "Sample alarm"}
    )
    temp_attrs = {"device_class": "temperature", "unit_of_measurement": "°C"}
    hass.states.async_set(temp, "18", temp_attrs)
    rows = await read()
    assert not any(r["source"] == "floorplan" for r in rows)
    auto = [r for r in rows if r["source"] == "discovery"]
    assert not any(r["enabled"] for r in auto)
    alarm = next(
        r for r in auto if r["entity_id"] == smoke and r["category"] == "safety"
    )
    hot = next(r for r in auto if r["entity_id"] == temp and r["condition"] == "above")
    assert alarm["severity"] == "critical" and alarm["hold_seconds"] == 0
    assert {r["value"] for r in auto if r["category"] == "system"} == {
        "repairs",
        "notifications",
    }
    assert prior == engine.enabled and len(calls) == count

    entry.runtime_data.last_send = None
    await edit(alarm["id"], "toggle", enabled=True, preview=alarm["preview"])
    hass.states.async_set(smoke, "on", {"device_class": "smoke"})
    await settle()
    assert len(calls) == count + 1 and calls[-1][0][-1] == alarm["message"]
    count = len(calls)
    hass.states.async_set(smoke, "on", {"device_class": "smoke", "battery": 71})
    await settle()
    assert len(calls) == count and alarm["id"] not in engine.pending
    rows = await toggle(alarm["id"], False)
    assert not next(r for r in rows if r["id"] == alarm["id"])["enabled"]
    hass.states.async_set(smoke, "off", {"device_class": "smoke"})
    await settle()

    # Controller permissions and fixed content with re-confirmation.
    params = {
        "message": "Check temperature",
        "value": "26",
        "severity": "critical",
        "hold_seconds": 0,
        "cooldown_minutes": 2,
    }
    try:
        await action(
            DOMAIN,
            "set_alert",
            {**gateway, "operation": "configure", "rule": params, "id": hot["id"]},
            who=user,
        )
    except HomeAssistantError:
        pass
    else:
        raise AssertionError("Non-admin could configure discovery")
    await toggle(hot["id"])
    await edit(hot["id"], "configure", rule=params)
    assert hot["id"] not in engine.enabled
    hass.states.async_set(temp, "27", temp_attrs)
    await toggle(hot["id"])
    await settle()
    assert len(calls) == count
    entry.runtime_data.last_send = None
    hass.states.async_set(temp, "26", temp_attrs)
    await settle()
    hass.states.async_set(temp, "27", temp_attrs)
    await settle()
    assert len(calls) == count + 1 and calls[-1][0][-1] == params["message"]
    count = len(calls)
    assert all(engine.enabled[k] == r for k, r in prior.items())
    print(
        "Automatic discovery, direct smoke activation, permissions and threshold edge OK"
    )

    # Persistent notifications use the public callback, without sending
    # notification IDs, titles or bodies. Exclude our own error/preview notices.
    secret = "private fixture payload"
    key = "h_notifications"
    pn.async_create(hass, secret, notification_id="private_test_original")
    await settle()
    await edit(key, "timing", rule={"hold_seconds": 60, "cooldown_minutes": 1})
    await toggle(key)
    pn.async_create(hass, secret, notification_id="private_test_original")
    pn.async_create(hass, secret, notification_id="deco_sms_alert_preview")
    pn.async_create(hass, secret, notification_id="deco_bulk_mock")
    entry.runtime_data.notice(secret)
    await settle()
    assert key not in engine.pending
    pn.async_create(hass, secret, notification_id="private_test_delayed")
    await settle()
    assert key in engine.pending
    pn.async_dismiss(hass, "private_test_delayed")
    await settle()
    assert key not in engine.pending and len(calls) == count
    await edit(key, "timing", rule={})
    entry.runtime_data.last_send = None
    pn.async_create(hass, secret, notification_id="private_test_ok")
    await settle()
    assert (
        len(calls) == count + 1 and calls[-1][0][-1] == engine.enabled[key]["message"]
    )
    assert secret not in calls[-1][0][-1]
    await toggle(key, False)
    count = len(calls)
    print("Core notifications, dismissal, self-notice suppression and fixed SMS OK")

    def repair(domain, issue_id):
        ir.async_create_issue(
            hass,
            domain,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="test",
            translation_placeholders={"details": secret},
        )

    key = "h_repairs"
    repair("sample", "private_test_existing")
    await settle()
    await edit(key, "timing", rule={"hold_seconds": 30, "cooldown_minutes": 1})
    await toggle(key)
    repair("sample", "private_test_existing")
    repair(DOMAIN, "private_test_self")
    await settle()
    assert key not in engine.pending
    repair("sample", "private_test_one")
    repair("sample", "private_test_two")
    await settle()
    assert key in engine.pending
    ir.async_delete_issue(hass, "sample", "private_test_one")
    await settle()
    assert key in engine.pending
    ir.async_ignore_issue(hass, "sample", "private_test_two", True)
    await settle()
    assert key not in engine.pending and len(calls) == count
    await edit(key, "timing", rule={})
    entry.runtime_data.last_send = None
    repair("sample", "private_test_new")
    await settle()
    assert (
        len(calls) == count + 1 and calls[-1][0][-1] == engine.enabled[key]["message"]
    )
    assert secret not in calls[-1][0][-1]
    assert all(
        marker not in json.dumps(engine.snapshot())
        for marker in (secret, "private_test_")
    )
    await toggle(key, False)
    assert not engine._system_listeners
    print(
        "Core repairs, grouping, ignored and removed issues, no stored event details OK"
    )
    return hot["id"]


async def verify_discovery_filters(hass, entry, action, calls, user):
    """Run discovery through Core's real entity, device and area registries."""
    from time import time

    from homeassistant.config_entries import SOURCE_IGNORE
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr

    gateway = {"entry_id": entry.entry_id}
    engine = entry.runtime_data.alerts
    armed = dict(engine.enabled)
    sent = len(calls)
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    studio = ar.async_get(hass).async_get_or_create("Test studio")
    loft = ar.async_get(hass).async_get_or_create("Test loft")

    async def read():
        return await action(DOMAIN, "list_alerts", gateway)

    def update(current, operation, **extra):
        return {
            **gateway,
            "operation": operation,
            "preview": current["discovery"]["revision"],
            **extra,
        }

    async def reject(payload, **kwargs):
        try:
            await action(DOMAIN, "set_alert", payload, **kwargs)
        except HomeAssistantError:
            return
        raise AssertionError("Unexpected discovery change")

    async def apply(current, **fields):
        settings = {**defaults, **fields} if fields else {}
        return await action(
            DOMAIN, "set_alert", update(current, "filters", rule=settings)
        )

    def suggestions(current):
        return {
            r["entity_id"]: r
            for r in current["rules"]
            if r["source"] == "discovery" and r["condition"] != "system"
        }

    def new_devices(current):
        return {d["id"] for d in current["discovery"]["devices"] if d["new"]}

    # Ignored config entries let us register independent synthetic providers
    # without setting up any additional integration or network connection.
    async def provider(domain):
        cfg = ConfigEntry(
            domain=domain,
            version=1,
            minor_version=1,
            source=SOURCE_IGNORE,
            unique_id=domain,
            data={},
            options={},
            title=domain,
            subentries_data=(),
            discovery_keys=MappingProxyType({}),
        )
        await hass.config_entries.async_add(cfg)
        return cfg

    def register(cfg, slug, serial):
        device = devices.async_get_or_create(
            config_entry_id=cfg.entry_id,
            identifiers={(cfg.domain, "fixture_id_" + slug)},
            name="Identical name",
            manufacturer="Sample Devices",
            model="Example",
            serial_number=serial,
        )
        entity = registry.async_get_or_create(
            "binary_sensor",
            cfg.domain,
            "private_fixture_" + slug,
            suggested_object_id=slug,
            original_name="Problem",
            has_entity_name=True,
            config_entry=cfg,
            device_id=device.id,
        )
        hass.states.async_set(entity.entity_id, "off", {"device_class": "problem"})
        return entity

    current = await read()
    defaults = current["discovery"]["settings"]
    assert defaults == {
        "filter_media": True,
        "hide_unavailable": False,
        "unavailable_days": 7,
        "integrations": [],
        "devices": [],
        "areas": [],
        "entities": [],
    }
    current = await action(DOMAIN, "set_alert", update(current, "review"))
    assert not new_devices(current)
    local, other = await provider("fixture_lan"), await provider("fixture_cloud")
    serial = "AB19347XZ"
    first = register(local, "studio_local", serial)
    second = register(other, "studio_cloud", serial)
    separate = register(local, "separate_unit", "CZ81654YG")
    assert first.device_id != second.device_id
    for row in (first, second):
        devices.async_update_device(row.device_id, area_id=studio.id)
    registry.async_update_entity(second.entity_id, area_id=loft.id)
    await hass.async_block_till_done()
    # A user reviewing an old list must not mark new arrivals as seen.
    await reject(update(current, "review"))
    current = await read()
    rows = suggestions(current)
    a, b, c = first.entity_id, second.entity_id, separate.entity_id
    group = rows[a]["device_key"]
    assert rows[b]["device_key"] == group != rows[c]["device_key"]
    assert new_devices(current) == {group, rows[c]["device_key"]}
    shared = next(d for d in current["discovery"]["devices"] if d["id"] == group)
    assert len(shared["integrations"]) == 2
    assert not any(
        r["enabled"] for r in current["rules"] if r["entity_id"] in (a, b, c)
    )
    for private in (serial, "private_fixture_", "fixture_id_"):
        assert private not in json.dumps(current)
        assert private not in json.dumps(engine.snapshot())
    choices = current["discovery"]["choices"]
    for field, expected in {
        "devices": {first.device_id, second.device_id, separate.device_id},
        "entities": {a, b, c},
        "integrations": {local.domain, other.domain},
        "areas": {studio.id, loft.id},
    }.items():
        assert expected <= {x["id"] for x in choices[field]}
    for operation, extra in (
        ("review", {}),
        ("filters", {"rule": {**defaults, "areas": [studio.id]}}),
    ):
        await reject(update(current, operation, **extra), who=user)
        await reject(update(current, operation, **extra), who=None)
        await reject(update(current, operation, enabled=True, **extra))
    for bad in (
        {"unavailable_days": 0},
        {"unavailable_days": True},
        {"unavailable_days": 366},
        {"recipient": PHONE},
    ):
        await reject(update(current, "filters", rule={**defaults, **bad}))
    assert (await read())["discovery"] == current["discovery"]
    stale = update(current, "filters", rule={})
    for settings, visible in (
        ({"integrations": [local.domain]}, {b}),
        ({"devices": [second.device_id]}, {a, c}),
        ({"entities": [c]}, {a, b}),
        ({"areas": [studio.id]}, {b, c}),
        ({"areas": [loft.id]}, {a, c}),
    ):
        current = await apply(current, **settings)
        assert set(suggestions(current)) & {a, b, c} == visible
        assert current["discovery"]["hidden"]["excluded"] > 0
    await reject(stale)
    # A review covers only visible device groups. Temporarily excluding a
    # new device must not implicitly mark that device as reviewed.
    current = await apply(current, entities=[c])
    assert new_devices(current) == {group}
    current = await action(DOMAIN, "set_alert", update(current, "review"))
    assert not new_devices(current)
    current = await apply(current)
    assert set(suggestions(current)) >= {a, b, c}
    assert current["discovery"]["settings"] == defaults
    assert new_devices(current) == {rows[c]["device_key"]}
    print(
        "Registry identity, cross-integration grouping, privacy, permissions and exclusion scopes OK"
    )

    virtual = "media_player.test_airplay"
    offline = "media_player.test_stale"
    playing = "media_player.test_receiver"
    old, recent = "camera.test_old", "camera.test_recent"
    hass.states.async_set(virtual, "idle", {"friendly_name": "Test AirPlay"})
    hass.states.async_set(offline, "unavailable")
    hass.states.async_set(playing, "playing")
    hass.states.async_set(old, "unavailable", timestamp=time() - 9 * 86400)
    hass.states.async_set(recent, "unavailable")
    current = await read()
    assert set(suggestions(current)) & {virtual, offline, playing, old, recent} == {
        playing,
        old,
        recent,
    }
    assert current["discovery"]["hidden"]["media"] >= 2
    # The original 0.1.2 failure: a player changes state after the editor opens.
    # The filter operation must succeed without acknowledging arriving devices.
    stale_review = update(current, "review")
    hass.states.async_set(playing, "unavailable")
    newcomer = "camera.arriving_during_edit"
    hass.states.async_set(newcomer, "idle")
    current = await apply(current, entities=[recent])
    assert recent not in suggestions(current)
    assert suggestions(current)[newcomer]["device_key"] in new_devices(current)
    await reject(stale_review)
    assert (await read())["discovery"] == current["discovery"]
    hass.states.async_set(playing, "playing")
    print(
        "Unrelated state and registry changes allow a filter save without reviewing new devices OK"
    )
    current = await apply(current, filter_media=False, hide_unavailable=True)
    assert set(suggestions(current)) & {virtual, offline, playing, old, recent} == {
        virtual,
        offline,
        playing,
        recent,
    }
    assert current["discovery"]["hidden"]["unavailable"] >= 1
    current = await apply(current, hide_unavailable=True, unavailable_days=10)
    assert old in suggestions(current)

    # A real media player can disappear after approval. Its offline alert must
    # stay visible and keep its existing deadline even when filters change.
    player = suggestions(current)[playing]
    target = {**gateway, "operation": "toggle", "id": player["id"]}
    await action(
        DOMAIN, "set_alert", {**target, "enabled": True, "preview": player["preview"]}
    )
    hass.states.async_set(playing, "unavailable")
    await hass.async_block_till_done()
    current = await read()
    timer = suggestions(current)[playing]["pending"]
    assert timer and timer["due_at"] - timer["triggered_at"] == 15
    current = await apply(current, entities=[playing])
    assert suggestions(current)[playing]["pending"] == timer
    from custom_components.tplink_deco_sms import diagnostics

    snapshot = json.dumps(engine.snapshot(), sort_keys=True)
    detail = (await diagnostics.async_get_config_entry_diagnostics(hass, entry))[
        "alerts"
    ]
    assert snapshot == json.dumps(engine.snapshot(), sort_keys=True)
    selected = next(
        row
        for row in detail["rules"]
        if row["diagnostic_ref"] == player["diagnostic_ref"]
    )
    assert selected["enabled"] and selected["pending"] and selected["active"]
    assert selected["hold_seconds"] == 15 and not selected["source_missing"]
    assert detail["summary"]["enabled_alerts"] == len(engine.enabled)
    assert detail["discovery"]["protected"] >= 1
    for private in (
        playing,
        player["id"],
        player["message"],
        engine.snapshot()["diagnostic_key"],
        PHONE,
    ):
        assert private not in json.dumps(detail)
    print(
        "Read-only alert diagnostics, protected player, private reference and pending delay OK"
    )
    hass.states.async_set(playing, "playing")
    await hass.async_block_till_done()
    assert not engine.pending
    current = await action(DOMAIN, "set_alert", {**target, "enabled": False})
    assert playing not in suggestions(current)

    # The existing temperature override and custom offline switch stay
    # armed. Their unconfigured sibling suggestions can still be excluded.
    protected = ["sensor.discovery_temperature", "vacuum.robot_fixture"]
    current = await apply(current, entities=protected)
    assert current["discovery"]["protected"] >= 1
    saved = [r for r in current["rules"] if r["entity_id"] in protected]
    assert len(saved) == 2 and all(r["enabled"] and not r["missing"] for r in saved)
    assert {r["source"] for r in saved} == {"custom", "discovery"}
    assert engine.enabled == armed and not engine.pending
    assert len(calls) == sent
    # A device detected after the review must remain new across two reloads.
    reviewed = await action(DOMAIN, "set_alert", update(current, "review"))
    assert not new_devices(reviewed)
    # Adding a second provider for an already reviewed device should not
    # introduce a new device or make two successive read-only scans disagree.
    alias = register(other, "same_unit_again", "CZ81654YG")
    current = await read()
    assert not new_devices(current)
    assert suggestions(current)[alias.entity_id]["device_key"] == rows[c]["device_key"]
    assert (await read())["discovery"]["revision"] == current["discovery"]["revision"]
    extra = register(local, "after_review", "Z87413KER")
    current = await read()
    key = suggestions(current)[extra.entity_id]["device_key"]
    assert new_devices(current) == {key}
    print(
        "Media filtering, unavailable duration, saved alert protection and explicit review OK"
    )
    return current["discovery"]["settings"], key


async def stage_alert_upgrades(hass, entry):
    """Load a 0.1.4 selection and a 0.1.5 draft through the real SMS store."""
    from custom_components.tplink_deco_sms.alerts import store_for

    store = store_for(hass, entry)
    state = await store.async_load()
    saved = {
        "id": "f_" + "a" * 32,
        "source": "floorplan",
        "custom": False,
        "entity_id": "binary_sensor.private_alarm",
        "name": "Approved private alarm",
        "message": "Use the approved SMS",
        "severity": "critical",
        "condition": "floorplan",
        "value": "opaque-existing-token",
        "hold_seconds": 1,
        "cooldown_minutes": 7,
    }
    key = saved["id"]
    state["enabled"][key] = saved
    state["timings"][key] = {"hold_seconds": 1, "cooldown_minutes": 7}
    state["last"][key] = 1700000000
    state["history"].insert(
        0,
        {
            "source": "alert",
            "status": "sent",
            "time": 1700000000,
            "name": saved["name"],
        },
    )
    draft_id = "c_" + "b" * 32
    state["custom"][draft_id] = {
        "id": draft_id,
        "source": "custom",
        "custom": True,
        "entity_id": "binary_sensor.other",
        "name": "Private warning",
        "message": "Former approved text",
        "severity": "warning",
        "review_required": True,
        "condition": "equals",
        "value": "",
        "hold_seconds": 0,
        "cooldown_minutes": 7,
    }
    await store.async_save(state)
    return saved, draft_id


async def verify_legacy_review(hass, entry, action, calls, draft_id, target):
    """Only explicit review, saving and re-enabling can arm an existing draft."""
    from homeassistant.helpers import issue_registry as ir

    from custom_components.tplink_deco_sms import diagnostics

    await start_alerts(hass, entry)
    registry = ir.async_get(hass)
    issue_id = f"alert_review_{entry.entry_id}"
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue and issue.severity == ir.IssueSeverity.WARNING
    assert issue.translation_key == "alert_review" and not issue.is_fixable
    gateway = {"entry_id": entry.entry_id}
    rows = (await action(DOMAIN, "list_alerts", gateway))["rules"]
    drafts = [r for r in rows if r.get("review_required")]
    assert len(drafts) == 1
    draft = drafts[0]
    assert draft["id"] == draft_id and draft["source"] == "custom"
    assert draft["value"] == "" and not draft["enabled"] and not draft["active"]
    assert draft["name"] == "Private warning"
    assert draft["message"] == "Former approved text"
    assert draft["entity_id"] == "binary_sensor.other"
    assert (draft["hold_seconds"], draft["cooldown_minutes"]) == (0, 7)
    assert not any(r["source"] == "floorplan" for r in rows)
    report = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
    for private in (draft["name"], draft["message"], draft["entity_id"], draft_id):
        assert private not in json.dumps(report)
        assert private not in json.dumps(issue.translation_placeholders)

    async def change(operation, **kwargs):
        result = await action(
            DOMAIN,
            "set_alert",
            {**gateway, "id": draft_id, "operation": operation, **kwargs},
        )
        return next(r for r in result["rules"] if r["id"] == draft_id)

    sent = len(calls)
    await action("switch", "turn_on", target, response=False)
    await hass.async_block_till_done()
    assert entry.data["send_enabled"]
    try:
        await change("toggle", enabled=True)
    except HomeAssistantError:
        pass
    else:
        raise AssertionError("A draft was armed without a reviewed condition")
    hass.states.async_set(draft["entity_id"], "on")
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id)
    settings = {
        name: draft[name]
        for name in (
            "name",
            "entity_id",
            "message",
            "severity",
            "hold_seconds",
            "cooldown_minutes",
        )
    }
    saved = await change(
        "save", rule={**settings, "condition": "equals", "value": "on"}
    )
    assert not saved.get("review_required") and not saved["enabled"]
    assert not registry.async_get_issue(DOMAIN, issue_id)
    assert (await change("toggle", enabled=True))["enabled"]
    await hass.async_block_till_done()
    assert len(calls) == sent and not entry.runtime_data.alerts.pending
    hass.states.async_set(draft["entity_id"], "off")
    await hass.async_block_till_done()
    hass.states.async_set(draft["entity_id"], "on")
    await asyncio.sleep(0.05)
    await hass.async_block_till_done()
    assert len(calls) == sent + 1 and calls[-1][0][-1] == draft["message"], (
        entry.runtime_data.alerts.history[:2]
    )
    print("0.1.5 draft persistence, warning, lockout and explicit review OK")


async def verify_entity_alerts(hass, entry, action, calls, saved):
    """Use Core state and registry events without importing a second integration."""
    from homeassistant.helpers import issue_registry as ir

    from custom_components.tplink_deco_sms import diagnostics

    registry = er.async_get(hass)
    engine = entry.runtime_data.alerts
    gateway = {"entry_id": entry.entry_id}
    before = len(calls)
    key, source = saved["id"], saved["entity_id"]

    async def read():
        await hass.async_block_till_done()
        return await action(DOMAIN, "list_alerts", gateway)

    async def toggle(row, enabled):
        data = {**gateway, "operation": "toggle", "enabled": enabled, "id": row["id"]}
        if enabled:
            data["preview"] = row["preview"]
        return await action(DOMAIN, "set_alert", data)

    def selected(result):
        return next(r for r in result["rules"] if r["id"] == key)

    def warning():
        return ir.async_get(hass).async_get_issue(
            DOMAIN, f"entity_alerts_unavailable_{entry.entry_id}"
        )

    def sensor(uid, slug, provider="sample_provider"):
        return registry.async_get_or_create(
            "binary_sensor",
            provider,
            uid,
            suggested_object_id=slug,
            original_device_class="problem",
            hidden_by=er.RegistryEntryHider.INTEGRATION,
        ).entity_id

    # Loading the SMS entry before the matching sensor must leave the approval
    # intact but suspended. The original source is free to operate independently.
    hass.states.async_set(source, "off", {"device_class": "smoke"})
    missing = await read()
    assert (
        missing["entity_alerts"]["enabled"] == missing["entity_alerts"]["missing"] == 1
    )
    assert selected(missing)["enabled"] and selected(missing)["source_missing"]
    assert not selected(missing)["active"] and engine.last[key] == 1700000000
    assert warning() and warning().translation_placeholders == {"count": "1"}
    assert any(
        h.get("name") == saved["name"] and h["time"] == 1700000000
        for h in missing["history"]
    )
    duplicate = next(
        r
        for r in missing["rules"]
        if r["source"] == "discovery"
        and r["entity_id"] == source
        and r["value"] == "on"
    )
    await toggle(duplicate, True)

    monitor = sensor(key, "private_problem")
    details = {
        "device_class": "problem",
        "alert_monitor": True,
        "alert_id": saved["value"],
        "source_entity_id": source,
        "alert_name": "Current problem label",
        "description": "Problem present",
        "severity": "critical",
        "offline": False,
        "matches": [{"condition": "equals", "value": "on"}],
    }
    incident = "2026-01-01T10:00:00+00:00"

    async def publish(occurrence=None, acknowledged=False, **override):
        attrs = {
            **details,
            "occurrence_id": occurrence,
            "acknowledged": acknowledged,
            **override,
        }
        hass.states.async_set(
            monitor, "on" if occurrence and not acknowledged else "off", attrs
        )
        return await read()

    # Neither a lookalike entity nor a repurposed unique ID may inherit a saved approval.
    assert selected(await publish(incident, alert_id="replacement"))["source_missing"]
    assert selected(await publish(incident, source_entity_id="binary_sensor.mismatch"))[
        "source_missing"
    ]
    assert selected(await publish(incident, matches=[{"condition": "equals"}]))[
        "source_missing"
    ]
    hass.states.async_remove(monitor)
    await read()
    first = await publish(incident)
    assert (
        first["entity_alerts"]["binary"] == 1 and not first["entity_alerts"]["missing"]
    )
    row = selected(first)
    assert not warning()
    assert row["source"] == "entity" and row["entity_id"] == monitor
    assert row["enabled"] and row["active"] and not row["source_missing"]
    assert row["message"] == saved["message"] and row["timing_overridden"]
    assert (row["hold_seconds"], row["cooldown_minutes"]) == (1, 7)
    assert row["pending"] is None and len(calls) == before
    shadow = next(r for r in first["rules"] if r["id"] == duplicate["id"])
    assert shadow["enabled"] and shadow["shadowed"] and not shadow["active"]
    assert not any(
        r["source"] == "discovery" and r["entity_id"] == monitor for r in first["rules"]
    )
    report = json.dumps(
        await diagnostics.async_get_config_entry_diagnostics(hass, entry)
    )
    for private in (
        key,
        saved["message"],
        source,
        saved["value"],
        monitor,
        details["alert_name"],
        incident,
    ):
        assert private not in report

    # The original and the published entity can change together. Only the
    # published entity may start a countdown while the approval covers both.
    await publish()
    hass.states.async_set(source, "on", {"device_class": "smoke"})
    assert selected(await publish(incident))["pending"]
    assert duplicate["id"] not in engine.pending
    ack = selected(await publish(incident, acknowledged=True))
    assert ack["acknowledged"] and not ack["active"] and key not in engine.pending
    assert selected(await publish(incident))["pending"] is None
    hass.states.async_set(source, "off", {"device_class": "smoke"})
    await publish()
    assert selected(await publish(incident))["pending"]
    assert selected(await publish())["pending"] is None
    assert selected(await publish(incident))["pending"]
    hass.states.async_set(monitor, "unavailable")
    assert selected(await read())["source_missing"] and key not in engine.pending
    assert selected(await publish(incident))["pending"] is None
    assert len(calls) == before and engine.last[key] == 1700000000
    await toggle(shadow, False)

    # Home Assistant permits two platforms to claim the same unique_id.
    # An ambiguous match must cancel a held SMS and suspend the selection.
    await publish()
    assert selected(await publish(incident))["pending"]
    conflict = sensor(key, "second_problem", "second_provider")
    hass.states.async_set(
        conflict, "on", {**details, "occurrence_id": incident, "acknowledged": False}
    )
    assert selected(await read())["source_missing"] and key not in engine.pending
    assert warning()
    hass.states.async_remove(conflict)
    resumed = selected(await read())
    assert resumed["active"] and not resumed["pending"] and len(calls) == before
    assert not warning()

    # Reconnect with an ongoing alert and reload the gateway. A later fresh
    # activation uses the exact approved message and cooldown only once.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await start_alerts(hass, entry)
    engine = entry.runtime_data.alerts
    restored = selected(await read())
    assert restored["active"] and restored["enabled"] and restored["pending"] is None
    assert engine.last[key] == 1700000000 and len(calls) == before
    await publish()
    entry.runtime_data.last_send = None
    pending = selected(await publish("2026-01-01T10:01:00+00:00"))["pending"]
    assert pending["due_at"] - pending["triggered_at"] == 1
    async with asyncio.timeout(5):
        while key in engine.pending:
            await asyncio.sleep(0.05)
    assert len(calls) == before + 1 and calls[-1][0][-1] == saved["message"]
    await publish()
    await publish("2026-01-01T10:02:00+00:00")
    assert engine.history[0]["reason"] == "cooldown" and len(calls) == before + 1
    await publish()

    # An offline sensor can trail its actual source by an event loop turn.
    # The source becoming healthy must immediately veto the countdown.
    vacuum = "vacuum.private_machine"
    offline = sensor("ordinary_provider_id", "private_machine_problem")
    offline_attrs = {
        **details,
        "alert_id": "unrelated-offline-token",
        "source_entity_id": vacuum,
        "alert_name": "Machine offline",
        "offline": True,
        "severity": "unavailable",
        "matches": [{"condition": "equals", "value": "unavailable"}],
        "acknowledged": False,
        "occurrence_id": None,
    }
    hass.states.async_set(vacuum, "docked")
    hass.states.async_set(offline, "off", offline_attrs)
    choice = next(r for r in (await read())["rules"] if r["entity_id"] == offline)
    assert (
        choice["source"] == "entity"
        and not choice["enabled"]
        and choice["hold_seconds"] == 15
    )
    await toggle(choice, True)
    hass.states.async_set(vacuum, "unavailable")
    await hass.async_block_till_done()
    assert choice["id"] not in engine.pending
    hass.states.async_set(offline, "on", {**offline_attrs, "occurrence_id": incident})
    await hass.async_block_till_done()
    ticket = engine.pending[choice["id"]]
    assert ticket.due_at - ticket.triggered_at == 15
    hass.states.async_set(vacuum, "docked")
    await hass.async_block_till_done()
    assert choice["id"] not in engine.pending and len(calls) == before + 1
    await toggle(choice, False)
    print(
        "0.1.4 migration, registry identity, duplicate filtering, privacy, reconnect and recovery guards OK"
    )


async def verify_native_alert(hass, entry, action, calls):
    """Exercise a real built-in Alert entity, including its acknowledgement actions."""
    from homeassistant.setup import async_setup_component

    gateway = {"entry_id": entry.entry_id}
    engine = entry.runtime_data.alerts
    watched, native = "input_boolean.native_trigger", "alert.native_example"
    before = len(calls)
    hass.states.async_set(watched, "on")
    assert await async_setup_component(
        hass,
        "alert",
        {
            "alert": {
                "native_example": {
                    "entity_id": watched,
                    "name": "Native example",
                    "repeat": 60,
                    "skip_first": True,
                    "notifiers": [],
                }
            }
        },
    )

    async def read(expected):
        await hass.async_block_till_done()
        assert hass.states.get(native).state == expected
        listing = await action(DOMAIN, "list_alerts", gateway)
        assert listing["entity_alerts"]["native"] == 1
        found = [r for r in listing["rules"] if r["entity_id"] == native]
        assert len(found) == 1 and found[0]["source"] == "entity"
        return found[0]

    candidate = await read("on")
    key = candidate["id"]
    assert candidate["active"] and not candidate["enabled"]

    async def edit(operation, **data):
        await action(
            DOMAIN, "set_alert", {**gateway, "operation": operation, "id": key, **data}
        )

    await edit("toggle", enabled=True, preview=candidate["preview"])
    assert (await read("on"))["pending"] is None and len(calls) == before
    await edit("timing", rule={"hold_seconds": 30, "cooldown_minutes": 5})
    hass.states.async_set(watched, "off")
    assert not (await read("idle"))["active"]
    hass.states.async_set(watched, "on")
    assert (await read("on"))["pending"]
    await action("alert", "turn_off", {"entity_id": native}, response=False)
    ack = await read("off")
    assert ack["acknowledged"] and not ack["active"] and not ack["pending"]
    await action("alert", "turn_on", {"entity_id": native}, response=False)
    assert not (await read("on"))["pending"]
    hass.states.async_set(watched, "off")
    assert not (await read("idle"))["acknowledged"]
    assert len(calls) == before
    await edit("timing", rule={"hold_seconds": 0, "cooldown_minutes": 5})
    entry.runtime_data.last_send = None
    hass.states.async_set(watched, "on")
    await read("on")
    async with asyncio.timeout(5):
        while len(calls) == before:
            await asyncio.sleep(0.05)
    await hass.async_block_till_done()
    assert len(calls) == before + 1 and calls[-1][0][-1] == candidate["message"]
    hass.states.async_set(watched, "off")
    assert (await read("idle"))["pending"] is None
    await edit("toggle", enabled=False)
    assert key not in engine.enabled
    print(
        "Built-in HA Alert discovery, acknowledgement, silence on reopening and single SMS OK"
    )


async def run(hass, version):
    current = version != "0.1.0b4"
    api = await hass.async_add_executor_job(
        importlib.import_module, "custom_components.tplink_deco_sms.api"
    )
    calls = []

    def sent(*args, **kwargs):
        calls.append((args, kwargs))
        return {
            "id": 11,
            "status": "sent",
            "state_code": 1,
            "reason_code": 0,
            "saved": True,
        }

    messages = []

    def fetch(*args, **kwargs):
        data = mock_fetch(*args, **kwargs)
        data["inbox"]["messages"] = list(messages)
        return data

    received = []

    @callback
    def on_receive(event):
        received.append(event.data)

    hass.bus.async_listen("tplink_deco_sms_received", on_receive)
    api.fetch = fetch
    api.send_sms = sent
    entry = entry_b4()
    await hass.config_entries.async_add(entry)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED, (entry.state, entry.reason)
    assert entry.data["port"] == 22
    p = panel(hass, version)
    print(
        "Registered panel", p.sidebar_title, p.frontend_url_path, p.config_panel_domain
    )
    actions = set(hass.services.async_services()[DOMAIN])
    print("Registered actions", sorted(actions))
    assert {"get_sms", "send_sms", "send_status", "list_gateways"} <= actions
    from homeassistant.helpers.service import _load_services_file

    integration = await loader.async_get_integration(hass, DOMAIN)
    descriptions = await hass.async_add_executor_job(_load_services_file, integration)
    assert set(descriptions) == actions
    for name in actions:
        assert descriptions[name].get("name"), name
    registry = er.async_get(hass)
    entities = {
        r.translation_key: r.entity_id
        for r in er.async_entries_for_config_entry(registry, entry.entry_id)
    }

    def state(key):
        return hass.states.get(entities[key]).state

    print("Entity count", len(entities))
    assert state("inbox_status") == "ok" and state("sim_status") == "ready"
    assert state("unread_messages") == "0"
    assert state("cellular_backup_enabled") == "on"
    owner = await hass.auth.async_create_user("Local test admin")
    assert owner.is_admin
    user = await hass.auth.async_create_user(
        "Local test user", group_ids=["system-users"]
    )
    assert not user.is_admin

    async def action(domain, name, data, *, who=owner, response=True):
        return await hass.services.async_call(
            domain,
            name,
            data,
            blocking=True,
            return_response=response,
            context=Context(user_id=who.id if who is not None else None),
        )

    gateways = await action(DOMAIN, "list_gateways", {})
    assert not gateways["gateways"][0]["send_enabled"]
    assert not calls
    messages.append(
        {
            "id": 8,
            "time": 12345678,
            "from": "test-only",
            "unread": True,
            "content": "private",
        }
    )
    await entry.runtime_data.async_refresh()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert (
        len(received) == 1
        and "content" not in received[0]
        and "sender" not in received[0]
    )
    assert "private" not in json.dumps(entry.runtime_data.data)
    print("Single redacted incoming event across two polls OK")
    if current:
        assert {
            "client_controls",
            "router_command",
            "router_info",
            "get_overview",
        } <= actions
        await validate_blueprints(hass, entry)
        await standalone_test(hass, entry, action, owner, user)
        # Reproduce the b11 timeout with a live coordinator and scheduler.
        # Only the transport and timer delay are synthetic. No network is used.
        from custom_components.tplink_deco_sms import coordinator, diagnostics

        co = entry.runtime_data
        sequence = []

        def slow_fetch(*args, **kwargs):
            result = fetch(*args, **kwargs)
            sequence.append("read")
            if len(sequence) == 1:
                result["mesh"].update(
                    clients_status="timeout",
                    clients=[],
                    counts={"online_nodes": 2, "node_count": 2},
                    clients_ms=15000.0,
                )
                result["mesh"]["transport_interrupted"] = True
                result.pop("router", None)
            else:
                result["mesh"]["counts"].update(
                    reported_clients=None, coverage_gap=None
                )
                result["mesh"].update(
                    reported_source="unavailable",
                    speed_comparison={
                        "rows": 1,
                        "matched": 1,
                        "missing": 1,
                        "extra": 0,
                    },
                )
                result["router"].update(_firmware_status="ok")
            return result

        with (
            patch.object(api, "fetch", slow_fetch),
            patch.object(coordinator, "_CLIENT_RECHECK_SECONDS", 0.15),
        ):
            await co.async_refresh()
            first = await action(DOMAIN, "get_overview", {"entry_id": entry.entry_id})
            assert first["mesh"]["last_client_sample"]["total"] == 2, first["mesh"]
            assert first["mesh"]["retry_at"] and first["mesh"]["clients"] == []
            assert first["mobile"]["sms_status"] == "ok"
            assert first["network"]["tracked_clients"] is None
            for _ in range(130):
                await asyncio.sleep(0.05)
                if co.data.get("clients_status") == "ok":
                    break
            assert co.data.get("clients_status") == "ok", co.data.get("clients_status")
            assert sequence == ["read", "read"], sequence
            assert co.client_retry_at is None and co.client_rechecks == 1
            second = await action(DOMAIN, "get_overview", {"entry_id": entry.entry_id})
            assert second["mesh"]["last_client_sample"] is None
            assert second["mesh"]["reported"] is None
            assert second["network"]["tracked_clients"] == 2
            assert second["mesh"]["speed_comparison"]["matched"] == 1
            report = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
            assert report["firmware"]["status"] == "ok"
            assert report["client_recovery"]["rechecks"] == 1
            assert "Laptop" not in json.dumps(report)
            assert not calls and len(received) == 1
        await co.async_refresh()
        print(
            "Client timeout, one scheduled read, recovery, independent counts and no SMS replay OK"
        )
        assert state("send_enabled") == "off", entities
        assert state("sms") == "unavailable"
        options = hass.config_entries.options
        flow = await options.async_init(entry.entry_id)
        assert flow["type"] == "form", flow
        result = await options.async_configure(
            flow["flow_id"], user_input={"recipient": "bad", "router_controls": False}
        )
        assert result["type"] == "form" and result["errors"].get("recipient")
        result = await options.async_configure(
            flow["flow_id"],
            user_input={
                "recipient": PHONE,
                "router_controls": False,
                "external_automations": True,
                "inbox_seconds": 0,
            },
        )
        assert result["type"] == "create_entry", result
        await hass.async_block_till_done()
        assert entry.options["recipient"] == PHONE
        assert not entry.options["router_controls"]
        assert state("sms") == "unavailable"
        from custom_components.tplink_deco_sms import web

        payload_web = {
            "recipient": PHONE,
            "external_automations": True,
            "router_controls": False,
            "web_mode": "https",
        }
        assert not entry.options.get("web_mode")
        pin = "f" * 64
        flow = await options.async_init(entry.entry_id)
        with patch.object(web, "probe", side_effect=[OSError(), pin]) as probe:
            retry = await options.async_configure(
                flow["flow_id"], user_input=dict(payload_web)
            )
            assert retry["errors"]["web_mode"] == "web_unreachable", retry
            confirm = await options.async_configure(
                flow["flow_id"], user_input=dict(payload_web)
            )
            assert (
                confirm["step_id"] == "web_confirm"
                and confirm["description_placeholders"]["fingerprint"] == pin
            )
            assert probe.call_count == 2
        rejected = await options.async_configure(
            flow["flow_id"], user_input={"confirm_web": False}
        )
        assert rejected["errors"]["confirm_web"] == "confirm_required"
        assert not entry.options.get("web_mode")

        def web_sample(conf, opts, mesh_data):
            assert opts["web_pin"] == pin and web.mode(conf, opts) == "https"
            mesh_data.update(
                traffic_coverage={"clients": 2, "both": 1, "down": 1, "up": 1},
                resources_source="web",
            )
            return {
                "status": "ok",
                "performance": "ok",
                "traffic": "no_data",
                "checked": 123,
            }

        with patch.object(web.Reader, "read", side_effect=web_sample) as read:
            confirmed = await options.async_configure(
                flow["flow_id"], user_input={"confirm_web": True}
            )
            assert (
                confirmed["type"] == "create_entry"
                and entry.options["web_mode"] == "https"
            )
            await hass.async_block_till_done()
            await co.async_refresh()
            assert read.called
            report = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
            overview = await action(
                DOMAIN, "get_overview", {"entry_id": entry.entry_id}
            )
            assert overview["mesh"]["web"] == report["web"]
            assert report["web"]["status"] == "ok"
            assert report["mesh_details"]["traffic_coverage"]["both"] == 1
            assert "router_state" in overview["router_health"]
            assert all(
                key not in json.dumps(report)
                for key in (pin, "mock-only", entry.options["web_gateway"])
            )
            read.side_effect = RuntimeError("secret details")
            await co.async_refresh()
            assert (
                co.last_update_success
                and co.data["web"]["status"] == "invalid_response"
            )
            assert (
                co.data.get("sms_status") == "ok"
                and co.data.get("inbox_status") == "ok"
            )
            assert "secret details" not in json.dumps(co.data)
            before = read.call_count
            prior = co.web
            flow = await options.async_init(entry.entry_id)
            disabled = await options.async_configure(
                flow["flow_id"], user_input={**payload_web, "web_mode": "off"}
            )
            assert (
                disabled["type"] == "create_entry"
                and entry.options["web_mode"] == "off"
            )
            await hass.async_block_till_done()
            await co.async_refresh()
            assert prior.cancelled.is_set() and not entry.options["web_pin"]
            assert "web" not in co.data and before == read.call_count
            assert (
                len(received) == 1 and not calls and entry.options["recipient"] == PHONE
            )
        print(
            "Web opt-in, failed certificate probe, confirmation, redaction, SDK failure isolation, disable and no SMS replay OK"
        )
        from unittest.mock import Mock

        from homeassistant.exceptions import Unauthorized

        sat_id = "b" * 24
        sat_ip = "192.168.10.11"
        sat_pin = "d" * 64
        sat_opts = {**payload_web, "web_mode": "off", "satellite_mode": "setup"}
        flow = await options.async_init(entry.entry_id)
        unavailable = await options.async_configure(
            flow["flow_id"], user_input=dict(sat_opts)
        )
        assert unavailable["errors"]["satellite_mode"] == "satellite_unavailable"

        def discovered_fetch(*args, **kwargs):
            result = fetch(*args, **kwargs)
            kwargs["monitor"].keywords["satellite_targets"][sat_id] = sat_ip
            return result

        def sat_read(conf, opts, host, node):
            assert host == sat_ip and node["id"] == sat_id and not node["master"]
            assert opts["satellite_pin"] == sat_pin and opts[
                "satellite_binding"
            ] == web.satellite_binding(conf, sat_id, host)
            node.update(cpu=21.5, memory=56)
            return {
                "status": "ok",
                "login": "ok",
                "login_ms": 450,
                "performance": "ok",
                "performance_ms": 750,
                "checked": 1010,
            }

        with (
            patch.object(api, "fetch", discovered_fetch),
            patch.object(
                web.Reader, "read_satellite", side_effect=sat_read
            ) as sat_reader,
            patch.object(web, "probe", side_effect=[TimeoutError(), sat_pin]) as probe,
        ):
            await co.async_refresh()
            assert co.satellite_choices() == {sat_id: ("Patio", sat_ip)}, (
                co.satellite_choices()
            )
            sat_reader.assert_not_called()
            choose = await options.async_configure(
                flow["flow_id"], user_input=dict(sat_opts)
            )
            assert choose["step_id"] == "satellite", choose
            failure = await options.async_configure(
                flow["flow_id"], user_input={"satellite": sat_id}
            )
            assert failure["errors"]["satellite"] == "satellite_https"
            confirm = await options.async_configure(
                flow["flow_id"], user_input={"satellite": sat_id}
            )
            assert confirm["step_id"] == "satellite_confirm", confirm
            assert confirm["description_placeholders"] == {
                "host": sat_ip,
                "fingerprint": sat_pin,
            }
            assert probe.call_count == 2
            rejected = await options.async_configure(
                flow["flow_id"], user_input={"confirm_satellite": False}
            )
            assert rejected["errors"]["confirm_satellite"] == "confirm_required"
            assert not entry.options.get("satellite_id")
            sat_reader.assert_not_called()
            gateway_reader = co.web
            accepted = await options.async_configure(
                flow["flow_id"], user_input={"confirm_satellite": True}
            )
            assert (
                accepted["type"] == "create_entry"
                and entry.options["satellite_id"] == sat_id
            )
            await hass.async_block_till_done()
            await co.async_refresh()
            await hass.async_block_till_done()
            assert co.web is gateway_reader and sat_reader.called
            report = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
            overview = await action(
                DOMAIN, "get_overview", {"entry_id": entry.entry_id}
            )
            assert report["web"]["status"] == "off"
            assert (
                report["web"]["satellites"] == "ok"
                and report["web"]["satellites_ms"] == 1200
            )
            assert overview["mesh"]["web"] == report["web"]
            assert all(
                secret not in json.dumps([overview, report])
                for secret in (sat_ip, sat_pin, entry.options["satellite_binding"])
            )
            assert co.data["cpu"] == 15.8 and co.data["memory"] == 68.3
            for metric, expected in (("cpu", 21.5), ("memory", 56)):
                entity_id = registry.async_get_entity_id(
                    "sensor", DOMAIN, f"{entry.entry_id}_node_{sat_id}_{metric}"
                )
                assert (
                    entity_id and float(hass.states.get(entity_id).state) == expected
                ), entity_id
            from datetime import datetime

            # Poll again with just the satellite resource read missing.
            observed = co.data["_observed"]
            assert hass.states.get(entity_id).attributes["cached"] is False
            sat_reader.side_effect = None
            sat_reader.return_value = {"status": "timeout", "performance": "timeout"}
            await co.async_refresh()
            await hass.async_block_till_done()
            overview = await action(
                DOMAIN, "get_overview", {"entry_id": entry.entry_id}
            )
            patio = next(
                row for row in overview["mesh"]["nodes"] if row["id"] == sat_id
            )
            assert patio["cached"] == {"cpu": observed, "memory": observed}
            assert patio["cpu"] == 21.5 and patio["memory"] == 56
            assert overview["mesh"]["web"]["satellites"] == "timeout"
            assert not overview["mesh"]["cached"] and overview["network"]["cpu"] == 15.8
            for metric, expected in (("cpu", 21.5), ("memory", 56)):
                entity_id = registry.async_get_entity_id(
                    "sensor", DOMAIN, f"{entry.entry_id}_node_{sat_id}_{metric}"
                )
                held = hass.states.get(entity_id)
                assert float(held.state) == expected
                assert held.attributes["cached"] is True
                assert (
                    datetime.fromisoformat(held.attributes["last_valid"]).timestamp()
                    == observed
                )
                assert (
                    datetime.fromisoformat(held.attributes["cached_until"]).timestamp()
                    == observed + 720
                )
                assert co.data["node_rows"][sat_id].get(metric) is None
            assert co._cancel_expiry and not calls
            former = co.satellite
            before = sat_reader.call_count
            flow = await options.async_init(entry.entry_id)
            off = await options.async_configure(
                flow["flow_id"], user_input={**sat_opts, "satellite_mode": "off"}
            )
            assert off["type"] == "create_entry"
            await hass.async_block_till_done()
            await co.async_refresh()
            assert former.cancelled.is_set() and not entry.options["satellite_pin"]
            assert not co.monitor.telemetry.held and co._cancel_expiry is None
            assert sat_reader.call_count == before and not calls and len(received) == 1
            assert hass.states.get(entity_id).state == "unavailable"
            assert entry.options["recipient"] == PHONE
        print(
            "Satellite-only discovery, HTTPS probe failure, consent, real CPU/RAM entity registration, timestamped cache, privacy and revocation OK"
        )

        handler, schema = hass.data["websocket_api"][DOMAIN + "/set_recipient"]
        con = Mock(user=user)
        payload = {
            "id": 56,
            "type": DOMAIN + "/set_recipient",
            "entry_id": entry.entry_id,
            "recipient": "+12025550145",
        }
        cmd = schema(payload)
        opts = dict(entry.options)
        try:
            handler(hass, con, cmd)
        except Unauthorized:
            pass
        else:
            raise AssertionError("Unauthorized recipient change")
        assert dict(entry.options) == opts and not calls
        con.user = owner
        handler(hass, con, {**cmd, "recipient": "bad"})
        con.send_error.assert_called_once()
        handler(hass, con, {**cmd, "entry_id": "unknown"})
        assert con.send_error.call_count == 2
        assert dict(entry.options) == opts and not calls
        for to in ["+12025550145", "", PHONE]:
            handler(hass, con, {**cmd, "recipient": to})
            await hass.async_block_till_done()
            con.send_result.assert_called_with(56, {"recipient_configured": bool(to)})
            assert dict(entry.options) == {**opts, "recipient": to}
            assert not calls and not entry.data["send_enabled"]
        print(
            "Options gear, panel recipient access, invalid entry, save, remove, no SMS and preserved options OK"
        )
        print("Options validation and advisory state OK")
        target = {"entity_id": entities["send_enabled"]}
        try:
            await action("switch", "turn_on", target, who=user, response=False)
        except HomeAssistantError:
            pass
        assert state("send_enabled") == "off"
        await action("switch", "turn_on", target, response=False)
        await hass.async_block_till_done()
        assert state("send_enabled") == "on"
        assert state("sms") != "unavailable"
        assert (await action(DOMAIN, "list_gateways", {}))["gateways"][0][
            "send_enabled"
        ]
        assert not calls
        print("Admin switch and notification availability OK")
        if "get_overview" in actions:
            info = await action(DOMAIN, "get_overview", {"entry_id": entry.entry_id})
            for sensitive in [PHONE, "mock-only", "owner@example.invalid"]:
                assert sensitive not in json.dumps(info)
            print("Panel read", sorted(info))
        await verify_router_guards(hass, entry, action, owner, user)
        message = {"entity_id": entities["sms"], "message": "Fake notification"}
        try:
            await action("notify", "send_message", message, who=user, response=False)
        except HomeAssistantError:
            pass
        assert not calls
        await action("notify", "send_message", message, who=None, response=False)
        assert len(calls) == 1 and PHONE in calls[0][0]
        try:
            await action(DOMAIN, "send_sms", {"to": PHONE, "message": "Duplicate"})
        except HomeAssistantError:
            pass
        assert len(calls) == 1
        print(
            "Notification from automation reached mock once, non-admin and cooldown checks OK"
        )
        saved_key, total_sends = await verify_alerts(
            hass, entry, action, calls, owner, user, entities
        )
        discovery_id = await verify_discovered_alerts(hass, entry, action, calls, user)
        filters, unreviewed = await verify_discovery_filters(
            hass, entry, action, calls, user
        )
        total_sends = len(calls)
        await action("switch", "turn_off", target, response=False)
        await hass.async_block_till_done()
        assert state("sms") == "unavailable"
        assert state("send_enabled") == "off"
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not frontend.async_panel_exists(hass, ROUTE)
    assert not hass.services.has_service(DOMAIN, "list_gateways")
    if current:
        legacy, draft_id = await stage_alert_upgrades(hass, entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    panel(hass, version)
    assert set(hass.services.async_services()[DOMAIN]) == actions
    assert state("sms_status") == "ok"
    if current:
        assert [draft_id] == [
            key
            for key, rule in entry.runtime_data.alerts.custom.items()
            if rule.get("review_required")
        ]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    panel(hass, version)
    assert state("sms_status") == "ok"
    assert len(received) == 1
    if current:
        listing = await action(DOMAIN, "list_alerts", {"entry_id": entry.entry_id})
        catalog = listing["discovery"]
        assert catalog["settings"] == filters
        assert {d["id"] for d in catalog["devices"] if d["new"]} == {unreviewed}
        assert any(r["id"] == saved_key and r["enabled"] for r in listing["rules"])
        assert listing["history"] and len(calls) == total_sends
        saved = next(r for r in listing["rules"] if r["id"] == discovery_id)
        assert saved["enabled"] and saved["overridden"] and saved["value"] == "26"
        assert saved["message"] == "Check temperature" and saved["pending"] is None
        offline = next(r for r in listing["rules"] if r["name"] == "Robot offline")
        assert offline["enabled"] and offline["custom"]
        assert (offline["hold_seconds"], offline["cooldown_minutes"]) == (1, 3)
        assert offline["pending"] is None
        assert any(
            row.get("name") == offline["name"]
            and row["status"] == "sent"
            and row["triggered_at"] <= row["submitted_at"] <= row["time"]
            for row in listing["history"]
        )
        print("Rule persistence and private history survived reload without replay")
        await verify_legacy_review(hass, entry, action, calls, draft_id, target)
        await verify_entity_alerts(hass, entry, action, calls, legacy)
        await verify_native_alert(hass, entry, action, calls)
    print("Unload, setup, reload and service recovery OK")
    assert await hass.config_entries.async_unload(entry.entry_id)


async def main(config_dir, version):
    print("Core", __version__, "integration", version)
    hass = HomeAssistant(str(config_dir))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    try:
        boot = await bootstrap.async_from_config_dict(
            {
                "homeassistant": {
                    "name": "Offline test",
                    "latitude": 0.0,
                    "longitude": 0.0,
                    "time_zone": "UTC",
                    "elevation": 1,
                    "unit_system": "metric",
                },
                "http": {"server_host": ["127.0.0.1"]},
                "frontend": {},
            },
            hass,
        )
        assert boot is not None and "frontend" in hass.config.components
        await run(hass, version)
    finally:
        await hass.async_stop(force=True)


def cli():
    package = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    source = package / "custom_components" / DOMAIN
    version = json.loads((source / "manifest.json").read_text())["version"]
    logging.basicConfig(level=logging.WARNING)
    with tempfile.TemporaryDirectory(prefix="deco-offline-") as folder:
        root = Path(folder)
        shutil.copytree(source, root / "custom_components" / DOMAIN)
        if (package / "blueprints").is_dir():
            shutil.copytree(package / "blueprints", root / "blueprints")
        # Keep the real Core lifecycle and frontend, skip unrelated optional
        # integrations such as cameras, voice, cloud and media players.
        domains = {
            "network",
            "sensor",
            "binary_sensor",
            "button",
            "switch",
            "notify",
            "frontend",
            "automation",
            "script",
            "zone",
            "person",
            "input_boolean",
            "device_tracker",
        }
        with (
            patch.object(bootstrap, "DEFAULT_INTEGRATIONS", domains),
            patch(
                "homeassistant.components.network.network.async_load_adapters",
                return_value=[],
            ),
            patch(
                "homeassistant.components.http.async_get_source_ip",
                return_value="127.0.0.1",
            ),
            patch.object(
                socket.socket, "connect", side_effect=AssertionError("network denied")
            ),
            patch.object(
                socket.socket,
                "connect_ex",
                side_effect=AssertionError("network denied"),
            ),
        ):
            asyncio.run(main(root, version))
    print("PASS", version)


if __name__ == "__main__":
    cli()
