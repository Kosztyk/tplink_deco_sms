"""Per-gateway discovery views. Never change which alerts are armed or delivered."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from typing import NamedTuple

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN

_KINDS = ("integrations", "devices", "entities", "areas")
_DAYS = 86400
_LIMIT = 16384
_VIRTUAL = re.compile(
    r"(?:^|[\W_])(?:airplay(?:[ _]?2)?|raop|virtual|speaker[ _]group|media[ _]group|ap[0-9a-f]{12})(?:$|[\W_])",
    re.IGNORECASE,
)
_PLACEHOLDERS = {
    "unknown",
    "none",
    "null",
    "na",
    "noserial",
    "notavailable",
    "undefined",
    "123456",
    "12345678",
    "123456789",
    "1234567890",
    "0123456789",
}


def defaults():
    return {
        "filter_media": True,
        "hide_unavailable": False,
        "unavailable_days": 7,
        "integrations": [],
        "devices": [],
        "entities": [],
        "areas": [],
    }


def _digest(key):
    return hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()[:32]


def _revision(value):
    return _digest(json.dumps(value, sort_keys=True, separators=(",", ":")))


def _error(key, message):
    return ServiceValidationError(
        message, translation_domain=DOMAIN, translation_key=key
    )


def _name(raw, fallback):
    if not isinstance(raw, str):
        return fallback
    return (
        " ".join("".join(c if c.isprintable() else " " for c in raw[:128]).split())
        or fallback
    )


def _links(device):
    """High-confidence matching only. Labels, IP addresses and areas are not IDs."""
    if not device or isinstance(device, dr.ChildDeviceEntry):
        return
    if composite := getattr(device, "composite_device_id", None):
        yield ("composite", composite)
    for kind, address in getattr(device, "connections", ()):
        if kind == dr.CONNECTION_NETWORK_MAC:
            mac = re.sub("[-:.]", "", address).lower()
            if (
                re.fullmatch("[0-9a-f]{12}", mac)
                and len(set(mac)) > 1
                and not int(mac[:2], 16) & 1
            ):
                yield ("mac", mac)
    manufacturer = (getattr(device, "manufacturer", None) or "").casefold().strip()
    serial = (getattr(device, "serial_number", None) or "").strip().casefold()
    compact = re.sub(r"[\W_]", "", serial)
    if (
        manufacturer
        and manufacturer not in _PLACEHOLDERS
        and len(compact) >= 6
        and len(set(compact)) >= 3
        and compact not in _PLACEHOLDERS
    ):
        yield ("serial", manufacturer, serial)


def _filtered_player(state, platform, name, device):
    if not state.entity_id.startswith("media_player."):
        return False
    return (
        state.state in ("unavailable", "unknown")
        or platform in {"airplay", "raop", "universal", "group", "browser_mod"}
        or bool(_VIRTUAL.search(f"{state.entity_id} {name} {device}"))
    )


class _Source(NamedTuple):
    unit: str
    integration: str
    device: str
    area: str
    name: str
    media: bool
    unavailable: bool


def _groups(links):
    """Keep distinct registry records selectable even when grouped for display."""
    roots = {unit: unit for unit in links}

    def root(unit):
        while unit != roots[unit]:
            roots[unit] = roots[roots[unit]]
            unit = roots[unit]
        return unit

    representatives = {}
    for unit, aliases in links.items():
        for alias in aliases:
            other = representatives.setdefault(alias, unit)
            roots[root(unit)] = root(other)
    groups = defaultdict(list)
    for unit in links:
        groups[root(unit)].append(unit)
    return list(groups.values())


def _choices(mapping):
    """Disambiguate devices even when a user has assigned identical labels."""
    counts = Counter(mapping.values())
    offsets = Counter()
    result = []
    for key, name in sorted(mapping.items(), key=lambda p: (p[1].casefold(), p[0])):
        if counts[name] > 1:
            offsets[name] += 1
            name = f"{name} ({offsets[name]})"
        result.append({"id": key, "name": name})
    return result


class Scan:
    """One local scan. Persist only options, opaque review IDs and outage times."""

    def __init__(self, hass, previous, now, started):
        self.hass = hass
        self.settings = previous.get("settings", defaults())
        self.known = previous.get("known")
        self.before = previous.get("outages", {})
        self.outages = {}
        self.now, self.started = now, started
        self.options = {kind: {} for kind in _KINDS}
        self.links = {}
        self.hidden = {"media": 0, "excluded": 0, "unavailable": 0}
        self.protected = 0
        self.devices = []
        self.details = {}
        self.visible = set()
        self.seen = set()
        self._new_members = {}

    def _stale(self, state, entry):
        """Carry the observed duration across Core restarts. A new outage resets it."""
        if state.state != "unavailable":
            return False
        key = _digest(
            f"{state.entity_id}/{getattr(entry, 'id', '')}/{getattr(entry, 'device_id', '')}"
        )
        changed = min(self.now, state.last_changed.timestamp())
        previous = self.before.get(key)
        since = changed
        if previous and (previous[1] == changed or changed <= self.started):
            since = min(changed, previous[0])
        if len(self.outages) < _LIMIT:
            self.outages[key] = [since, changed]
        return self.now - since >= self.settings["unavailable_days"] * _DAYS

    def _sources(self, candidates):
        registry = er.async_get(self.hass)
        sources = {}
        devices = {}
        areas = self.options["areas"]
        for rule in candidates.values():
            eid = rule["entity_id"]
            if (
                not eid
                or eid in sources
                or (state := self.hass.states.get(eid)) is None
            ):
                continue
            entry = registry.async_get(eid)
            integration = getattr(entry, "platform", None) or ""
            did = getattr(entry, "device_id", None) or ""
            if did and did not in devices:
                devices[did] = dr.async_get(self.hass).async_get(did)
            device = devices.get(did)
            area = (
                getattr(entry, "area_id", None)
                or getattr(device, "area_id", None)
                or ""
            )
            if area and area not in areas:
                row = ar.async_get(self.hass).async_get_area(area)
                areas[area] = _name(getattr(row, "name", None), area)
            if integration:
                self.options["integrations"][integration] = integration
            label = _name(state.attributes.get("friendly_name"), eid)
            self.options["entities"][eid] = label
            name = _name(
                getattr(device, "name_by_user", None) or getattr(device, "name", None),
                label,
            )
            if did:
                self.options["devices"].setdefault(
                    did, " · ".join(filter(None, [name, integration, areas.get(area)]))
                )
            binding = getattr(entry, "id", None) or eid
            unit = _digest(f"device/{did}" if did else f"entity/{binding}")
            if unit not in self.links:
                self.links[unit] = tuple(_links(device))
            sources[eid] = _Source(
                unit,
                integration,
                did,
                area,
                name,
                _filtered_player(state, integration, label, name),
                self._stale(state, entry),
            )
        return sources

    def _reason(self, source, excluded, eid):
        if (
            eid in excluded["entities"]
            or source.area in excluded["areas"]
            or source.device in excluded["devices"]
            or source.integration in excluded["integrations"]
        ):
            return "excluded"
        if self.settings["filter_media"] and source.media:
            return "media"
        if self.settings["hide_unavailable"] and source.unavailable:
            return "unavailable"
        return None

    def select(self, candidates, protected):
        """Filter only unconfigured discoveries. Always keep each independent rule ID."""
        sources = self._sources(candidates)
        selected = {}
        excluded = {kind: set(self.settings[kind]) for kind in _KINDS}
        for kind, keys in excluded.items():
            for key in keys:
                # Removed or temporarily unavailable records must remain removable.
                self.options[kind].setdefault(key, key)
        visible = defaultdict(list)
        for key, rule in candidates.items():
            eid = rule["entity_id"]
            if (source := sources.get(eid)) is not None:
                if reason := self._reason(source, excluded, eid):
                    if key not in protected:
                        self.hidden[reason] += 1
                        continue
                    self.protected += 1
                visible[source.unit].append(eid)
            selected[key] = rule
        self._summarize(sources, visible)
        return selected

    def _summarize(self, sources, visible):
        prior = {
            unit: rank
            for rank, unit in enumerate(
                sorted(self.links) if self.known is None else self.known
            )
        }
        names = {}
        groups = {}
        for units in _groups(self.links):
            known = [unit for unit in units if unit in prior]
            if known:
                self.seen.update(units)
            rows = sorted({eid for unit in units for eid in visible.get(unit, ())})
            if not rows:
                continue
            # Reuse an existing group key when a second integration joins.
            group = min(known, key=prior.get) if known else min(units)
            if not known:
                self._new_members[group] = sorted(units)
            self.visible.update(units)
            platforms = sorted(
                {sources[eid].integration for eid in rows if sources[eid].integration}
            )
            main = sources[rows[0]]
            area = self.options["areas"].get(main.area)
            names[group] = " · ".join(filter(None, [main.name, area]))
            groups[group] = {"integrations": platforms, "new": not known}
            for eid in rows:
                self.details[eid] = {
                    "device_key": group,
                    "integration": sources[eid].integration,
                }
        self.devices = [{**item, **groups[item["id"]]} for item in _choices(names)]

    def snapshot(self, *, review=False, settings=None):
        """Keep reviewed devices across transient loss. Prune absent IDs first."""
        seen = self.seen | (self.visible if review else set())
        # Preserve the order in which integrations joined. A later alias with a
        # smaller digest must not invalidate an identical second read.
        prior = self.known or []
        added = sorted(seen.difference(prior))
        excess = len(prior) + len(added) - _LIMIT
        if excess > 0:
            obsolete = set([k for k in prior if k not in seen][:excess])
            prior = [k for k in prior if k not in obsolete]
        return {
            "settings": settings if settings is not None else self.settings,
            "known": (prior + added)[-_LIMIT:],
            "outages": self.outages,
        }

    def _review_revision(self):
        # Review exactly the new groups presented, including linked identities.
        # Known devices may come and go without invalidating the confirmation.
        return _revision([self._new_members, [d for d in self.devices if d["new"]]])

    def public(self):
        record = {
            "settings": {
                **self.settings,
                **{key: list(self.settings[key]) for key in _KINDS},
            },
            "choices": {k: _choices(v) for k, v in self.options.items()},
            "devices": self.devices,
            "hidden": self.hidden,
            "protected": self.protected,
        }
        # Keep the existing single preview field for action callers. Validate
        # only the portion that the requested operation can modify.
        filters = record["filters_revision"] = _revision(self.settings)
        review = record["review_revision"] = self._review_revision()
        record["revision"] = f"{filters}.{review}"
        return record

    def edited(self, data):
        op = data.get("operation")
        expected = {"operation", "preview"}
        if op == "filters":
            expected.add("rule")
        preview = data.get("preview")
        if (
            op not in ("filters", "review")
            or set(data) - {"entry_id"} != expected
            or not isinstance(preview, str)
            or not re.fullmatch(r"[a-f0-9]{32}\.[a-f0-9]{32}", preview)
        ):
            raise _error(
                "discovery_invalid_request",
                "Reopen discovery and try again with a current preview and the required fields.",
            )
        filters, review = preview.split(".")
        if op == "review":
            if review != self._review_revision():
                raise _error(
                    "discovery_devices_changed",
                    "The new device list changed. Check the latest list before marking it reviewed.",
                )
            return self.snapshot(review=True)
        if filters != _revision(self.settings):
            raise _error(
                "discovery_filters_changed",
                "Discovery filters changed in another session. Review the saved filters before saving again.",
            )
        requested = data["rule"]
        if requested == {}:
            return self.snapshot(settings=defaults())
        if (
            not isinstance(requested, dict)
            or set(requested) != set(defaults())
            or type(requested["filter_media"]) is not bool
            or type(requested["hide_unavailable"]) is not bool
            or type(requested["unavailable_days"]) is not int
            or not 1 <= requested["unavailable_days"] <= 365
        ):
            raise _error(
                "discovery_invalid_filters",
                "Check the discovery settings. Use on or off for switches and a whole number from 1 to 365 for days.",
            )
        settings = dict(requested)
        for kind in _KINDS:
            keys = settings[kind]
            if (
                not isinstance(keys, list)
                or len(keys) > _LIMIT
                or any(not isinstance(key, str) for key in keys)
                or len(set(keys)) != len(keys)
            ):
                raise _error(
                    "discovery_invalid_exclusions",
                    "Select each exclusion from the list once.",
                )
            if any(key not in self.options[kind] for key in keys):
                raise _error(
                    "discovery_selection_missing",
                    "A selected exclusion is no longer available. Deselect it or wait for the source to return.",
                )
            settings[kind] = sorted(keys)
        return self.snapshot(settings=settings)
