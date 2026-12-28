"""One session per gateway at a time. Never store an inbox in HA state."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from time import monotonic, time

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, Unauthorized
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import api, mesh, web
from .const import CONF_INTERVAL, CONF_KEY, DEFAULT_INTERVAL, DEFAULT_PORT, DOMAIN, NAME

_INBOX_TIMEOUT = 50
_CLIENT_RECHECK_SECONDS = 30


async def direct_admin(hass, context):
    """Resolve the current administrator from a direct user action."""
    if not context or not context.user_id or context.parent_id is not None:
        raise Unauthorized(context=context)
    user = await hass.auth.async_get_user(context.user_id)
    if not user or not user.is_active or not user.is_admin:
        raise Unauthorized(context=context)
    return user


@dataclass(frozen=True, slots=True)
class AdminGuard:
    """Pair a synchronous gateway precondition with a direct admin context."""

    context: Context
    check: Callable[[], None]

    def __call__(self):
        self.check()


async def run_local(hass, host, fn, *args, guard=None):
    """Serialize polls, setup and actions, including a canceled caller's outstanding I/O."""
    locks = hass.data.setdefault(DOMAIN, {}).setdefault("locks", {})
    lock = locks.setdefault(host, asyncio.Lock())
    await lock.acquire()
    try:
        if isinstance(guard, AdminGuard):
            # Removing a user need not change flags on an old User object.
            # Re-read the HA store, then check options and target freshness.
            await direct_admin(hass, guard.context)
        if guard is not None:
            guard()
        job = hass.async_add_executor_job(fn, *args)
    except BaseException:
        lock.release()
        raise

    def finished(future):
        lock.release()
        # An inbox timeout or unload may have detached the awaiting task.
        if not future.cancelled():
            future.exception()

    job.add_done_callback(finished)
    return await asyncio.shield(job)


def remember_snapshot(hass, config, data):
    """Hand the first sanitized snapshot to the coordinator, without a second login."""
    page = data.pop("inbox", None)
    if page is not None:
        if type(page.get("sum")) is int:
            data["inbox_total"] = page["sum"]
        data["_baseline"] = [(m["id"], m["time"]) for m in page["messages"]]
    pool = hass.data.setdefault(DOMAIN, {})
    key = (config[CONF_HOST], config.get(CONF_PORT, DEFAULT_PORT), config[CONF_KEY])
    record = (monotonic(), data)
    pool[key] = record

    def expire():
        if pool.get(key) is record:
            pool.pop(key, None)

    hass.loop.call_later(30, expire)


class DecoCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            logging.getLogger(__name__),
            name=NAME,
            config_entry=entry,
            update_interval=timedelta(
                seconds=entry.data.get(CONF_INTERVAL, DEFAULT_INTERVAL)
            ),
            always_update=False,
        )
        self.monitor = mesh.Monitor(self)
        self.web = web.Reader()
        self.satellite = web.Reader()
        self._satellite_targets = {}
        self._satellite_observed = 0
        self._pending_addresses = None
        self._node_addresses = {}
        self._address_deadline = 0
        self._cancel_addresses = None
        self.seen = deque(maxlen=256)
        self.anchor = None
        self._backup_wan = True
        self.wan_supplement = {}
        self.client_retry_at = None
        self._cancel_expiry = None
        self._cancel_retry = None
        self._client_timeout_streak = 0
        self.client_rechecks = 0
        self.initialized = False
        self.last_send = None
        self._latest_id = None
        self.closing = False
        self._inbox_seconds = 0
        self._cancel_inbox = None
        self._inbox_task = None
        self._inbox_auth_failed = False

    async def async_shutdown(self) -> None:
        """Also retire the inbox timer when platform setup fails before unload."""
        self.closing = True
        self.clear_telemetry()
        self.web.cancel()
        self.satellite.cancel()
        self._satellite_targets.clear()
        self.clear_node_addresses()
        self.cancel_client_retry()
        self.setup_inbox_timer()
        await super().async_shutdown()

    @callback
    def clear_node_addresses(self):
        """Invalidate the last display and discard any worker still in flight."""
        self._pending_addresses = None
        self._node_addresses.clear()
        self._address_deadline = 0
        if self._cancel_addresses is not None:
            self._cancel_addresses()
            self._cancel_addresses = None

    @callback
    def node_addresses(self):
        """Only for the administrator's explicit request. Never refresh the router."""
        if self._node_addresses and (
            self.closing
            or self.hass.is_stopping
            or not self.last_update_success
            or self.monitor.stale
            or self.config_entry.options.get("pause_mesh")
            or (self.data or {}).get("nodes_status") != "ok"
            or monotonic() >= self._address_deadline
        ):
            self.clear_node_addresses()
        return dict(self._node_addresses)

    @callback
    def _remember_addresses(self, addresses, snapshot):
        if (
            not addresses
            or self.hass.is_stopping
            or self.config_entry.options.get("pause_mesh")
            or snapshot.get("nodes_status") != "ok"
            or snapshot["mesh"].get("transport_interrupted")
        ):
            return
        current = snapshot["node_rows"]
        self._node_addresses = {k: v for k, v in addresses.items() if k in current}
        if not self._node_addresses:
            return
        ttl = self.config_entry.data.get(CONF_INTERVAL, DEFAULT_INTERVAL) + 60
        self._address_deadline = monotonic() + ttl

        @callback
        def expire(_now):
            if self._cancel_addresses is cancel:
                self._cancel_addresses = None
                self.clear_node_addresses()

        cancel = async_call_later(self.hass, ttl, expire)
        self._cancel_addresses = cancel

    @callback
    def clear_telemetry(self):
        self.monitor.telemetry.clear()
        self._plan_expiry()

    @callback
    def _plan_expiry(self):
        """Remove cached sensor values on time without starting another poll."""
        if self._cancel_expiry is not None:
            self._cancel_expiry()
            self._cancel_expiry = None
        cache = self.monitor.telemetry
        deadline = cache.deadline
        if deadline is None or self.closing:
            return

        @callback
        def expire(_now):
            self._cancel_expiry = None
            if self.closing:
                return
            cache.expire(int(time()))
            self._plan_expiry()
            self.async_update_listeners()

        self._cancel_expiry = async_call_later(
            self.hass, max(0.1, deadline - time()), expire
        )

    @callback
    def cancel_client_retry(self):
        if self._cancel_retry is not None:
            self._cancel_retry()
            self._cancel_retry = None
        self.client_retry_at = None

    @callback
    def _plan_client_retry(self, snapshot):
        """One early regular read per run of timeouts, in a new pinned session."""
        status = snapshot.get("clients_status")
        if status == "ok" or status == "paused":
            self._client_timeout_streak = 0
        if status != "timeout":
            return
        self._client_timeout_streak += 1
        if (
            self._client_timeout_streak != 1
            or self.closing
            or self.hass.is_stopping
            or self.config_entry.options.get("pause_mesh")
            or self.config_entry.data.get(CONF_INTERVAL, DEFAULT_INTERVAL) < 120
        ):
            return
        self.client_retry_at = int(time()) + _CLIENT_RECHECK_SECONDS

        async def retry(_now):
            if self._cancel_retry is not cancel:
                return
            self._cancel_retry = None
            self.client_retry_at = None
            if (
                self.closing
                or self.hass.is_stopping
                or self.config_entry.options.get("pause_mesh")
                or not self.last_update_success
                or not self.data
                or self.data.get("clients_status") != "timeout"
            ):
                return
            self.client_rechecks += 1
            await self.async_request_refresh()

        cancel = async_call_later(self.hass, _CLIENT_RECHECK_SECONDS, retry)
        self._cancel_retry = cancel

    @callback
    def setup_inbox_timer(self) -> None:
        """Adjust the optional timer without resetting the existing SMS baseline."""
        seconds = self.config_entry.options.get("inbox_seconds", 0)
        if (
            self.closing
            or self.config_entry.data.get("poll_inbox") is not True
            or type(seconds) is not int
            or not 60 <= seconds <= 3600
        ):
            seconds = 0
        if seconds == self._inbox_seconds:
            return
        if self._cancel_inbox is not None:
            self._cancel_inbox()
            self._cancel_inbox = None
        if self._inbox_task is not None:
            self._inbox_task.cancel()
        self._inbox_seconds = seconds
        if seconds:
            self._cancel_inbox = async_track_time_interval(
                self.hass,
                partial(self._poll_inbox, seconds),
                timedelta(seconds=seconds),
                cancel_on_shutdown=True,
            )

    async def _poll_inbox(self, seconds, _now) -> None:
        """Read a transient inbox window without rescheduling mobile diagnostics."""
        if (
            self.closing
            or self.hass.is_stopping
            or self.config_entry.data.get("poll_inbox") is not True
            or seconds != self._inbox_seconds
            or self._inbox_task is not None
            or self._inbox_auth_failed
            or isinstance(self.last_exception, ConfigEntryAuthFailed)
        ):
            return
        self._inbox_task = asyncio.current_task()
        try:
            async with asyncio.timeout(_INBOX_TIMEOUT):
                result = await self.execute(api.fetch_inbox, self.anchor)
        except (api.HostKeyChanged, api.InvalidAuth):
            # Defer reauthentication to the main coordinator. Do not retry
            # these credentials on the faster inbox timer.
            self._inbox_auth_failed = True
            result = {"inbox_status": "connection_error"}
        except (TimeoutError, api.CannotConnect):
            result = {"inbox_status": "connection_error"}
        except api.UnsupportedSMS:
            reason = self.data.get("sms_status")
            result = {
                "inbox_status": reason
                if reason in ("locked", "unknown_version")
                else "unsupported"
            }
        except api.RouterRejected as err:
            result = {
                "inbox_status": "router_error",
                "error_codes": {"inbox": err.code},
            }
        except api.ProtocolError:
            result = {"inbox_status": "invalid_response"}
        finally:
            self._inbox_task = None
        if self.closing or self.hass.is_stopping or seconds != self._inbox_seconds:
            return
        page = result.pop("inbox", None)
        if page is not None:
            self.monitor.mailbox("inbox", page)
            msgs = page["messages"]
            self._accept([(m["id"], m["time"]) for m in msgs], msgs)
        # Do not use async_set_updated_data here. It would reset the normal
        # refresh deadline and mark stale modem readings as available.
        updated = {
            **self.data,
            **self.monitor.meta,
            "inbox_status": result["inbox_status"],
        }
        if page is not None and "inbox_total" not in self.monitor.meta:
            updated.pop("inbox_total", None)
        errors = dict(updated.get("error_codes", {}))
        codes = ("inbox", "sms") if "sms_status" in result else ("inbox",)
        for key in codes:
            errors.pop(key, None)
            if key in result.get("error_codes", {}):
                errors[key] = result["error_codes"][key]
        updated["error_codes"] = errors
        if "sms_status" in result:
            updated["sms_status"] = result["sms_status"]
            updated["unread_messages"] = result.get("unread_messages")
        if updated != self.data:
            self.data = updated
            self.async_update_listeners()

    async def execute(self, fn, *args, guard=None):
        conf = self.config_entry.data
        operation = partial(fn, port=conf.get(CONF_PORT, DEFAULT_PORT))
        if fn is api.fetch:
            discovered = {}
            operation = partial(
                operation,
                monitor=partial(
                    mesh.read,
                    satellite_targets=discovered,
                    node_addresses=self._pending_addresses,
                    paused=self.config_entry.options.get("pause_mesh") is True,
                    diagnostics=self.monitor.router_due(time()),
                    skip_resources="resources" in self.monitor.resource_rejections,
                    skip_resource_stats="resource_stats"
                    in self.monitor.resource_rejections,
                ),
            )
        snapshot = await run_local(
            self.hass,
            conf[CONF_HOST],
            operation,
            conf[CONF_HOST],
            conf[CONF_EMAIL],
            conf[CONF_PASSWORD],
            conf[CONF_KEY],
            *args,
            guard=guard,
        )
        if fn is api.fetch and not self.closing and conf == self.config_entry.data:
            self._satellite_targets = {
                ident: host
                for ident, host in discovered.items()
                if host != conf[CONF_HOST]
            }
            self._satellite_observed = monotonic()
        return snapshot

    def satellite_choices(self):
        """Provide current, authenticated discoveries only to the Options flow."""
        if (
            self.closing
            or not self.last_update_success
            or self.config_entry.options.get("pause_mesh")
            or not 0
            <= monotonic() - self._satellite_observed
            <= self.config_entry.data.get(CONF_INTERVAL, DEFAULT_INTERVAL) + 60
        ):
            return {}
        nodes = (self.data or {}).get("mesh", {}).get("nodes", ())
        return {
            node["id"]: (node["name"], self._satellite_targets[node["id"]])
            for node in nodes
            if node.get("id") in self._satellite_targets
            and node.get("online") is True
            and node.get("master") is False
        }

    def _accept(self, keys, messages=None):
        """Suppress old rows on initial load. Remember IDs and timestamps only."""
        if self.closing:
            return
        known = set(self.seen)
        floor = self.anchor[1] if self.anchor else None
        # Firmware returns newest first. Even an SMS with a delayed network timestamp
        # can appear above the previous anchor. Ignore older pages on mailbox shrink.
        above_anchor = (
            set(keys[: keys.index(self.anchor)]) if self.anchor in keys else set()
        )
        if self.initialized and messages:
            for msg in sorted(messages, key=lambda msg: (msg["time"], msg["id"])):
                key = (msg["id"], msg["time"])
                if key in known or (
                    key not in above_anchor
                    and floor is not None
                    and msg["time"] < floor
                ):
                    continue
                known.add(key)
                event = {
                    "entry_id": self.config_entry.entry_id,
                    "message_id": msg["id"],
                    "timestamp": msg["time"],
                    "unread": msg["unread"],
                }
                if self.config_entry.data.get("event_content", False):
                    event.update(sender=msg["from"], content=msg["content"])
                self.hass.bus.async_fire("tplink_deco_sms_received", event)
        self.initialized = True
        for key in reversed(keys):
            if key not in self.seen:
                self.seen.append(key)
        if keys:
            self.anchor = max(keys, key=lambda k: (k[1], k[0]))
        else:
            self.anchor = None

    def notice(self, reason):
        if not self.closing:
            persistent_notification.async_create(
                self.hass,
                reason,
                title="Deco SMS",
                notification_id=f"deco_sms_{self.config_entry.entry_id}",
            )

    def record_result(self, result, *, reconcile=False):
        if self.closing:
            return
        # A status lookup is only a continuation of an outstanding send.
        # Routers can expire IDs. Do not replace a confirmed outcome (or
        # its original timestamp) with a late, ambiguous lookup.
        if reconcile and (
            self._latest_id is None
            or self._latest_id != result.get("id")
            or self.monitor.meta.get("last_sms_result") not in ("unknown", "sending")
        ):
            return
        if not reconcile:
            self._latest_id = result.get("id")
        status = result.get("status", "unknown")
        reason = result.get("reason")
        if status in ("unknown", "failed", "error"):
            reason = reason or (
                "SMS submission failed."
                if status == "failed"
                else "Submission unconfirmed. Check Sent before retrying."
            )
            self.notice(reason)
        self.monitor.meta.update(
            last_sms_result=status, last_sms_time=int(time()), last_sms_reason=reason
        )
        if status == "sent":
            self.monitor.meta.pop("outbox_total", None)
            self.data.pop("outbox_total", None)
        self.monitor.save()
        self.data = {**self.data, **self.monitor.meta}
        self.async_update_listeners()

    async def _async_update_data(self):
        # A manual or scheduled update supersedes a pending early poll.
        self.cancel_client_retry()
        self.clear_node_addresses()
        # The worker may finish after pause, unload or cancellation. Only accept
        # its separate output after the matching snapshot has been validated.
        conf = self.config_entry.data
        addresses = self._pending_addresses = {}
        try:
            snapshot = await self._refresh_gateway()
        except (ConfigEntryAuthFailed, UpdateFailed):
            if (
                hasattr(self, "alerts")
                and (self.alerts.enabled or self.config_entry.data.get("send_enabled"))
                and not self.monitor.stale
            ):
                self.notice(
                    "The Deco gateway could not be reached. SMS alerts may be unavailable."
                )
            self.monitor.invalidate()
            self._plan_expiry()
            if hasattr(self, "alerts"):
                self.alerts.observe()
            raise
        finally:
            current_poll = self._pending_addresses is addresses
            if current_poll:
                self._pending_addresses = None
        if self.closing:
            return snapshot
        self.monitor.accept(snapshot, int(time()))
        self._plan_expiry()
        self._plan_client_retry(snapshot)
        if hasattr(self, "alerts"):
            self.alerts.observe()
            if self.monitor.bulk_loss and self.config_entry.options.get("watch"):
                persistent_notification.async_create(
                    self.hass,
                    "Many clients disappeared in one poll. Offline alerts are paused until a fresh baseline is available.",
                    title="Deco network",
                    notification_id=f"deco_bulk_{self.config_entry.entry_id}",
                )
            if (self.config_entry.data.get("send_enabled") or self.alerts.enabled) and (
                (self.monitor.triggered & {"sim_problem", "backup_failed"})
                or (
                    self.data
                    and self.data.get("sms_status") == "ok"
                    and snapshot.get("sms_status") != "ok"
                )
            ):
                self.notice(
                    "The SIM, mobile backup or SMS gateway is unavailable. Check Deco SMS → Cellular."
                )
        if current_poll and conf == self.config_entry.data:
            self._remember_addresses(addresses, snapshot)
        return snapshot

    async def _refresh_gateway(self):
        # A remembered startup snapshot or a failed poll has no current
        # address evidence. Never reuse an earlier satellite address.
        self._satellite_targets = {}
        conf = self.config_entry.data
        key = (conf[CONF_HOST], conf.get(CONF_PORT, DEFAULT_PORT), conf[CONF_KEY])
        startup = self.hass.data.get(DOMAIN, {}).pop(key, None)
        try:
            if startup and monotonic() - startup[0] < 30:
                snapshot = startup[1]
                if "_baseline" in snapshot:
                    self.monitor.mailbox("inbox", {"sum": snapshot.get("inbox_total")})
                    self._accept(snapshot.pop("_baseline"))
            else:
                # The first refresh still establishes the b5 baseline. The
                # separate timer is installed only after successful setup.
                separate = bool(self._inbox_seconds)
                previous = self.data or {}
                try_wan = (
                    self._backup_wan
                    and previous.get("cellular_backup_enabled") is True
                    and "cellular_wan_internet" not in previous.get("components", {})
                )
                snapshot = await self.execute(
                    api.fetch,
                    conf.get("poll_inbox", False) and not separate,
                    self.anchor,
                    *((True,) if try_wan else ()),
                )
                if snapshot.pop("_wan_supplement", False):
                    outcome = snapshot.get("wan_read")
                    self.wan_supplement = {
                        "status": outcome,
                        "checked": int(time()),
                        "code": snapshot.get("error_codes", {}).get(
                            "wan_link",
                            snapshot.get("error_codes", {}).get("wan_status"),
                        ),
                    }
                    # Explicitly unsupported reads stop until reload. A lost
                    # packet should not disable path detection permanently.
                    if outcome in ("router_error", "invalid_response", "locked"):
                        self._backup_wan = False
                self._inbox_auth_failed = False
                page = snapshot.pop("inbox", None)
                if page is not None:
                    self.monitor.mailbox("inbox", page)
                    msgs = page["messages"]
                    self._accept([(m["id"], m["time"]) for m in msgs], msgs)
                elif separate and self.data:
                    snapshot["inbox_status"] = self.data.get("inbox_status", "pending")
                    errors = self.data.get("error_codes", {})
                    if "inbox" in errors:
                        snapshot.setdefault("error_codes", {})["inbox"] = errors[
                            "inbox"
                        ]
            snapshot.setdefault(
                "inbox_status", "disabled" if not conf.get("poll_inbox") else "pending"
            )
            if not self.closing:
                await self._supplement(snapshot, conf)
            return snapshot
        except api.HostKeyChanged:
            raise ConfigEntryAuthFailed(
                "Deco SSH key changed. Verify the device before signing in."
            ) from None
        except api.InvalidAuth:
            raise ConfigEntryAuthFailed("Deco owner sign-in was rejected.") from None
        except api.CannotConnect as err:
            raise UpdateFailed(
                f"Local Deco connection failed ({err.reason}, TCP {key[1]})."
            ) from None
        except api.ProtocolError:
            raise UpdateFailed(
                "The Deco did not return a valid local response."
            ) from None

    async def _supplement(self, snapshot, conf):
        """Work on copies. A late response cannot restore a disabled reader."""
        options = self.config_entry.options
        if options.get("pause_mesh"):
            return
        enabled = web.mode(conf, options) != "off"
        ident = options.get("satellite_id")
        if not enabled and not ident:
            return

        reader, satellite = self.web, self.satellite
        original = snapshot.get("mesh", {})
        readings = deepcopy(original) if enabled else original
        host = self._satellite_targets.get(ident)
        node = (
            next(
                (dict(n) for n in original.get("nodes", ()) if n.get("id") == ident),
                None,
            )
            if ident
            else None
        )

        async def gateway_poll():
            if not enabled:
                return {"status": "off"}
            try:
                return await run_local(
                    self.hass, conf[CONF_HOST], reader.read, conf, options, readings
                )
            except Exception:  # noqa: BLE001 - prevent SDK errors exposing private response data
                return {"status": "invalid_response"}

        async def satellite_poll():
            if not ident:
                return {}
            if (
                not host
                or not node
                or host == conf[CONF_HOST]
                or original.get("nodes_status") != "ok"
                or original.get("transport_interrupted")
            ):
                return {"status": "unavailable"}
            try:
                return await run_local(
                    self.hass, host, satellite.read_satellite, conf, options, host, node
                )
            except Exception:  # noqa: BLE001 - never fail the gateway or emit addresses from a satellite exception
                return {"status": "invalid_response"}

        # Finish the gateway (including its traffic table) before starting
        # the satellite. Each reader still owns its own session and pin.
        status = await gateway_poll()
        if (
            self.closing
            or conf != self.config_entry.data
            or self.config_entry.options.get("pause_mesh")
        ):
            return
        sat = (
            await satellite_poll()
            if satellite is self.satellite
            and ident == self.config_entry.options.get("satellite_id")
            else {}
        )
        if self.closing or conf != self.config_entry.data:
            return
        if reader is not self.web or status.get("status") == "invalid_response":
            readings = original
            if reader is not self.web:
                status = {
                    "status": "off"
                    if web.mode(conf, self.config_entry.options) == "off"
                    else "unavailable"
                }
        if sat and satellite is self.satellite:
            status.update(web.satellite_report(sat))
            if sat["status"] == "ok" and node:
                for row in readings.get("nodes", ()):
                    if row.get("id") == ident:
                        for field in ("cpu", "memory"):
                            if row.get(field) is None and node.get(field) is not None:
                                row[field] = node[field]
                        break
        snapshot["web"] = status
        snapshot["mesh"] = readings
