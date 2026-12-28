"""Discovery-only filtering, identity matching and per-entry review safeguards."""

import json
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.core import State
from homeassistant.exceptions import ServiceValidationError

from custom_components.tplink_deco_sms import discovery
from custom_components.tplink_deco_sms import discovery_catalog as catalog

DAY = 86400
NOW = 1_799_900_000


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.items = {}
        self.entries = {}
        self.devices = {}
        self.hass = SimpleNamespace(
            states=SimpleNamespace(
                get=self.items.get,
                async_all=lambda domain: [
                    state for state in self.items.values() if state.domain == domain
                ],
            )
        )
        for module, data in ((catalog.er, self.entries), (catalog.dr, self.devices)):
            self.enterContext(
                patch.object(
                    module,
                    "async_get",
                    return_value=SimpleNamespace(async_get=data.get),
                )
            )
        self.enterContext(
            patch.object(
                catalog.ar,
                "async_get",
                return_value=SimpleNamespace(
                    async_get_area=lambda area: SimpleNamespace(name=area.title())
                ),
            )
        )

    def put(
        self,
        eid,
        value="idle",
        *,
        changed=NOW,
        name="Example",
        platform="sample",
        device=None,
        area=None,
    ):
        self.items[eid] = State(
            eid,
            value,
            {"friendly_name": name},
            last_changed=datetime.fromtimestamp(changed, tz=UTC),
        )
        self.entries[eid] = SimpleNamespace(
            id="entry-" + eid, platform=platform, device_id=device, area_id=area
        )

    def scan(self, prior=None, now=NOW, started=0):
        result = catalog.Scan(self.hass, prior or {}, now, started)
        candidates = discovery.state_rules(self.hass)
        visible = result.select(candidates, set())
        return result, {r["entity_id"] for r in visible.values()}

    def test_default_media_filter_preserves_real_standby_and_hidden_baseline(self):
        self.put("media_player.kitchen", "off")
        self.put("media_player.unavailable", "unavailable")
        self.put("media_player.unknown", "unknown")
        self.put("media_player.airplay_2", "playing")
        self.put("media_player.air", "playing", name="Living room AirPlay")
        self.put("media_player.raop", "idle")
        self.put("media_player.speakers", "playing", platform="group")
        self.put("media_player.virtual_device", "playing")
        self.put("media_player.apcccc1234abcd")
        self.put("media_player.airplayer")
        self.put("camera.virtual", "unavailable")
        scan, shown = self.scan()
        self.assertEqual(
            shown, {"media_player.kitchen", "media_player.airplayer", "camera.virtual"}
        )
        self.assertEqual(scan.hidden, {"media": 8, "unavailable": 0, "excluded": 0})
        self.assertFalse(any(d["new"] for d in scan.devices))
        settings = {**scan.settings, "filter_media": False}
        updated = scan.edited(
            {
                "operation": "filters",
                "preview": scan.public()["revision"],
                "rule": settings,
            }
        )
        other, shown = self.scan(updated)
        self.assertEqual(shown, set(self.items))
        self.assertFalse(any(d["new"] for d in other.devices))

    def test_group_by_registry_or_reliable_hardware_never_label(self):
        mac = "12:34:56:78:9a:a0"
        self.devices["one"] = SimpleNamespace(connections={("mac", mac)})
        self.devices["two"] = SimpleNamespace(
            connections={("mac", "12-34-56-78-9A-A0")}
        )
        for i in ("three", "four"):
            self.devices[i] = SimpleNamespace(composite_device_id="split-parent")
        for i in ("five", "six"):
            self.devices[i] = SimpleNamespace(
                connections={("mac", "00:00:00:00:00:00")},
                manufacturer="Vendor",
                serial_number="unknown",
            )
        for i in self.devices:
            self.put(
                ("lock." if i == "six" else "camera.") + i,
                platform="platform_" + i,
                device=i,
            )
        self.put("vacuum.other", device="six")
        group, _ = self.scan()
        self.assertEqual(len(group.devices), 4)
        self.assertEqual(len(group.options["devices"]), 6)
        self.assertEqual(
            group.details["camera.one"]["device_key"],
            group.details["camera.two"]["device_key"],
        )
        self.assertEqual(
            group.details["camera.three"]["device_key"],
            group.details["camera.four"]["device_key"],
        )
        self.assertNotEqual(
            group.details["camera.five"]["device_key"],
            group.details["lock.six"]["device_key"],
        )
        self.assertEqual(
            group.details["lock.six"]["device_key"],
            group.details["vacuum.other"]["device_key"],
        )
        for secret in (mac, "12-34-56-78-9A-A0", "split-parent", "unknown"):
            self.assertNotIn(secret, json.dumps([group.snapshot(), group.public()]))

    def test_alias_arrival_keeps_revision_stable_and_preserves_approval(self):
        # Add an alias that sorts before the current grouping key.
        order = sorted(
            ("apple", "orange"), key=lambda k: catalog._digest("device/" + k)
        )
        later, first = order
        for key in order:
            self.devices[key] = SimpleNamespace(
                manufacturer="Vendor", serial_number="Synthetic-1234"
            )
        self.put("camera.primary", device=first)
        scan, _ = self.scan()
        key = scan.devices[0]["id"]
        self.put("camera.secondary", platform="other", device=later)
        merged, _ = self.scan(scan.snapshot())
        self.assertEqual(merged.devices[0]["id"], key)
        self.assertFalse(merged.devices[0]["new"])
        again, _ = self.scan(merged.snapshot())
        self.assertEqual(again.public(), merged.public())
        del self.items["camera.primary"]
        secondary, _ = self.scan(again.snapshot())
        self.assertFalse(secondary.devices[0]["new"])
        self.put("camera.primary", device=first)
        restored, _ = self.scan(secondary.snapshot())
        self.assertEqual(merged.public(), restored.public())

    def test_age_survives_restart_but_recovery_and_another_outage_reset_it(self):
        eid = "camera.entry"
        self.put(eid, "unavailable", changed=NOW - 6 * DAY)
        prior = {"settings": {**catalog.defaults(), "hide_unavailable": True}}
        before, shown = self.scan(prior)
        self.assertIn(eid, shown)
        self.put(eid, "unavailable", changed=NOW + DAY)
        held, shown = self.scan(before.snapshot(), now=NOW + DAY, started=NOW + DAY)
        self.assertNotIn(eid, shown)
        self.assertEqual(held.hidden["unavailable"], 1)
        # A new last_changed after startup proves an intervening state change,
        # even if the user did not open the panel during the recovery.
        self.put(eid, "unavailable", changed=NOW + 2 * DAY)
        recent, shown = self.scan(held.snapshot(), now=NOW + 2 * DAY, started=NOW + DAY)
        self.assertIn(eid, shown)
        self.put(eid, "idle")
        online, _ = self.scan(recent.snapshot(), now=NOW + 2 * DAY)
        self.assertFalse(online.outages)
        self.put(eid, "unknown", changed=NOW - 9 * DAY)
        unknown, shown = self.scan(online.snapshot())
        self.assertIn(eid, shown)
        self.assertFalse(unknown.outages)

    def test_exclusion_uses_entity_area_and_allows_undo_after_source_disappears(self):
        self.devices["a"] = SimpleNamespace(area_id="hall")
        self.devices["b"] = SimpleNamespace(area_id="hall")
        self.put("camera.back", device="a", area="garden")
        self.put("camera.front", device="b")
        before, _ = self.scan()
        settings = {**catalog.defaults(), "areas": ["hall"]}
        hidden, shown = self.scan({**before.snapshot(), "settings": settings})
        self.assertEqual(shown, {"camera.back"})
        self.assertEqual(hidden.hidden["excluded"], 1)
        del self.items["camera.front"]
        removed, _ = self.scan(hidden.snapshot())
        self.assertIn("hall", removed.options["areas"])
        self.assertEqual(
            removed.edited(
                {
                    "operation": "filters",
                    "preview": removed.public()["revision"],
                    "rule": {},
                }
            )["settings"],
            catalog.defaults(),
        )

    def test_filter_save_ignores_unrelated_activity_and_new_sources(self):
        self.put("camera.front", name="Front camera")
        self.put("media_player.speaker", "playing", name="Living room")
        before, _ = self.scan()
        catalog_view = before.public()
        settings = {**catalog_view["settings"], "entities": ["camera.front"]}
        self.put("media_player.speaker", "unavailable")
        for i in range(250):
            self.put(f"media_player.airplay_{i}", "unavailable")
        self.put("camera.new", name="New camera")
        now, _ = self.scan(before.snapshot())
        self.assertNotEqual(now.public()["revision"], catalog_view["revision"])
        self.assertEqual(
            now.public()["filters_revision"], catalog_view["filters_revision"]
        )
        saved = now.edited(
            {
                "operation": "filters",
                "preview": catalog_view["revision"],
                "rule": settings,
            }
        )
        after, shown = self.scan(saved)
        self.assertEqual(after.settings, settings)
        self.assertEqual(shown, {"camera.new"})
        self.assertTrue(after.devices[0]["new"])
        self.assertEqual(after.hidden["media"], 251)
        self.assertEqual(after.hidden["excluded"], 1)

    def test_review_ignores_known_player_but_detects_unseen_alias(self):
        self.put("media_player.receiver", name="Main receiver")
        first, _ = self.scan()
        self.devices["first"] = self.devices["second"] = SimpleNamespace(
            manufacturer="Example", serial_number="Synthetic-1234"
        )
        self.put("camera.one", device="first", name="New camera")
        review, _ = self.scan(first.snapshot())
        command = {"operation": "review", "preview": review.public()["revision"]}
        self.put("media_player.receiver", "unavailable")
        current, _ = self.scan(review.snapshot())
        self.assertEqual(current.edited(command), current.snapshot(review=True))
        # A newly linked identity can leave the label and provider unchanged.
        self.put("camera.two", device="second", name="New camera")
        merged, _ = self.scan(current.snapshot())
        with self.assertRaises(ServiceValidationError) as caught:
            merged.edited(command)
        self.assertEqual(caught.exception.translation_key, "discovery_devices_changed")
        self.assertTrue(merged.devices[0]["new"])

    def test_disappearing_selection_and_concurrent_filter_change_are_distinct(self):
        self.put("camera.front")
        before, _ = self.scan()
        update = {
            "operation": "filters",
            "preview": before.public()["revision"],
            "rule": {**before.settings, "entities": ["camera.front"]},
        }
        saved = before.edited(update)
        del self.items["camera.front"]
        missing, _ = self.scan(before.snapshot())
        other, _ = self.scan(saved)
        for scan, data, key in (
            (missing, update, "discovery_selection_missing"),
            (other, {**update, "rule": {}}, "discovery_filters_changed"),
            (before, {**update, "preview": "a" * 32}, "discovery_invalid_request"),
            (before, {**update, "rule": {"fake": True}}, "discovery_invalid_filters"),
            (
                before,
                {**update, "rule": {**before.settings, "entities": ["x", "x"]}},
                "discovery_invalid_exclusions",
            ),
        ):
            with (
                self.subTest(key=key),
                self.assertRaises(ServiceValidationError) as caught,
            ):
                scan.edited(data)
            self.assertEqual(caught.exception.translation_domain, "tplink_deco_sms")
            self.assertEqual(caught.exception.translation_key, key)
            self.assertNotIn("camera.front", str(caught.exception))
        self.assertEqual(other.settings["entities"], ["camera.front"])

    def test_stale_review_and_invalid_input_cannot_change_settings(self):
        self.put("camera.one")
        before, _ = self.scan()
        previous = before.snapshot()
        self.put("camera.two")
        scan, _ = self.scan(previous)
        revision = scan.public()["revision"]
        for invalid in (
            {"operation": "review", "preview": before.public()["revision"]},
            {"operation": "review", "preview": revision, "rule": {}},
            {"operation": "filters", "preview": revision, "rule": {}, "id": "x"},
            {"operation": "filters", "preview": revision, "rule": {}, "enabled": True},
            {
                "operation": "filters",
                "preview": revision,
                "rule": {"entity_id": "camera.one"},
            },
        ):
            with self.assertRaises(ServiceValidationError):
                scan.edited(invalid)
        for override in (
            {"hide_unavailable": 0},
            {"filter_media": 1},
            {"unavailable_days": True},
            {"unavailable_days": 366},
            {"unavailable_days": 0},
            {"entities": [[]]},
            {"entities": ["camera.one", "camera.one"]},
            {"devices": "any"},
            {"integrations": ["not_a_platform"]},
            {"areas": ["not_an_area"]},
        ):
            with self.assertRaises(ServiceValidationError):
                scan.edited(
                    {
                        "operation": "filters",
                        "preview": revision,
                        "rule": {**catalog.defaults(), **override},
                    }
                )
        self.assertEqual(scan.snapshot(), previous)

    def test_bound_prunes_missing_devices_first(self):
        self.put("camera.live")
        first, _ = self.scan()
        previous = first.snapshot()
        previous["known"] += ["disappeared", "another"]
        with patch.object(catalog, "_LIMIT", 2):
            scan, _ = self.scan(previous)
            self.assertEqual(len(scan.snapshot()["known"]), 2)
            self.assertIn(first.devices[0]["id"], scan.snapshot()["known"])
