"""Exercise the alert engine with a controlled clock, memory store and fake modem."""

from __future__ import annotations

import asyncio
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.exceptions import ServiceValidationError

from custom_components.tplink_deco_sms import alert_rules as rules
from custom_components.tplink_deco_sms import alerts, api, mesh, services

OFFLINE = "vacuum.robot|unavailable"
CRITICAL = "binary_sensor.alarm|unavailable"
CUSTOM = "c_saved"
RECIPIENT = "+12025550144"


def timing(seconds, minutes):
    return {"hold_seconds": seconds, "cooldown_minutes": minutes}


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
        registry = Mock()
        registry.async_get_entity_id.return_value = None
        registry.async_get.return_value = None
        self.enterContext(patch.object(rules.er, "async_get", return_value=registry))
        self.definitions = [
            {
                "entity": key.split("|")[0],
                "kind": "unavailable",
                "label": name,
                "severity": severity,
            }
            for key, name, severity in [
                (OFFLINE, "Robot offline", "unavailable"),
                (CRITICAL, "Alarm disconnected", "critical"),
            ]
        ]
        self.states = {
            rules.FLOOR: SimpleNamespace(state="0", attributes={"alerts": []}),
            "sensor.demo": SimpleNamespace(state="ok", attributes={}),
            "vacuum.robot": SimpleNamespace(state="docked", attributes={}),
            "binary_sensor.alarm": SimpleNamespace(state="off", attributes={}),
        }
        self.hass = SimpleNamespace(
            loop=SimpleNamespace(call_soon=Mock(), call_later=self.call_later),
            bus=Mock(),
            states=SimpleNamespace(get=self.states.get, async_all=lambda domain: []),
            data={"floorplan_alert_manager": SimpleNamespace(rules=self.definitions)},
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
        self.ids = {r["value"]: k for k, r in rules.floor_rules(self.hass).items()}
        self.offline = self.ids[OFFLINE]
        self.critical = self.ids[CRITICAL]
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

    def publish(self, key=OFFLINE, *, acknowledged=False):
        for definition in self.definitions:
            entity_id = definition["entity"]
            status = "unavailable" if key == entity_id + "|unavailable" else "off"
            self.states[entity_id] = SimpleNamespace(state=status, attributes={})
        items = [{"id": key, "acknowledged": acknowledged}] if key else []
        old = self.states[rules.FLOOR]
        new = self.states[rules.FLOOR] = SimpleNamespace(
            state=str(len(items)), attributes={"alerts": items}
        )
        self.engine._changed(
            SimpleNamespace(
                data={"entity_id": rules.FLOOR, "old_state": old, "new_state": new}
            )
        )

    async def test_upgrade_migrates_armed_b15_rules_but_keeps_custom_timing_and_history(
        self,
    ):
        await self.engine.stop()
        armed = rules.floor_rules(self.hass)
        for rule in armed.values():
            rule["hold_seconds"] = 120
            rule["description"] += " · 120 s"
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
            "enabled": {**armed, CUSTOM: custom},
            "custom": {CUSTOM: custom},
            "history": history,
            "last": {self.offline: self.now - 2000},
        }
        await self.start()
        self.assert_timing(self.offline, 15, 15, enabled=True)
        self.assert_timing(self.critical, 0, 5, enabled=True)
        self.assert_timing(CUSTOM, 120, 23, enabled=True)
        self.assertEqual(self.engine.history, history)
        self.assertEqual(self.engine.last[self.offline], self.now - 2000)
        self.assertNotIn("120 s", self.row(self.offline)["description"])
        await self.edit(CUSTOM, timing(19, 31))
        await self.restart()
        self.assert_timing(CUSTOM, 19, 31, enabled=True)
        self.assert_timing(self.offline, 15, 15, enabled=True)
        self.send.assert_not_called()

    async def test_rule_settings_survive_toggle_restart_and_reset(self):
        self.assert_timing(self.offline, 15, 15, enabled=False)
        self.assert_timing(self.critical, 0, 5, enabled=False)
        await self.edit(self.offline, timing(0, 1))
        self.assertTrue(self.row(self.offline)["timing_overridden"])
        await self.restart()
        self.assert_timing(self.offline, 0, 1, enabled=False)
        await self.toggle(self.offline)
        await self.edit(self.offline, timing(86400, 1440))
        await self.restart()
        self.assert_timing(self.offline, 86400, 1440, enabled=True)
        self.assert_timing(self.critical, 0, 5, enabled=False)
        await self.toggle(self.offline, False)
        await self.restart()
        self.assert_timing(self.offline, 86400, 1440, enabled=False)
        await self.toggle(self.offline)
        await self.edit(self.offline, {})
        await self.restart()
        self.assert_timing(self.offline, 15, 15, enabled=True)
        self.assertFalse(self.row(self.offline)["timing_overridden"])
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

    async def test_recovery_or_acknowledgement_cancels_and_next_activation_can_send(
        self,
    ):
        await self.toggle(self.offline)
        for reason in ("recovered", "acknowledged"):
            self.publish()
            await self.advance(14)
            if reason == "recovered":
                self.publish(None)
            else:
                self.publish(acknowledged=True)
            await self.advance(2)
            self.assertIsNone(self.row(self.offline)["pending"])
            self.assertNotIn(self.offline, self.engine.last)
            self.send.assert_not_called()
            row = self.engine.history[0]
            self.assertEqual((row["status"], row["reason"]), ("cancelled", reason))
            self.assertEqual(row["triggered_at"], self.now - 16)
            self.assertIsNone(row.get("submitted_at"))
            self.publish(None)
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

    async def test_entity_recovery_vetoes_a_still_active_popup(self):
        await self.toggle(self.offline)
        self.publish()
        await self.advance(9)
        entity = "vacuum.robot"
        old = self.states[entity]
        new = self.states[entity] = SimpleNamespace(state="docked", attributes={})
        self.engine._changed(
            SimpleNamespace(
                data={"entity_id": entity, "old_state": old, "new_state": new}
            )
        )
        await self.advance(6)
        self.send.assert_not_called()
        self.assertIsNone(self.row(self.offline)["pending"])
        self.assertEqual(self.engine.history[0]["reason"], "recovered")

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

    async def test_queue_recheck_acknowledged_even_without_an_event_callback(self):
        await self.toggle(self.offline)
        self.publish()

        def acknowledged():
            self.states[rules.FLOOR].attributes["alerts"][0]["acknowledged"] = True

        self.before_reserve = acknowledged
        await self.advance(15)
        self.assertNotIn(self.offline, self.engine.last)
        (row,) = self.engine.history
        self.assertEqual((row["status"], row["reason"]), ("cancelled", "acknowledged"))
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
