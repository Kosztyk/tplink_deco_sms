"""Synthetic conditions, public entity sources and safe upgrade identity checks.

Run PYTHONPATH=$PWD python3 -Bu tests/test_alert_rules.py
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from homeassistant.exceptions import ServiceValidationError

from custom_components.tplink_deco_sms import alert_rules as rules
from custom_components.tplink_deco_sms import alerts, entity_alerts


def _state(value, entity_id="sensor.test", **attributes):
    return SimpleNamespace(entity_id=entity_id, state=value, attributes=attributes)


def _hass(*states):
    entities = {item.entity_id: item for item in states}
    return SimpleNamespace(
        states=SimpleNamespace(
            get=entities.get,
            async_all=lambda domain: [
                x for x in states if x.entity_id.startswith(domain + ".")
            ],
        ),
        loop=Mock(),
    )


BASE = {
    "name": "Test threshold",
    "message": "Check temperature",
    "severity": "warning",
    "entity_id": "sensor.test",
    "condition": "above",
    "value": "10.0",
    "hold_seconds": 15,
    "cooldown_minutes": 60,
}


class CustomRuleTest(unittest.TestCase):
    def setUp(self):
        self.hass = _hass(_state("0"))

    def rule(self, **changes):
        return rules.custom(self.hass, {**BASE, **changes})

    def test_strict_thresholds_and_nonfinite_states(self):
        above = self.rule()
        below = self.rule(condition="below")
        self.assertTrue(rules.match(above, _state("1.001e1")))
        self.assertTrue(rules.match(below, _state("-0.01")))
        for rule in (above, below):
            self.assertFalse(rules.match(rule, None))
            self.assertFalse(rules.match(rule, _state("10")))
            self.assertFalse(
                rules.match(rule, _state("99" if rule is above else "0", restored=True))
            )
            for bad in (
                "nan",
                "inf",
                "-Infinity",
                "1e9999",
                "unknown",
                "unavailable",
                "broken",
            ):
                with self.subTest(condition=rule["condition"], invalid=bad):
                    self.assertFalse(rules.match(rule, _state(bad)))
                    with self.assertRaises(ServiceValidationError):
                        self.rule(condition=rule["condition"], value=bad)

    def test_exact_string_states_and_existing_id(self):
        payload = {**BASE, "value": " unavailable ", "condition": "equals"}
        rule = rules.custom(self.hass, payload, "c_old")
        self.assertEqual(rule["id"], "c_old")
        self.assertEqual(rules.watch(rule), "sensor.test")
        self.assertTrue(rules.match(rule, _state("unavailable")))
        self.assertFalse(rules.match(rule, _state("unknown")))
        self.assertFalse(rules.match(rule, _state("Unavailable")))
        self.assertFalse(rules.match(rule, _state("unavailable", restored=True)))
        self.assertEqual(payload["value"], " unavailable ")

    def test_reject_invalid_incomplete_or_extra_fields(self):
        for changes in (
            {"entity_id": "sensor.missing"},
            {"name": ""},
            {"name": "a\nb"},
            {"severity": "high"},
            {"condition": "template"},
            {"enabled": True},
            {"hold_seconds": -1},
            {"hold_seconds": 86401},
            {"hold_seconds": True},
            {"cooldown_minutes": 0},
            {"cooldown_minutes": 1441},
            {"cooldown_minutes": 1.0},
        ):
            with (
                self.subTest(changes=changes),
                self.assertRaises(ServiceValidationError),
            ):
                self.rule(**changes)
        with self.assertRaises(ServiceValidationError):
            rules.custom(self.hass, {"name": "No other fields"})
        for delay, cooldown in [(0, 1), (86400, 1440)]:
            self.assertTrue(
                self.rule(hold_seconds=delay, cooldown_minutes=cooldown)["custom"]
            )

    def test_single_segment_gsm_extensions_and_utf16_surrogate_pairs(self):
        for exact in ("a" * 160, "^" * 80, "€" * 80, "ă" * 70, "📨" * 35):
            with self.subTest(sample=exact[0]):
                self.assertEqual(self.rule(message=exact)["message"], exact)
                with self.assertRaises(ServiceValidationError):
                    self.rule(message=exact + "A")
        for invalid in ("", "   ", "abc\x00", "\ud800", None):
            with self.assertRaises(ServiceValidationError):
                self.rule(message=invalid)
        self.assertEqual(self.rule(message="{{ 4 + 2 }}")["message"], "{{ 4 + 2 }}")


class PublicEntityTest(unittest.TestCase):
    def setUp(self):
        self.key = "f_" + "a" * 32
        self.eid = "binary_sensor.generic_problem"
        self.token = "opaque token #1"
        self.source = "sensor.test"
        self.entries = {
            self.eid: SimpleNamespace(
                id="provider-entry",
                unique_id=self.key,
                disabled_by=None,
                hidden_by="integration",
                platform="generic_provider",
            )
        }
        registry = self.enterContext(patch.object(entity_alerts.er, "async_get"))
        registry.return_value.async_get.side_effect = self.entries.get

    def problem(self, value="off", entity_id=None, **changes):
        attributes = {
            "device_class": "problem",
            "alert_monitor": True,
            "source_entity_id": self.source,
            "alert_id": self.token,
            "occurrence_id": None,
            "offline": True,
            "alert_name": "Current label",
            "acknowledged": False,
            "severity": "unavailable",
            "matches": [{"condition": "equals", "value": "unavailable"}],
            **changes,
        }
        return _state(value, entity_id or self.eid, **attributes)

    def monitor(self, *states):
        hass = _hass(*states)
        hass.bus = Mock()
        monitor = entity_alerts.EntityAlerts(hass, Mock(), Mock())
        monitor.start()
        self.addCleanup(monitor.stop)
        return monitor

    def old_selection(self, **changes):
        return entity_alerts.legacy_selection(
            {
                **BASE,
                "source": "floorplan",
                "condition": "floorplan",
                "custom": False,
                "value": self.token,
                "id": self.key,
                **changes,
            }
        )

    def test_native_alerts_accept_standard_states_without_registry_or_custom_attributes(
        self,
    ):
        for state, active, ack in (
            ("idle", False, False),
            ("on", True, False),
            ("off", False, True),
        ):
            item = entity_alerts.read(_hass(), _state(state, "alert.example"))
            self.assertIs(item.active, active)
            self.assertIs(item.acknowledged, ack)
            self.assertEqual(item.rule["source"], "entity")
            self.assertEqual(item.rule["entity_id"], "alert.example")
            self.assertIsNone(item.occurrence)
        for value in ("unknown", "unavailable", "alerting"):
            self.assertIsNone(
                entity_alerts.read(_hass(), _state(value, "alert.example"))
            )
        self.assertIsNone(
            entity_alerts.read(_hass(), _state("on", "alert.example", restored=True))
        )

    def test_old_approved_settings_require_matching_public_identity(self):
        monitor = self.monitor(self.problem())
        saved = self.old_selection()
        self.assertTrue(saved["pending_binding"])
        self.assertIsNone(monitor.current(saved))
        self.assertEqual(monitor.check(saved, None), "unavailable")
        for change in (
            {"value": ""},
            {"value": "another"},
            {"entity_id": "sensor.other"},
            {"id": "f_" + "b" * 32},
        ):
            self.assertIsNone(monitor.bind(self.old_selection(**change)))
        bound = monitor.bind(saved)
        self.assertEqual(bound["entity_id"], self.eid)
        self.assertEqual(bound["registry_id"], "provider-entry")
        self.assertNotIn("pending_binding", bound)
        for field in (
            "name",
            "severity",
            "message",
            "hold_seconds",
            "cooldown_minutes",
        ):
            self.assertEqual(bound[field], saved[field])
        self.assertEqual(monitor.check(bound, None), "recovered")
        self.assertFalse(monitor.transition.called)
        self.entries[self.eid].id = "replacement"
        self.assertEqual(monitor.check(bound, None), "unavailable")
        self.assertIsNone(self.monitor(self.problem()).bind(bound))

    def test_two_platforms_claiming_the_same_selection_do_not_bind(self):
        other = "binary_sensor.independent"
        self.entries[other] = SimpleNamespace(
            id="another-entry",
            unique_id=self.key,
            disabled_by=None,
            platform="other_platform",
        )
        monitor = self.monitor(self.problem(), self.problem(entity_id=other))
        self.assertIsNone(monitor.bind(self.old_selection()))
        self.assertNotIn(self.key, monitor.readings)

    def test_advertised_overlaps_and_occurrence_validation(self):
        active = self.problem("on", occurrence_id="episode one")
        monitor = self.monitor(active)
        item = monitor.readings[self.key]
        self.assertEqual(item.rule["hold_seconds"], 15)
        self.assertEqual(item.rule["cooldown_minutes"], 15)
        self.assertTrue(item.active)
        self.assertEqual(monitor.check(item.rule, "episode two"), "recovered")
        self.assertIsNone(monitor.check(item.rule, "episode one"))
        discovery = {
            "source": "discovery",
            "entity_id": self.source,
            "condition": "equals",
            "value": "unavailable",
        }
        self.assertTrue(entity_alerts.covered(discovery, item.matches))
        for change in (
            {"value": "unknown"},
            {"source": "custom"},
            {"condition": "above"},
        ):
            self.assertFalse(
                entity_alerts.covered({**discovery, **change}, item.matches)
            )
        # Last-minute ACK must win even if the state callback has not run yet.
        monitor.hass.states.get = lambda eid: self.problem(
            acknowledged=True, occurrence_id="episode one"
        )
        self.assertEqual(monitor.check(item.rule, "episode one"), "acknowledged")

    def test_invalid_or_unregistered_problem_sensors_fail_closed(self):
        for changes in (
            {"restored": True},
            {"alert_monitor": 1},
            {"device_class": "smoke"},
            {"source_entity_id": self.eid},
            {"source_entity_id": "invalid"},
            {"alert_id": ""},
            {"acknowledged": "false"},
            {"acknowledged": True},
            {"occurrence_id": "stale"},
            {"value": "on"},
            {"value": "on", "occurrence_id": "episode", "acknowledged": True},
            {"offline": 0},
            {"severity": "urgent"},
            {"matches": [{"condition": "above", "value": "0"}]},
            {"matches": [None]},
            {"matches": {}},
            {"value": "unavailable"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(entity_alerts.read(_hass(), self.problem(**changes)))
        self.entries[self.eid].disabled_by = "user"
        self.assertIsNone(entity_alerts.read(_hass(), self.problem()))
        self.entries.clear()
        self.assertIsNone(entity_alerts.read(_hass(), self.problem()))

    def test_drafts_do_not_acquire_an_implied_trigger(self):
        draft = {
            **BASE,
            "id": "c_example",
            "custom": True,
            "source": "custom",
            "review_required": True,
            "condition": "equals",
            "value": "",
        }
        for state in ("", "on", "unavailable", "10.5"):
            self.assertFalse(rules.match(draft, _state(state)))
        with self.assertRaises(ServiceValidationError):
            rules.custom(_hass(_state("on")), {key: draft[key] for key in rules.FIELDS})

    def test_no_provider_internals_or_reconstructed_identifier_algorithm(self):
        from pathlib import Path

        folder = Path(alerts.__file__).parent
        for path in folder.glob("*.py"):
            self.assertNotIn("floorplan_alert_manager", path.read_text(), path.name)
        for module in (rules, alerts, entity_alerts):
            source = Path(module.__file__).read_text()
            self.assertNotIn("hass.data", source)
            self.assertNotIn("._ready", source)
        self.assertNotIn(
            "services.async_call", Path(entity_alerts.__file__).read_text()
        )
        for name in ("_key", "_ident", "floor_rules", "active_floor", "floor_triggers"):
            self.assertFalse(hasattr(rules, name))


class TrueNASTest(unittest.TestCase):
    def test_map_all_buckets_and_compare_attributes_only(self):
        expected = {
            "emergency": "critical",
            "alert": "critical",
            "critical": "critical",
            "error": "critical",
            "warning": "warning",
            "notice": "info",
            "info": "info",
            "unknown": "warning",
        }
        entity = "sensor.truenas_demo_alerts"
        counts = dict.fromkeys(expected, 0)
        state = _state("33", entity, **counts, messages=["sensitive body"])
        result = rules.server_rules(_hass(state))
        self.assertNotIn("sensitive body", repr(result))
        self.assertEqual(
            {r["attribute"]: r["severity"] for r in result.values()}, expected
        )
        for rule in result.values():
            self.assertEqual(rules.watch(rule), entity)
            attr = rule["attribute"]
            self.assertFalse(rules.match(rule, state))
            self.assertTrue(rules.match(rule, _state("0", entity, **{attr: "2"})))
            for value in ("bad", "inf", "nan", -1, None):
                self.assertFalse(
                    rules.match(rule, _state("11", entity, **{attr: value}))
                )
            self.assertFalse(rules.match(rule, _state("unknown", entity, **{attr: 1})))
            self.assertFalse(
                rules.match(rule, _state("unavailable", entity, **{attr: 1}))
            )

    def test_invalid_or_incomplete_sources_and_distinct_servers(self):
        counts = {
            "emergency": 0,
            "alert": "1",
            "critical": 0,
            "warning": 2,
            "info": 0,
            "notice": "NaN",
        }
        source = _hass(
            _state("5", "sensor.truenas_a_alerts", **counts),
            _state("5", "sensor.truenas_b_alerts", **counts),
            _state("5", "sensor.other_alerts", **counts),
            _state("5", "sensor.truenas_a_status", **counts),
            _state("5", "sensor.truenas_partial_alerts", critical=4),
        )
        found = rules.server_rules(source)
        self.assertEqual(len(found), 10)
        self.assertEqual(
            {r["entity_id"] for r in found.values()},
            {"sensor.truenas_a_alerts", "sensor.truenas_b_alerts"},
        )
        self.assertNotIn("notice", {r["attribute"] for r in found.values()})


if __name__ == "__main__":
    unittest.main()
