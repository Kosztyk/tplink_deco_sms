"""Exercise the extra inbox timer without connecting to a router or server.

Run PYTHONPATH=$PWD python3 -B tests/test_inbox.py
"""

from __future__ import annotations

import asyncio
import threading
import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, coordinator
from custom_components.tplink_deco_sms.const import DOMAIN


def _rows(*ids):
    return [
        {
            "id": i,
            "time": 300 + i,
            "unread": True,
            "from": "+12025550143",
            "content": "sensitive",
        }
        for i in ids
    ]


def _inbox(*ids):
    return {
        "inbox": {"messages": _rows(*ids)},
        "inbox_status": "ok",
        "sms_status": "ok",
        "unread_messages": len(ids),
        "error_codes": {},
    }


class TimerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        loop = asyncio.get_running_loop()
        self.hass = SimpleNamespace(
            data={},
            is_stopping=False,
            bus=Mock(),
            loop=loop,
            async_add_executor_job=lambda fn, *args: loop.run_in_executor(
                None, fn, *args
            ),
        )
        self.entry = SimpleNamespace(
            entry_id="example",
            options={},
            data={
                "host": "192.168.10.1",
                "email": "demo@example.invalid",
                "password": "synthetic",
                "host_key_sha256": "a" * 64,
                "port": 22,
                "poll_seconds": 300,
                "poll_inbox": True,
            },
            async_on_unload=Mock(),
        )
        self.co = coordinator.DecoCoordinator(self.hass, self.entry)
        self.co.async_update_listeners = Mock()
        self.execute = AsyncMock(return_value={**_inbox(1), "operator": "LTE"})
        self.co.execute = self.execute
        self.timer = self.enterContext(
            patch.object(coordinator, "async_track_time_interval")
        )
        self.events = self.hass.bus.async_fire

    async def asyncTearDown(self):
        self.co.closing = True
        self.co.setup_inbox_timer()
        await self.co.async_shutdown()

    async def _start(self, seconds=60):
        self.entry.options["inbox_seconds"] = seconds
        self.co.data = await self.co._async_update_data()
        self.co.setup_inbox_timer()
        return self.timer.call_args.args[1] if self.timer.called else None

    async def test_default_and_invalid_intervals_preserve_combined_poll(self):
        await self._start(0)
        self.execute.assert_awaited_once_with(api.fetch, True, None)
        for seconds in (None, False, 59, 3601, "90", 90.5):
            self.entry.options["inbox_seconds"] = seconds
            self.co.setup_inbox_timer()
        self.timer.assert_not_called()
        self.execute.return_value = _inbox(2, 1)
        await self.co._async_update_data()
        self.execute.assert_awaited_with(api.fetch, True, (1, 301))
        self.events.assert_called_once()

    async def test_no_repeated_unsupported_wan(self):
        self.entry.data["poll_inbox"] = False
        self.execute.return_value = {"cellular_backup_enabled": True, "components": {}}
        await self._start()
        self.execute.return_value = {
            "cellular_backup_enabled": True,
            "components": {},
            "_wan_supplement": True,
            "wan_read": "invalid_response",
        }
        self.co.data = await self.co._async_update_data()
        self.execute.assert_awaited_with(api.fetch, False, None, True)
        self.assertNotIn("_wan_supplement", self.co.data)
        await self.co._async_update_data()
        self.execute.assert_awaited_with(api.fetch, False, None)

    async def test_disabled_never_reads_mail(self):
        self.entry.data["poll_inbox"] = False
        self.execute.return_value = {"unread_messages": 1}
        await self._start()
        self.execute.assert_awaited_once_with(api.fetch, False, None)
        self.timer.assert_not_called()
        self.assertEqual(self.co.data["inbox_status"], "disabled")
        self.assertFalse(self.co.initialized)

    async def test_cadence_privacy_and_dedupe(self):
        tick = await self._start()
        self.timer.assert_called_once_with(
            self.hass, tick, timedelta(seconds=60), cancel_on_shutdown=True
        )
        self.execute.assert_awaited_once_with(api.fetch, True, None)
        self.events.assert_not_called()
        self.assertEqual(self.co.anchor, (1, 301))
        self.assertNotIn("inbox", self.co.data)
        self.execute.return_value = _inbox(2, 1)
        await tick(None)
        self.execute.assert_awaited_with(api.fetch_inbox, (1, 301))
        self.events.assert_called_once_with(
            "tplink_deco_sms_received",
            {"entry_id": "example", "message_id": 2, "timestamp": 302, "unread": True},
        )
        self.assertEqual(self.co.data["operator"], "LTE")
        self.assertEqual(self.co.data["unread_messages"], 2)
        self.assertNotIn("sensitive", repr(self.co.data))
        self.execute.return_value = _inbox(2, 1)
        await tick(None)
        self.events.assert_called_once()
        self.co.async_update_listeners.assert_called_once()
        self.entry.data["event_content"] = True
        self.execute.return_value = _inbox(3, 2, 1)
        await tick(None)
        self.assertEqual(self.events.call_args.args[1]["content"], "sensitive")
        self.assertNotIn("sensitive", repr(self.co.data))
        self.assertEqual(self.co.update_interval, timedelta(seconds=300))

    async def test_startup_snapshot_keeps_baseline(self):
        coordinator.remember_snapshot(self.hass, self.entry.data, _inbox(7))
        tick = await self._start(3600)
        self.execute.assert_not_awaited()
        self.events.assert_not_called()
        self.assertNotIn("_baseline", self.co.data)
        self.execute.return_value = _inbox(8, 7)
        await tick(None)
        self.execute.assert_awaited_once_with(api.fetch_inbox, (7, 307))
        self.events.assert_called_once()
        self.assertEqual(self.events.call_args.args[1]["message_id"], 8)

    async def test_changes_keep_baseline_and_disarm_old_ticks(self):
        old = await self._start()
        self.entry.options["recipient"] = "+12025550143"
        self.co.setup_inbox_timer()
        self.timer.assert_called_once()
        self.entry.options["inbox_seconds"] = 120
        self.co.setup_inbox_timer()
        self.timer.return_value.assert_called_once_with()
        current = self.timer.call_args.args[1]
        await old(None)
        self.execute.assert_awaited_once()
        self.execute.return_value = _inbox(3, 1)
        await current(None)
        self.events.assert_called_once()
        self.entry.options["inbox_seconds"] = 0
        self.co.setup_inbox_timer()
        await current(None)
        self.assertEqual(self.execute.await_count, 2)
        self.execute.return_value = _inbox(3, 1)
        await self.co._async_update_data()
        self.execute.assert_awaited_with(api.fetch, True, (3, 303))
        self.events.assert_called_once()

    async def test_separate_poll_preserves_mobile_health(self):
        tick = await self._start()
        self.co.last_update_success = False
        self.execute.side_effect = api.RouterRejected(8)
        await tick(None)
        self.assertEqual(self.co.data["inbox_status"], "router_error")
        self.assertEqual(self.co.data["error_codes"]["inbox"], 8)
        self.assertFalse(self.co.last_update_success)
        self.execute.side_effect = None
        self.execute.return_value = {"operator": "Other", "error_codes": {"pin": 3}}
        self.co.data = await self.co._async_update_data()
        self.execute.assert_awaited_with(api.fetch, False, (1, 301))
        self.assertEqual(self.co.data["inbox_status"], "router_error")
        self.assertEqual(self.co.data["error_codes"], {"inbox": 8, "pin": 3})
        self.execute.return_value = _inbox(2, 1)
        await tick(None)
        self.assertEqual(self.co.data["inbox_status"], "ok")
        self.assertEqual(self.co.data["error_codes"], {"pin": 3})
        self.assertEqual(self.co.data["operator"], "Other")
        self.assertFalse(self.co.last_update_success)

    async def test_auth_failure_suspends_fast_timer(self):
        tick = await self._start()
        self.execute.side_effect = api.HostKeyChanged()
        await tick(None)
        await tick(None)
        self.assertEqual(self.execute.await_count, 2)
        self.assertEqual(self.co.data["inbox_status"], "connection_error")
        self.execute.side_effect = None
        self.execute.return_value = {"sms_status": "ok"}
        self.co.data = await self.co._async_update_data()
        self.execute.return_value = _inbox(2, 1)
        await tick(None)
        self.events.assert_called_once()

    async def test_timeout_and_later_recovery(self):
        tick = await self._start()

        async def stalled(*args):
            await asyncio.Event().wait()

        self.execute.side_effect = stalled
        with patch.object(coordinator, "_INBOX_TIMEOUT", 0.01):
            await tick(None)
        self.assertEqual(self.co.data["inbox_status"], "connection_error")
        self.assertEqual(self.co.anchor, (1, 301))
        self.execute.side_effect = None
        self.execute.return_value = _inbox(2, 1)
        await tick(None)
        self.events.assert_called_once()

    async def test_unload_cancels_waiter_keeps_lock_until_executor_finishes(self):
        tick = await self._start()
        del self.co.execute
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        release = threading.Event()

        def blocking(*args, **kwargs):
            loop.call_soon_threadsafe(started.set)
            release.wait(2)
            return _inbox(2, 1)

        with patch.object(api, "fetch_inbox", side_effect=blocking) as fetch:
            task = asyncio.create_task(tick(None))
            try:
                await asyncio.wait_for(started.wait(), 1)
                await tick(None)
                fetch.assert_called_once()
                self.co.closing = True
                self.co.setup_inbox_timer()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                lock = self.hass.data[DOMAIN]["locks"][self.entry.data["host"]]
                self.assertTrue(lock.locked())
                await tick(None)
                fetch.assert_called_once()
            finally:
                release.set()
            await asyncio.wait_for(lock.acquire(), 1)
            lock.release()
        self.assertEqual(self.co.anchor, (1, 301))
        self.events.assert_not_called()
        self.co.async_update_listeners.assert_not_called()

    async def test_shutdown_also_cancels_timer_on_failed_setup(self):
        tick = await self._start()
        await self.co.async_shutdown()
        self.timer.return_value.assert_called_once_with()
        await tick(None)
        self.execute.assert_awaited_once()


class InboxSessionTest(unittest.TestCase):
    def _fetch(self, client):
        with patch.object(tmp, "session", return_value=client):
            return api.fetch_inbox(
                "192.168.10.1",
                "owner@example.invalid",
                "synthetic",
                "a" * 64,
                (1, 301),
                port=22,
            )

    def test_backup_uses_only_sms_reads(self):
        from unittest.mock import MagicMock, call

        client = MagicMock()
        client.__enter__.return_value = client
        client.read.side_effect = [
            {"component_list": [{"id": "operation_mode", "ver_code": 1}]},
            {
                "mode": "router",
                "backup_list": [
                    {
                        "type": "lte",
                        "mode": "router",
                        "enable": True,
                        "backup_component_list": [{"id": "sms", "ver_code": 1}],
                    }
                ],
            },
            {"unread_messages": 12},
            {"message_list": _rows(2, 1), "sum": 42, "more": True},
        ]
        result = self._fetch(client)
        self.assertEqual(result["inbox_status"], "ok")
        self.assertEqual(result["unread_messages"], 12)
        self.assertEqual(
            client.read.call_args_list,
            [
                call(tmp.OP_NEGOTIATE),
                call(tmp.OP_MODE),
                call(tmp.OP_OVERVIEW),
                call(tmp.OP_LIST, {"box": "inbox", "amount": 8}),
            ],
        )
        client.change.assert_not_called()

    def test_locked_inbox_skips_overview_and_list(self):
        from unittest.mock import MagicMock

        client = MagicMock()
        client.__enter__.return_value = client
        client.read.return_value = {
            "component_list": [{"id": "sms", "ver_code": 1, "lock": 1}]
        }
        with self.assertRaises(api.UnsupportedSMS):
            self._fetch(client)
        client.read.assert_called_once_with(tmp.OP_NEGOTIATE)


if __name__ == "__main__":
    unittest.main()
