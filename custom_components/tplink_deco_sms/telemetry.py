"""Short-lived display values, kept separate from all live mesh measurements."""

from __future__ import annotations

from collections import defaultdict
from math import isfinite
from typing import NamedTuple

from .const import CONF_INTERVAL, DEFAULT_INTERVAL

_RESOURCES = ("cpu", "memory")
_TRAFFIC = ("down", "up")
_AVERAGES = ("cpu_average", "memory_average")
FIELDS = frozenset((*_RESOURCES, *_TRAFFIC, *_AVERAGES))
_REJECTED = {
    "auth_failed",
    "certificate_changed",
    "address_changed",
    "unsupported",
    "paused",
}


class Sample(NamedTuple):
    value: int | float
    observed: int
    expires: int


class Telemetry:
    """Retain only numeric fields for devices still present in a trusted snapshot."""

    def __init__(self):
        self.clear()

    def clear(self):
        self._master = None
        self._last = {}
        self._members = {}
        self.held = {}

    @property
    def averages(self):
        return {
            key: sample.value
            for key in _RESOURCES
            if (sample := self._last.get((("gateway", None), key + "_average")))
        }

    def _smooth(self, data, now):
        # A previous average is valid only for this master and within its own
        # lifetime. A missing measurement must not extend another field's TTL.
        for key in _RESOURCES:
            value = data.get(key)
            if value is None:
                continue
            name = key + "_average"
            previous = self._last.get((("gateway", None), name))
            if previous and previous.observed <= now < previous.expires:
                value = (previous.value * 2 + value) / 3
            data[name] = round(value, 2)

    def accept(self, data, entry, now):
        mesh = data.get("mesh", {})
        nodes = data.get("node_rows", {})
        web = data.get("web", {})
        masters = [key for key, row in nodes.items() if row.get("master")]
        if (
            entry.options.get("pause_mesh")
            or mesh.get("transport_interrupted")
            or mesh.get("nodes_status") != "ok"
            or len(masters) != 1
            or nodes[masters[0]].get("online") is False
            or web.get("status") in _REJECTED
        ):
            self.clear()
            self._smooth(data, now)
            return
        if self._master != masters[0]:
            self.clear()
            self._master = masters[0]

        self._smooth(data, now)
        ttl = 2 * entry.data.get(CONF_INTERVAL, DEFAULT_INTERVAL) + 120
        previous, self._last = self._last, {}
        old_members, self._members = self._members, {}
        self.held = {}

        def update(group, ident, row, fields, members=None):
            # A total is comparable only while the same devices contribute.
            scope = (group, ident)
            if members is not None:
                self._members[scope] = members
            for key in fields:
                value = row.get(key)
                if type(value) in (float, int) and isfinite(value) and value >= 0:
                    sample = Sample(value, now, now + ttl)
                else:
                    sample = previous.get((scope, key))
                    if (
                        sample is None
                        or not sample.observed <= now < sample.expires
                        or (members is not None and members != old_members.get(scope))
                    ):
                        continue
                    self.held.setdefault(scope, {})[key] = sample
                self._last[scope, key] = sample

        update("gateway", None, data, (*_RESOURCES, *_AVERAGES))
        complete = data.get("client_health") == "ok"
        attached = defaultdict(set)
        if complete:
            clients = mesh.get("clients", ())
            for row in clients:
                attached[row.get("node_id")].add(row["id"])
                update("client", row["id"], row, _TRAFFIC)
            update("gateway", None, data, _TRAFFIC, {r["id"] for r in clients})
        for ident, row in nodes.items():
            if row.get("online") is not True:
                continue
            if ident == entry.options.get("satellite_id") and web.get("satellites") in (
                *_REJECTED,
                "unavailable",
                "off",
            ):
                continue
            update("node", ident, row, _RESOURCES)
            if complete:
                update("node", ident, row, _TRAFFIC, attached[ident])

    @property
    def deadline(self):
        return min(
            (s.expires for row in self.held.values() for s in row.values()),
            default=None,
        )

    def expire(self, now):
        """Drop expired references even if the next poll is still in progress."""
        for scope, row in list(self.held.items()):
            for key, sample in list(row.items()):
                if not sample.observed <= now < sample.expires:
                    del row[key]
                    self._last.pop((scope, key), None)
            if not row:
                del self.held[scope]

    def overlay(self, group, ident, row):
        fields = self.held.get((group, ident))
        if not fields:
            return row
        return {
            **row,
            **{k: s.value for k, s in fields.items()},
            "cached": {k: s.observed for k, s in fields.items()},
        }

    def counts(self):
        return {
            "cached_clients": sum(group == "client" for group, _ in self.held),
            "cached_nodes": sum(group == "node" for group, _ in self.held),
            "gateway_fields": sorted(self.held.get(("gateway", None), {})),
            "next_expiry": self.deadline,
        }
