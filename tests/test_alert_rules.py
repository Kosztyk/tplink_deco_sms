"""Synthetic alert sources, conditions and safe upgrade drafts.

Run PYTHONPATH=$PWD python3 -Bu tests/test_alert_rules.py
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from homeassistant.exceptions import ServiceValidationError

from custom_components.tplink_deco_sms import alert_rules as rules
from custom_components.tplink_deco_sms import alerts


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


class RetiredSourceTest(unittest.TestCase):
    def test_older_selections_without_timing_fields(self):
        stored = {k: BASE[k] for k in ("entity_id", "name", "message", "severity")}
        stored["severity"] = "unavailable"
        draft = rules.review_draft(stored, {})
        self.assertEqual((draft["hold_seconds"], draft["cooldown_minutes"]), (15, 15))
        stored["severity"] = "critical"
        draft = rules.review_draft(stored, {"hold_seconds": 7})
        self.assertEqual((draft["hold_seconds"], draft["cooldown_minutes"]), (7, 5))

    def test_only_local_settings_survive_and_no_trigger_is_inferred(self):
        for old_value in ("unavailable", "on", "private|hidden", None):
            former = {
                **BASE,
                "id": "opaque",
                "source": "floorplan",
                "condition": "floorplan",
                "value": old_value,
                "description": "private",
            }
            draft = rules.review_draft(former, {"hold_seconds": 19})
            self.assertEqual(draft["hold_seconds"], 19)
            self.assertEqual(draft["cooldown_minutes"], 60)
            self.assertTrue(draft["review_required"])
            self.assertEqual(draft["source"], "custom")
            self.assertEqual(draft["value"], "")
            self.assertNotIn("private", str(draft))
            for state in ("", "on", "unavailable", "10.5"):
                self.assertFalse(rules.match(draft, _state(state)))
            with self.assertRaises(ServiceValidationError):
                rules.custom(_hass(_state("on")), {k: draft[k] for k in rules.FIELDS})

    def test_no_manager_access_or_manager_identifier_algorithm(self):
        from pathlib import Path

        for module in (rules, alerts):
            source = Path(module.__file__).read_text()
            self.assertNotIn("floorplan_alert_manager", source)
            self.assertNotIn("hass.data", source)
            self.assertNotIn("_ready", source.replace("sim_ready", ""))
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
