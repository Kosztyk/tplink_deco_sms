"""Observe standard HA alert states and opt-in problem binary sensors.

No imports, service calls, private data or identifier algorithms from a
provider. The optional public metadata is described in the operator guide.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import callback, valid_entity_id
from homeassistant.helpers import entity_registry as er

from . import alert_rules as rules
from .const import DOMAIN


def legacy_selection(rule):
    """Normalize our own stored selection. Its old trigger is opaque."""
    return {
        **rule,
        "source": "entity",
        "source_entity_id": rule["entity_id"],
        "alert_id": rule.get("value"),
        "condition": "equals",
        "value": "on",
        "pending_binding": True,
        "description": "Waiting for a matching alert entity",
        "hold_seconds": rule.get("hold_seconds", rules.default_hold(rule)),
        "cooldown_minutes": rule.get(
            "cooldown_minutes", 5 if rule["severity"] == "critical" else 15
        ),
    }


def covered(rule, bindings):
    return (
        rule["source"] == "discovery"
        and rule["condition"] == "equals"
        and (rule["entity_id"], rule["value"]) in bindings
    )


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def _entity_setting_id(identity):
    """Namespace IDs for newly selected standard HA entities."""
    return "e_" + hashlib.sha256(identity.encode()).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class Reading:
    rule: dict
    active: bool
    acknowledged: bool
    occurrence: str | None
    matches: frozenset[tuple[str, str]]

    def same_source(self, other):
        return all(
            self.rule.get(k) == other.get(k)
            for k in (
                "id",
                "registry_id",
                "entity_id",
                "alert_id",
                "source_entity_id",
                "offline",
            )
        )


def read(hass, state):
    """Return no candidate for a restored, ambiguous or invalid state."""
    if state is None or state.attributes.get("restored"):
        return None
    eid = state.entity_id
    attrs = state.attributes
    native = eid.startswith("alert.")
    if native:
        if state.state not in ("idle", "on", "off"):
            return None
    elif (
        not eid.startswith("binary_sensor.")
        or attrs.get("alert_monitor") is not True
        or attrs.get("device_class") != "problem"
        or state.state not in ("on", "off")
    ):
        return None
    entry = er.async_get(hass).async_get(eid)
    if entry and (entry.disabled_by or entry.platform == DOMAIN):
        return None
    registry_id = entry.id if entry else None
    key = _entity_setting_id(registry_id or eid)
    active = state.state == "on"
    acknowledged = state.state == "off"
    occurrence = None
    offline = False
    level = "warning"
    matches = {(eid, "on")}
    details = {}
    label = attrs.get("friendly_name") or eid
    description = eid
    if not native:
        if not entry:
            return None
        source = attrs.get("source_entity_id")
        token = attrs.get("alert_id")
        occurrence = attrs.get("occurrence_id")
        acknowledged = attrs.get("acknowledged")
        offline = attrs.get("offline", False)
        if (
            not _text(token)
            or not _text(source)
            or not valid_entity_id(source)
            or source == eid
            or type(acknowledged) is not bool
            or type(offline) is not bool
            or (active and acknowledged)
            or ((active or acknowledged) and not _text(occurrence))
            or (not active and not acknowledged and occurrence is not None)
        ):
            return None
        # A registered sensor can carry one of our existing opaque settings
        # keys. No rule IDs are derived from entity names or conditions.
        if isinstance(entry.unique_id, str) and re.fullmatch(
            "f_[0-9a-f]{32}", entry.unique_id
        ):
            key = entry.unique_id
        details = {"alert_id": token, "source_entity_id": source}
        level = attrs.get("severity", "warning")
        if level not in rules.LEVELS:
            return None
        label = attrs.get("alert_name") or label
        if _text(attrs.get("description")):
            description = source + " · " + attrs["description"][:180]
        hints = attrs.get("matches", ())
        if not isinstance(hints, (tuple, list)):
            return None
        for hint in hints:
            if (
                not isinstance(hint, Mapping)
                or hint.get("condition") != "equals"
                or not _text(hint.get("value"))
            ):
                return None
            matches.add((source, hint["value"]))
    name = " ".join(label.split())[:100] if _text(label) else eid[:100]
    rule = {
        "id": key,
        "registry_id": registry_id,
        "name": name,
        "source": "entity",
        "custom": False,
        "entity_id": eid,
        "description": description,
        "condition": "equals",
        "value": "on",
        "severity": level,
        "offline": offline,
        "hold_seconds": rules.OFFLINE_DELAY
        if (offline or level == "unavailable") and level != "critical"
        else 0,
        "cooldown_minutes": 5 if level == "critical" else 15,
        "message": rules._message(level, name),
        **details,
    }
    return Reading(rule, active, acknowledged, occurrence, frozenset(matches))


class EntityAlerts:
    """Track a baseline, identity changes and occurrences without polling."""

    def __init__(self, hass, changed, transition):
        self.hass = hass
        self.changed = changed
        self.transition = transition
        self._by_entity = {}
        self.readings = {}
        self._unsub = None

    def _index(self):
        # A registry unique ID is scoped to its platform. Never choose between
        # two different providers claiming the same migrated setting.
        grouped = {}
        for item in self._by_entity.values():
            key = item.rule["id"]
            grouped[key] = None if key in grouped else item
        self.readings = {k: v for k, v in grouped.items() if v is not None}

    def start(self):
        for domain in ("alert", "binary_sensor"):
            for state in self.hass.states.async_all(domain):
                if item := read(self.hass, state):
                    self._by_entity[state.entity_id] = item
        self._index()
        self._unsub = self.hass.bus.async_listen(
            EVENT_STATE_CHANGED, self._event, event_filter=self._relevant
        )

    def stop(self):
        if self._unsub:
            self._unsub()
            self._unsub = None

    @callback
    def _relevant(self, data):
        entity = data["entity_id"]
        if entity.startswith("alert.") or entity in self._by_entity:
            return True
        state = data.get("new_state")
        return (
            entity.startswith("binary_sensor.")
            and state is not None
            and state.attributes.get("alert_monitor") is True
        )

    @callback
    def _event(self, event):
        if self._unsub is None:
            return
        eid = event.data["entity_id"]
        old = self._by_entity.get(eid)
        new = read(self.hass, event.data.get("new_state"))
        if old == new:
            return
        if new:
            self._by_entity[eid] = new
        else:
            self._by_entity.pop(eid, None)
        same = old and new and new.same_source(old.rule)
        if not same or old.matches != new.matches or old.rule != new.rule:
            self._index()
            self.changed()
        elif new.rule["id"] in self.readings:
            self.readings[new.rule["id"]] = new
        # An addition, identity change or reconnect is a baseline.
        if same and self.readings.get(new.rule["id"]) is new:
            self.transition(old, new)

    def bind(self, approved):
        """Resolve only a previously approved setting. Never guess by label."""
        item = self.readings.get(approved["id"])
        if item is None:
            return None
        current = item.rule
        if approved.get("pending_binding"):
            if not approved.get("alert_id") or not all(
                approved.get(k) == current.get(k)
                for k in ("alert_id", "source_entity_id")
            ):
                return None
        elif item.same_source(approved):
            # The panel reads live descriptions from the current reading.
            # Replacing the approval for a display change would invalidate
            # the pending delivery's settings check, even at the modem lock.
            return approved
        elif not approved.get("registry_id") or not all(
            approved.get(k) == current.get(k)
            for k in ("registry_id", "alert_id", "source_entity_id", "offline")
        ):
            return None
        return {
            **current,
            **{
                k: approved[k]
                for k in (
                    "name",
                    "severity",
                    "message",
                    "hold_seconds",
                    "cooldown_minutes",
                )
            },
        }

    def current(self, rule):
        item = self.readings.get(rule["id"])
        if item is None or rule.get("pending_binding") or not item.same_source(rule):
            return None
        return item

    def check(self, rule, occurrence):
        """Last check after all modem waits, independent of event callback order."""
        if self.current(rule) is None:
            return "unavailable"
        item = read(self.hass, self.hass.states.get(rule["entity_id"]))
        if item is None or not item.same_source(rule):
            return "unavailable"
        if item.acknowledged:
            return "acknowledged"
        if not item.active or item.occurrence != occurrence:
            return "recovered"
        return None
