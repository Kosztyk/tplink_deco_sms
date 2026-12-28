"""Resolve the local Floorplan Alert Manager's own rule IDs and HA state rules."""

from __future__ import annotations

import hashlib
import math
from uuid import uuid4

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from . import api
from .const import DOMAIN

FLOOR = "sensor.floorplan_alert_manager"
LEVELS = ("critical", "warning", "unavailable", "info")
FIELDS = frozenset(
    {
        "name",
        "message",
        "entity_id",
        "condition",
        "value",
        "severity",
        "hold_seconds",
        "cooldown_minutes",
    }
)


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _text(value, maximum):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value.strip()) > maximum
        or not value.strip().isprintable()
    ):
        raise ServiceValidationError("Check the alert name and condition.")
    return value.strip()


OFFLINE_DELAY = 15
_TIMING_FIELDS = {"hold_seconds", "cooldown_minutes"}
_OFFLINE_STATES = {
    "offline",
    "unavailable",
    "not_connected",
    "not_home",
    "disconnected",
}


def timing(payload):
    """The timing action can never replace an alert's trigger, message or recipient."""
    if not isinstance(payload, dict) or set(payload) != _TIMING_FIELDS:
        raise ServiceValidationError("Provide both a delay and a cooldown.")
    for key, lo, hi in (("hold_seconds", 0, 86400), ("cooldown_minutes", 1, 1440)):
        if type(payload[key]) is not int or not lo <= payload[key] <= hi:
            raise ServiceValidationError("Invalid delay or cooldown.")
    return dict(payload)


def floor_offline(rule):
    """Only direct unavailability checks can use entity recovery as a second veto."""
    return (
        rule["source"] == "floorplan"
        and rule["value"] == rule["entity_id"] + "|unavailable"
    )


def default_hold(rule):
    """Apply the same defaults to new rules and previously enabled built-ins."""
    if rule["severity"] == "critical":
        return 0
    if (
        rule["severity"] == "unavailable"
        or rule.get("id", "").startswith("d_node_")
        or (rule.get("source") == "floorplan" and "|unavailable" in rule["value"])
        or (
            rule["condition"] == "equals"
            and isinstance(rule["value"], str)
            and rule["value"].strip().casefold() in _OFFLINE_STATES
        )
    ):
        return OFFLINE_DELAY
    return rule.get("hold_seconds", 0)


def custom(hass, payload, identifier=None):
    """Allow fixed, single-segment content only. Never render user templates."""
    if not isinstance(payload, dict) or set(payload) not in (
        FIELDS,
        FIELDS - {"hold_seconds"},
    ):
        raise ServiceValidationError("Incomplete alert.")
    rule = dict(payload)
    for k, mx in (("name", 70), ("entity_id", 255), ("value", 100)):
        rule[k] = _text(rule[k], mx)
    if not hass.states.get(rule["entity_id"]):
        raise ServiceValidationError("Choose an existing entity.")
    if rule["severity"] not in LEVELS or rule["condition"] not in (
        "equals",
        "above",
        "below",
    ):
        raise ServiceValidationError("Invalid severity or condition.")
    if rule["condition"] != "equals" and _number(rule["value"]) is None:
        raise ServiceValidationError("Enter a finite threshold.")
    rule.setdefault("hold_seconds", default_hold(rule))
    timing({k: rule[k] for k in _TIMING_FIELDS})
    try:
        api.validate_sms("000", rule["message"])
    except ValueError:
        raise ServiceValidationError("Enter a single SMS segment.") from None
    rule.update(id=identifier or "c_" + uuid4().hex, custom=True, source="custom")
    return rule


def _key(rule):
    """Match Floorplan Alert Manager 1.1 identifiers, including report-specific suffixes."""
    key = rule.get("kind", "on")
    if rule.get("attribute"):
        key += ":" + str(rule["attribute"])
    if rule.get("threshold") is not None:
        key += ":" + str(rule["threshold"])
    if rule.get("values"):
        key += ":" + ",".join(str(v) for v in rule["values"])
    return rule["entity"] + "|" + key


def _ident(key):
    return "f_" + hashlib.sha256(key.encode()).hexdigest()[:32]


def _message(level, name):
    text = level.capitalize() + " - " + name
    # Keep one segment even for a non-ASCII label.
    try:
        api.validate_sms("000", text)
    except ValueError:
        text = text.encode("utf-16-be")[:134].decode("utf-16-be", "ignore") + "..."
    return text


def floor_rules(hass):
    """Read live definitions only. The manager remains responsible for evaluating them."""
    manager = hass.data.get("floorplan_alert_manager")
    rows = getattr(manager, "rules", None)
    output = {}
    if not isinstance(rows, (list, tuple)):
        return output
    for raw in rows:
        if not isinstance(raw, dict) or not isinstance(raw.get("entity"), str):
            continue
        try:
            key = _key(raw)
        except (TypeError, KeyError):
            continue
        level = raw.get("severity", "warning")
        if level not in LEVELS:
            level = "info"
        name = " ".join(str(raw.get("label") or raw["entity"]).split())[:100]
        source = "Floorplan · " + raw["entity"]
        identifier = _ident(key)
        output.setdefault(
            identifier,
            {
                "id": identifier,
                "name": name,
                "source": "floorplan",
                "custom": False,
                "entity_id": raw["entity"],
                "description": source,
                "condition": "floorplan",
                "value": key,
                "severity": level,
                "hold_seconds": 0,
                "cooldown_minutes": 5 if level == "critical" else 15,
                "message": _message(level, name),
            },
        )
    for rule in output.values():
        rule["hold_seconds"] = default_hold(rule)
    return output


def network_rules(hass, entry):
    """Extra, individually selectable Deco checks only where HA exposes the source."""
    result = {}
    registry = er.async_get(hass)

    def add(key, entity, name, level, value, delay=0, comparison="equals"):
        if not entity or not hass.states.get(entity):
            return
        identifier = "n_" + key
        result[identifier] = {
            "id": identifier,
            "source": "network",
            "entity_id": entity,
            "name": name,
            "condition": comparison,
            "value": value,
            "hold_seconds": delay,
            "severity": level,
            "custom": False,
            "cooldown_minutes": 15,
            "message": _message(level, name),
        }

    def sensor(key):
        return registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{key}")

    add(
        "signal",
        sensor("signal_strength"),
        "Deco cellular signal below 25%",
        "warning",
        "25",
        120,
        "below",
    )
    add("sim_ready", sensor("sim_status"), "Deco SIM ready", "info", "ready", 30)
    add(
        "unread",
        sensor("unread_messages"),
        "Deco inbox has unread SMS",
        "info",
        "0",
        0,
        "above",
    )
    add(
        "ethernet",
        sensor("ethernet_wan"),
        "Deco Ethernet WAN offline",
        "unavailable",
        "offline",
        OFFLINE_DELAY,
    )
    add(
        "lte",
        sensor("cellular_wan"),
        "Deco cellular WAN enabled",
        "info",
        "enabled",
        30,
    )
    for slug, label, ro, severity, delay in (
        (
            "wired_lost",
            "Wired internet lost",
            "Conexiune prin cablu întreruptă",
            "critical",
            0,
        ),
        (
            "backup_failed",
            "4G backup failed",
            "Conexiunea de rezervă 4G a eșuat",
            "critical",
            0,
        ),
        (
            "sim_problem",
            "SIM missing or locked",
            "SIM absent sau blocat",
            "critical",
            0,
        ),
        ("data_95", "Mobile data at 95%", "Consum de date la 95%", "critical", 0),
        (
            "failover_active",
            "Internet switched to mobile backup",
            "Trecere pe conexiunea mobilă",
            "warning",
            0,
        ),
        ("data_80", "Mobile data at 80%", "Consum de date la 80%", "warning", 0),
        (
            "new_client",
            "New device on the network",
            "Dispozitiv nou în rețea",
            "warning",
            0,
        ),
        (
            "high_cpu",
            "Router CPU at or above 90%",
            "Procesor router la cel puțin 90%",
            "warning",
            120,
        ),
        (
            "high_memory",
            "Router memory at or above 90%",
            "Memorie router la cel puțin 90%",
            "warning",
            120,
        ),
        (
            "guest_open",
            "Guest Wi-Fi enabled without protection",
            "Rețea de oaspeți fără protecție",
            "warning",
            0,
        ),
        (
            "wired_restored",
            "Wired internet restored",
            "Conexiune prin cablu restabilită",
            "info",
            0,
        ),
        (
            "update_available",
            "Deco firmware update available",
            "Actualizare firmware Deco disponibilă",
            "info",
            0,
        ),
    ):
        result["d_" + slug] = _local(slug, label, ro, severity, delay)
    for node in (
        (getattr(entry.runtime_data, "data", {}) or {}).get("mesh", {}).get("nodes", [])
    ):
        name = node["name"][:48]
        key = "node_" + node["id"]
        result["d_" + key] = _local(
            key, name + " offline", name + " deconectat", "warning", OFFLINE_DELAY
        )
        if not node.get("master"):
            key = "backhaul_" + node["id"]
            result["d_" + key] = _local(
                key,
                name + " switched from Ethernet to Wi-Fi",
                name + " a trecut de la cablu la Wi-Fi",
                "warning",
                0,
            )
    for ident, name in entry.options.get("watch", {}).items():
        for prefix, label, ro, level in (
            ("away_", "offline", "deconectat", "critical"),
            ("return_", "reconnected", "reconectat", "info"),
            ("roam_", "changed Deco node", "a schimbat unitatea Deco", "info"),
        ):
            key = prefix + ident
            result["d_" + key] = _local(
                key, name + " " + label, name + " " + ro, level, 0
            )
    return result


def _local(key, name, ro, level, delay):
    return {
        "id": "d_" + key,
        "source": "network",
        "entity_id": "",
        "name": name,
        "name_ro": ro,
        "condition": "local",
        "value": key,
        "severity": level,
        "hold_seconds": delay,
        "cooldown_minutes": 15,
        "custom": False,
        "message": _message(level, name),
        "description": "Deco · Local poll",
        "description_ro": "Deco · Citire locală",
    }


def reminder_rules(hass):
    """Offer named alert and reminder automations without inspecting private actions."""
    result = {}
    for state in hass.states.async_all("automation"):
        entity = state.entity_id
        name = " ".join(str(state.attributes.get("friendly_name") or entity).split())[
            :100
        ]
        label = (name + " " + entity).casefold()
        if not any(
            k in label
            for k in (
                "notific",
                "notify",
                "reminder",
                "alert",
                "avertizare",
                "înștiințare",
            )
        ):
            continue
        stable = str(state.attributes.get("id") or entity)
        identifier = (
            "a_"
            + hashlib.sha256((stable + "|" + entity + "|" + name).encode()).hexdigest()[
                :32
            ]
        )
        result[identifier] = {
            "id": identifier,
            "source": "reminder",
            "entity_id": entity,
            "description": "When automation runs, including manual runs · " + entity,
            "description_ro": "La rularea automatizării, inclusiv manual · " + entity,
            "name": name,
            "condition": "run",
            "value": "",
            "attribute": "last_triggered",
            "hold_seconds": 0,
            "severity": "info",
            "custom": False,
            "cooldown_minutes": 15,
            "message": _message("info", name),
        }
    return result


def server_rules(hass):
    """Offer explicit TrueNAS severity buckets without reading any alert bodies."""
    result = {}
    for state in hass.states.async_all("sensor"):
        entity = state.entity_id
        if not (entity.startswith("sensor.truenas") and entity.endswith("_alerts")):
            continue
        parts = state.attributes
        if not {"emergency", "alert", "critical", "warning", "info"} <= parts.keys():
            continue
        for bucket, level in (
            ("emergency", "critical"),
            ("alert", "critical"),
            ("critical", "critical"),
            ("error", "critical"),
            ("warning", "warning"),
            ("notice", "info"),
            ("info", "info"),
            ("unknown", "warning"),
        ):
            if _number(parts.get(bucket)) is None:
                continue
            identifier = (
                "s_" + hashlib.sha256((entity + "|" + bucket).encode()).hexdigest()[:32]
            )
            name = "TrueNAS severity - " + bucket.capitalize()
            result[identifier] = {
                "id": identifier,
                "source": "server",
                "entity_id": entity,
                "description": entity + " · " + bucket + " > 0",
                "name": name,
                "condition": "above",
                "value": "0",
                "attribute": bucket,
                "hold_seconds": 0,
                "severity": level,
                "custom": False,
                "cooldown_minutes": 15,
                "message": _message(level, name),
            }
    return result


def active_floor(state):
    if state is None or state.state in ("unknown", "unavailable"):
        return {}
    rows = state.attributes.get("alerts", [])
    if not isinstance(rows, (list, tuple)):
        return {}
    items = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not row["id"]
        ):
            continue
        key = row.get("rule_id") or row["id"]
        if isinstance(key, str):
            items.setdefault(key, row)
    return items


def held_sample(state):
    return (
        state is not None
        and state.attributes.get("cached") is True
        and "cached_until" in state.attributes
    )


def match(rule, state):
    if state is None or state.attributes.get("restored") or held_sample(state):
        return False
    if rule["source"] == "reminder":
        # A run is a point in time. An enabled automation is never an active alarm.
        return False
    if rule["source"] == "floorplan":
        return rule["value"] in active_floor(state)
    if rule["condition"] == "equals":
        return state.state == rule["value"]
    if state.state in ("unavailable", "unknown"):
        return False
    val = _number(
        state.attributes.get(rule["attribute"])
        if rule.get("attribute")
        else state.state
    )
    limit = _number(rule["value"])
    if val is None or limit is None:
        return False
    return val > limit if rule["condition"] == "above" else val < limit


def watch(rule):
    return FLOOR if rule["source"] == "floorplan" else rule["entity_id"]


def configure(rule, payload):
    """Allow only presentation, numeric thresholds and timing for discovered rules."""
    numeric = rule["condition"] in ("above", "below")
    fields = _TIMING_FIELDS | {"severity", "message"}
    if numeric:
        fields.add("value")
    if not isinstance(payload, dict) or set(payload) != fields:
        raise ServiceValidationError("Provide the settings for this alert only.")
    if payload["severity"] not in LEVELS:
        raise ServiceValidationError("Invalid severity.")
    settings = timing({key: payload[key] for key in _TIMING_FIELDS})
    try:
        api.validate_sms("000", payload["message"])
    except ValueError:
        raise ServiceValidationError("Enter a single SMS segment.") from None
    content = {"severity": payload["severity"], "message": payload["message"]}
    if numeric:
        val = _text(payload["value"], 100)
        limit = _number(val)
        if limit is None or rule.get("unit") == "%" and not 0 <= limit <= 100:
            raise ServiceValidationError("Check the threshold and its unit.")
        content["value"] = val
    return content, settings


def floor_triggers(definitions):
    """Index comparable, direct Floor Plan triggers without altering manager IDs."""
    triggers = set()
    for rule in definitions:
        if rule["source"] != "floorplan":
            continue
        entity = rule["entity_id"]
        predicate = rule["value"].removeprefix(entity + "|")
        kind, _, args = predicate.partition(":")
        if kind in ("above", "below"):
            if (value := _number(args)) is not None:
                triggers.add((entity, kind, value))
        elif kind in ("state", "equals"):
            for state in args.split(","):
                triggers.add((entity, "equals", state))
        elif not args:
            triggers.add((entity, "equals", kind))
    return triggers


def covered(rule, triggers):
    if rule["source"] != "discovery" or rule["condition"] == "system":
        return False
    value = rule["value"]
    if rule["condition"] in ("above", "below"):
        value = _number(value)
    return (rule["entity_id"], rule["condition"], value) in triggers
