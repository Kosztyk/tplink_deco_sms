"""Regression checks for queued writes, result reconciliation and gateway identity."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError, Unauthorized

from custom_components.tplink_deco_sms import coordinator, mesh, services, switch


class QueuedCommands(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = SimpleNamespace(id="owner", is_admin=True, is_active=True)
        self.call = SimpleNamespace(
            context=Context(user_id=self.user.id),
            hass=SimpleNamespace(
                auth=SimpleNamespace(async_get_user=AsyncMock(return_value=self.user))
            ),
            service="router_command",
            data={"confirm": True, "command": "block", "target": "one-use"},
        )
        self.execute = AsyncMock(side_effect=self.run_guard)
        self.entry = SimpleNamespace(
            options={"router_controls": True},
            runtime_data=SimpleNamespace(
                closing=False,
                client_choices=(500, self.user.id, {"one-use": "target"}),
                execute=self.execute,
            ),
        )
        self.clock = self.enterContext(
            patch.object(services, "monotonic", return_value=510)
        )
        self.during_wait = Mock()
        self.write = Mock()

    async def run_guard(self, *args, guard):
        self.during_wait()
        guard()
        if self.call.service == "client_controls":
            return [], {}
        self.write()
        return {"status": "verified"}

    async def test_client_reference_expires_while_queued(self):
        self.during_wait.side_effect = lambda: setattr(self.clock, "return_value", 620)
        with self.assertRaises(ServiceValidationError):
            await services._router(self.call, self.entry)
        self.execute.assert_awaited_once()
        self.write.assert_not_called()

    async def test_replaced_client_list_invalidates_queued_reference(self):
        self.during_wait.side_effect = lambda: setattr(
            self.entry.runtime_data, "client_choices", (511, self.user.id, {})
        )
        with self.assertRaises(ServiceValidationError):
            await services._router(self.call, self.entry)
        self.execute.assert_awaited_once()
        self.write.assert_not_called()

    async def test_admin_revoked_before_gateway_is_free(self):
        self.call.data = {"confirm": True, "command": "led_on"}
        self.during_wait.side_effect = lambda: setattr(self.user, "is_admin", False)
        with self.assertRaises(Unauthorized):
            await services._router(self.call, self.entry)
        self.execute.assert_awaited_once()
        self.write.assert_not_called()

    async def test_removed_admin_cannot_use_queued_client_or_router_controls(self):
        hass = self.call.hass
        lock = asyncio.Lock()
        hass.data = {services.DOMAIN: {"locks": {"gateway": lock}}}
        hass.async_add_executor_job = Mock(side_effect=AssertionError("unexpected I/O"))
        user = SimpleNamespace(id="secondary", is_admin=True, is_active=True)
        self.call.context = Context(user_id=user.id)
        users = {}
        hass.auth.async_get_user.side_effect = users.get
        waiting = asyncio.Event()

        async def execute(fn, *args, guard):
            waiting.set()
            return await coordinator.run_local(hass, "gateway", fn, *args, guard=guard)

        co = self.entry.runtime_data
        co.execute = execute
        entity = SimpleNamespace(
            coordinator=co,
            _context=self.call.context,
            hass=hass,
            available=True,
            ident="test",
        )
        for action in ("client_controls", "router_command", "led", "access"):
            with self.subTest(action=action):
                waiting.clear()
                users[user.id] = user
                co.client_choices = (500, user.id, {"one-use": "target"})
                self.call.service = "router_command" if action == "led" else action
                if action == "led":
                    self.call.data = {"confirm": True, "command": "led_on"}
                async with lock:
                    task = asyncio.create_task(
                        switch.InternetAccess._change(entity, True)
                        if action == "access"
                        else services._router(self.call, self.entry)
                    )
                    await asyncio.wait_for(waiting.wait(), timeout=2)
                    # The auth store removes the user without mutating its flags.
                    users.pop(user.id)
                    self.assertTrue(user.is_admin and user.is_active)
                with self.assertRaises(Unauthorized):
                    await task
                self.assertFalse(lock.locked())
                hass.async_add_executor_job.assert_not_called()

    async def test_parent_context_cannot_change_router_or_sending_permission(self):
        self.call.context = Context(user_id=self.user.id, parent_id="automation")
        for action in ("client_controls", "router_command"):
            self.call.service = action
            with self.assertRaises(Unauthorized):
                await services._router(self.call, self.entry)
        self.execute.assert_not_awaited()
        permission = SimpleNamespace(_context=self.call.context, hass=self.call.hass)
        with self.assertRaises(Unauthorized):
            await switch.SendingPermission._set_permission(permission, True)


class DeliveryStatus(unittest.TestCase):
    def test_expired_lookup_cannot_undo_a_confirmed_result(self):
        for status in ("sent", "failed"):
            with self.subTest(status=status):
                co = SimpleNamespace(
                    closing=False,
                    notice=Mock(),
                    monitor=SimpleNamespace(meta={}, save=Mock()),
                    data={},
                    async_update_listeners=Mock(),
                )
                record = coordinator.DecoCoordinator.record_result
                record(co, {"id": 13, "status": "sending"})
                record(co, {"id": 13, "status": status}, reconcile=True)
                self.assertEqual(co.data["last_sms_result"], status)
                confirmed = dict(co.data)
                co.notice.reset_mock()
                record(co, {"id": 13, "status": "unknown"}, reconcile=True)
                self.assertEqual(co.data, confirmed)
                co.notice.assert_not_called()
                self.assertEqual(co.monitor.save.call_count, 2)


class ResourceAverages(unittest.TestCase):
    def setUp(self):
        entry = SimpleNamespace(options={}, data={"poll_seconds": 300})
        self.monitor = mesh.Monitor(SimpleNamespace(config_entry=entry))

    def poll(self, now, cpu=None, memory=None, master="gateway"):
        sample = {
            "mesh": {
                "nodes_status": "ok",
                "nodes": [{"id": master, "master": True, "online": True}],
                "cpu": cpu,
                "memory": memory,
            }
        }
        self.monitor.accept(sample, now)
        return sample

    def test_average_resets_when_master_changes(self):
        self.poll(1000, 60, 90)
        second = self.poll(1300, 30, 60)
        self.assertEqual(second["cpu_average"], 50)
        self.assertEqual(second["memory_average"], 80)
        replacement = self.poll(1600, 0, 15, master="replacement")
        self.assertEqual(replacement["cpu_average"], 0)
        self.assertEqual(replacement["memory_average"], 15)

    def test_expiry_is_independent_for_each_resource(self):
        self.poll(1000, 60, 90)
        self.poll(1300, memory=60)
        self.poll(1600)
        latest = self.poll(1720, 30, 50)
        self.assertEqual(latest["cpu_average"], 30)
        self.assertEqual(latest["memory_average"], 70)

    def test_pause_or_failed_poll_resets_both_averages(self):
        for reset in (self.monitor.pause, self.monitor.invalidate):
            self.poll(1000, 80, 60)
            reset()
            self.assertFalse(self.monitor.smooth)
            latest = self.poll(1300, 20, 30)
            self.assertEqual(latest["cpu_average"], 20)
            self.assertEqual(latest["memory_average"], 30)
