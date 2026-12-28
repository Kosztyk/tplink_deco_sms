"""Opt-in state suggestions from synthetic local Home Assistant entities."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.core import State

from custom_components.tplink_deco_sms import alert_rules, api, discovery
from custom_components.tplink_deco_sms.const import DOMAIN


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.states = {}
        self.registry = {}
        self.hass = SimpleNamespace(
            states=SimpleNamespace(
                get=self.states.get,
                async_all=lambda domain: [
                    s for s in self.states.values() if s.domain == domain
                ],
            )
        )
        self.enterContext(
            patch.object(
                discovery.er,
                "async_get",
                return_value=SimpleNamespace(async_get=self.registry.get),
            )
        )

    def add(self, entity, raw="off", **attributes):
        self.states[entity] = State(entity, raw, attributes)

    def suggestions(self, category=None):
        items = discovery.state_rules(self.hass)
        selected = []
        for key, rule in items.items():
            self.assertEqual(key, rule["id"])
            self.assertRegex(key, r"^h_[0-9a-f]{32}$")
            self.assertEqual(rule["source"], "discovery")
            self.assertFalse(rule.get("enabled"))
            self.assertFalse(rule["custom"])
            self.assertTrue(rule["name_ro"])
            self.assertIn(rule["severity"], alert_rules.LEVELS)
            self.assertTrue(discovery.current(self.hass, rule))
            api.validate_sms("000", rule["message"])
            if not category or rule["category"] == category:
                selected.append(rule)
        return selected

    def test_safety_and_leaks(self):
        for kind in ("smoke", "gas", "carbon_monoxide", "moisture"):
            self.add(f"binary_sensor.test_{kind}", device_class=kind)
        self.assertEqual(len(self.suggestions("safety")), 3)
        self.assertEqual(len(self.suggestions("water")), 1)
        for rule in self.suggestions("safety") + self.suggestions("water"):
            self.assertEqual(rule["condition"], "equals")
            self.assertTrue(alert_rules.match(rule, State(rule["entity_id"], "on")))
            self.assertEqual(rule["severity"], "critical")
            self.assertEqual(rule["hold_seconds"], 0)

    def test_security_and_alarm_states(self):
        self.add("alarm_control_panel.home", "disarmed")
        self.add("lock.entry", "locked")
        self.add("cover.garage", "closed", device_class="garage")
        self.add("cover.blind", "open", device_class="blind")
        classes = (
            "door",
            "window",
            "opening",
            "lock",
            "garage_door",
            "tamper",
            "glass_break",
        )
        for kind in classes:
            self.add(f"binary_sensor.test_{kind}", device_class=kind)
        found = self.suggestions("security")
        self.assertEqual(
            {(r["entity_id"], r["value"]) for r in found},
            {
                ("alarm_control_panel.home", "triggered"),
                ("lock.entry", "jammed"),
                ("lock.entry", "unlocked"),
                ("cover.garage", "open"),
                *((f"binary_sensor.test_{kind}", "on") for kind in classes),
            },
        )
        alarm = next(r for r in found if r["value"] == "triggered")
        self.assertEqual(alarm["severity"], "critical")
        self.assertEqual(alarm["hold_seconds"], 0)

    def test_battery_and_climate_require_native_units(self):
        self.add("binary_sensor.low", device_class="battery")
        self.add("binary_sensor.charge", device_class="battery_charging")
        self.add("sensor.level", "90", device_class="battery", unit_of_measurement="%")
        self.add("sensor.volts", "3.6", device_class="battery", unit_of_measurement="V")
        self.add("sensor.percentage", "44", unit_of_measurement="%")
        self.add("sensor.weather", "22", device_class="temperature")
        expected = {
            "sensor.c": ("°C", "5", "35"),
            "sensor.f": ("°F", "41", "95"),
            "sensor.k": ("K", "278.15", "308.15"),
            "sensor.rh": ("%", "30", "70"),
        }
        for entity, (unit, _, _) in expected.items():
            self.add(
                entity,
                "unknown",
                device_class="humidity" if unit == "%" else "temperature",
                unit_of_measurement=unit,
            )
        batteries = self.suggestions("battery")
        self.assertEqual(
            {(r["entity_id"], r["condition"], r["value"]) for r in batteries},
            {("binary_sensor.low", "equals", "on"), ("sensor.level", "below", "20")},
        )
        climate = self.suggestions("climate")
        self.assertEqual(len(climate), len(expected) * 2)
        for entity, (unit, lo, hi) in expected.items():
            rules = [r for r in climate if r["entity_id"] == entity]
            self.assertEqual(
                {(r["condition"], r["unit"], r["value"]) for r in rules},
                {("above", unit, hi), ("below", unit, lo)},
            )

    def test_faults_exact_states_and_no_unrelated_options(self):
        self.add("vacuum.cleaner", "idle")
        self.add("binary_sensor.device", device_class="problem")
        self.add("binary_sensor.washer_fault")
        self.add("sensor.washing_machine_status", "running")
        self.add(
            "sensor.dishwasher_state",
            "idle",
            device_class="enum",
            options=["idle", "Error", "private text", None],
        )
        self.add(
            "sensor.kitchen", "idle", device_class="enum", options=["idle", "fault"]
        )
        self.registry["sensor.kitchen"] = SimpleNamespace(
            translation_key="operation_state"
        )
        self.add(
            "sensor.dishwasher_power",
            "888",
            device_class="power",
            unit_of_measurement="W",
        )
        self.add(
            "sensor.washer_status",
            "idle",
            device_class="enum",
            options=["idle", "paused"],
        )
        self.add("sensor.washer_error_code", "0")
        self.add(
            "sensor.unrelated", "fault", device_class="enum", options=["idle", "fault"]
        )
        found = self.suggestions("appliances")
        self.assertEqual(
            {(r["entity_id"], r["value"]) for r in found},
            {
                ("vacuum.cleaner", "error"),
                ("binary_sensor.device", "on"),
                ("binary_sensor.washer_fault", "on"),
                ("sensor.washing_machine_status", "error"),
                ("sensor.dishwasher_state", "Error"),
                ("sensor.kitchen", "fault"),
            },
        )
        self.assertNotIn("private text", repr(found))

    def test_eligible_devices_and_stable_representative(self):
        for eid in (
            "switch.z",
            "light.x",
            "switch.a",
            "light.a",
            "light.diagnostic",
            "switch.helper",
        ):
            self.add(eid)
        for eid in ("switch.z", "light.x", "switch.a", "light.a"):
            self.registry[eid] = SimpleNamespace(device_id="lamp")
        self.registry["light.diagnostic"] = SimpleNamespace(
            device_id="other", entity_category="config"
        )
        self.add("binary_sensor.connect", "on", device_class="connectivity")
        self.add("camera.front", "idle")
        self.add("device_tracker.phone", "not_home")
        self.add("person.example", "not_home")
        self.add("binary_sensor.motion", "on", device_class="motion")
        self.add("switch.night_mode", "on")
        self.add("sensor.unrelated", "unavailable")
        found = self.suggestions("availability")
        self.assertEqual(
            {(r["entity_id"], r["value"]) for r in found},
            {
                ("light.a", "unavailable"),
                ("camera.front", "unavailable"),
                ("binary_sensor.connect", "off"),
            },
        )
        self.assertTrue(all(r["hold_seconds"] == 15 for r in found))
        self.assertTrue(all(r["severity"] == "unavailable" for r in found))
        self.states = dict(reversed(self.states.items()))
        self.hass.states.get = self.states.get
        self.assertCountEqual(found, self.suggestions("availability"))

    def test_updating_the_registry_or_changing_class_invalidates_approval(self):
        eid = "binary_sensor.local"
        self.add(eid, device_class="smoke", friendly_name="Example")
        self.registry[eid] = SimpleNamespace(
            platform="example", unique_id="local-private-identifier"
        )
        (rule,) = self.suggestions("safety")
        self.assertNotIn("local-private-identifier", repr(rule))
        self.add(eid, "on", device_class="smoke", friendly_name="Rename")
        self.assertTrue(discovery.current(self.hass, rule))
        self.assertEqual(self.suggestions("safety")[0]["id"], rule["id"])
        self.add(eid, "on", device_class="gas")
        self.assertFalse(discovery.current(self.hass, rule))
        self.add(eid, "on", device_class="smoke")
        self.registry[eid].unique_id = "replacement"
        self.assertFalse(discovery.current(self.hass, rule))
        self.assertNotEqual(self.suggestions("safety")[0]["id"], rule["id"])
        self.registry.clear()
        self.assertFalse(discovery.current(self.hass, rule))
        self.states.clear()
        self.assertFalse(discovery.current(self.hass, rule))

    def test_recheck_units_without_inventory_scan(self):
        eid = "sensor.room"
        self.add(eid, "23", device_class="temperature", unit_of_measurement="°C")
        rule = next(r for r in self.suggestions("climate") if r["condition"] == "above")
        with patch.object(
            self.hass.states, "async_all", side_effect=AssertionError("full scan")
        ):
            self.assertTrue(discovery.current(self.hass, dict(rule, value="31.5")))
            self.add(eid, "75", device_class="temperature", unit_of_measurement="°F")
            self.assertFalse(discovery.current(self.hass, rule))
            self.add(eid, "36", device_class="temperature")
            self.assertFalse(discovery.current(self.hass, rule))

    def test_outage_without_device_class_retains_identity(self):
        eid = "binary_sensor.garage"
        self.add(eid, "off", device_class="door")
        self.registry[eid] = SimpleNamespace(id="registry-a", unique_id="one")
        (rule,) = self.suggestions("availability")
        self.add(eid, "unavailable")
        self.assertTrue(discovery.current(self.hass, rule))
        self.registry[eid].id = "registry-b"
        self.assertFalse(discovery.current(self.hass, rule))

    def test_excludes_hidden_own_restored_and_private_states(self):
        self.assertEqual(self.suggestions(), [])
        self.add(
            alert_rules.FLOOR, device_class="temperature", unit_of_measurement="°C"
        )
        self.add("vacuum.restored", "unavailable", restored=True)
        for key, setting in [
            ("self", {"platform": DOMAIN}),
            ("disabled", {"disabled_by": "user"}),
            ("hidden", {"hidden_by": "user"}),
        ]:
            eid = "binary_sensor." + key
            self.add(eid, device_class="problem")
            self.registry[eid] = SimpleNamespace(**setting)
        self.add("input_text.note", "private")
        self.add("persistent_notification.report", "private")
        self.add("sensor.noise", "private", device_class=["smoke"])
        self.assertEqual(self.suggestions(), [])
        for name in ("Kitchen\n\x00🔔" + "Ș" * 220, ["not a label"], "\ud800"):
            self.add(
                "binary_sensor.local",
                "private",
                device_class="gas",
                friendly_name=name,
                content="private",
            )
            report = self.suggestions()
            self.assertTrue(report)
            self.assertNotIn("private", repr(report))
            self.assertTrue(all(r["name"].isprintable() for r in report))
            json.dumps(report, ensure_ascii=False).encode("utf-8")
