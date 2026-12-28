"""Opt-in display of current mesh MACs with synthetic authenticated responses."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from homeassistant.helpers.update_coordinator import UpdateFailed
from test_native import Fixture
from test_web import CONFIG

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, coordinator, mesh, native

EXPECTED = {
    native._digest("node", "unit-a"): "02:AA:BB:CC:DD:10",
    native._digest("node", "unit-b"): "0A:01:02:03:04:11",
}


def fixture():
    dev = Fixture()
    dev.nodes[0]["mac"] = "02-aa-bb-cc-dd-10"
    dev.nodes[1]["device_mac"] = "0A0102030411"
    return dev


class NodeAddresses(unittest.TestCase):
    def test_explicit_node_fields_only_without_new_reads_or_public_data(self):
        baseline = Fixture()
        baseline.nodes.reverse()
        native.read(baseline, {})
        dev = fixture()
        dev.nodes.reverse()
        addresses = {}
        data = native.read(dev, {}, node_addresses=addresses)
        self.assertEqual(addresses, EXPECTED)
        self.assertEqual(dev.reads, baseline.reads)
        for value in [*EXPECTED.values(), "02-aa-bb-cc-dd-10", "0A0102030411"]:
            self.assertNotIn(value, json.dumps(data))
        # Neither the client table nor the gateway IP supplies missing MACs.
        native.read(Fixture(), {}, node_addresses=addresses)
        self.assertEqual(addresses, {})

    def test_reject_ambiguous_malformed_and_non_unicast(self):
        for value in (
            1,
            None,
            [],
            {},
            " 020203040506",
            "02:02:03-04:05:06",
            "00:00:00:00:00:00",
            "01:02:03:04:05:06",
            "FFFFFFFFFFFF",
        ):
            with self.subTest(value=value):
                dev = fixture()
                dev.nodes[0]["mac"] = value
                addresses = {}
                native.read(dev, {}, node_addresses=addresses)
                self.assertEqual(list(addresses.values()), ["0A:01:02:03:04:11"])
        for field in (
            {"mac": "0a-01-02-03-04-11"},
            {"device_mac": "0a-01-02-03-04-11"},
            {"device_id": "UNIT-B"},
        ):
            with self.subTest(field=field):
                dev = fixture()
                dev.nodes[0].update(field)
                addresses = {}
                native.read(dev, {}, node_addresses=addresses)
                self.assertEqual(addresses, {})

    def test_pause_or_incomplete_reads_clear_output(self):
        addresses = dict(EXPECTED)
        mesh.read(fixture(), {}, paused=True, node_addresses=addresses)
        self.assertFalse(addresses)
        dev = fixture()
        dev.docs[tmp.OP_NODES]["more"] = True
        native.read(dev, {}, node_addresses=addresses)
        self.assertFalse(addresses)
        dev = fixture()
        dev.docs[tmp.OP_CLIENTS] = TimeoutError()
        native.read(dev, {}, node_addresses=addresses)
        self.assertFalse(addresses)


class AddressLifecycle(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        hass = SimpleNamespace(
            loop=asyncio.get_running_loop(), data={}, is_stopping=False, bus=Mock()
        )
        entry = SimpleNamespace(
            entry_id="fixture",
            domain="tplink_deco_sms",
            data={**CONFIG, "email": "test@example.invalid", "poll_seconds": 300},
            options={},
            async_on_unload=Mock(),
        )
        self.co = coordinator.DecoCoordinator(hass, entry)
        entry.runtime_data = self.co
        self.dev = fixture()
        self.after_read = Mock()
        self.enterContext(patch.object(coordinator, "run_local", self.local))

    async def local(self, hass, host, operation, *args, **kwargs):
        self.assertIs(operation.func, api.fetch)
        data = {"components": {}, "sms_status": "ok", "sim_status": "ready"}
        operation.keywords["monitor"](self.dev, data)
        self.after_read()
        return data

    async def poll(self):
        self.co.data = await self.co._async_update_data()

    async def asyncTearDown(self):
        await self.co.async_shutdown()
        self.assertFalse(self.co.node_addresses())
        self.assertFalse(self.co._node_addresses)
        self.assertIsNone(self.co._pending_addresses)
        self.assertIsNone(self.co._cancel_addresses)

    async def test_only_current_snapshot_in_memory_and_no_mutable_access(self):
        await self.poll()
        self.assertEqual(self.co.node_addresses(), EXPECTED)
        self.co.node_addresses().clear()
        self.assertEqual(self.co.node_addresses(), EXPECTED)
        shared = json.dumps([self.co.data, self.co.monitor.export()], default=str)
        for value in EXPECTED.values():
            self.assertNotIn(value, shared)
        del self.dev.nodes[1]["device_mac"]
        await self.poll()
        self.assertEqual(list(self.co.node_addresses().values()), ["02:AA:BB:CC:DD:10"])

    async def test_failed_or_superseded_worker_cannot_restore_previous_map(self):
        await self.poll()
        self.after_read.side_effect = api.ProtocolError("fixture")
        with self.assertRaises(UpdateFailed):
            await self.poll()
        self.assertFalse(self.co._node_addresses)
        self.assertIsNone(self.co._pending_addresses)
        self.after_read.side_effect = self.co.clear_node_addresses
        await self.poll()
        self.assertFalse(self.co.node_addresses())
        self.after_read.side_effect = None
        await self.poll()
        self.assertEqual(self.co.node_addresses(), EXPECTED)

    async def test_expiry_timer_and_deadline(self):
        with patch.object(coordinator, "async_call_later") as schedule:
            await self.poll()
            expire = next(
                c.args[2] for c in schedule.call_args_list if c.args[1] == 360
            )
            expire(None)
            self.assertFalse(self.co._node_addresses)
        await self.poll()
        with patch.object(
            coordinator, "monotonic", return_value=self.co._address_deadline
        ):
            self.assertEqual(self.co.node_addresses(), {})
            self.assertFalse(self.co._node_addresses)
        await self.poll()
        self.co.monitor.invalidate()
        self.assertEqual(self.co.node_addresses(), {})
