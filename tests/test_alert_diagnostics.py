"""Verify the read-only, anonymous alert view in Home Assistant diagnostics."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.core import State

from custom_components.tplink_deco_sms import alert_rules as rules
from custom_components.tplink_deco_sms import alerts, diagnostics, discovery_catalog


class AlertDiagnosticsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = Mock()
        self.store.async_load = AsyncMock(return_value={})
        self.store.async_save = AsyncMock()
        self.enterContext(patch.object(alerts, "store_for", return_value=self.store))
        self.enterContext(patch.object(alerts, "async_at_started", return_value=None))
        registry = Mock()
        registry.async_get_entity_id.return_value = None
        registry.async_get.return_value = None
        self.enterContext(patch.object(rules.er, "async_get", return_value=registry))
        self.states = {rules.FLOOR: State(rules.FLOOR, "0", {"alerts": []})}
        self.definitions = []
        self.hass = SimpleNamespace(
            bus=Mock(),
            states=SimpleNamespace(
                get=self.states.get,
                async_all=lambda domain: [
                    s for s in self.states.values() if s.domain == domain
                ],
            ),
            data={"floorplan_alert_manager": SimpleNamespace(rules=self.definitions)},
        )
        self.co = SimpleNamespace(
            data={},
            client_retry_at=None,
            client_rechecks=0,
            wan_supplement={},
            monitor=SimpleNamespace(
                active={},
                last_counts=None,
                resource_rejections={},
                telemetry=SimpleNamespace(counts=dict),
            ),
            last_update_success=True,
        )
        self.entry = SimpleNamespace(
            domain="tplink_deco_sms",
            entry_id="private_gateway",
            data={},
            options={"recipient": "+12025550129"},
            runtime_data=self.co,
            async_on_unload=Mock(),
        )
        self.submit = AsyncMock()
        await self.start()

    async def start(self):
        self.engine = self.co.alerts = alerts.AlertEngine(
            self.hass, self.entry, self.submit
        )
        await self.engine.start()

    async def report(self):
        # A first setup can schedule saving the reference key. Only the download
        # itself must be free of writes.
        self.store.async_delay_save.reset_mock()
        self.store.async_save.reset_mock()
        before = deepcopy(self.engine.snapshot())
        report = await diagnostics.async_get_config_entry_diagnostics(
            self.hass, self.entry
        )
        self.assertEqual(self.engine.snapshot(), before)
        self.store.async_save.assert_not_awaited()
        self.store.async_delay_save.assert_not_called()
        self.submit.assert_not_awaited()
        return report["alerts"]

    async def test_floor_plan_timing_activation_and_reference_privacy(self):
        self.definitions.extend(
            {
                "entity": f"binary_sensor.private_alarm_{i}",
                "kind": "on" if i < 33 else "unavailable",
                "label": f"Private alert {i}",
                "severity": "critical"
                if i < 23
                else "warning"
                if i < 33
                else "unavailable",
            }
            for i in range(50)
        )
        self.states[rules.FLOOR] = State(
            rules.FLOOR, "1", {"alerts": [{"id": "binary_sensor.private_alarm_0|on"}]}
        )
        floor = list(rules.floor_rules(self.hass).values())
        for rule in floor[:5] + [floor[33]]:
            self.engine.enabled[rule["id"]] = rule
        self.engine.history.append({"name": "Private history", "message_id": 57291})
        result = await self.report()
        summary = result["summary"]
        self.assertEqual(summary["floorplan_rules"], 50)
        self.assertEqual(summary["enabled_floorplan"], 6)
        self.assertEqual(summary["active_alerts"], 1)
        self.assertEqual(summary["missing_alerts"], 0)
        self.assertEqual(summary["enabled_by_severity"]["critical"], 5)
        self.assertEqual(summary["enabled_by_severity"]["unavailable"], 1)
        rows = {r["diagnostic_ref"]: r for r in result["rules"]}
        self.assertEqual(len(rows), 50)
        listing = self.engine.listing(remember=False)
        refs = {r["id"]: r["diagnostic_ref"] for r in listing["rules"]}
        for i, rule in enumerate(floor):
            ref = refs[rule["id"]]
            self.assertRegex(ref, r"^[A-F0-9]{16}$")
            row = rows[ref]
            self.assertEqual(row["enabled"], i < 5 or i == 33)
            self.assertEqual(row["active"], i == 0)
            self.assertEqual(row["hold_seconds"], 15 if i >= 33 else 0)
            self.assertEqual(row["cooldown_minutes"], 5 if i < 23 else 15)
        encoded = json.dumps(result).lower()
        for secret in (
            "private",
            "binary_sensor.",
            "+12025550129",
            "history",
            floor[0]["id"],
            self.engine.snapshot()["diagnostic_key"],
        ):
            self.assertNotIn(secret, encoded)

    async def test_references_survive_reload_but_are_scoped_to_the_gateway(self):
        self.definitions.append({"entity": "binary_sensor.private_alarm"})
        first = (await self.report())["rules"][0]["diagnostic_ref"]
        self.store.async_load.return_value = deepcopy(self.engine.snapshot())
        await self.start()
        self.assertEqual((await self.report())["rules"][0]["diagnostic_ref"], first)
        self.entry.entry_id = "another_private_gateway"
        self.store.async_load.return_value = {}
        await self.start()
        self.assertNotEqual((await self.report())["rules"][0]["diagnostic_ref"], first)

    async def test_floor_plan_change_reports_effective_approved_settings(self):
        source = {"entity": "binary_sensor.private_alarm", "severity": "critical"}
        self.definitions.append(source)
        self.engine.enabled.update(rules.floor_rules(self.hass))
        source["severity"] = "warning"
        report = await self.report()
        (row,) = report["rules"]
        self.assertTrue(row["definition_changed"])
        self.assertEqual(row["severity"], "critical")
        self.assertEqual(row["cooldown_minutes"], 5)
        self.assertEqual(report["summary"]["floorplan_by_severity"]["critical"], 1)

    async def test_media_filter_first_scan_and_new_devices_do_not_change_on_download(
        self,
    ):
        for index in range(277):
            eid = f"media_player.private_screen_{index}"
            self.states[eid] = State(eid, "unavailable" if index < 249 else "off")
        for index in range(5):
            eid = f"camera.private_camera_{index}"
            self.states[eid] = State(eid, "unavailable")
        first = await self.report()
        discovery = first["discovery"]
        self.assertEqual(discovery["hidden"]["media"], 249)
        self.assertEqual(discovery["devices"], 33)
        self.assertEqual(discovery["active_availability"], 5)
        self.assertEqual(discovery["active_conditions"], 5)
        self.assertEqual(discovery["enabled_rules"], 0)
        self.assertEqual(first["summary"]["active_alerts"], 0)
        self.assertEqual(discovery["new_devices"], 0)
        self.assertEqual(first["rules"], [])
        self.assertEqual(self.engine._catalog, {})
        self.engine.listing()
        self.states["camera.private_new"] = State("camera.private_new", "idle")
        for _ in range(2):
            result = await self.report()
            self.assertEqual(result["discovery"]["new_devices"], 1)
            self.assertNotIn("private", json.dumps(result))

    async def test_exclusions_overrides_pending_and_missing(self):
        eid = "camera.private_new"
        self.states[eid] = State(eid, "idle")
        self.engine._catalog = {
            "settings": {
                **discovery_catalog.defaults(),
                "devices": ["private_device"],
                "areas": ["private_area"],
                "entities": [eid],
                "integrations": ["private_platform"],
            }
        }
        first = (await self.report())["discovery"]
        self.assertEqual(first["hidden"]["excluded"], 1)
        self.assertEqual(list(first["exclusions"].values()), [1, 1, 1, 1])
        (key,) = alerts.discovery.state_rules(self.hass)
        self.engine.timings[key] = {"hold_seconds": 47, "cooldown_minutes": 37}
        second = await self.report()
        self.assertEqual(second["discovery"]["protected"], 1)
        self.assertEqual(second["rules"][0]["hold_seconds"], 47)
        self.assertTrue(second["rules"][0]["timing_overridden"])
        self.engine.enabled[key] = self.engine.sources()[key]
        self.engine.pending[key] = alerts.Pending(key, "private_ticket", 10000, 10047)
        del self.states[eid]
        result = await self.report()
        (missing,) = result["rules"]
        self.assertTrue(missing["source_missing"])
        self.assertTrue(missing["missing"])
        self.assertTrue(missing["pending"])
        self.assertEqual(result["summary"]["missing_alerts"], 1)
        self.assertEqual(result["summary"]["pending_alerts"], 1)
        for secret in ("private", key, "triggered_at", "due_at"):
            self.assertNotIn(secret, json.dumps(result))

    async def test_unavailable_custom_sensor_distinguishes_definition_from_reading(
        self,
    ):
        eid = "sensor.private_meter"
        self.states[eid] = State(eid, "unknown")
        key = "c_private_id"
        self.engine.custom[key] = self.engine.enabled[key] = rules.custom(
            self.hass,
            {
                "name": "Private alert",
                "entity_id": eid,
                "message": "Do not disclose this SMS.",
                "severity": "warning",
                "condition": "equals",
                "value": "confidential",
                "cooldown_minutes": 9,
                "hold_seconds": 18,
            },
            key,
        )
        report = await self.report()
        (custom,) = report["rules"]
        self.assertEqual(custom["source"], "custom")
        self.assertFalse(custom["missing"])
        self.assertTrue(custom["source_missing"])
        self.assertEqual(report["summary"]["missing_alerts"], 1)
        for secret in ("private", "do not disclose", "confidential"):
            self.assertNotIn(secret, json.dumps(report).lower())
        self.engine.enabled.clear()
        (disabled,) = (await self.report())["rules"]
        self.assertFalse(disabled["enabled"])
        self.assertNotIn("source_missing", disabled)

    async def test_scan_failure_does_not_remove_other_diagnostics_or_expose_errors(
        self,
    ):
        with patch.object(self.engine, "listing", side_effect=ValueError("private")):
            report = await diagnostics.async_get_config_entry_diagnostics(
                self.hass, self.entry
            )
        self.assertEqual(report["alerts"], {"status": "unavailable"})
        self.assertIn("mesh_counts", report)
        self.assertNotIn("private", json.dumps(report))
