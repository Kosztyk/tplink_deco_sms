"""Synthetic alert sources, conditions, occurrence IDs and acknowledgements.

Run PYTHONPATH=$PWD python3 -Bu tests/test_alert_rules.py
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from homeassistant.exceptions import ServiceValidationError

from custom_components.tplink_deco_sms import alert_rules as rules
from custom_components.tplink_deco_sms import alerts, api


def _state(value, entity_id="sensor.test", **attributes):
    return SimpleNamespace(entity_id=entity_id, state=value, attributes=attributes)


def _hass(*states, definitions=()):
    entities = {item.entity_id: item for item in states}
    return SimpleNamespace(
        states=SimpleNamespace(
            get=entities.get,
            async_all=lambda domain: [
                x for x in states if x.entity_id.startswith(domain + ".")
            ],
        ),
        data={"floorplan_alert_manager": SimpleNamespace(rules=definitions)},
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


class FloorplanTest(unittest.TestCase):
    def test_definition_keys_deduplicate_and_keep_distinct_reports(self):
        sample = {
            "entity": "sensor.report",
            "kind": "above",
            "attribute": "hot",
            "threshold": 0,
            "severity": "critical",
            "label": "  High\n reading ",
        }
        definitions = [
            sample,
            sample,
            {**sample, "attribute": "cold"},
            {"entity": "sensor.host", "kind": "state", "values": ["bad", "lost"]},
            {"entity": "sensor.host", "kind": "unavailable", "severity": "unavailable"},
            {"entity": "sensor.battery", "severity": "other", "label": "📨" * 99},
            {},
            None,
        ]
        source = _hass(definitions=definitions)
        found = rules.floor_rules(source)
        self.assertEqual(
            set(found), set(rules.floor_rules(_hass(definitions=definitions[::-1])))
        )
        keyed = {x["value"]: x for x in found.values()}
        self.assertEqual(
            set(keyed),
            {
                "sensor.report|above:hot:0",
                "sensor.report|above:cold:0",
                "sensor.host|state:bad,lost",
                "sensor.host|unavailable",
                "sensor.battery|on",
            },
        )
        self.assertEqual(keyed["sensor.report|above:hot:0"]["name"], "High reading")
        self.assertEqual(keyed["sensor.report|above:hot:0"]["cooldown_minutes"], 5)
        self.assertEqual(keyed["sensor.host|unavailable"]["hold_seconds"], 15)
        self.assertEqual(keyed["sensor.battery|on"]["severity"], "info")
        for item in found.values():
            self.assertEqual(rules.watch(item), rules.FLOOR)
            api.validate_sms("000", item["message"])
        self.assertEqual(rules.floor_rules(SimpleNamespace(data={})), {})

    def test_manager_occurrences_and_legacy_ids(self):
        rule = {"source": "floorplan", "value": "sensor.report|on"}
        for occurrence in ("recent-1", "recent-2"):
            row = {"rule_id": rule["value"], "id": occurrence, "acknowledged": True}
            active = _state("1", alerts=[row])
            self.assertEqual(rules.active_floor(active)[rule["value"]], row)
            self.assertTrue(rules.match(rule, active))
        legacy = _state("1", alerts=({"id": rule["value"]},))
        self.assertTrue(rules.match(rule, legacy))
        for item in (
            None,
            _state("unavailable", alerts=legacy.attributes["alerts"]),
            _state("unknown"),
            _state("0", alerts=None),
            _state(
                "0",
                alerts=[None, {}, {"rule_id": [], "id": []}, {"rule_id": {}, "id": 12}],
            ),
        ):
            self.assertEqual(rules.active_floor(item), {})

    def test_unchanged_startup_report_does_not_consume_first_activation(self):
        source = _hass()
        manager = source.data["floorplan_alert_manager"]
        manager._ready = False
        entry = SimpleNamespace(runtime_data=SimpleNamespace(closing=False))
        with patch.object(alerts, "store_for", return_value=Mock()):
            engine = alerts.AlertEngine(source, entry, Mock())
        engine._start(source)
        self.assertTrue(engine._floor_warming)
        manager._ready = True
        source.loop.call_later.call_args.args[1]()
        self.assertFalse(engine._floor_warming)
        self.assertIsNone(engine._warmup)
        engine.detach()

    def test_ack_cancels_pending_and_only_a_new_occurrence_rearms(self):
        source = _hass(
            definitions=[{"entity": "binary_sensor.leak", "severity": "critical"}]
        )
        rule = next(iter(rules.floor_rules(source).values()))
        entry = SimpleNamespace(
            runtime_data=SimpleNamespace(closing=False),
            data={"send_enabled": True},
            options={"recipient": "+12025550144"},
        )
        with patch.object(alerts, "store_for", return_value=Mock()):
            engine = alerts.AlertEngine(source, entry, Mock())
        engine.enabled = {rule["id"]: rule}
        engine.by_entity = {rules.FLOOR: [rule]}
        engine._active = True
        engine._floor_warming = False

        def occurrence(uid, ack=False):
            return _state(
                "1",
                rules.FLOOR,
                alerts=[{"rule_id": rule["value"], "id": uid, "acknowledged": ack}],
            )

        def change(old, new):
            engine._changed(
                SimpleNamespace(
                    data={"entity_id": rules.FLOOR, "old_state": old, "new_state": new}
                )
            )

        first = occurrence("recent-1")
        ack = occurrence("recent-1", True)
        change(_state("0"), first)
        self.assertIn(rule["id"], engine.pending)
        change(first, ack)
        self.assertNotIn(rule["id"], engine.pending)
        source.loop.call_later.return_value.cancel.assert_called_once()
        change(ack, first)
        change(first, occurrence("recent-1"))
        self.assertEqual(source.loop.call_later.call_count, 1)
        change(first, occurrence("recent-2"))
        self.assertEqual(source.loop.call_later.call_count, 2)
        engine.submit.assert_not_called()
        engine.cancel_all()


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
