"""Per-entry alert allowlist, transition tracking, cancellation and private history."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from time import monotonic, time

from homeassistant.core import CoreState, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store

from . import alert_rules as rules
from . import discovery, mesh, metrics, system_alerts
from .const import DOMAIN
from .discovery_catalog import Scan

_LOGGER = logging.getLogger(__name__)
# Never keep a message pending long enough to make a stale alert look current.
MAX_AGE = 300
GAP = 10.1


def _preview(rule):
    """Bind the confirmation dialog to the exact suggestion it displayed."""
    fields = (
        "id",
        "name",
        "value",
        "unit",
        "severity",
        "message",
        "hold_seconds",
        "cooldown_minutes",
    )
    values = json.dumps([rule.get(key) for key in fields])
    return hashlib.sha256(values.encode()).hexdigest()


def store_for(hass, entry):
    return Store(
        hass, 1, f"{DOMAIN}.alerts.{entry.entry_id}", private=True, atomic_writes=True
    )


@dataclass(slots=True)
class Pending:
    """One occurrence, held only in memory. A timer never survives a reload."""

    key: str
    name: str
    triggered_at: float
    due_at: float
    stage: str = "waiting"
    submitted_at: float | None = None
    cancelled: bool = False
    new_clients: frozenset[str] = frozenset()
    # Coalesced system events live only until delivery or cancellation.
    events: set[str | tuple[str, str]] = field(default_factory=set)

    def public(self):
        return {
            "triggered_at": self.triggered_at,
            "due_at": self.due_at,
            "stage": self.stage,
        }


class AlertEngine:
    """One listener for enabled conditions. Activation never evaluates current state as new."""

    def __init__(self, hass, entry, submit):
        self.hass = hass
        self.entry = entry
        self.coord = entry.runtime_data
        self.submit = submit
        self.store = store_for(hass, entry)
        self.custom = {}
        self.enabled = {}
        self.timings = {}
        self.preferences = {}
        self._catalog = {}
        self._diagnostic_key = secrets.token_hex(32)
        # Core reports is_running during STARTING as well. Capture the full
        # startup window, but never classify a live config entry reload as a boot.
        starting = getattr(hass, "state", None) in (
            CoreState.not_running,
            CoreState.starting,
        )
        self._startup_end = time() if starting else 0
        self._floor_enabled = set()
        self._system_listeners = []
        self.history = []
        self.last = {}
        self.pending = {}
        self.handles = {}
        self.by_entity = {}
        self.recovery_sources = {}
        self.contexts = {}
        self._active = False
        self._unsub = self._starting = self._automation = None
        self._edit = asyncio.Lock()
        self._serial = asyncio.Lock()
        self._stopped = False
        self._muting = set()
        self._warmup = None
        self._floor_warming = False
        self._refresh = None

    async def start(self):
        state = await self.store.async_load() or {}
        self.custom = state.get("custom", {})
        self.timings = state.get("timings", {})
        self.preferences = state.get("discovery", {})
        self._catalog = state.get("catalog", {})
        if key := state.get("diagnostic_key"):
            self._diagnostic_key = key
        # b15 persisted enabled rule copies with hard-coded delays. Migrate
        # only built-in timing and keep the original trigger and user choices.
        for key, rule in state.get("enabled", {}).items():
            if rule.get("custom") or rule["source"] == "discovery":
                self.enabled[key] = rule
                continue
            defaults = {"hold_seconds": rules.default_hold(rule)}
            self.enabled[key] = {**rule, **self.timings.get(key, defaults)}
        self.history = state.get("history", [])[:100]
        self.last = state.get("last", {})
        # Also prune on startup if HA stopped between two independent storage writes.
        orphaned = {
            k.split("_", 2)[2]
            for k in self.enabled.keys() | self.timings.keys()
            if k.startswith(("d_away_", "d_return_", "d_roam_"))
        } - self.entry.options.get("watch", {}).keys()
        if orphaned:
            await self.retire_clients(orphaned)
        self.entry.async_on_unload(self.detach)
        self._starting = async_at_started(self.hass, self._start)
        self._automation = self.hass.bus.async_listen(
            "automation_triggered", self._capture
        )
        if not state.get("diagnostic_key"):
            self.store.async_delay_save(self.snapshot, 1)

    @callback
    def _capture(self, event):
        eid = event.data.get("entity_id", "")
        if isinstance(eid, str) and eid.startswith("automation."):
            if len(self.contexts) >= 100:
                self.contexts.pop(next(iter(self.contexts)))
            self.contexts[event.context.id] = eid[:160]

    def initiator(self, context):
        return self.contexts.get(context.id) or self.contexts.get(context.parent_id)

    @callback
    def _start(self, _hass):
        if self._stopped:
            return
        if self._startup_end:
            self._startup_end = time()
        self._active = True
        self._finish_warmup()
        self._subscribe()

    @callback
    def _finish_warmup(self):
        # Manager.refresh() can report identical state on startup. That emits
        # no state_changed event, so never discard the next real activation.
        self._warmup = None
        self._floor_warming = (
            getattr(self.hass.data.get("floorplan_alert_manager"), "_ready", True)
            is False
        )
        if self._floor_warming and not self._stopped:
            self._warmup = self.hass.loop.call_later(0.1, self._finish_warmup)

    def _subscribe(self):
        if self._unsub:
            self._unsub()
            self._unsub = None
        self._clear_system_listeners()
        self.by_entity = {}
        self.recovery_sources = {}
        self._floor_enabled = rules.floor_triggers(self.enabled.values())
        if not self._active:
            return
        self._system_listeners = list(
            system_alerts.subscribe(self.hass, self.enabled, self._system_event)
        )
        for rule in self.enabled.values():
            if rules.covered(rule, self._floor_enabled):
                self.cancel(rule["id"], "settings_changed")
                continue
            if rule["condition"] not in ("local", "system") and not rule[
                "id"
            ].startswith("n_node_"):
                self.by_entity.setdefault(rules.watch(rule), []).append(rule)
                if rules.floor_offline(rule):
                    self.recovery_sources.setdefault(rule["entity_id"], []).append(
                        rule["id"]
                    )
        tracked = self.by_entity.keys() | self.recovery_sources.keys()
        if tracked:
            self._unsub = async_track_state_change_event(
                self.hass, tuple(tracked), self._changed
            )

    def _clear_system_listeners(self):
        for unsubscribe in self._system_listeners:
            unsubscribe()
        self._system_listeners.clear()

    @callback
    def _system_event(self, key, event_id, added):
        rule = self.enabled.get(key)
        if not rule or self._stopped or key in self._muting:
            return
        token = self.pending.get(key)
        if added and self._allowed():
            self._queue(rule)
            if (token := self.pending.get(key)) is not None:
                token.events.add(event_id)
        elif not added and token is not None:
            token.events.discard(event_id)
            if not token.events:
                self.cancel(key, "recovered")
        else:
            return
        self._schedule_refresh()

    def snapshot(self):
        return {
            "diagnostic_key": self._diagnostic_key,
            "custom": dict(self.custom),
            "timings": dict(self.timings),
            "discovery": dict(self.preferences),
            "catalog": self._catalog,
            "enabled": dict(self.enabled),
            "history": list(self.history),
            "last": dict(self.last),
        }

    def remember(
        self,
        source,
        status,
        name=None,
        message_id=None,
        *,
        triggered_at=None,
        submitted_at=None,
        reason=None,
    ):
        """Keep only status metadata. No numbers, message bodies or router payloads."""
        if self._stopped:
            return
        row = {"source": source, "status": status, "time": time()}
        if triggered_at is not None:
            row["triggered_at"] = triggered_at
        if submitted_at is not None:
            row["submitted_at"] = submitted_at
        if reason:
            row["reason"] = reason
        if name:
            row["name"] = name[:160]
        if type(message_id) is int:
            row["message_id"] = message_id
        self.history.insert(0, row)
        del self.history[100:]
        self.store.async_delay_save(self.snapshot, 1)

    def reconcile(self, result):
        if type(result.get("id")) is not int:
            return
        for row in self.history:
            if row.get("message_id") == result["id"]:
                if row["status"] in ("unknown", "sending"):
                    row["status"] = result["status"]
                    row["time"] = time()
                    self.store.async_delay_save(self.snapshot, 1)
                return

    def _scan(self):
        return Scan(self.hass, self._catalog, time(), self._startup_end)

    def _definitions(self, scan=None):
        floor = rules.floor_rules(self.hass)
        triggers = rules.floor_triggers(floor.values())
        discovered = {}
        for key, base in discovery.state_rules(self.hass).items():
            candidate = {**base, **self.preferences.get(key, {})}
            if (
                key not in self.enabled
                and key not in self.preferences
                and key not in self.timings
                and rules.covered(candidate, triggers)
            ):
                continue
            discovered[key] = candidate
        for key, base in system_alerts.system_rules().items():
            discovered[key] = {**base, **self.preferences.get(key, {})}
        # A representative may temporarily lose its class or unit during an
        # outage. Keep an existing offline watch visible while identity matches.
        for key, rule in self.enabled.items():
            if (
                key not in discovered
                and rule.get("category") == "availability"
                and rule.get("source") == "discovery"
                and discovery.current(self.hass, rule)
            ):
                discovered[key] = {
                    **rule,
                    "hold_seconds": rules.OFFLINE_DELAY,
                    "cooldown_minutes": 15,
                }
        # A renamed device must not silently change the approved outgoing text.
        for key, rule in discovered.items():
            if key in self.enabled:
                rule["message"] = self.enabled[key]["message"]
        protected = self.enabled.keys() | self.preferences.keys() | self.timings.keys()
        discovered = (scan or self._scan()).select(discovered, protected)
        return {
            **floor,
            **discovered,
            **rules.network_rules(self.hass, self.entry),
            **rules.server_rules(self.hass),
            **rules.reminder_rules(self.hass),
            **self.custom,
        }

    def sources(self, scan=None):
        return {
            key: {**rule, **self.timings.get(key, {})}
            for key, rule in self._definitions(scan).items()
        }

    def _enabled_status(self, rule):
        """Return (active, source missing) using the same checks as the sensors."""
        if rules.covered(rule, self._floor_enabled):
            return False, False
        if rule["condition"] == "system":
            return rule["id"] in self.pending, False
        if rule["condition"] == "local":
            active = (
                self.coord.monitor.active.get(rule["value"])
                if self.coord.last_update_success
                else None
            )
            return active is True, active is None
        state = self.hass.states.get(rules.watch(rule))
        active = rules.match(rule, state)
        missing = (
            rule["id"].startswith("n_node_")
            or state is None
            or rules.held_sample(state)
            or (
                rule["source"] == "discovery" and not discovery.current(self.hass, rule)
            )
            or (not active and state.state in ("unavailable", "unknown"))
        )
        return active, missing

    def counts(self):
        totals = {
            "enabled_alerts": len(self.enabled),
            "active_alerts": 0,
            "missing_alerts": 0,
        }
        for level in rules.LEVELS:
            totals["enabled_" + level] = totals["active_" + level] = 0
        for rule in self.enabled.values():
            level = rule["severity"]
            totals["enabled_" + level] += 1
            active, missing = self._enabled_status(rule)
            if missing:
                totals["missing_alerts"] += 1
            elif active:
                totals["active_alerts"] += 1
                totals["active_" + level] += 1
        return totals

    def listing(self, *, remember=True):
        """Diagnostics can observe discovery without creating a review baseline."""
        active = rules.active_floor(self.hass.states.get(rules.FLOOR))
        scan = self._scan()
        available = self.sources(scan)
        if remember and not self._stopped:
            snapshot = scan.snapshot()
            if snapshot != self._catalog:
                self._catalog = snapshot
                self.store.async_delay_save(self.snapshot, 1)
        output = []
        for key, rule in {**self.enabled, **available}.items():
            local = rule["condition"] == "local"
            system = rule["condition"] == "system"
            shadowed = rules.covered(rule, self._floor_enabled)
            condition = (
                self.coord.monitor.active.get(rule["value"])
                if local and self.coord.last_update_success
                else None
            )
            state = None if local or system else self.hass.states.get(rules.watch(rule))
            item = (
                active.get(rule["value"], {}) if rule["source"] == "floorplan" else {}
            )
            row = {
                **rule,
                "diagnostic_ref": hmac.digest(
                    self._diagnostic_key.encode(), key.encode(), "sha256"
                )
                .hex()[:16]
                .upper(),
                "active": key in self.pending
                if system
                else condition is True
                if local
                else (
                    key in available
                    and not shadowed
                    and not key.startswith("n_node_")
                    and rules.match(rule, state)
                ),
                "waiting": local and condition is None,
                "acknowledged": bool(item.get("acknowledged")),
                "enabled": key in self.enabled,
                "timing_overridden": key in self.timings,
                "pending": self.pending[key].public() if key in self.pending else None,
                "missing": key not in available
                or (not (local or system) and state is None),
                "overridden": key in self.preferences or key in self.timings,
                "shadowed": shadowed,
            }
            if key in self.enabled:
                row["source_missing"] = self._enabled_status(self.enabled[key])[1]
            if rule["source"] == "discovery":
                row["preview"] = _preview(rule)
                if key in available:
                    row.update(scan.details.get(rule["entity_id"], {}))
            output.append(row)
        # Keep the original sources in their previous order. An existing device
        # can now have several suggestions alongside its Floor Plan rule.
        output.sort(
            key=lambda r: (
                r["source"] == "discovery",
                rules.LEVELS.index(r["severity"]),
                r["name"].casefold(),
            )
        )
        return {
            "rules": output,
            "discovery": scan.public(),
            "history": [dict(v) for v in self.history],
            "server_time": time(),
        }

    async def retire_clients(self, removed):
        """Disarm only built-in client rules, even across a later re-selection."""
        async with self._edit:
            if self._stopped:
                return
            keys = {
                f"d_{prefix}_{ident}"
                for prefix in ("return", "away", "roam")
                for ident in removed
            }
            changed = False
            for key in keys:
                self.cancel(key, "disabled")
                if self.timings.pop(key, None) is not None:
                    changed = True
                if self.enabled.pop(key, None) is not None:
                    changed = True
            if changed:
                self.coord.async_update_listeners()
                await self.store.async_save(self.snapshot())

    async def change(self, data):
        async with self._edit:
            if self.coord.closing or self._stopped:
                raise ServiceValidationError("The gateway is unloading.")
            op = data["operation"]
            if op in ("filters", "review"):
                scan = self._scan()
                self._definitions(scan)
                updated = scan.edited(data)
                await self.store.async_save({**self.snapshot(), "catalog": updated})
                # This operation must never cancel an alert or reset its countdown.
                self._catalog = updated
                return self.listing()
            key = data.get("id")
            available = self.sources()
            saved = dict(self.custom)
            timings = dict(self.timings)
            preferences = dict(self.preferences)
            enabled = dict(self.enabled)
            if op == "save":
                if key is not None and key not in saved:
                    raise ServiceValidationError("Only custom rules can be edited.")
                if key is None and len(saved) >= 200:
                    raise ServiceValidationError(
                        "Up to 200 custom rules are supported."
                    )
                rule = rules.custom(self.hass, data.get("rule"), key)
                source = er.async_get(self.hass).async_get(rule["entity_id"])
                if (
                    source
                    and source.platform == DOMAIN
                    and source.translation_key in metrics.COUNTERS
                ):
                    raise ServiceValidationError(
                        "Alert counters cannot be used as their own alert source."
                    )
                key = rule["id"]
                saved[key] = rule
                enabled.pop(key, None)
            elif (
                op == "configure"
                and key in available
                and available[key]["source"] == "discovery"
                and "enabled" not in data
            ):
                # Editing text, severity or a threshold needs a new opt-in.
                if data.get("rule") == {}:
                    preferences.pop(key, None)
                    timings.pop(key, None)
                else:
                    preferences[key], timings[key] = rules.configure(
                        available[key], data.get("rule")
                    )
                enabled.pop(key, None)
            elif op == "timing" and key in available and "enabled" not in data:
                payload = data.get("rule")
                if payload == {} and key not in saved:
                    timings.pop(key, None)
                    original = self._definitions()[key]
                    values = {
                        k: original[k] for k in ("hold_seconds", "cooldown_minutes")
                    }
                else:
                    values = rules.timing(payload)
                    if key in saved:
                        saved[key] = {**saved[key], **values}
                    else:
                        timings[key] = values
                if key in enabled:
                    enabled[key] = {**enabled[key], **values}
            elif op == "delete" and key in saved:
                saved.pop(key)
                enabled.pop(key, None)
            elif (
                op == "toggle"
                and type(data.get("enabled")) is bool
                and key in (available.keys() | enabled.keys())
            ):
                if data["enabled"]:
                    if key in available and rules.covered(
                        available[key], self._floor_enabled
                    ):
                        raise ServiceValidationError(
                            "An enabled Floor Plan rule covers this alert."
                        )
                    if key not in available or (
                        available[key]["condition"] not in ("local", "system")
                        and self.hass.states.get(rules.watch(available[key])) is None
                    ):
                        raise ServiceValidationError("This alert source is missing.")
                    if "preview" in data and data["preview"] != _preview(
                        available[key]
                    ):
                        raise ServiceValidationError(
                            "Alert settings changed. Refresh and review the new preview."
                        )
                    enabled[key] = available[key]
                else:
                    enabled.pop(key, None)
            else:
                raise ServiceValidationError("Invalid alert operation.")
            self._muting.add(key)
            self.cancel(
                key,
                "settings_changed"
                if op in ("save", "timing", "configure")
                else "disabled",
            )
            try:
                # A failed save must not accidentally arm an alert.
                snap = self.snapshot()
                snap.update(
                    custom=saved,
                    enabled=enabled,
                    timings=timings,
                    discovery=preferences,
                )
                if op == "delete":
                    snap["last"].pop(key, None)
                await self.store.async_save(snap)
                self.custom, self.enabled, self.timings = saved, enabled, timings
                self.preferences = preferences
                if op == "delete":
                    self.last.pop(key, None)
                self._subscribe()
                self.coord.async_update_listeners()
            finally:
                self._muting.discard(key)
            return self.listing()

    def cancel(self, key, reason="disabled"):
        ticket = self.pending.pop(key, None)
        handle = self.handles.pop(key, None)
        if handle:
            handle.cancel()
        if ticket is not None and ticket.submitted_at is None:
            ticket.cancelled = True
            self.remember(
                "alert",
                "cancelled",
                ticket.name,
                triggered_at=ticket.triggered_at,
                reason=reason,
            )

    def cancel_all(self, reason="disabled"):
        for key in list(self.pending):
            self.cancel(key, reason)

    def submitted(self, ticket, stamp):
        """Start the individual cooldown only after the final gateway guard."""
        ticket.stage = "submitting"
        ticket.submitted_at = stamp
        self.last[ticket.key] = stamp
        self.store.async_delay_save(self.snapshot, 1)

    @staticmethod
    def _recovered(state):
        return (
            state is not None
            and state.state not in ("unknown", "unavailable")
            and not state.attributes.get("restored")
        )

    def _allowed(self):
        return (
            self._active
            and not self._stopped
            and getattr(self.hass, "is_stopping", False) is not True
            and not self.coord.closing
            and self.entry.data.get("send_enabled") is True
            and bool(self.entry.options.get("recipient"))
        )

    @callback
    def _schedule_refresh(self):
        # A device may update many entities together. Evaluate each event right
        # away, but notify the coordinator's sensors only once per loop turn.
        if (
            self._refresh is None
            and not self._stopped
            and hasattr(self.coord, "async_update_listeners")
        ):
            self._refresh = self.hass.loop.call_soon(self._refresh_counts)

    @callback
    def _refresh_counts(self):
        self._refresh = None
        if not self._stopped:
            self.coord.async_update_listeners()

    @callback
    def _changed(self, event):
        self._schedule_refresh()
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        eid = event.data["entity_id"]
        # A device may reconnect before the manager dismisses its popup.
        # Direct states can cancel an alert but can never create one.
        if self._recovered(new):
            for key in self.recovery_sources.get(eid, ()):
                self.cancel(key, "recovered")
        if eid == rules.FLOOR and self._floor_warming:
            self._floor_warming = False
            return
        old_items = rules.active_floor(old) if eid == rules.FLOOR else {}
        new_items = rules.active_floor(new) if eid == rules.FLOOR else {}
        for rule in sorted(
            self.by_entity.get(eid, ()), key=lambda r: rules.LEVELS.index(r["severity"])
        ):
            key = rule["id"]
            if (
                key in self._muting
                or not self._allowed()
                or new is None
                or new.attributes.get("restored")
            ):
                self.cancel(
                    key,
                    "unavailable"
                    if new is None or new.attributes.get("restored")
                    else "disabled",
                )
                continue
            if rule["source"] == "discovery" and not discovery.current(self.hass, rule):
                self.cancel(key, "unavailable")
                continue
            if rule["source"] == "reminder":
                # Only a new action start while armed counts. Reject old timestamps,
                # entity reloads, on/off transitions and long-running script updates.
                if (
                    new.state != "on"
                    or old is None
                    or old.state != "on"
                    or old.attributes.get("restored")
                ):
                    self.cancel(key)
                    continue
                stamp = new.attributes.get("last_triggered")
                if (
                    not isinstance(stamp, datetime)
                    or stamp.tzinfo is None
                    or stamp == old.attributes.get("last_triggered")
                    or not -1 <= time() - stamp.timestamp() <= 30
                ):
                    continue
            elif not rules.match(rule, new):
                self.cancel(
                    key,
                    "unavailable"
                    if new.state in ("unknown", "unavailable") or rules.held_sample(new)
                    else "recovered",
                )
                continue
            if old is None or old.attributes.get("restored") or rules.held_sample(old):
                continue
            if rule["source"] == "floorplan":
                current = new_items.get(rule["value"], {})
                if current.get("acknowledged") or old.state in (
                    "unavailable",
                    "unknown",
                ):
                    self.cancel(
                        key,
                        "acknowledged"
                        if current.get("acknowledged")
                        else "unavailable",
                    )
                    continue
                if rules.floor_offline(rule) and self._recovered(
                    self.hass.states.get(rule["entity_id"])
                ):
                    self.cancel(key, "recovered")
                    continue
                if old_items.get(rule["value"], {}).get("id") == current.get("id"):
                    continue
            elif rules.match(rule, old):
                continue
            elif rule["source"] == "discovery":
                # Reconnecting to an existing alarm is not a new activation.
                if not self._recovered(old):
                    continue
                if rule.get("unit") and (
                    old.attributes.get("unit_of_measurement") != rule["unit"]
                    or rules._number(old.state) is None
                ):
                    continue
            self._queue(rule)

    def _local_condition(self, slug, pending):
        """A one-poll event may outlive that poll, as long as its result still holds."""
        monitor = self.coord.monitor
        active = monitor.active.get(slug)
        if pending is None or active is None:
            return active
        if slug == "new_client":
            latest = monitor.previous
            if latest.get("client_health") != "ok":
                return None
            return not pending.new_clients.isdisjoint(monitor.online_ids)
        if slug == "wired_restored":
            return monitor.previous.get("wired_lost") is False
        if slug.startswith(("return_", "roam_")):
            return (
                monitor.previous.get("watched", {})
                .get(slug.split("_", 1)[1], {})
                .get("online")
            )
        if slug.startswith("backhaul_"):
            node = monitor.previous.get("node_rows", {}).get(
                slug.removeprefix("backhaul_"), {}
            )
            if node.get("online") is not True or node.get("wired") is None:
                return None
            return node["wired"] is False
        return active

    def observe(self):
        """Called once per new router snapshot, never by polling the panel."""
        for rule in sorted(
            self.enabled.values(), key=lambda r: rules.LEVELS.index(r["severity"])
        ):
            if rule["condition"] != "local":
                continue
            key, slug = rule["id"], rule["value"]
            if not self._allowed() or key in self._muting:
                self.cancel(key, "disabled")
                continue
            pending = self.pending.get(key)
            status = self._local_condition(slug, pending)
            if pending is not None:
                if status is True:
                    # Coalesce new arrivals while a member of this group is
                    # still present. Do not retain IDs of departed clients.
                    if slug == "new_client":
                        monitor = self.coord.monitor
                        pending.new_clients = (
                            pending.new_clients & monitor.online_ids
                        ) | monitor.new_clients
                    continue
                self.cancel(key, "recovered" if status is False else "unavailable")
            if (
                slug in self.coord.monitor.triggered
                and self.coord.monitor.active.get(slug) is True
            ):
                self._queue(rule)

    def _queue(self, rule):
        key = rule["id"]
        previous = self.pending.get(key)
        if previous is not None and previous.submitted_at is None:
            # Consecutive reports for the same live incident share a deadline.
            return
        triggered = time()
        if (
            key in self.last
            and triggered - self.last[key] < rule["cooldown_minutes"] * 60
        ):
            self.remember(
                "alert",
                "skipped",
                rule["name"],
                triggered_at=triggered,
                reason="cooldown",
            )
            return
        token = Pending(key, rule["name"], triggered, triggered + rule["hold_seconds"])
        if rule["condition"] == "local" and rule["value"] == "new_client":
            token.new_clients = self.coord.monitor.new_clients
        self.pending[key] = token
        recipient = self.entry.options["recipient"]

        deadline = monotonic() + rule["hold_seconds"] + MAX_AGE

        def dispatch(r=rule, t=token, number=recipient):
            if self.pending.get(r["id"]) is t:
                self.handles.pop(r["id"], None)
                t.stage = "queued"
                self.hass.async_create_task(self._deliver(r, t, number, deadline))

        self.handles[key] = self.hass.loop.call_later(rule["hold_seconds"], dispatch)

    def _blocked_reason(self, rule, token, number, deadline):
        """Recheck the source on the HA event loop, including after gateway waits."""
        key = rule["id"]
        if not self._allowed() or self.pending.get(key) is not token:
            return "disabled"
        if (
            key in self._muting
            or self.enabled.get(key) != rule
            or self.entry.options.get("recipient") != number
        ):
            return "settings_changed"
        if monotonic() > deadline:
            return "expired"
        if rule["condition"] == "system":
            return None if system_alerts.still_active(self.hass, token) else "recovered"
        if rule["source"] == "discovery" and (
            rules.covered(rule, self._floor_enabled)
            or not discovery.current(self.hass, rule)
        ):
            return "unavailable"
        if rule["condition"] == "local":
            if not mesh.ready(
                self.entry, self.coord.data, self.coord.last_update_success
            ) or key not in rules.network_rules(self.hass, self.entry):
                return "unavailable"
            status = self._local_condition(rule["value"], token)
            if status is None:
                return "unavailable"
            return None if status else "recovered"
        state = self.hass.states.get(rules.watch(rule))
        if (
            state is None
            or state.attributes.get("restored")
            or rules.held_sample(state)
        ):
            return "unavailable"
        if rule["source"] == "reminder":
            if state.state != "on" or key not in rules.reminder_rules(self.hass):
                return "disabled"
            return None
        if not rules.match(rule, state):
            return (
                "unavailable"
                if state.state in ("unknown", "unavailable")
                else "recovered"
            )
        if rule["source"] == "floorplan":
            if rules.floor_offline(rule) and self._recovered(
                self.hass.states.get(rule["entity_id"])
            ):
                return "recovered"
            if rules.active_floor(state).get(rule["value"], {}).get("acknowledged"):
                return "acknowledged"
            if key not in rules.floor_rules(self.hass):
                return "unavailable"
        if rule["source"] == "network":
            source = rules.network_rules(self.hass, self.entry).get(key)
            if source is None or source["entity_id"] != rule["entity_id"]:
                return "unavailable"
        return None

    async def _deliver(self, rule, token, number, deadline):
        key = rule["id"]

        def guard():
            reason = self._blocked_reason(rule, token, number, deadline)
            if reason:
                if self.pending.get(key) is token:
                    self.cancel(key, reason)
                raise ServiceValidationError(
                    "Alert disabled or cleared before submission."
                )

        try:
            async with self._serial:
                guard()
                if self.coord.last_send is not None:
                    delay = GAP - (monotonic() - self.coord.last_send)
                    if delay > 0:
                        await asyncio.sleep(delay)
                        guard()
                await self.submit(
                    self.entry,
                    rule["message"],
                    source="alert",
                    name=rule["name"],
                    guard=guard,
                    ticket=token,
                )
        except HomeAssistantError:
            # Either the guard cancelled it or submit recorded the error. Never retry.
            pass
        except Exception as exc:  # noqa: BLE001 - prevent private action data reaching the logger
            if not token.cancelled:
                self.remember(
                    "alert",
                    "error",
                    rule["name"],
                    triggered_at=token.triggered_at,
                    submitted_at=token.submitted_at,
                )
            _LOGGER.warning("SMS alert could not be completed (%s)", type(exc).__name__)
        finally:
            if self.pending.get(key) is token:
                self.pending.pop(key)
                if rule["condition"] == "system" and not self._stopped:
                    self.coord.async_update_listeners()

    @callback
    def detach(self):
        if self._stopped:
            return
        self._active = False
        self._stopped = True
        if self._refresh is not None:
            self._refresh.cancel()
            self._refresh = None
        if self._warmup:
            self._warmup.cancel()
            self._warmup = None
        self.cancel_all()
        self._clear_system_listeners()
        for remove in (self._starting, self._unsub, self._automation):
            if remove:
                remove()

    async def stop(self):
        self.detach()
        async with self._edit:
            await self.store.async_save(self.snapshot())
