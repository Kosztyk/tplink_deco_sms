"""Build opt-in SMS suggestions from this Home Assistant instance's entity metadata."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from typing import NamedTuple

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from . import alert_rules
from .const import DOMAIN


class _Trigger(NamedTuple):
    category: str
    label: str
    label_ro: str
    severity: str = "warning"
    value: str = "on"
    condition: str = "equals"
    unit: str = ""


_BINARY = {
    "smoke": _Trigger("safety", "Smoke detected", "Fum detectat", "critical"),
    "gas": _Trigger("safety", "Gas detected", "Gaz detectat", "critical"),
    "carbon_monoxide": _Trigger(
        "safety", "Carbon monoxide detected", "Monoxid de carbon detectat", "critical"
    ),
    "moisture": _Trigger("water", "Water detected", "Apă detectată", "critical"),
    "door": _Trigger("security", "Door open", "Ușă deschisă"),
    "garage_door": _Trigger("security", "Garage door open", "Ușă de garaj deschisă"),
    "window": _Trigger("security", "Window open", "Fereastră deschisă"),
    "opening": _Trigger("security", "Contact open", "Contact deschis"),
    "lock": _Trigger("security", "Unlocked", "Descuiat"),
    "tamper": _Trigger(
        "security", "Tampering detected", "Sabotaj detectat", "critical"
    ),
    "glass_break": _Trigger(
        "security", "Glass break detected", "Geam spart", "critical"
    ),
    "battery": _Trigger("battery", "Low battery", "Baterie descărcată"),
    "problem": _Trigger("appliances", "Problem reported", "Problemă semnalată"),
    "connectivity": _Trigger(
        "availability", "Disconnected", "Deconectat", "unavailable", "off"
    ),
}
_EQUIPMENT = {
    "vacuum": (
        _Trigger("appliances", "Vacuum error", "Eroare aspirator", value="error"),
    ),
    "alarm_control_panel": (
        _Trigger(
            "security", "Alarm triggered", "Alarmă declanșată", "critical", "triggered"
        ),
    ),
    "lock": (
        _Trigger("security", "Unlocked", "Descuiat", value="unlocked"),
        _Trigger("security", "Lock jammed", "Încuietoare blocată", value="jammed"),
    ),
}
_UNAVAILABLE = _Trigger(
    "availability", "Unavailable", "Indisponibil", "unavailable", "unavailable"
)
# Prefer primary controls over supporting measurements when suggesting a single
# availability check per physical device. No person, tracker or notification states.
_PRIMARY = (
    *_EQUIPMENT,
    "cover",
    "camera",
    "climate",
    "water_heater",
    "humidifier",
    "fan",
    "media_player",
    "light",
    "switch",
)
_DOMAINS = (*_PRIMARY, "binary_sensor", "sensor")
_TEMPERATURES = {"°C": ("5", "35"), "°F": ("41", "95"), "K": ("278.15", "308.15")}
_APPLIANCE = re.compile(
    r"(?:^|_)(?:vacuum|washing_machine|washer|dishwasher|dish_washer|dryer|aspirator|masina_de_spalat)(?:_|$)"
)
_STATUS = ("_status", "_state", "_error", "_fault", "_problem")


def _appliance_faults(
    state: State, entry: er.RegistryEntry | None
) -> Iterator[_Trigger]:
    """Accept defined fault states, never arbitrary enum names, codes or event text."""
    slug = state.entity_id.split(".", 1)[1]
    recognized = _APPLIANCE.search(slug) and slug.endswith(_STATUS)
    if state.entity_id.startswith("binary_sensor."):
        if recognized and slug.endswith(("_fault", "_error", "_problem")):
            yield _BINARY["problem"]
        return
    # Some integrations use a custom device name plus 'operation_state'.
    if not recognized and getattr(entry, "translation_key", None) not in (
        "operation_state",
        "machine_state",
        "appliance_status",
    ):
        return
    options = state.attributes.get("options")
    if options is None:
        options = ("error",)
    if isinstance(options, (list, tuple)):
        for value in options[:64]:
            if isinstance(value, str) and value.lower() in (
                "error",
                "fault",
                "failure",
            ):
                yield _Trigger(
                    "appliances", "Appliance error", "Eroare aparat", value=value
                )


def _class(state: State, entry: er.RegistryEntry | None):
    return (
        state.attributes.get("device_class")
        or getattr(entry, "device_class", None)
        or getattr(entry, "original_device_class", None)
    )


def _triggers(
    state: State, domain: str, entry: er.RegistryEntry | None
) -> Iterator[_Trigger]:
    kind = _class(state, entry)
    if kind is not None and not isinstance(kind, str):
        return
    if domain in _EQUIPMENT:
        yield from _EQUIPMENT[domain]
    elif domain == "cover" and kind in ("door", "garage", "gate", "window"):
        yield _Trigger("security", "Open", "Deschis", value="open")
    elif domain == "binary_sensor":
        if kind in _BINARY:
            yield _BINARY[kind]
        elif not kind:
            yield from _appliance_faults(state, entry)
    elif domain == "sensor":
        unit = state.attributes.get("unit_of_measurement")
        if kind == "battery" and unit == "%":
            yield _Trigger(
                "battery",
                "Low battery",
                "Baterie descărcată",
                "warning",
                "20",
                "below",
                "%",
            )
        elif kind == "humidity" and unit == "%":
            yield _Trigger(
                "climate",
                "Low humidity",
                "Umiditate scăzută",
                "warning",
                "30",
                "below",
                "%",
            )
            yield _Trigger(
                "climate",
                "High humidity",
                "Umiditate ridicată",
                "warning",
                "70",
                "above",
                "%",
            )
        elif kind == "temperature" and isinstance(unit, str) and unit in _TEMPERATURES:
            low, high = _TEMPERATURES[unit]
            yield _Trigger(
                "climate",
                "Low temperature",
                "Temperatură scăzută",
                "warning",
                low,
                "below",
                unit,
            )
            yield _Trigger(
                "climate",
                "High temperature",
                "Temperatură ridicată",
                "warning",
                high,
                "above",
                unit,
            )
        elif kind in (None, "enum") and not unit:
            yield from _appliance_faults(state, entry)


def _identity(state: State, entry: er.RegistryEntry | None, trigger: _Trigger) -> str:
    """Bind approvals to registry identity and measurement units, never display labels."""
    fields = [
        state.entity_id,
        getattr(entry, "platform", None),
        getattr(entry, "config_entry_id", None),
        getattr(entry, "device_id", None),
        getattr(entry, "id", None),
        getattr(entry, "unique_id", None),
        _class(state, entry) if trigger is not _UNAVAILABLE else None,
        trigger.category,
        trigger.condition,
        trigger.value if trigger.condition == "equals" else trigger.unit,
    ]
    token = "\0".join(str(part or "") for part in fields)
    return (
        "h_" + hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()[:32]
    )


def _excluded(state: State, entry: er.RegistryEntry | None) -> bool:
    return bool(
        state.attributes.get("restored")
        or state.entity_id == alert_rules.FLOOR
        or getattr(entry, "platform", None) == DOMAIN
        or getattr(entry, "disabled_by", None)
        or getattr(entry, "hidden_by", None)
    )


def current(hass: HomeAssistant, rule: dict) -> bool:
    """Revalidate only one source, also when the gateway was busy before dispatch."""
    eid = rule["entity_id"]
    state = hass.states.get(eid)
    entry = er.async_get(hass).async_get(eid)
    if state is None or _excluded(state, entry):
        return False
    # An unavailable sensor may no longer advertise its class or unit.
    if rule["category"] == "availability" and rule["value"] == "unavailable":
        return rule["id"] == _identity(state, entry, _UNAVAILABLE)
    return any(
        rule["id"] == _identity(state, entry, trigger)
        for trigger in _triggers(state, eid.split(".", 1)[0], entry)
    )


def _suggestion(
    state: State, entry: er.RegistryEntry | None, trigger: _Trigger
) -> dict:
    entity = state.entity_id
    raw = state.attributes.get("friendly_name")
    label = ""
    if isinstance(raw, str):
        label = " ".join(
            "".join(c if c.isprintable() else " " for c in raw[:256]).split()
        )
    label = (label or entity)[:65]
    name = f"{trigger.label} · {label}"
    return {
        "id": _identity(state, entry, trigger),
        "source": "discovery",
        "category": trigger.category,
        "entity_id": entity,
        "name": name,
        "name_ro": f"{trigger.label_ro} · {label}",
        "description": entity,
        "condition": trigger.condition,
        "value": trigger.value,
        **({"unit": trigger.unit} if trigger.unit else {}),
        "hold_seconds": alert_rules.OFFLINE_DELAY
        if trigger.severity == "unavailable"
        else 0,
        "severity": trigger.severity,
        "custom": False,
        "cooldown_minutes": 5 if trigger.severity == "critical" else 15,
        "message": alert_rules._message(trigger.severity, f"{trigger.label} - {label}"),
    }


def state_rules(hass: HomeAssistant) -> dict[str, dict]:
    """Discover suggestions only. Reading the catalog never arms a rule or sends SMS."""
    result = {}
    registry = er.async_get(hass)
    representatives = {}
    for rank, domain in enumerate(_DOMAINS):
        for state in hass.states.async_all(domain):
            eid = state.entity_id
            entry = registry.async_get(eid)
            if _excluded(state, entry):
                continue
            triggers = tuple(_triggers(state, domain, entry))
            for trigger in triggers:
                rule = _suggestion(state, entry, trigger)
                result[rule["id"]] = rule
            device = getattr(entry, "device_id", None)
            if domain not in _PRIMARY and not triggers:
                continue
            if domain in ("light", "switch") and (
                not device or getattr(entry, "entity_category", None)
            ):
                continue
            if triggers and triggers[0].category == "availability":
                continue
            # Stable tie break, independent of discovery order and the latest value.
            key = device or eid
            priority = (rank, eid)
            if key not in representatives or priority < representatives[key][0]:
                representatives[key] = (priority, state, entry)
    for _, state, entry in representatives.values():
        rule = _suggestion(state, entry, _UNAVAILABLE)
        result[rule["id"]] = rule
    return result
