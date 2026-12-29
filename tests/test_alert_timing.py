"""Exercise the alert engine with a controlled clock, memory store and fake modem."""

from __future__ import annotations

import asyncio
import json
import unittest
from copy import deepcopy
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.core import CoreState, State
from homeassistant.exceptions import ServiceValidationError

from custom_components.tplink_deco_sms import alert_rules as rules
from custom_components.tplink_deco_sms import alerts, api, mesh, services

OFFLINE = "vacuum.robot"
CRITICAL = "binary_sensor.alarm"
CUSTOM = "c_saved"
RECIPIENT = "+12025550144"


def timing(seconds, minutes):
    return {"hold_seconds": seconds, "cooldown_minutes": minutes}


def legacy_rule(i, entity_id, severity):
    """A stored 0.1.4 selection. The old condition and ID are opaque."""
    return {
        "id": f"f_{i:032x}",
        "source": "floorplan",
        "custom": False,
        "entity_id": entity_id,
        "name": f"Saved alert {i}",
        "message": f"Saved text {i}",
        "condition": "floorplan",
        "value": f"opaque-legacy-token-{i}",
        "severity": severity,
        **(timing(0, 5) if severity == "critical" else timing(15, 15)),
    }


def old_draft(old):
    return {
        **old,
        "source": "custom",
        "id": "c_example",
        "condition": "equals",
        "value": "",
        "custom": True,
        "review_required": True,
    }


class TestAlertTiming(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 1800000000
        self.timers = []
        self.tasks = []
        self.saved = {}
        self.before_reserve = None
        self.store = Mock()
        self.store.async_load = AsyncMock(side_effect=lambda: deepcopy(self.saved))
        self.store.async_save = AsyncMock(side_effect=self.save)
        self.enterContext(patch.object(alerts, "store_for", return_value=self.store))
        self.enterContext(patch.object(alerts, "async_track_state_change_event"))
        self.issue = self.enterContext(patch.object(alerts.ir, "async_create_issue"))
        self.dismiss = self.enterContext(patch.object(alerts.ir, "async_delete_issue"))
        self.enterContext(
            patch.object(alerts, "async_at_started", lambda hass, fn: fn(hass))
        )
        self.enterContext(patch.object(alerts, "time", lambda: self.now))
        self.enterContext(patch.object(alerts, "monotonic", lambda: self.now))
        self.enterContext(patch.object(services, "monotonic", lambda: self.now))
        self.enterContext(patch.object(services, "time", lambda: self.now))
        self.send = self.enterContext(
            patch.object(api, "send_sms", return_value={"status": "sent", "id": 7})
        )
        self.registry = registry = Mock()
        registry.async_get_entity_id.return_value = None
        registry.async_get.return_value = None
        self.enterContext(patch.object(rules.er, "async_get", return_value=registry))
        self.states = {
            "sensor.demo": SimpleNamespace(state="ok", attributes={}),
            OFFLINE: State(OFFLINE, "docked"),
            CRITICAL: State(CRITICAL, "off"),
        }
        self.hass = SimpleNamespace(
            is_stopping=False,
            loop=SimpleNamespace(call_soon=Mock(), call_later=self.call_later),
            bus=Mock(),
            states=SimpleNamespace(get=self.states.get, async_all=lambda domain: []),
            data={},
            async_create_task=self.spawn,
        )
        self.co = SimpleNamespace(
            hass=self.hass,
            closing=False,
            last_send=None,
            last_update_success=True,
            monitor=SimpleNamespace(active={}, triggered=set()),
            async_update_listeners=Mock(),
            execute=self.execute,
            record_result=Mock(),
            data={
                "components": {"sms": {"version": 1, "lock": 0}},
                "sim_status": "ready",
                "sms_status": "ok",
                "mesh": {
                    "nodes": [{"id": "testnode", "name": "Satellite", "master": False}]
                },
            },
        )
        self.entry = SimpleNamespace(
            entry_id="test",
            title="Fixture",
            options={"recipient": RECIPIENT},
            data={"send_enabled": True},
            runtime_data=self.co,
            async_on_unload=Mock(),
        )
        self.saved["custom"] = {}
        for entity, name, severity, cooldown in (
            (OFFLINE, "Robot offline", "unavailable", 15),
            (CRITICAL, "Alarm disconnected", "critical", 5),
        ):
            rule = rules.custom(
                self.hass,
                {
                    "entity_id": entity,
                    "name": name,
                    "message": name + " SMS",
                    "severity": severity,
                    "condition": "equals",
                    "value": "unavailable",
                    "cooldown_minutes": cooldown,
                },
            )
            self.saved["custom"][rule["id"]] = rule
        self.offline, self.critical = self.saved["custom"]
        await self.start()

    async def asyncTearDown(self):
        self.engine.detach()
        if self.tasks:
            await asyncio.gather(*self.tasks)

    def save(self, data):
        self.saved = deepcopy(data)

    async def start(self):
        self.co.alerts = self.engine = alerts.AlertEngine(
            self.hass, self.entry, services.submit
        )
        await self.engine.start()

    async def restart(self):
        await self.engine.stop()
        await self.start()

    def spawn(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.tasks.append(task)
        return task

    def call_later(self, delay, fn, *args):
        handle = Mock()
        self.timers.append((self.now + delay, handle, fn, args))
        return handle

    async def advance(self, seconds):
        self.now += seconds
        for timer in self.timers.copy():
            when, handle, fn, args = timer
            if when <= self.now:
                self.timers.remove(timer)
                if not handle.cancel.called:
                    fn(*args)
        if self.tasks:
            await asyncio.gather(*self.tasks)
            self.tasks.clear()

    async def execute(self, fn, *args, guard):
        # The real coordinator checks the guard after acquiring its gateway lock.
        if self.before_reserve:
            self.before_reserve()
        guard()
        self.assertIs(fn, self.send)
        result = fn(*args)
        self.now += 3
        return result

    def row(self, key):
        return next(r for r in self.engine.listing()["rules"] if r["id"] == key)

    def assert_timing(self, key, seconds, minutes, *, enabled):
        row = self.row(key)
        self.assertEqual(
            (row["hold_seconds"], row["cooldown_minutes"]), (seconds, minutes)
        )
        self.assertIs(row["enabled"], enabled)
        if enabled:
            active = self.engine.enabled[key]
            self.assertEqual(
                (active["hold_seconds"], active["cooldown_minutes"]), (seconds, minutes)
            )

    async def edit(self, key, payload):
        return await self.engine.change(
            {"id": key, "operation": "timing", "rule": payload}
        )

    async def toggle(self, key, enabled=True):
        return await self.engine.change(
            {"id": key, "operation": "toggle", "enabled": enabled}
        )

    def publish(self, entity=OFFLINE):
        for eid, normal in ((OFFLINE, "docked"), (CRITICAL, "off")):
            if entity == eid:
                self.report({"entity_id": eid}, "unavailable")
            elif self.states[eid].state != normal:
                self.report({"entity_id": eid}, normal)

    def suggestion(self, state, category):
        self.states[state.entity_id] = state
        self.hass.states.async_all = lambda domain: [
            s
            for s in self.states.values()
            if isinstance(s, State) and s.domain == domain
        ]
        return next(
            row
            for row in self.engine.listing()["rules"]
            if row["source"] == "discovery"
            and row["entity_id"] == state.entity_id
            and row["category"] == category
        )

    def report(self, rule, value, **attributes):
        eid = rule["entity_id"]
        old = self.states[eid]
        new = self.states[eid] = State(eid, value, {**old.attributes, **attributes})
        self.engine._changed(
            SimpleNamespace(data={"entity_id": eid, "old_state": old, "new_state": new})
        )

    def smoke(self, value="off"):
        return self.suggestion(
            State(
                "binary_sensor.smoke",
                value,
                {"device_class": "smoke", "friendly_name": "Kitchen"},
            ),
            "safety",
        )

    async def test_discovered_alarm_reconnect_is_not_a_new_incident(self):
        rule = self.smoke("on")
        await self.toggle(rule["id"])
        for state in ("unknown", "unavailable"):
            self.report(rule, state)
            self.report(rule, "on")
            await self.advance(0)
            self.send.assert_not_called()
        self.report(rule, "off")
        self.report(rule, "on")
        await self.advance(0)
        self.send.assert_called_once_with(RECIPIENT, rule["message"])

    async def test_discovered_threshold_requires_a_finite_previous_sample(self):
        rule = self.suggestion(
            State(
                "sensor.cell",
                "12",
                {"device_class": "battery", "unit_of_measurement": "%"},
            ),
            "battery",
        )
        await self.toggle(rule["id"])
        for state in ("unknown", "unavailable", "NaN", "inf", "invalid"):
            self.report(rule, state)
            self.report(rule, "12")
            await self.advance(0)
            self.send.assert_not_called()
        self.report(rule, "21")
        self.report(rule, "19")
        await self.advance(0)
        self.send.assert_called_once_with(RECIPIENT, rule["message"])

    async def test_discovery_confirmation_cannot_arm_a_stale_preview(self):
        rule = self.smoke()
        key = rule["id"]

        async def confirm(row):
            self.assertIsInstance(row["preview"], str)
            await self.engine.change(
                {
                    "id": key,
                    "operation": "toggle",
                    "enabled": True,
                    "preview": row["preview"],
                }
            )

        self.report(rule, "off", friendly_name="Garage")
        with self.assertRaises(ServiceValidationError):
            await confirm(rule)
        self.assertNotIn(key, self.engine.enabled)
        renamed = self.row(key)
        self.assertNotEqual(renamed["message"], rule["message"])
        await self.edit(key, timing(7, 5))
        with self.assertRaises(ServiceValidationError):
            await confirm(renamed)
        self.assertNotIn(key, self.engine.enabled)
        await confirm(self.row(key))
        self.report(rule, "on")
        await self.advance(6)
        self.send.assert_not_called()
        await self.advance(1)
        self.send.assert_called_once_with(RECIPIENT, renamed["message"])

    async def test_discovery_configure_validates_before_changing_a_pending_rule(self):
        rule = self.suggestion(
            State(
                "sensor.cell",
                "25",
                {"device_class": "battery", "unit_of_measurement": "%"},
            ),
            "battery",
        )
        key = rule["id"]
        await self.toggle(key)
        await self.edit(key, timing(15, 9))
        self.report(rule, "19")
        pending = self.engine.pending[key]
        change = {"id": key, "operation": "configure"}
        valid = dict(
            timing(8, 20), severity="critical", message="Change cell", value="24.5"
        )
        snapshot = deepcopy(self.engine.snapshot())
        for invalid in (
            {"value": "101"},
            {"value": "NaN"},
            {"value": "-0.5"},
            {"value": 20},
            {"message": "ø" * 161},
            {"message": None},
            {"severity": "urgent"},
            {"cooldown_minutes": False},
            {"hold_seconds": 86401},
            {"entity_id": "sensor.other"},
            {"condition": "above"},
            {"recipient": "other"},
        ):
            with (
                self.subTest(invalid=invalid),
                self.assertRaises(ServiceValidationError),
            ):
                await self.engine.change({**change, "rule": {**valid, **invalid}})
        for payload in (
            {"enabled": True},
            {"id": self.offline},
            {"id": "missing"},
            {"rule": {"message": "Incomplete"}},
        ):
            with self.assertRaises(ServiceValidationError):
                await self.engine.change({**change, "rule": valid, **payload})
        self.assertIs(self.engine.pending[key], pending)
        self.assertEqual(self.engine.snapshot(), snapshot)
        await self.engine.change({**change, "rule": valid})
        self.assertTrue(pending.cancelled)
        self.assert_timing(key, 8, 20, enabled=False)
        await self.advance(15)
        self.send.assert_not_called()
        await self.toggle(key)
        await self.restart()
        self.assert_timing(key, 8, 20, enabled=True)
        self.assertEqual(self.row(key)["value"], "24.5")
        await self.engine.change({**change, "rule": {}})
        self.assert_timing(key, 0, 15, enabled=False)
        self.assertEqual(self.row(key)["value"], "20")
        self.assertFalse(self.row(key)["overridden"])
        self.assertEqual(self.row(key)["message"], rule["message"])

    async def test_discovery_guard_blocks_removed_and_replaced_sources(self):
        rule = self.smoke()
        key = rule["id"]
        await self.toggle(key)
        self.report(rule, "on")
        self.before_reserve = lambda: self.states.pop(rule["entity_id"])
        await self.advance(0)
        self.assertTrue(self.row(key)["missing"])
        self.assertNotIn(key, self.engine.last)
        self.smoke()
        self.report(rule, "on")
        self.before_reserve = lambda: self.states.update(
            {rule["entity_id"]: State(rule["entity_id"], "on", {"device_class": "gas"})}
        )
        await self.advance(0)
        self.assertTrue(self.row(key)["missing"])
        self.assertNotIn(key, self.engine.last)
        self.send.assert_not_called()

    async def test_legacy_draft_never_suppresses_or_replays_a_discovered_alarm(self):
        await self.engine.stop()
        old = legacy_rule(1, "binary_sensor.smoke", "critical")
        self.saved["custom"] = {"c_example": old_draft(old)}
        await self.start()
        rule = self.smoke()
        key = rule["id"]
        await self.toggle(key)
        await self.edit(key, timing(15, 10))
        self.report(rule, "on")
        ticket = self.engine.pending[key]
        draft = next(
            row for row in self.engine.custom.values() if row.get("review_required")
        )
        with self.assertRaises(ServiceValidationError):
            await self.toggle(draft["id"])
        self.assertIs(self.engine.pending[key], ticket)
        await self.engine.change({"operation": "delete", "id": draft["id"]})
        self.dismiss.assert_called_once_with(
            self.hass, alerts.DOMAIN, "alert_review_test"
        )
        self.assertIs(self.engine.pending[key], ticket)
        await self.advance(15)
        self.send.assert_called_once_with(RECIPIENT, rule["message"])
        await self.restart()
        self.assertEqual(set(self.engine.enabled), {key})
        self.assertNotIn(draft["id"], self.engine.custom)
        self.report(rule, "on")
        await self.advance(15)
        self.send.assert_called_once()

    async def test_shutdown_blocks_both_waiting_and_new_discoveries(self):
        rule = self.smoke()
        await self.toggle(rule["id"])
        self.report(rule, "on")
        self.assertIn(rule["id"], self.engine.pending)
        self.before_reserve = lambda: setattr(self.hass, "is_stopping", True)
        await self.advance(0)
        self.assertTrue(self.hass.is_stopping)
        self.assertNotIn(rule["id"], self.engine.last)
        self.report(rule, "off")
        self.report(rule, "on")
        self.assertFalse(self.engine.pending)
        self.send.assert_not_called()

    async def test_listener_refresh_coalesces_without_delaying_cancellation(self):
        rule = self.smoke()
        await self.toggle(rule["id"])
        self.hass.loop.call_soon = asyncio.get_running_loop().call_soon
        refresh = self.co.async_update_listeners
        refresh.reset_mock()
        self.report(rule, "on")
        self.assertIn(rule["id"], self.engine.pending)
        self.report(rule, "off")
        self.assertFalse(self.engine.pending)
        await asyncio.sleep(0)
        refresh.assert_called_once()
        self.report(rule, "on")
        await asyncio.sleep(0)
        self.assertEqual(refresh.call_count, 2)
        await self.advance(0)
        self.send.assert_called_once()

    async def test_disarmed_015_draft_requires_new_condition_then_separate_opt_in(self):
        await self.engine.stop()
        selected = legacy_rule(1, OFFLINE, "unavailable")
        key = selected["id"]
        self.saved = {
            "custom": {"c_example": {**old_draft(selected), **timing(18, 7)}},
            "last": {"c_example": self.now - 600},
        }
        await self.start()
        self.assertFalse(self.smoke("on")["enabled"])
        self.assertFalse(self.engine.enabled)
        (draft,) = self.engine.custom.values()
        new_id = draft["id"]
        self.assert_timing(new_id, 18, 7, enabled=False)
        self.assertEqual(self.engine.last[new_id], self.now - 600)
        self.assertNotIn(key, self.engine.timings)
        self.assertNotIn(key, self.engine.last)
        self.assertNotIn(key, self.engine.sources())
        self.publish()
        await self.advance(18)
        self.send.assert_not_called()
        payload = {field: draft[field] for field in rules.FIELDS}
        save = {"id": new_id, "operation": "save"}
        with self.assertRaises(ServiceValidationError):
            await self.engine.change({**save, "rule": payload})
        with self.assertRaises(ServiceValidationError):
            await self.edit(new_id, timing(1, 1))
        with self.assertRaises(ServiceValidationError):
            await self.toggle(new_id)
        with self.assertRaises(ServiceValidationError):
            await self.toggle(key)
        self.assertTrue(self.row(new_id)["review_required"])
        self.assert_timing(new_id, 18, 7, enabled=False)
        self.assertFalse(self.engine.pending)
        payload["value"] = "unavailable"
        await self.engine.change({**save, "rule": payload})
        self.assertFalse(self.row(new_id).get("review_required"))
        self.assert_timing(new_id, 18, 7, enabled=False)
        await self.toggle(new_id)
        await self.restart()
        self.assert_timing(new_id, 18, 7, enabled=True)
        self.publish()
        await self.advance(60)
        self.send.assert_not_called()
        self.publish(None)
        self.publish()
        await self.advance(17)
        self.send.assert_not_called()
        await self.advance(1)
        self.send.assert_called_once_with(RECIPIENT, selected["message"])

    async def test_missing_entity_preserves_approval_even_if_disable_save_fails(self):
        await self.engine.stop()
        old = legacy_rule(3, CRITICAL, "critical")
        self.saved = {"enabled": {old["id"]: old}}
        self.store.async_save.reset_mock()
        await self.start()
        self.store.async_save.assert_not_awaited()
        self.assertTrue(self.row(old["id"])["missing"])
        self.assertTrue(self.row(old["id"])["pending_binding"])
        self.issue.assert_called_once()
        self.store.async_save.side_effect = OSError("Storage unavailable")
        with self.assertRaises(OSError):
            await self.toggle(old["id"], False)
        self.assertIn(old["id"], self.engine.enabled)
        self.store.async_save.side_effect = self.save
        await self.toggle(old["id"], False)
        self.assertFalse(self.engine.enabled)
        self.dismiss.assert_called_once()
        self.send.assert_not_called()

    async def test_upgrade_preserves_approved_delay_custom_timing_and_history(
        self,
    ):
        await self.engine.stop()
        old = legacy_rule(1, OFFLINE, "unavailable")
        old["hold_seconds"] = 120
        old["description"] = "Legacy description"
        custom = rules.custom(
            self.hass,
            {
                "entity_id": "sensor.demo",
                "name": "My rule",
                "message": "Private text",
                "condition": "equals",
                "value": "unavailable",
                "severity": "unavailable",
                **timing(120, 23),
            },
            CUSTOM,
        )
        history = [{"status": "sent", "source": "alert", "time": self.now - 2000}]
        self.saved = {
            "enabled": {old["id"]: old, CUSTOM: custom},
            "custom": {CUSTOM: custom},
            "history": history,
            "last": {old["id"]: self.now - 2000},
        }
        await self.start()
        key = old["id"]
        self.assert_timing(key, 120, 15, enabled=True)
        self.assert_timing(CUSTOM, 120, 23, enabled=True)
        self.assertEqual(self.engine.history, history)
        self.assertEqual(self.engine.last[key], self.now - 2000)
        self.assertNotIn("Legacy description", json.dumps(self.row(key)))
        await self.edit(CUSTOM, timing(19, 31))
        await self.restart()
        self.assert_timing(CUSTOM, 19, 31, enabled=True)
        self.assert_timing(key, 120, 15, enabled=True)
        self.assertEqual(set(self.engine.enabled), {CUSTOM, key})
        self.assertTrue(self.row(key)["missing"])
        self.send.assert_not_called()

    async def test_rule_settings_survive_toggle_restart_and_reset(self):
        key = "d_node_testnode"
        self.assert_timing(key, 15, 15, enabled=False)
        self.assert_timing(self.critical, 0, 5, enabled=False)
        await self.edit(key, timing(0, 1))
        self.assertTrue(self.row(key)["timing_overridden"])
        await self.restart()
        self.assert_timing(key, 0, 1, enabled=False)
        await self.toggle(key)
        await self.edit(key, timing(86400, 1440))
        await self.restart()
        self.assert_timing(key, 86400, 1440, enabled=True)
        self.assert_timing(self.critical, 0, 5, enabled=False)
        await self.toggle(key, False)
        await self.restart()
        self.assert_timing(key, 86400, 1440, enabled=False)
        await self.toggle(key)
        await self.edit(key, {})
        await self.restart()
        self.assert_timing(key, 15, 15, enabled=True)
        self.assertFalse(self.row(key)["timing_overridden"])
        self.send.assert_not_called()

    async def test_missing_custom_hold_uses_severity_and_raw_offline_state(self):
        body = {
            "entity_id": "sensor.demo",
            "name": "Fixture state",
            "message": "Test message",
            "condition": "equals",
            "cooldown_minutes": 5,
        }
        cases = (
            ("warning", "unavailable", 15),
            ("warning", "not_connected", 15),
            ("unavailable", "off", 15),
            ("critical", "unavailable", 0),
            ("critical", "on", 0),
            ("info", "connected", 0),
        )
        for severity, value, expected in cases:
            with self.subTest(severity=severity, value=value):
                payload = {**body, "severity": severity, "value": value}
                self.assertEqual(
                    rules.custom(self.hass, payload)["hold_seconds"], expected
                )
                payload["hold_seconds"] = 31
                self.assertEqual(rules.custom(self.hass, payload)["hold_seconds"], 31)

    async def test_local_network_rule_has_independent_timing(self):
        key = "d_node_testnode"
        self.assert_timing(key, 15, 15, enabled=False)
        await self.toggle(key)
        await self.edit(key, timing(7, 40))
        self.co.monitor.active["node_testnode"] = True
        self.co.monitor.triggered.add("node_testnode")
        self.engine.observe()
        self.assertEqual(self.row(key)["pending"]["due_at"], self.now + 7)
        await self.advance(6)
        self.co.monitor.active["node_testnode"] = False
        self.co.monitor.triggered.clear()
        self.engine.observe()
        await self.advance(10)
        self.assertIsNone(self.row(key)["pending"])
        self.assertEqual(self.engine.history[0]["reason"], "recovered")
        self.send.assert_not_called()

    async def test_invalid_timing_cannot_mutate_an_armed_rule_or_pending_send(self):
        await self.toggle(self.offline)
        self.publish()
        pending = self.row(self.offline)["pending"]
        before = deepcopy(self.engine.snapshot())
        for value in (
            None,
            [],
            False,
            {"hold_seconds": 0},
            {"cooldown_minutes": 1},
            {"enabled": True, **timing(0, 1)},
            {"message": "changed", **timing(0, 1)},
            timing(True, 1),
            timing(0, False),
            timing(1.0, 1),
            timing(0, "5"),
            timing(-1, 15),
            timing(86401, 15),
            timing(0, 0),
            timing(0, 1441),
        ):
            with self.subTest(value=value), self.assertRaises(ServiceValidationError):
                await self.edit(self.offline, value)
        with self.assertRaises(ServiceValidationError):
            await self.edit("f_invalid", timing(0, 1))
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(self.row(self.offline)["pending"], pending)
        self.send.assert_not_called()

    async def test_six_of_fifty_from_014_and_016_no_replay_or_retargeting(self):
        await self.engine.stop()
        selected, records = {}, {}
        self.states["sensor.demo"] = State("sensor.demo", "ok")
        self.hass.states.async_all = lambda domain: [
            s for eid, s in self.states.items() if eid.startswith(domain + ".")
        ]
        self.registry.async_get.side_effect = records.get
        for i in range(50):
            eid = f"binary_sensor.example_{i}"
            target = f"binary_sensor.problem_{i}"
            self.states[eid] = State(eid, "off")
            r = legacy_rule(
                i, eid, "critical" if i < 23 else "warning" if i < 33 else "unavailable"
            )
            if i < 5 or i == 33:
                selected[r["id"]] = r
            records[target] = SimpleNamespace(
                id=f"record{i}",
                platform="test",
                unique_id=r["id"],
                disabled_by=None,
                hidden_by="integration",
            )
            self.states[target] = State(
                target,
                "on" if i == 0 else "off",
                {
                    "alert_id": r["value"],
                    "alert_monitor": True,
                    "device_class": "problem",
                    "source_entity_id": eid,
                    "alert_name": "Current name",
                    "severity": r["severity"],
                    "offline": i >= 33,
                    "matches": [],
                    "occurrence_id": "one" if i == 0 else None,
                    "acknowledged": False,
                },
            )
        self.saved = {
            "enabled": selected,
            "last": {next(iter(selected)): self.now - 5000},
        }
        await self.start()
        self.assertEqual(set(self.engine.enabled), set(selected))
        self.assertFalse(self.engine.custom)
        self.assertEqual(
            self.engine.listing()["entity_alerts"],
            {"rules": 50, "binary": 50, "native": 0, "enabled": 6, "missing": 0},
        )
        self.assertEqual(self.engine.counts()["enabled_critical"], 5)
        self.assertEqual(self.engine.counts()["enabled_unavailable"], 1)
        self.assertEqual(self.engine.counts()["active_alerts"], 1)
        for key, original in selected.items():
            current = self.engine.enabled[key]
            self.assertEqual(current["source"], "entity")
            self.assertEqual(current["source_entity_id"], original["entity_id"])
            for field in (
                "message",
                "name",
                "severity",
                "hold_seconds",
                "cooldown_minutes",
            ):
                self.assertEqual(current[field], original[field])
        self.assertNotIn("opaque-legacy-token", json.dumps(self.engine.listing()))
        await self.restart()
        await self.advance(20)
        self.assertFalse(self.engine.pending)
        # Registry replacements and cross-platform duplicate unique IDs are unsafe.
        target = "binary_sensor.problem_0"
        records[target].id = "other-record"
        await self.restart()
        self.assertEqual(self.engine.counts()["missing_alerts"], 1)
        records[target].id = "record0"
        clone = "binary_sensor.copy"
        records[clone] = SimpleNamespace(
            id="other",
            platform="another",
            unique_id=records[target].unique_id,
            disabled_by=None,
            hidden_by=None,
        )
        self.states[clone] = State(clone, "on", self.states[target].attributes)
        await self.restart()
        self.assertEqual(self.engine.counts()["missing_alerts"], 1)
        del self.states[clone]
        await self.restart()
        self.assertEqual(self.engine.counts()["missing_alerts"], 0)
        self.send.assert_not_called()

    async def arm_problem_sensor(self):
        eid = "binary_sensor.robot_problem"
        record = SimpleNamespace(
            id="problem-record",
            platform="test",
            unique_id="robot-problem",
            disabled_by=None,
            hidden_by=None,
        )
        self.registry.async_get.side_effect = {eid: record}.get
        self.states[eid] = State(
            eid,
            "off",
            {
                "alert_monitor": True,
                "device_class": "problem",
                "alert_id": "robot-error",
                "source_entity_id": OFFLINE,
                "description": "Robot needs attention",
                "acknowledged": False,
            },
        )
        self.hass.states.async_all = lambda domain: (
            [self.states[eid]] if domain == "binary_sensor" else []
        )
        await self.restart()
        (key,) = self.engine.entities.readings
        await self.edit(key, timing(15, 5))
        await self.toggle(key)

        def publish(value="on", **attributes):
            old = self.states[eid]
            new = self.states[eid] = State(eid, value, {**old.attributes, **attributes})
            self.engine.entities._event(
                SimpleNamespace(
                    data={"entity_id": eid, "new_state": new, "old_state": old}
                )
            )

        publish(occurrence_id="first")
        return key, publish

    async def test_problem_description_refresh_keeps_original_sms_deadline(self):
        key, publish = await self.arm_problem_sensor()
        message = self.engine.enabled[key]["message"]
        start = self.now
        await self.advance(10)
        publish(description="Updated details")
        self.assertIn("Updated details", self.row(key)["description"])
        await self.advance(4)
        self.send.assert_not_called()
        self.assertEqual(self.row(key)["pending"]["due_at"], start + 15)
        self.before_reserve = lambda: publish(description="New details at modem lock")
        await self.advance(1)
        await self.advance(30)
        self.send.assert_called_once_with(RECIPIENT, message)
        (record,) = self.engine.history
        self.assertEqual(record["status"], "sent")
        self.assertEqual(record["submitted_at"], start + 15)

    async def test_problem_description_refresh_still_honors_acknowledgement(self):
        key, publish = await self.arm_problem_sensor()
        self.before_reserve = lambda: publish(
            "off", acknowledged=True, description="Acknowledged at modem lock"
        )
        await self.advance(15)
        self.send.assert_not_called()
        self.assertNotIn(key, self.engine.last)
        (record,) = self.engine.history
        self.assertEqual(record["reason"], "acknowledged")

    async def test_problem_description_refresh_cannot_retarget_pending_sms(self):
        key, publish = await self.arm_problem_sensor()
        await self.advance(10)
        publish(alert_id="different-alert", description="Different source")
        self.assertTrue(self.row(key)["missing"])
        self.assertNotIn(key, self.engine.pending)
        await self.advance(15)
        self.send.assert_not_called()
        self.assertNotIn(key, self.engine.last)
        (record,) = self.engine.history
        self.assertEqual(record["reason"], "unavailable")

    async def test_alert_rechecks_at_modem_lock_and_waits_for_explicit_clear(self):
        eid = "alert.door_open"
        self.states[eid] = State(eid, "idle")
        self.hass.states.async_all = lambda domain: (
            [self.states[eid]] if domain == "alert" else []
        )
        await self.restart()
        row = next(r for r in self.engine.listing()["rules"] if r["source"] == "entity")
        key = row["id"]
        await self.toggle(key)

        def publish(value):
            new = State(eid, value)
            old = self.states[eid]
            self.states[eid] = new
            self.engine.entities._event(
                SimpleNamespace(
                    data={"entity_id": eid, "new_state": new, "old_state": old}
                )
            )

        publish("on")
        self.assertIn(key, self.engine.pending)
        self.before_reserve = lambda: self.states.update({eid: State(eid, "off")})
        await self.advance(0)
        self.send.assert_not_called()
        self.assertEqual(self.engine.history[0]["reason"], "acknowledged")
        self.before_reserve = None
        publish("off")
        publish("on")
        await self.advance(0)
        self.send.assert_not_called()
        publish("idle")
        publish("on")
        await self.advance(0)
        self.send.assert_called_once()

    async def test_filters_preserve_armed_discoveries_and_custom_countdowns(self):
        safety = self.smoke()
        await self.toggle(safety["id"])
        await self.edit(safety["id"], timing(10, 20))
        await self.toggle(self.offline)
        self.publish()
        self.report(safety, "on")
        before = dict(self.engine.pending)
        self.assertEqual(set(before), {safety["id"], self.offline})
        catalog = self.engine.listing()["discovery"]
        result = await self.engine.change(
            {
                "operation": "filters",
                "preview": catalog["revision"],
                "rule": {**catalog["settings"], "entities": [safety["entity_id"]]},
            }
        )
        self.assertEqual(result["discovery"]["protected"], 1)
        self.assertEqual(self.engine.pending, before)
        self.assertEqual(self.engine.counts()["active_alerts"], 2)
        self.assertTrue(self.row(safety["id"])["enabled"])
        self.publish(None)
        await self.advance(10)
        self.send.assert_called_once_with(RECIPIENT, safety["message"])
        await self.toggle(safety["id"], False)
        self.assertEqual(self.engine.listing()["discovery"]["protected"], 1)
        await self.edit(safety["id"], {})
        self.assertNotIn(safety["id"], self.engine.sources())
        await self.restart()
        self.assertTrue(self.row(self.offline)["enabled"])
        self.assertNotIn(safety["id"], self.engine.sources())
        catalog = self.engine.listing()["discovery"]
        await self.engine.change(
            {"operation": "filters", "preview": catalog["revision"], "rule": {}}
        )
        self.assertFalse(self.row(safety["id"])["enabled"])

    async def test_discovery_outage_clock_distinguishes_restart_from_reload(self):
        eid = "camera.entry"

        def unavailable():
            return State(
                eid,
                "unavailable",
                last_changed=datetime.fromtimestamp(self.now, tz=UTC),
            )

        self.suggestion(unavailable(), "availability")
        catalog = self.engine.listing()["discovery"]
        await self.engine.change(
            {
                "operation": "filters",
                "preview": catalog["revision"],
                "rule": {
                    **catalog["settings"],
                    "hide_unavailable": True,
                    "unavailable_days": 1,
                },
            }
        )
        self.now += 86401
        self.hass.state = CoreState.starting
        self.states[eid] = unavailable()
        await self.restart()
        self.assertEqual(self.engine.listing()["discovery"]["hidden"]["unavailable"], 1)
        # A later state change on a running host has stronger evidence than
        # the previous saved timestamp, even if the entry was reloaded.
        self.now += 60
        self.hass.state = CoreState.running
        self.states[eid] = unavailable()
        await self.restart()
        self.assertEqual(self.engine.listing()["discovery"]["hidden"]["unavailable"], 0)

    async def test_upgrade_preserves_012_catalog_and_rejects_stale_concurrent_save(
        self,
    ):
        safety = self.smoke()
        await self.toggle(self.offline)
        await self.edit(self.offline, timing(42, 9))
        first = self.engine.listing()["discovery"]
        saved = {**first["settings"], "entities": [safety["entity_id"]]}
        await self.engine.change(
            {"operation": "filters", "preview": first["revision"], "rule": saved}
        )
        await self.engine.stop()
        self.saved.pop("diagnostic_key", None)
        old = deepcopy(self.saved)
        await self.start()
        self.assertEqual(self.engine.snapshot()["catalog"], old["catalog"])
        current = self.engine.listing()["discovery"]
        self.assertEqual(current["settings"], saved)
        self.assertEqual(current["hidden"]["excluded"], 2)
        self.assertFalse(any(d["new"] for d in current["devices"]))
        self.assert_timing(self.offline, 42, 9, enabled=True)
        self.publish()
        before = self.engine.pending[self.offline]
        # Two editors use the same preview. The later write cannot erase
        # the first editor's changes, and neither can reset the running timer.
        commands = [
            {
                "operation": "filters",
                "rule": {**saved, **change},
                "preview": current["revision"],
            }
            for change in ({"filter_media": False}, {"unavailable_days": 14})
        ]
        results = await asyncio.gather(
            *(self.engine.change(c) for c in commands), return_exceptions=True
        )
        self.assertIsInstance(results[0], dict)
        self.assertIsInstance(results[1], ServiceValidationError)
        self.assertEqual(results[1].translation_key, "discovery_filters_changed")
        self.assertEqual(self.saved["catalog"]["settings"], commands[0]["rule"])
        self.assertIs(self.engine.pending[self.offline], before)
        self.send.assert_not_called()

    async def test_filter_failure_leaves_live_options_and_approvals_untouched(self):
        rule = self.smoke()
        await self.toggle(rule["id"])
        catalog = self.engine.listing()["discovery"]
        before = deepcopy(self.engine.snapshot())
        self.store.async_save.side_effect = OSError("Synthetic failure")
        with self.assertRaises(OSError):
            await self.engine.change(
                {
                    "operation": "filters",
                    "preview": catalog["revision"],
                    "rule": {**catalog["settings"], "filter_media": False},
                }
            )
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(self.engine.listing()["discovery"], catalog)
        self.store.async_save.side_effect = self.save

    async def test_failed_storage_commit_does_not_change_live_settings(self):
        await self.toggle(self.offline)
        await self.edit(self.offline, timing(42, 5))
        self.store.async_save.side_effect = OSError("Synthetic failure")
        with self.assertRaises(OSError):
            await self.edit(self.offline, timing(0, 1))
        self.assert_timing(self.offline, 42, 5, enabled=True)
        self.store.async_save.side_effect = self.save
        await self.restart()
        self.assert_timing(self.offline, 42, 5, enabled=True)
        self.send.assert_not_called()

    async def test_15_second_hold_then_single_submission_with_three_distinct_times(
        self,
    ):
        await self.toggle(self.offline)
        start = self.now
        self.publish()
        self.assertEqual(self.engine.listing()["server_time"], start)
        pending = self.row(self.offline)["pending"]
        self.assertEqual(
            (pending["triggered_at"], pending["due_at"], pending["stage"]),
            (start, start + 15, "waiting"),
        )
        await self.advance(14)
        self.publish()
        self.assertEqual(self.row(self.offline)["pending"]["due_at"], start + 15)
        self.send.assert_not_called()
        await self.advance(1)
        self.send.assert_called_once()
        self.assertIsNone(self.row(self.offline)["pending"])
        history = self.engine.listing()["history"]
        self.assertEqual(len(history), 1)
        row = history[0]
        self.assertEqual(
            (row["triggered_at"], row["submitted_at"], row["time"]),
            (start, start + 15, start + 18),
        )
        self.assertEqual((row["status"], row["message_id"]), ("sent", 7))
        self.assertNotIn(RECIPIENT, json.dumps(history))
        self.assertNotIn(self.row(self.offline)["message"], json.dumps(history))
        await self.restart()
        await self.advance(40)
        self.assertEqual(self.engine.history, history)
        self.send.assert_called_once()

    async def test_zero_delay_critical_overrides_offline_and_cooldown_expires(self):
        await self.toggle(self.critical)
        await self.edit(self.critical, timing(0, 1))
        self.publish(CRITICAL)
        await self.advance(0)
        self.send.assert_called_once()
        self.publish(None)
        await self.advance(30)
        self.publish(CRITICAL)
        await self.advance(0)
        self.send.assert_called_once()
        skipped = self.engine.history[0]
        self.assertEqual(
            (skipped["status"], skipped["reason"]), ("skipped", "cooldown")
        )
        self.assertIsNone(skipped.get("submitted_at"))
        self.publish(None)
        await self.advance(31)
        self.publish(CRITICAL)
        await self.advance(0)
        self.assertEqual(self.send.call_count, 2)

    async def test_recovery_cancels_and_next_activation_can_send(self):
        await self.toggle(self.offline)
        self.publish()
        await self.advance(14)
        self.publish(None)
        await self.advance(2)
        self.assertIsNone(self.row(self.offline)["pending"])
        self.assertNotIn(self.offline, self.engine.last)
        self.send.assert_not_called()
        row = self.engine.history[0]
        self.assertEqual((row["status"], row["reason"]), ("cancelled", "recovered"))
        self.assertEqual(row["triggered_at"], self.now - 16)
        self.assertIsNone(row.get("submitted_at"))
        self.publish()
        await self.advance(15)
        self.send.assert_called_once()

    async def test_recovered_while_waiting_for_gateway_has_one_cancellation_and_no_cooldown(
        self,
    ):
        await self.toggle(self.offline)
        self.before_reserve = lambda: self.publish(None)
        self.publish()
        await self.advance(15)
        self.send.assert_not_called()
        self.assertIsNone(self.row(self.offline)["pending"])
        self.assertNotIn(self.offline, self.engine.last)
        self.assertEqual(len(self.engine.history), 1)
        row = self.engine.history[0]
        self.assertEqual((row["status"], row["reason"]), ("cancelled", "recovered"))
        self.assertIsNone(row.get("submitted_at"))

    async def test_timing_edit_and_restart_do_not_replay_active_incidents(self):
        await self.toggle(self.offline)
        self.publish()
        await self.advance(1)
        await self.edit(self.offline, timing(3, 5))
        self.assertIsNone(self.row(self.offline)["pending"])
        self.assertEqual(self.engine.history[0]["reason"], "settings_changed")
        await self.advance(20)
        self.publish(None)
        self.publish()
        await self.advance(2)
        await self.restart()
        self.assertTrue(self.row(self.offline)["active"])
        self.assertIsNone(self.row(self.offline)["pending"])
        await self.advance(5)
        self.send.assert_not_called()
        self.publish(None)
        self.publish()
        await self.advance(3)
        self.send.assert_called_once()

    async def test_removed_source_cancels_without_treating_reload_as_a_new_incident(
        self,
    ):
        await self.toggle(self.offline)
        self.publish()
        await self.advance(9)
        old = self.states.pop(OFFLINE)
        self.engine._changed(
            SimpleNamespace(
                data={"entity_id": OFFLINE, "old_state": old, "new_state": None}
            )
        )
        self.assertIsNone(self.row(self.offline)["pending"])
        self.assertEqual(self.engine.history[0]["reason"], "unavailable")
        self.states[OFFLINE] = State(OFFLINE, "unavailable")
        self.engine._changed(
            SimpleNamespace(
                data={
                    "entity_id": OFFLINE,
                    "old_state": None,
                    "new_state": self.states[OFFLINE],
                }
            )
        )
        await self.advance(15)
        self.send.assert_not_called()

    async def test_recovery_after_reservation_does_not_replace_modem_result(self):
        await self.toggle(self.offline)
        stages = []

        def lock_acquired():
            stages.append(self.row(self.offline)["pending"]["stage"])
            self.now += 4

        def modem(*args):
            stages.append(self.row(self.offline)["pending"]["stage"])
            self.publish(None)
            return {"status": "sending", "id": 27}

        self.before_reserve = lock_acquired
        self.send.side_effect = modem
        start = self.now
        self.publish()
        await self.advance(15)
        self.send.assert_called_once()
        self.assertEqual(stages, ["queued", "submitting"])
        self.assertEqual(len(self.engine.history), 1)
        self.assertEqual(self.engine.history[0]["status"], "sending")
        self.engine.reconcile({"id": 27, "status": "sent"})
        row = self.engine.history[0]
        self.assertEqual(row["status"], "sent")
        self.assertEqual(
            (row["triggered_at"], row["submitted_at"]), (start, start + 19)
        )
        self.assertIsNone(self.row(self.offline)["pending"])

    def network_poll(self, *, changed=False, tablet=True, fresh=()):
        clients = [{"id": "laptop", "node_id": "testnode" if changed else "main"}]
        if tablet:
            clients.append({"id": "tablet", "node_id": "main"})
        clients.extend({"id": ident, "node_id": "main"} for ident in fresh)
        snapshot = {
            "components": self.co.data["components"],
            "sms_status": "ok",
            "sim_status": "ready",
            "cellular_backup_enabled": True,
            "ethernet_wan": "enabled" if changed else "offline",
            "cellular_wan": "disabled" if changed else "enabled",
            "mesh": {
                "available": True,
                "nodes_status": "ok",
                "clients_status": "ok",
                "nodes": [
                    {"id": "main", "master": True, "name": "Hall", "online": True},
                    {
                        "id": "testnode",
                        "master": False,
                        "name": "Satellite",
                        "online": True,
                        "wired": not changed,
                    },
                ],
                "clients": clients,
                "counts": {"reported_clients": len(clients), "coverage_gap": 0},
            },
        }
        # Match the order in DecoCoordinator._async_update_data.
        self.co.monitor.accept(snapshot, self.now)
        self.engine.observe()
        self.co.data = snapshot

    async def begin_network_events(self):
        self.entry.options["watch"] = {"tablet": "Tablet", "laptop": "Laptop"}
        self.co.config_entry = self.entry
        self.co.monitor = mesh.Monitor(self.co)
        self.network_poll()
        # Offline confirmation needs two consecutive complete polls without the tablet.
        for _ in range(2):
            await self.advance(300)
            self.network_poll(tablet=False)
        self.assertFalse(self.co.data["watched"]["tablet"]["online"])
        episodes = {
            "d_return_tablet": 410,
            "d_roam_laptop": 430,
            "d_backhaul_testnode": 450,
            "d_wired_restored": 470,
            "d_new_client": 490,
        }
        for key, delay in episodes.items():
            await self.edit(key, timing(delay, 1))
            await self.toggle(key)
        await self.advance(300)
        self.network_poll(changed=True, fresh=("new-device",))
        for key, delay in episodes.items():
            self.assertEqual(self.row(key)["pending"]["due_at"], self.now + delay, key)
        return episodes

    async def test_event_alerts_outlive_one_poll_when_confirmation_remains_valid(self):
        episodes = await self.begin_network_events()
        started = self.now
        await self.advance(300)
        self.network_poll(changed=True, fresh=("new-device",))
        self.send.assert_not_called()
        self.assertFalse(self.co.monitor.triggered)
        for key, delay in episodes.items():
            self.assertIsNotNone(self.row(key)["pending"], key)
            await self.advance(started + delay - self.now)
            record = self.engine.history[0]
            self.assertEqual(
                (record["status"], record["name"]), ("sent", self.row(key)["name"])
            )
            self.assertEqual(
                (record["triggered_at"], record["submitted_at"]),
                (started, started + delay),
            )
        self.assertEqual(self.send.call_count, len(episodes))

    async def test_delayed_events_cancel_on_contradiction_or_lost_gateway(self):
        await self.begin_network_events()
        await self.advance(300)
        self.network_poll(changed=False, fresh=())
        self.assertIsNone(self.row("d_wired_restored")["pending"])
        self.assertIsNone(self.row("d_backhaul_testnode")["pending"])
        self.assertIsNone(self.row("d_new_client")["pending"])
        self.co.monitor.invalidate()
        self.engine.observe()
        self.assertFalse(self.engine.pending)
        await self.advance(300)
        self.send.assert_not_called()

    async def test_consecutive_new_client_polls_keep_the_original_deadline(self):
        self.co.config_entry = self.entry
        self.co.monitor = mesh.Monitor(self.co)
        self.network_poll()
        key = "d_new_client"
        await self.edit(key, timing(700, 1))
        await self.toggle(key)
        await self.advance(300)
        self.network_poll(fresh=("new-a",))
        started = self.now
        await self.advance(300)
        self.network_poll(fresh=("new-a", "new-b"))
        ticket = self.row(key)["pending"]
        self.assertEqual(
            (ticket["triggered_at"], ticket["due_at"]), (started, started + 700)
        )
        # A disappears but B remains. One ticket covers the uninterrupted series.
        await self.advance(300)
        self.network_poll(fresh=("new-b",))
        self.assertEqual(self.row(key)["pending"], ticket)
        listing = json.dumps(self.engine.listing())
        self.assertNotIn("new-a", listing)
        self.assertNotIn("new-b", listing)
        await self.advance(100)
        self.send.assert_called_once()
        self.assertEqual(len(self.engine.history), 1)

    async def test_complete_replacement_starts_new_client_delay_afresh(self):
        self.co.config_entry = self.entry
        self.co.monitor = mesh.Monitor(self.co)
        self.network_poll()
        key = "d_new_client"
        await self.edit(key, timing(350, 1))
        await self.toggle(key)
        await self.advance(300)
        self.network_poll(fresh=("new-a",))
        await self.advance(300)
        self.network_poll(fresh=("new-b",))
        self.assertEqual(self.row(key)["pending"]["due_at"], self.now + 350)
        self.assertEqual(self.engine.history[0]["reason"], "recovered")
        await self.advance(50)
        self.send.assert_not_called()
        await self.advance(300)
        self.send.assert_called_once()

    async def test_stalled_timer_expires_without_a_modem_submission(self):
        await self.toggle(self.offline)
        self.publish()
        await self.advance(15 + alerts.MAX_AGE + 1)
        self.send.assert_not_called()
        self.assertNotIn(self.offline, self.engine.last)
        (row,) = self.engine.history
        self.assertEqual((row["status"], row["reason"]), ("cancelled", "expired"))
        self.assertNotIn("submitted_at", row)

    async def test_queue_recheck_recovery_even_without_an_event_callback(self):
        await self.toggle(self.offline)
        self.publish()

        def recovery():
            self.states[OFFLINE] = State(OFFLINE, "docked")

        self.before_reserve = recovery
        await self.advance(15)
        self.assertNotIn(self.offline, self.engine.last)
        (row,) = self.engine.history
        self.assertEqual((row["status"], row["reason"]), ("cancelled", "recovered"))
        self.send.assert_not_called()
        self.co.record_result.assert_not_called()

    async def test_busy_gateway_then_failed_modem_preserves_attempt_times_without_retry(
        self,
    ):
        await self.toggle(self.offline)
        self.publish()
        start = self.now

        def wait_for_gateway():
            self.now += 14

        self.before_reserve = wait_for_gateway
        self.send.return_value = {
            "id": 123,
            "status": "failed",
            "reason": "simulated failure",
        }
        await self.advance(15)
        await self.advance(1000)
        (row,) = self.engine.history
        self.assertEqual(row["status"], "failed")
        self.assertEqual(
            (row["triggered_at"], row["submitted_at"], row["time"]),
            (start, start + 29, start + 32),
        )
        self.assertNotIn("simulated failure", json.dumps(row))
        self.send.assert_called_once()

    async def test_noncritical_ethernet_and_previously_enabled_satellite_follow_new_defaults(
        self,
    ):
        registry = rules.er.async_get(self.hass)
        registry.async_get_entity_id.side_effect = lambda _platform, _domain, uid: (
            "sensor.wan" if uid.endswith("_ethernet_wan") else None
        )
        self.states["sensor.wan"] = SimpleNamespace(state="online", attributes={})
        original = rules.network_rules(self.hass, self.entry)
        keys = {
            "n_ethernet": 60,
            "d_node_testnode": 180,
            "d_high_cpu": 120,
            "d_high_memory": 120,
            "d_wired_lost": 0,
        }
        await self.engine.stop()
        self.saved = {
            "enabled": {
                k: {**original[k], "hold_seconds": old} for k, old in keys.items()
            }
        }
        await self.start()
        for key, old in keys.items():
            with self.subTest(key=key):
                self.assert_timing(
                    key,
                    15 if key in ("n_ethernet", "d_node_testnode") else old,
                    15,
                    enabled=True,
                )
        self.send.assert_not_called()
