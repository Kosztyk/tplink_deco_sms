"""One local session, independent node/client polls and conservative presence tracking."""

from __future__ import annotations

import logging
from time import time

from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import api, cellular, native, router, telemetry
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
COUNTS = (
    "node_count",
    "online_nodes",
    "reported_clients",
    "tracked_clients",
    "main_clients",
    "guest_clients",
    "iot_clients",
    "wired_clients",
    "band2_4_clients",
    "band5_clients",
    "band6_clients",
    "coverage_gap",
)
POLL_GROUPS = ("nodes", "clients")
ROUTER_INTERVAL = 300
# DataUpdateCoordinator rounds scheduled calls to seconds. A small allowance
# accommodates its sub-second jitter without triggering extra manual polls.
ROUTER_JITTER = 2
FIRMWARE_VALUES = ("update_available", "latest_firmware")
ROUTER_META = (
    "router_checked",
    "router_state",
    "firmware_checked",
    "firmware_cached",
    "router_cached_fields",
)
META = (
    "last_sms_result",
    "last_sms_reason",
    "last_sms_time",
    "last_inbox_check",
    "inbox_total",
    "outbox_total",
)


def store_for(hass, entry):
    return Store(
        hass, 1, f"{DOMAIN}.monitor.{entry.entry_id}", private=True, atomic_writes=True
    )


def read(
    client,
    data,
    *,
    paused=False,
    diagnostics=True,
    skip_resources=False,
    skip_resource_stats=False,
    satellite_targets=None,
    node_addresses=None,
):
    """Called in the existing worker, after critical SMS and cellular reads."""
    if node_addresses is not None:
        node_addresses.clear()
    if paused:
        data["mesh"] = {"source": "paused"}
        return
    features = data.get("components", {})
    try:
        data["mesh"] = native.read(
            client,
            features,
            skip_resources=skip_resources,
            skip_resource_stats=skip_resource_stats,
            satellite_targets=satellite_targets,
            node_addresses=node_addresses,
        )
    except Exception as exc:  # noqa: BLE001 - contain optional parser failures without leaking private data
        _LOGGER.warning("Local mesh read failed (%s)", type(exc).__name__)
        data["mesh"] = {"source": "unavailable", "transport_interrupted": True}
        return
    if diagnostics and not data["mesh"].get("transport_interrupted"):
        try:
            data["router"] = router.monitor(client, features)
        except Exception as exc:  # noqa: BLE001 - preserve SMS and hide private payloads
            _LOGGER.warning("Local router diagnostics failed (%s)", type(exc).__name__)
            data["router"] = {"_transport_interrupted": True}


def ready(entry, data, live):
    """Panel alerts require a recipient and a verified SMS interface."""
    try:
        api._check_sms(data.get("components", {}))
    except api.UnsupportedSMS:
        return False
    return bool(
        live
        and entry.data.get("send_enabled") is True
        and entry.options.get("recipient")
        and data.get("sms_status") == "ok"
        and data.get("sim_status") == "ready"
    )


def snapshot(hass, entry):
    """Only filtered data may reach the administrator panel."""
    co = entry.runtime_data
    data = co.data or {}
    live = co.last_update_success and not entry.options.get("pause_mesh")
    mesh = data.get("mesh", {}) if live else {}
    cache = co.monitor.telemetry
    gateway = cache.overlay("gateway", None, mesh) if live else {}
    coverage = mesh.get("traffic_coverage")
    if coverage is not None:
        coverage = {**coverage, "cached_clients": cache.counts()["cached_clients"]}
    state = (
        data.get("mesh_source", "unavailable")
        if live
        else ("paused" if entry.options.get("pause_mesh") else "stale")
    )
    return {
        "available": bool(mesh.get("nodes") or mesh.get("clients_status") == "ok"),
        "source": state,
        "polling": state != "paused",
        "nodes": [cache.overlay("node", r["id"], r) for r in mesh.get("nodes", ())],
        "clients": [
            cache.overlay("client", r["id"], r) for r in mesh.get("clients", ())
        ],
        "counts": {k: data.get(k) if live else None for k in COUNTS},
        "reported": data.get("reported_clients") if live else None,
        "coverage": mesh.get("coverage"),
        "reported_source": mesh.get("reported_source"),
        "speed_comparison": mesh.get("speed_comparison"),
        "traffic_coverage": coverage,
        "web": data.get("web", {"status": "off"})
        if live
        else {"status": "paused" if state == "paused" else "unavailable"},
        "resources_source": mesh.get("resources_source"),
        "resource_status": mesh.get("resources_status"),
        "retry_at": co.client_retry_at if live else None,
        "last_client_sample": co.monitor.last_counts
        if live
        and data.get("client_health") != "ok"
        and co.monitor.last_counts
        and 0
        <= time() - co.monitor.last_counts["time"]
        <= 2 * entry.data.get("poll_seconds", 300) + 60
        else None,
        "cached": gateway.get("cached", {}),
        "down": gateway.get("down"),
        "up": gateway.get("up"),
        "iot_wifi": data.get("iot_wifi") if live else None,
        "main_wifi": data.get("main_wifi") if live else None,
        "guest_wifi": data.get("guest_wifi") if live else None,
        "watch": entry.options.get("watch", {}),
        "watched": {
            ident: cache.overlay("client", ident, row)
            for ident, row in data.get("watched", {}).items()
        }
        if live
        else {},
        "events": list(co.monitor.events),
        "health": dict(co.monitor.health),
    }


class Monitor:
    """Maintain private status metadata, fresh poll boundaries and client baselines."""

    def __init__(self, co):
        self.co = co
        self.entry = co.config_entry
        self.store = None
        self.meta = {}
        self.health = {}
        self.events = []
        self.seen = {}
        self.present = {}
        self.absences = {}
        self.last_seen = {}
        self.baseline = False
        self.previous = {}
        self.telemetry = telemetry.Telemetry()
        self.clear_router()
        self.limits = {}
        self.active = {}
        self.triggered = set()
        self.stale = False
        self.online_ids = set()
        self.new_clients = frozenset()
        self.bulk_loss = False
        self.last_counts = None
        self.resource_rejections = {}

    @property
    def smooth(self):
        """Current gateway averages, including any unexpired held samples."""
        return self.telemetry.averages

    async def load(self):
        self.store = store_for(self.co.hass, self.entry)
        saved = await self.store.async_load() or {}
        self.meta = {k: v for k, v in saved.get("meta", {}).items() if k in META}
        self.limits = saved.get("limits", {})
        self.seen = dict.fromkeys(saved.get("known", []))
        self.last_seen = saved.get("last_seen", {})

    def save(self):
        if self.store and not self.co.closing:
            self.store.async_delay_save(self.export, 2)

    def export(self):
        return {
            "meta": dict(self.meta),
            "limits": dict(self.limits),
            "known": list(self.seen)[-4096:],
            "last_seen": {
                k: v
                for k, v in self.last_seen.items()
                if k in self.entry.options.get("watch", {})
            },
        }

    def mailbox(self, box, page):
        if box == "inbox":
            self.meta["last_inbox_check"] = int(time())
        self.meta.pop(box + "_total", None)
        if type(page.get("sum")) is int and page["sum"] >= 0:
            self.meta[box + "_total"] = page["sum"]
        self.save()

    def sync_watch(self):
        """A new selection establishes a baseline without triggering alerts."""
        watch = self.entry.options.get("watch", {})
        data = self.co.data
        viewed = data.setdefault("watched", {})
        for key in set(viewed) - watch.keys():
            viewed.pop(key)
            self.present.pop(key, None)
            self.absences.pop(key, None)
            self.last_seen.pop(key, None)
            for prefix in ("away_", "return_", "roam_"):
                self.active.pop(prefix + key, None)
                self.co.alerts.cancel("d_" + prefix + key)
        if self.baseline:
            for row in data.get("mesh", {}).get("clients", ()):
                key = row["id"]
                if key in watch and key not in viewed:
                    self.present[key] = row
                    self.last_seen[key] = data.get("clients_success")
                    viewed[key] = {
                        **row,
                        "online": True,
                        "last_seen": self.last_seen[key],
                    }
                    for prefix in ("away_", "return_", "roam_"):
                        self.active[prefix + key] = False
        self.save()

    def pause(self):
        self.telemetry.clear()
        self.last_counts = None
        self.baseline = False
        self.absences.clear()
        self.present.clear()
        self.previous = {}
        self.health.update(
            nodes_status="paused",
            clients_status="paused",
            nodes_ms=None,
            clients_ms=None,
        )
        self.triggered.clear()
        self.active = {
            k: v
            for k, v in self.active.items()
            if k in ("data_80", "data_95", "sim_problem")
        }
        self.clear_router()

    def invalidate(self):
        self.telemetry.clear()
        self.last_counts = None
        self.baseline = False
        self.absences.clear()
        self.present.clear()
        self.previous = {}
        self.stale = True
        self.clear_router()
        self.active.clear()
        self.triggered.clear()

    def clear_router(self):
        """Remove context-bound data after a pause, outage, or manual change."""
        self.checked = 0
        self.cache = {}
        self._sampled = {}
        self._firmware = {}
        self._firmware_checked = 0
        self._router_meta = {}

    def router_due(self, now):
        age = now - self.checked
        return not self.checked or age < 0 or age >= ROUTER_INTERVAL - ROUTER_JITTER

    def _router_data(self, data, now):
        """Separate the next GET deadline from the lifetime of prior readings.

        Remember the age of each diagnostic, so a partial response can never
        keep another field alive indefinitely. A security-sensitive access
        list must never outlive a failed read.
        """
        attempted = "router" in data
        result = data.pop("router", None) or {}
        if self.entry.options.get("pause_mesh"):
            self.clear_router()
            data["router_state"] = "paused"
            return
        if now < self.checked:
            self.clear_router()
        period = max(
            ROUTER_INTERVAL, self.entry.data.get("poll_seconds", ROUTER_INTERVAL)
        )
        # A previous optional GET can fail before the firmware phase.
        # The negotiated capabilities are already known even in that case.
        components = data.get("components")
        revoked = None
        if self._firmware and isinstance(components, dict):
            _, revoked = router.firmware_query(components)
        if revoked or (
            self._firmware_checked and now - self._firmware_checked > 2 * period + 60
        ):
            self._firmware.clear()
            self._firmware_checked = 0
            # A fresh observation after expiry starts a new alert baseline.
            self._prior.pop("update_available", None)
            if revoked:
                self._router_meta["_firmware_status"] = revoked
                self._router_meta.pop("_firmware_code", None)
        # A transport fault can prevent the optional router phase altogether.
        sample = {
            k: v
            for k, v in result.items()
            if v is not None
            and k
            not in (
                *FIRMWARE_VALUES,
                "_firmware_status",
                "_firmware_code",
                "router_errors",
                "_transport_interrupted",
            )
        }
        outcome = result.get("_firmware_status")
        failed = (
            not result
            or bool(result.get("router_errors"))
            or result.get("_transport_interrupted")
            or outcome
            in (
                "timeout",
                "connection_error",
                "invalid_response",
                "router_error",
                "incomplete",
                "skipped",
            )
        )
        confirmed_fw = type(result.get("update_available")) is bool
        if attempted:
            self.checked = now
            self._router_meta = {
                k: result[k]
                for k in ("_firmware_status", "_firmware_code", "router_errors")
                if k in result
            }
            if confirmed_fw:
                self._firmware = {
                    k: result[k] for k in FIRMWARE_VALUES if result.get(k) is not None
                }
                self._firmware_checked = now
            elif outcome in (
                "locked",
                "unsupported_version",
                "unknown_version",
                "not_advertised",
            ) or (outcome is None and not failed):
                self._firmware.clear()
                self._firmware_checked = 0
            if not failed:
                self.cache.clear()
                self._sampled.clear()
            self.cache.update(sample)
            self._sampled.update(dict.fromkeys(sample, now))
        # Expire only old values, never drop a whole prior snapshot because
        # a poll crossed the refresh boundary while awaiting a client list.
        for key in list(self.cache):
            age = now - self._sampled[key]
            if (
                age > period + 60
                or age < 0
                or (
                    key == "_blocked_ids"
                    and (
                        age >= ROUTER_INTERVAL
                        or (attempted and key not in sample)
                        or data.get("mesh", {}).get("transport_interrupted")
                    )
                )
            ):
                del self.cache[key]
                self._sampled.pop(key)
        held = [k for k in self.cache if k not in sample and not k.startswith("_")]
        data.update(self.cache)
        data.update(self._router_meta)
        if self.checked:
            data["router_checked"] = self.checked
        if self._firmware:
            data.update(self._firmware)
            data["firmware_checked"] = self._firmware_checked
            data["firmware_cached"] = not confirmed_fw
        if held:
            data["router_cached_fields"] = sorted(held)
        if not attempted:
            state = (
                "cached"
                if self.cache or self._firmware
                else ("stale" if self.checked else "unavailable")
            )
        elif failed or held or data.get("firmware_cached"):
            state = "partial" if self.cache or self._firmware else "unavailable"
        else:
            state = "fresh" if self.cache or self._firmware else "unavailable"
        data["router_state"] = state

    def event(self, kind, key, now, **details):
        item = {
            "entry_id": self.entry.entry_id,
            "event": kind,
            "client_id": key,
            "timestamp": now,
            **details,
        }
        self.co.hass.bus.async_fire(f"{DOMAIN}_client_event", item)
        self.events.insert(0, item)
        del self.events[50:]

    def _clients(self, data, mesh, now):
        watch = self.entry.options.get("watch", {})
        rows = {r["id"]: r for r in mesh.get("clients", ())}
        complete = (
            mesh.get("clients_status") == "ok"
            and data.get("coverage_gap") in (None, 0)
            and (
                data.get("reported_clients") is None
                or len(rows) == data["reported_clients"]
            )
        )
        lost = self.online_ids - rows.keys()
        if (
            complete
            and self.baseline
            and len(lost) >= 2
            and len(lost) * 2 >= len(self.online_ids)
            and len(rows) < len(self.online_ids)
        ):
            self.bulk_loss = True
            data["client_health"] = "bulk_change"
            complete = False
        else:
            self.bulk_loss = False
            data["client_health"] = (
                "ok"
                if complete
                else ("paused" if mesh.get("source") == "paused" else "incomplete")
            )
        if not complete:
            self.baseline = False
            self.absences.clear()
            self.present.clear()
            data["watched"] = {}
            return
        # Cache only a timestamped total, never reuse stale rows as live
        # trackers, comparable counts, access targets or event sources.
        self.last_counts = {"time": now, "total": len(rows)}
        self.online_ids = set(rows)
        delay = self.entry.options.get("offline_delay", 180)
        known = set(self.seen)
        # One join alert per poll, never one billable message per discovered client.
        new = rows.keys() - known if self.baseline else set()
        if new:
            self.triggered.add("new_client")
            for key in sorted(new):
                self.event("first_seen", key, now)
        self.new_clients = frozenset(new)
        self.active["new_client"] = bool(new)
        self.seen.update(dict.fromkeys(rows))
        if len(self.seen) > 4096:
            self.seen = dict.fromkeys(list(self.seen)[-4096:])
        self.present = {k: v for k, v in self.present.items() if k in watch}
        self.absences = {k: v for k, v in self.absences.items() if k in watch}
        data["watched"] = {}
        for key in watch:
            row = rows.get(key)
            old = self.present.get(key)
            online = None
            if row:
                online = True
                self.absences.pop(key, None)
                self.last_seen[key] = now
                if old is False:
                    self.event("connected", key, now)
                    self.triggered.add("return_" + key)
                elif isinstance(old, dict):
                    a, b = old.get("node_id"), row.get("node_id")
                    if a and b and a != b:
                        self.event("roamed", key, now, previous_node=a, node=b)
                        self.triggered.add("roam_" + key)
                self.present[key] = row
            elif old is False:
                online = False
            elif old:
                start, count = self.absences.get(key, (now, 0))
                self.absences[key] = (start, count + 1)
                if count >= 1 and now - start >= delay:
                    online = False
                    self.present[key] = False
                    self.event("disconnected", key, now)
                    self.triggered.add("away_" + key)
                # Until confirmed, presence is unknown. Don't replay stale traffic.
            data["watched"][key] = {
                **(row or {}),
                "online": online,
                "last_seen": self.last_seen.get(key),
            }
            self.active["away_" + key] = None if online is None else not online
            self.active["return_" + key] = (
                ("return_" + key in self.triggered) if online is not None else None
            )
            self.active["roam_" + key] = (
                ("roam_" + key in self.triggered) if online is not None else None
            )
        self.baseline = True
        if new or watch or set(self.seen) != known:
            self.save()

    def _conditions(self, data, mesh):
        previous = self.previous
        for key in (
            "wired_lost",
            "backup_failed",
            "failover_active",
            "guest_open",
            "update_available",
        ):
            self.active[key] = data.get(key)
        sim = data.get("sim_status")
        self.active["sim_problem"] = (
            sim in ("no_sim", "pin_lock", "puk_lock", "blocked")
            if sim not in (None, "unknown")
            else None
        )
        self.active["wired_restored"] = bool(
            data.get("uplink_event") == "recovery"
            or (previous.get("wired_lost") is True and data.get("wired_lost") is False)
        )
        if self.active["wired_restored"]:
            self.triggered.add("wired_restored")
        for resource in ("cpu", "memory"):
            val = data.get(resource)
            self.active["high_" + resource] = val >= 90 if val is not None else None
        cycle = data.get("billing_cycle_start")
        used = data.get("data_usage")
        if cycle and used is not None:
            # A change in the configured day or a transient drop alone is insufficient.
            if (
                self.limits.get("cycle")
                and cycle > self.limits["cycle"]
                and self.limits.get("day") == data.get("billing_day")
                and used < self.limits.get("usage", 0)
            ):
                self.limits.clear()
            if not self.limits.get("cycle") or self.limits.get("day") != data.get(
                "billing_day"
            ):
                self.limits.update(cycle=cycle, day=data["billing_day"])
            if self.limits.get("cycle") == cycle:
                self.limits["usage"] = used
                self.save()
        percent = data.get("data_used_percent")
        for level in (80, 95):
            key = f"data_{level}"
            on = percent >= level if percent is not None else None
            self.active[key] = on
            if on and not self.limits.get(key):
                self.limits[key] = True
                self.save()
                if (
                    previous.get("data_used_percent") is not None
                    and previous["data_used_percent"] < level
                ):
                    self.triggered.add(key)
        before = {r["id"]: r for r in previous.get("mesh", {}).get("nodes", ())}
        if mesh.get("nodes_status") == "ok":
            for n in mesh.get("nodes", ()):
                key = n["id"]
                state = n.get("online")
                self.active["node_" + key] = None if state is None else not state
                if state is False and before.get(key, {}).get("online") is True:
                    self.triggered.add("node_" + key)
                if not n.get("master"):
                    changed = (
                        state is True
                        and n.get("wired") is False
                        and before.get(key, {}).get("wired") is True
                    )
                    self.active["backhaul_" + key] = changed
                    if changed:
                        self.triggered.add("backhaul_" + key)
        for k in (
            "wired_lost",
            "failover_active",
            "backup_failed",
            "guest_open",
            "update_available",
            "high_cpu",
            "high_memory",
            "sim_problem",
        ):
            if (k == "update_available" and data.get("firmware_cached")) or (
                k == "guest_open" and k in data.get("router_cached_fields", ())
            ):
                continue
            if self.active.get(k) is True and self._prior.get(k) is False:
                self.triggered.add(k)

    def accept(self, data, now):
        # A long gap or wall-clock rollback starts a new baseline.
        elapsed = now - self.previous.get("_observed", now)
        if (
            self.stale
            or not 0 <= elapsed <= 2 * self.entry.data.get("poll_seconds", 300) + 30
        ):
            self.invalidate()
        data["_observed"] = now
        self.stale = False
        self.triggered = set()
        self._prior = self.active
        self.active = {}
        if self.entry.options.get("pause_mesh"):
            data["mesh"] = {"source": "paused"}
            data.pop("router", None)
        mesh = data.get("mesh", {})
        for name in ("resources", "resource_stats"):
            if mesh.get(name + "_status") == "router_error":
                self.resource_rejections[name] = {
                    "code": mesh.get(name + "_code"),
                    "checked": now,
                }
        self._router_data(data, now)
        for name in POLL_GROUPS:
            status = mesh.get(
                name + "_status",
                "paused" if mesh.get("source") == "paused" else "unavailable",
            )
            self.health[name + "_status"] = status
            self.health[name + "_ms"] = mesh.get(name + "_ms")
            self.health.setdefault(name + "_timeouts", 0)
            if status == "ok":
                self.health[name + "_success"] = now
            elif status != "paused":
                self.health[name + "_error"] = status
                if status == "timeout":
                    self.health[name + "_timeouts"] += 1
        data.update(self.health)
        data["mesh_source"] = (
            "paused"
            if mesh.get("source") == "paused"
            else "standalone"
            if "ok" in (data["nodes_status"], data["clients_status"])
            else "unavailable"
        )
        data.update({k: mesh.get("counts", {}).get(k) for k in COUNTS})
        compare = mesh.get("speed_comparison") or {}
        for label in ("rows", "matched", "missing", "extra"):
            data["client_speed_" + label] = compare.get(label)
        for key in ("cpu", "memory", "down", "up"):
            data[key] = mesh.get(key)
        data.update(self.meta)
        data["node_rows"] = {row["id"]: row for row in mesh.get("nodes", [])}
        cellular.track_uplink(data, self.previous, now)
        cellular.allowance(data)
        cellular.billing(data, dt_util.now().date())
        self._clients(data, mesh, now)
        self._conditions(data, mesh)
        self.telemetry.accept(data, self.entry, now)
        self.previous = data
