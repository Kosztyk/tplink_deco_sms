"""One private snapshot of the local TMP mesh, independent of HA trackers.

Read shapes follow Deco Android 3.8.145 DeviceListResult, ClientListResult and
their resource and speed beans. Opcode reference: mthsg/pydeco, opcodes.py.
The published snapshot excludes raw identities and addresses. Separate private
outputs support pinned satellite reads and the admin-only node address view.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from time import monotonic

import paramiko

from . import _transport as tmp
from . import api

_MAC = re.compile(r"[a-fA-F0-9]{2}([:-]?)[a-fA-F0-9]{2}(?:\1[a-fA-F0-9]{2}){4}")
_ADDRESS = re.compile(
    r"(?:[a-f0-9]{2}[:_ -]){5}[a-f0-9]{2}|[a-f0-9]{12,}|"
    r"(?:\d{1,3}[._]){3}\d{1,3}|(?:[0-9a-f]{0,4}:){2}|://|@|\+?\d{10,}",
    re.IGNORECASE,
)
_BANDS = {
    "band2_4": "2.4 GHz",
    "band5": "5 GHz",
    "band6": "6 GHz",
    "wired": "Ethernet",
    "plc": "PLC",
    "bluetooth": "Bluetooth",
    "zigbee": "Zigbee",
}
_ALIASES = {
    "band2": "band2_4",
    "band5_1": "band5",
    "band5_2": "band5",
    "band6_1": "band6",
    "band6_2": "band6",
    "ethernet": "wired",
}
_NETWORKS = ("main", "guest", "iot")
_COUNTS = (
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
_WAN = (
    "ewan",
    "lte_backup",
    "nr_backup",
    "re_lte_backup",
    "re_nr_backup",
    "hotspot_backup",
)
_BACKUP = (
    "well",
    "unplugged",
    "fixed_wan_port_unplugged",
    "lte_backup_online",
    "5g_backup_online",
    "re_lte_backup_online",
    "re_nr_backup_online",
)


def _digest(kind, value):
    return hashlib.sha256(f"{kind}:{value}".encode("ascii")).hexdigest()[:24]


def client_id(mac):
    """Stable local lookup key across polls and MAC display formats."""
    if not isinstance(mac, str) or not _MAC.fullmatch(mac):
        return None
    address = mac.replace("-", "").replace(":", "").lower()
    if address in ("000000000000", "ffffffffffff"):
        return None
    return _digest("client", address)


def _node_id(raw):
    return raw if isinstance(raw, str) and tmp.NODE_ID.fullmatch(raw) else None


def _text(raw, *, encoded=False):
    if not isinstance(raw, str):
        return None
    if encoded:
        try:
            raw = api._text(raw)
        except api.ProtocolError:
            return None
    if len(raw) > 100 or not raw.isprintable() or _ADDRESS.search(raw):
        return None
    return raw.strip() or None


def _number(raw, minimum=0, maximum=2**31 - 1):
    if isinstance(raw, str) and re.fullmatch(r"-?\d{1,18}(?:\.\d{1,8})?", raw):
        raw = float(raw)
    if type(raw) in (float, int) and minimum <= raw <= maximum and math.isfinite(raw):
        return raw
    return None


def _bool(raw):
    return raw if type(raw) is bool else None


def _status(raw, yes, no):
    return True if raw == yes else False if raw == no else _bool(raw)


def _dict(raw):
    return raw if isinstance(raw, dict) else {}


def _links(raw):
    """Preserve MLO links without counting one client twice on the same band."""
    labels = raw if isinstance(raw, list) else [raw]
    links = []
    for label in labels:
        if not isinstance(label, str) or len(label) > 48:
            return []
        for band in label.lower().split("+"):
            band = _ALIASES.get(band, band)
            if band not in _BANDS:
                return []
            if band not in links:
                links.append(band)
    return links


def _link_label(links):
    return " + ".join(_BANDS[b] for b in links) or None


def _link_rate(row, direction):
    """Negotiated rates have their own units. Don't infer them from traffic."""
    key = f"{direction}_rate"
    value = _number(row.get(f"{key}_mbps"))
    if value is not None:
        return value
    value = _number(row.get(f"{key}_kbps"))
    if value is not None:
        return value / 1000
    value = _number(row.get(key))
    unit = row.get(f"{key}_unit", row.get("rate_unit"))
    if value is not None and isinstance(unit, str):
        if unit.lower() in ("mbps", "mbit/s"):
            return value
        if unit.lower() in ("kbps", "kbit/s"):
            return value / 1000
    return None


def _traffic(row, direction):
    # ClientDetailActivity uses FlowUnitUtils.m to display down/up_speed as
    # decimal kbit/s. The b7 panel and sensors expect decimal kilobytes/s.
    value = _number(row.get(f"{direction}_speed"))
    return value / 8 if value is not None else None


def _resources(row):
    cpu = _number(row.get("cpu_usage"), maximum=100)
    total = _number(row.get("memory_total"), maximum=2**53)
    used = _number(row.get("memory_usage"), maximum=2**53)
    memory = _number(row.get("memory_percent"), maximum=100)
    if total and used is not None and used <= total:
        memory = round(100 * used / total, 2)
    return {"cpu": cpu, "memory": memory}


def _resource_stats(row):
    """DeviceResourceAnalysisResult reports idle CPU and free memory."""
    idle = _number(row.get("cpu_idle_percentage"), maximum=100)
    total = _number(row.get("total_memory"), minimum=1, maximum=2**53)
    free = _number(row.get("free_memory"), maximum=2**53)
    return {
        "cpu": round(100 - idle, 2) if idle is not None else None,
        "memory": round(100 * (total - free) / total, 2)
        if total and free is not None and free <= total
        else None,
    }


def _node(row, key):
    links = _links(row.get("connection_type"))
    online = _status(
        row.get("group_status", row.get("online")), "connected", "disconnected"
    )
    # Absence of Ethernet alone doesn't prove a Wi-Fi switchover, e.g.
    # disconnected radios or PLC backhaul. Require an actual Wi-Fi link.
    wired = None
    if "wired" in links or (not links and row.get("is_wired") is True):
        wired = True
    elif (
        any(band.startswith("band") for band in links)
        and row.get("is_wired") is not True
    ):
        wired = False
    label = _text(row.get("custom_nickname"), encoded=True)
    nickname = _text(row.get("nickname"))
    if not label and nickname and nickname.lower() != "custom":
        label = nickname.replace("_", " ").capitalize()
    count = api._integer(row.get("client_count"), 4096)
    return {
        "id": _digest("node", key),
        "name": label or "Deco",
        "model": _text(row.get("device_model")),
        "firmware": _text(row.get("software_ver")),
        "hardware": _text(row.get("hardware_ver")),
        "master": row.get("role") == "master" or row.get("master") is True,
        "online": online,
        "internet": _status(row.get("inet_status"), "online", "offline"),
        # A future explicit route must not be interpreted as an old node
        # that omits its connection type and needs the wired fallback.
        "inet_connection_type": (
            api._label(row.get("inet_connection_type"), _WAN) or "unknown"
        )
        if "inet_connection_type" in row
        else None,
        "inet_error_msg": api._label(row.get("inet_error_msg"), _BACKUP),
        "parent": None,
        "wired": wired,
        "backhaul": _link_label(links) or ("Ethernet" if wired else None),
        "clients": count,
        "clients_source": "node_counts" if count is not None else None,
        "uptime": api._integer(row.get("runtime")),
        "tx_rate": _link_rate(row, "tx"),
        "rx_rate": _link_rate(row, "rx"),
        "down": _traffic(row, "down") if online is not False else None,
        "up": _traffic(row, "up") if online is not False else None,
        **_resources(row),
    }


def _client(row, identity, nodes):
    linked = _dict(row.get("linked_device_info"))
    if not linked:
        linked = row
    node = nodes.get(_node_id(linked.get("device_id")), {})
    links = _links(linked.get("connection_type"))
    preference = _dict(row.get("link_priority"))
    preferred_node = nodes.get(_node_id(preference.get("device_id")), {})
    limits = _dict(row.get("speed_limit"))
    signal = _number(linked.get("signal_dbm"), -130, -1)
    if signal is None and linked.get("signal_unit") == "dBm":
        strength = linked.get("signal_strength")
        if isinstance(strength, dict) and len(links) == 1:
            strength = strength.get(links[0])
        signal = _number(strength, -130, -1)
    down, up = _traffic(row, "down"), _traffic(row, "up")
    return {
        "id": identity,
        "name": _text(row.get("name"), encoded=True) or "Client",
        "node": node.get("name"),
        "node_id": node.get("id"),
        "network": api._label(row.get("interface"), _NETWORKS),
        "link": links[0] if len(links) == 1 else "+".join(links) or None,
        "links": links,
        "down": down,
        "up": up,
        "down_source": "client_list" if down is not None else None,
        "up_source": "client_list" if up is not None else None,
        "tx_rate": _link_rate(linked, "tx"),
        "rx_rate": _link_rate(linked, "rx"),
        "signal_dbm": signal,
        "isolation": _bool(row.get("enable_isolation")),
        "mesh": _bool(row.get("client_mesh")),
        "preferred_node": "Auto"
        if preference.get("device_auto") is True
        else preferred_node.get("name"),
        "preferred_band": "Auto"
        if preference.get("band_auto") is True
        else _link_label(_links(preference.get("band"))),
        "priority": _bool(row.get("enable_priority")),
        # ClientDetailActivity uses seconds for the countdown. -1 is Always.
        "priority_remaining": api._integer(row.get("remain_time"))
        if row.get("enable_priority") is True
        else None,
        "speed_limit": _bool(limits.get("enable")),
        # The app formats positive speeds as kbit/s and <=0 as Unlimited.
        "download_limit": _number(
            _dict(limits.get("download")).get("speed"), minimum=1
        ),
        "upload_limit": _number(_dict(limits.get("upload")).get("speed"), minimum=1),
    }


def _locked(components, *names):
    return any(
        name in components and _dict(components[name]).get("lock") != 0
        for name in names
    )


def _supported(components, *names):
    return any(api._readable(_dict(components.get(name))) for name in names)


def _rows(doc, field, limit):
    """Only complete lists can establish absence.

    TMP reassembles chunks with PT_PULL. Neither v1 list has an app cursor.
    Reject unexpected paging instead of synthesizing an undocumented next read.
    max_count is a capacity, not a row count.
    """
    raw = doc.get(field)
    if (
        not isinstance(raw, list)
        or len(raw) > limit
        or any(not isinstance(r, dict) for r in raw)
    ):
        return "invalid_response", []
    if (
        any(
            k in doc and api._integer(doc[k]) != len(raw)
            for k in ("sum", "total", "total_count", "total_num")
        )
        or any(
            doc.get(k) not in (None, False, 0)
            for k in ("more", "has_more", "start_index", "offset", "current_index")
        )
        or any(doc.get(k) is not None for k in ("next_id", "next_index", "next_cursor"))
    ):
        return "incomplete", []
    return "ok", raw


class _Reader:
    """Stop using the session after a fatal wire error. A rejected read is local."""

    def __init__(self, client, components, out):
        self.client = client
        self.components = components
        self.out = out
        self.broken = False

    def get(self, name, opcode, field, limit, features, ids=None):
        def status(value, rows=None):
            self.out[name + "_status"] = value
            return rows or []

        if self.broken or ids == []:
            return status("skipped")
        if _locked(self.components, *features):
            return status("locked")
        start = monotonic()
        try:
            if ids is None:
                doc = self.client.read(opcode)
            else:
                doc = self.client.read(
                    opcode, {"device_list": [{"device_id": key} for key in ids]}
                )
        except tmp.RouterError as exc:
            self.out[name + "_code"] = exc.code
            return status("router_error")
        except TimeoutError:
            self.broken = True
            return status("timeout")
        except tmp.BadFrame:
            self.broken = True
            return status("invalid_response")
        except (OSError, EOFError, tmp.ConnectionFailure, paramiko.SSHException):
            self.broken = True
            return status("connection_error")
        finally:
            self.out[name + "_ms"] = round((monotonic() - start) * 1000, 2)
        return status(*_rows(_dict(doc), field, limit))


def _count(clients):
    result = {"tracked_clients": len(clients)}
    if all(c["network"] for c in clients):
        for network in _NETWORKS:
            result[network + "_clients"] = sum(c["network"] == network for c in clients)
    if all(c["links"] for c in clients):
        for band in ("band2_4", "band5", "band6", "wired"):
            result[band + "_clients"] = sum(band in c["links"] for c in clients)
    return result


def _sum(rows, key):
    if rows and all(row[key] is not None for row in rows):
        return sum(row[key] for row in rows)
    return None


def _apply_speeds(rows, targets, get_id, out, group):
    updates = {}
    for row in rows:
        key = get_id(row)
        if key is None or key in updates:
            out[group + "_status"] = "invalid_response"
            return
        updates[key] = {d: _traffic(row, d) for d in ("up", "down")}
    for key in targets.keys() & updates.keys():
        if group == "node_speed" and targets[key]["online"] is False:
            continue
        for direction, value in updates[key].items():
            if value is not None:
                targets[key][direction] = value
                if group == "client_speed":
                    targets[key][direction + "_source"] = "speed_table"
    if group == "client_speed" and out[group + "_status"] == "ok":
        # 0x4014 is a second table, not a second presence list. It can omit
        # idle devices or include a client that left between the two reads.
        out["speed_comparison"] = {
            "rows": len(updates),
            "matched": len(targets.keys() & updates.keys()),
            "missing": len(targets.keys() - updates.keys()),
            "extra": len(updates.keys() - targets.keys()),
        }


def _traffic_summary(out, attached=None):
    """Count current measurements separately from matches in the speed table."""
    clients = out["clients"]
    if attached is None:
        attached = defaultdict(list)
        for client in clients:
            attached[client["node_id"]].append(client)
    coverage = {"clients": len(clients)}
    for direction in ("down", "up"):
        sources = Counter(c[direction + "_source"] for c in clients)
        coverage[direction] = len(clients) - sources[None]
        for source in ("client_list", "speed_table", "web"):
            coverage[f"{source}_{direction}"] = sources[source]
    both = sum(c["down"] is not None and c["up"] is not None for c in clients)
    partial = coverage["down"] + coverage["up"] - 2 * both
    coverage.update(both=both, partial=partial, missing=len(clients) - both - partial)
    out["traffic_coverage"] = coverage

    # Keep measured clients available across a count mismatch, but don't
    # publish partial sums. Backhaul can carry the same traffic twice.
    if out["counts"]["coverage_gap"] not in (None, 0):
        return
    unassigned = len(attached.get(None, ()))
    for node in out["nodes"]:
        if node["clients_source"] == "node_counts":
            # A client with no node ID can account for at most one open slot.
            slots = node["clients"] - len(attached[node["id"]])
            if not 0 <= slots <= unassigned:
                return
            unassigned -= slots
    for direction in ("down", "up"):
        total = _sum(clients, direction)
        out[direction] = total
        out[direction + "_source"] = "client_sum" if total is not None else None
        for node in out["nodes"]:
            if (
                node[direction] is None
                and "counts" in node
                and node["online"] is not False
            ):
                node[direction] = _sum(attached[node["id"]], direction)


def supplement_traffic(mesh, result):
    """Fill missing rates in this poll from a read-only LuCI client_list result.

    LuCI and TMP use kbit/s for up_speed and down_speed. Never copy a LuCI
    identity or use the second list as evidence for presence or absence.
    """
    if mesh.get("clients_status") != "ok" or not mesh.get("clients"):
        return "skipped"
    status, rows = _rows(_dict(result), "client_list", 4096)
    if status != "ok":
        return status
    targets = {c["id"]: c for c in mesh["clients"]}
    seen, changes = set(), []
    for row in rows:
        key = client_id(row.get("mac"))
        if key is None or key in seen:
            return "invalid_response"
        seen.add(key)
        if key not in targets or row.get("online") is not True:
            continue
        for direction in ("down", "up"):
            if targets[key][direction] is None:
                rate = _traffic(row, direction)
                if rate is not None:
                    changes.append((targets[key], direction, rate))
    if not changes:
        return "no_data"
    # Commit only after checking the whole table, including duplicate MACs.
    for target, direction, rate in changes:
        target[direction] = rate
        target[direction + "_source"] = "web"
    _traffic_summary(mesh)
    return "ok"


def _read_resources(reader, nodes, raw_nodes, skip_resources, skip_resource_stats):
    """Prefer the filtered resource GET and use a separate read for older X20s.

    DeviceResourceInfoResult uses per-node IDs. The independent, unfiltered
    DeviceResourceAnalysisListResult is read-only and needs no analytics changes.
    Never attribute a reading to a node by position or by inferred identity.
    """
    out, components = reader.out, reader.components
    features = ("device_resource", "device_resource_info")
    device = _dict(components.get("device"))
    advertised = _supported(components, *features)
    live = {k: v for k, v in nodes.items() if v["online"] is not False}
    master = next((k for k, n in live.items() if n["master"]), None)
    legacy = bool(
        master
        and api._readable(device)
        and device.get("version") == 5
        and re.fullmatch(
            r"(?:Deco )?X20(?:-4G)?(?:[ (].*)?",
            live[master]["model"] or "",
            re.IGNORECASE,
        )
    )
    sources = {
        field: "node_list"
        for field in ("cpu", "memory")
        if master and live[master][field] is not None
    }

    def apply(rows, group, allowed, parse, source):
        if out[group + "_status"] != "ok":
            return
        ids = [_node_id(r.get("device_id")) for r in rows]
        if None in ids or len(ids) != len(set(ids)) or not set(ids) <= allowed:
            out[group + "_status"] = "invalid_response"
            return
        valid = 0
        for key, row in zip(ids, rows, strict=True):
            if key not in live:
                continue
            for field, value in parse(row).items():
                if value is None:
                    continue
                valid += 1
                if group == "resource_stats" and live[key][field] is not None:
                    continue
                live[key][field] = value
                if key == master:
                    sources[field] = source
        if not valid:
            out[group + "_status"] = "no_data"

    ids = [
        key
        for key in live
        if raw_nodes[key].get("resource_support") is True
        or (
            raw_nodes[key].get("resource_support") is None
            and (advertised or (legacy and key == master and len(sources) < 2))
        )
    ]
    if skip_resources:
        out["resources_status"] = "suppressed"
    else:
        rows = reader.get(
            "resources", tmp.OP_RESOURCES, "device_list", 64, features, ids
        )
        apply(rows, "resources", set(ids), _resources, "resource_info")
    out["resource_stats_status"] = "skipped"
    if legacy and len(sources) < 2 and not reader.broken:
        if skip_resource_stats:
            out["resource_stats_status"] = "suppressed"
        else:
            # The separate 0x431A GET returns aggregate CPU/RAM by device.
            rows = reader.get(
                "resource_stats",
                tmp.OP_RESOURCE_STATS,
                "device_resource_list",
                64,
                (*features, "ga"),
            )
            apply(
                rows, "resource_stats", nodes.keys(), _resource_stats, "resource_stats"
            )
    kinds = set(sources.values())
    out["resources_source"] = "mixed" if len(kinds) > 1 else next(iter(kinds), None)


def _satellite_hosts(nodes, raw_nodes):
    """Map opaque node IDs to unique LAN addresses from this TMP list only."""
    # TMPDeviceBaseBean uses ip and EnumDeviceRole serializes master/slave.
    # A missing or unfamiliar role is never evidence that a node is a satellite.
    addresses = {}
    for key, row in raw_nodes.items():
        try:
            addresses[key] = api.validate_host(row.get("ip"))
        except ValueError:
            continue
    counts = Counter(addresses.values())
    identities = Counter(key.casefold() for key in nodes)

    def eligible(key, role):
        row = raw_nodes[key]
        is_master = role == "master"
        return (
            row.get("role") == role
            and row.get("master", is_master) is is_master
            and nodes[key]["online"] is True
            and row.get("online", True) is True
            and identities[key.casefold()] == 1
            and key in addresses
            and counts[addresses[key]] == 1
            and row.get("device_ip", addresses[key]) == addresses[key]
        )

    master = next((key for key, node in nodes.items() if node["master"]), None)
    if master is None or not eligible(master, "master"):
        return {}
    return {
        node["id"]: addresses[key]
        for key, node in nodes.items()
        if eligible(key, "slave")
    }


def _node_addresses(nodes, raw_nodes):
    """Only direct node MACs from this authenticated list, never inferred addresses."""
    addresses = {}
    identities = Counter(key.casefold() for key in nodes)
    for key, row in raw_nodes.items():
        values = set()
        for field in ("mac", "device_mac"):
            if field not in row:
                continue
            raw = row[field]
            if not isinstance(raw, str) or not _MAC.fullmatch(raw):
                values.add(None)
                continue
            compact = raw.replace("-", "").replace(":", "").upper()
            if compact == "000000000000" or int(compact[:2], 16) & 1:
                values.add(None)
                continue
            values.add(":".join(compact[i : i + 2] for i in range(0, 12, 2)))
        addresses[key] = values
    counts = Counter(value for values in addresses.values() for value in values)
    return {
        nodes[key]["id"]: value
        for key, values in addresses.items()
        if len(values) == 1 and identities[key.casefold()] == 1
        for value in values
        if value and counts[value] == 1
    }


def read(
    client,
    components,
    *,
    skip_resources=False,
    skip_resource_stats=False,
    satellite_targets=None,
    node_addresses=None,
):
    """Read mesh and clients in the existing authenticated mobile session."""
    if satellite_targets is not None:
        satellite_targets.clear()
    if node_addresses is not None:
        node_addresses.clear()
    counts = dict.fromkeys(_COUNTS)
    out = {
        "available": False,
        "source": "standalone",
        "polling": True,
        "nodes": [],
        "clients": [],
        "ssids": {},
        "main_wifi": None,
        "guest_wifi": None,
        "iot_wifi": None,
        "cpu": None,
        "memory": None,
        "up": None,
        "down": None,
        "up_source": None,
        "down_source": None,
        "reported": None,
        "reported_source": "unavailable",
        "counts": counts,
        "nodes_ms": None,
        "clients_ms": None,
    }
    reader = _Reader(client, components, out)
    devices = reader.get(
        "nodes", tmp.OP_NODES, "device_list", 64, ("device", "device_list")
    )
    nodes, raw_nodes = {}, {}
    for row in devices:
        key = _node_id(row.get("device_id"))
        if not key or key in nodes:
            out["nodes_status"] = "invalid_response"
            break
        nodes[key] = _node(row, key)
        raw_nodes[key] = row
    if out["nodes_status"] == "ok" and (
        not nodes or sum(r["master"] for r in nodes.values()) > 1
    ):
        out["nodes_status"] = "invalid_response"
    if out["nodes_status"] != "ok":
        nodes.clear()
        raw_nodes.clear()
    else:
        for key, node in nodes.items():
            parent = _node_id(raw_nodes[key].get("parent_device_id"))
            if parent != key and parent in nodes:
                node["parent"] = nodes[parent]["name"]
        counts["node_count"] = len(nodes)
        counts["online_nodes"] = _sum(nodes.values(), "online")
        counts["reported_clients"] = _sum(nodes.values(), "clients")
        if counts["reported_clients"] is not None:
            out["reported_source"] = "node_counts"
        out["nodes"] = sorted(
            nodes.values(), key=lambda n: (not n["master"], n["name"].casefold())
        )

    records = reader.get(
        "clients", tmp.OP_CLIENTS, "client_list", 4096, ("client", "client_list")
    )
    clients, seen = {}, set()
    attached = defaultdict(list)
    for row in records:
        key = client_id(row.get("mac"))
        if not key or key in seen or _bool(row.get("online")) is None:
            out["clients_status"] = "incomplete"
            clients.clear()
            break
        seen.add(key)
        if row["online"]:
            clients[key] = _client(row, key, nodes)
    if out["clients_status"] == "ok":
        out["clients"] = sorted(clients.values(), key=lambda c: c["name"].casefold())
        counts.update(_count(out["clients"]))
        if counts["reported_clients"] is not None:
            gap = counts["reported_clients"] - len(clients)
            counts["coverage_gap"] = gap
            out["coverage"] = {"gap": gap, "nodes": [], "links": {}, "networks": {}}
        for client_row in clients.values():
            attached[client_row["node_id"]].append(client_row)
        if None not in attached:
            for node in out["nodes"]:
                local = attached[node["id"]]
                if node["clients"] is None:
                    node["clients"] = len(local)
                    node["clients_source"] = "client_list"
                elif "coverage" in out:
                    out["coverage"]["nodes"].append(
                        {
                            "name": node["name"],
                            "reported": node["clients"],
                            "tracked": len(local),
                        }
                    )
                node["counts"] = _count(local)

    # Never infer a disconnected mesh from failure of an optional resource read.
    _read_resources(reader, nodes, raw_nodes, skip_resources, skip_resource_stats)
    ids = [
        k
        for k, row in raw_nodes.items()
        if nodes[k]["online"] is not False
        and (
            row.get("speed_get_support") is True
            or (
                row.get("speed_get_support") is None
                and _supported(components, "device_list_speed")
            )
        )
    ]
    speeds = reader.get(
        "node_speed",
        tmp.OP_NODE_SPEED,
        "device_list_speed",
        64,
        ("device_list_speed",),
        ids,
    )
    _apply_speeds(
        speeds, nodes, lambda r: _node_id(r.get("device_id")), out, "node_speed"
    )
    if clients:
        speeds = reader.get(
            "client_speed",
            tmp.OP_CLIENT_SPEED,
            "client_list_speed",
            4096,
            ("client_speed", "client_list_speed"),
        )
        _apply_speeds(
            speeds, clients, lambda r: client_id(r.get("mac")), out, "client_speed"
        )
    if out["clients_status"] == "ok":
        _traffic_summary(out, attached)
    for node in out["nodes"]:
        if node["master"]:
            out.update(cpu=node["cpu"], memory=node["memory"])
    out["reported"] = counts["reported_clients"]
    out["transport_interrupted"] = reader.broken
    out["available"] = out["nodes_status"] == "ok" or out["clients_status"] == "ok"
    if out["nodes_status"] == "ok" and not reader.broken:
        if satellite_targets is not None:
            satellite_targets.update(_satellite_hosts(nodes, raw_nodes))
        if node_addresses is not None:
            node_addresses.update(_node_addresses(nodes, raw_nodes))
    return out
