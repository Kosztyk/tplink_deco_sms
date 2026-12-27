"""Client changes, transport framing and HA command guards with local fixtures.

Run PYTHONPATH=$PWD python3 -B tests/test_commands.py from the project root.
No external connections. Only synthetic packets are constructed here.
"""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, clients, router, services

MAC = "12-34-56-78-90-AB"
NAME = "UmFkaW8="  # Radio
CLIENT = {"mac": MAC, "name": NAME, "client_type": "audio"}
TARGET = (MAC.replace("-", ":"), "Radio", False, False)
HOST = "192.168.10.1"
CONNECTION = (HOST, "test@example.invalid", "synthetic", "A" * 64)


class Session:
    def __init__(self):
        self.local_ip = "192.168.10.10"
        self.row = dict(
            CLIENT,
            online=True,
            connection_type="band5",
            ip="192.168.10.12",
            enable_priority=False,
            space_id=1,
        )
        self.available = [self.row]
        self.blocked = []
        self.features = [{"id": "client", "ver_code": 1}]
        self.qos = {"has_set_bandwidth": True, "enable": True}
        self.reads = []
        self.changes = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, opcode):
        self.reads.append(opcode)
        return {
            0x4012: {"client_list": self.available},
            0x4018: {"client_list": self.blocked},
            0x4219: self.qos,
            0x4001: {"component_list": self.features},
        }[opcode]

    def change(self, opcode, params):
        self.changes.append((opcode, params))
        (item,) = params["client_list"]
        if opcode == 0x4017:
            self.blocked.append(item)
        elif opcode == 0x4019:
            self.blocked[:] = [r for r in self.blocked if r["mac"] != item]
        elif opcode == 0x4013:
            self.row["enable_priority"] = item["enable_priority"]
        else:
            raise AssertionError("Unexpected change")


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.dev = Session()
        self.session = self.enterContext(
            patch.object(tmp, "session", return_value=self.dev)
        )

    def listing(self):
        return clients.listing(*CONNECTION, port=22)

    def apply(self, command, target=TARGET):
        return clients.apply(*CONNECTION, command, target, port=22)["status"]

    def test_listing_opaque_tokens_and_no_identity_data(self):
        self.dev.blocked.append({"mac": "12:34:56:78:90:CE"})
        choices, refs = self.listing()
        self.assertEqual(len(choices), 2)
        view = json.dumps(choices)
        for private in [MAC, TARGET[0], self.dev.row["ip"], "12:34:56:78:90:CE"]:
            self.assertNotIn(private, view)
        blocked, allowed = sorted(choices, key=lambda x: not x["blocked"])
        self.assertTrue(blocked["blocked"])
        self.assertIsNone(blocked["priority"])
        self.assertEqual(refs[allowed["ref"]], TARGET)
        self.assertEqual(allowed["name"], "Radio")
        self.assertTrue(set(refs).isdisjoint(self.listing()[1]))
        self.assertFalse(self.dev.changes)

    def test_exclude_infrastructure_offline_and_unknown_clients(self):
        for updates in [
            {"ip": HOST},
            {"ip": self.dev.local_ip},
            {"ip": "not-an-address"},
            {"device_type": "deco"},
            {"client_type": "router"},
            {"master": False},
            {"device_type": "router"},
            {"device_type": "gateway"},
            {"client_type": "ap"},
            {"connection_type": "wired"},
            {"connection_type": ["wired"]},
            {"name": None},
            {"online": False},
            {"online": 0},
            {"online": "false"},
            {"mac": "broken"},
        ]:
            with self.subTest(updates=updates):
                self.dev.available = [dict(self.dev.row, **updates)]
                self.assertEqual(self.listing(), ([], {}))
                with self.assertRaises(api.ProtocolError):
                    self.apply("block")
        self.assertFalse(self.dev.changes)

    def test_local_ip_required(self):
        self.dev.local_ip = None
        self.assertEqual(self.listing(), ([], {}))
        with self.assertRaises(api.ProtocolError):
            self.apply("block")
        self.assertFalse(self.dev.changes)

    def test_changed_name_duplicate_and_disappeared_targets(self):
        for rows in [[], [dict(self.dev.row, name="Other")], [self.dev.row] * 2]:
            self.dev.available = rows
            with self.assertRaises(api.ProtocolError):
                self.apply("block")
        self.assertFalse(self.dev.changes)

    def test_block_and_unblock_verified_against_new_lists(self):
        self.assertEqual(self.apply("block"), "verified")
        self.dev.available.clear()
        choices, refs = self.listing()
        self.assertEqual(self.apply("unblock", refs[choices[0]["ref"]]), "verified")
        self.assertEqual(
            self.dev.changes,
            [
                (0x4017, {"client_list": [CLIENT]}),
                (0x4019, {"client_list": [MAC]}),
            ],
        )
        self.assertEqual(self.dev.reads[-1], 0x4018)

    def test_priority_limited_to_one_hour_and_restore(self):
        self.assertEqual(self.apply("unprioritize"), "unchanged")
        self.assertFalse(self.dev.changes)
        self.assertEqual(self.apply("prioritize"), "verified")
        self.assertEqual(self.apply("unprioritize", (*TARGET[:3], True)), "verified")
        for (opcode, params), desired, period in zip(
            self.dev.changes, [True, False], [3600, -1], strict=True
        ):
            self.assertEqual(opcode, 0x4013)
            self.assertEqual(
                params,
                {
                    "client_list": [
                        dict(
                            CLIENT,
                            space_id=1,
                            enable_priority=desired,
                            time_period=period,
                            remain_time=period,
                        )
                    ]
                },
            )

    def test_priority_conflicting_readback_is_unknown_and_never_retried(self):
        self.dev.row["time_period"] = 60
        self.assertEqual(self.apply("prioritize"), "unknown")
        self.assertEqual(len(self.dev.changes), 1)

    def test_locked_or_unconfigured_qos_blocks_priority(self):
        for key in ["has_set_bandwidth", "enable"]:
            self.dev.qos[key] = False
            self.assertIsNone(self.listing()[0][0]["priority"])
            with self.assertRaises(api.ProtocolError):
                self.apply("prioritize")
            self.dev.qos[key] = True
        self.dev.features.append({"id": "qos", "lock": 1})
        with self.assertRaises(api.ProtocolError):
            self.apply("prioritize")
        self.dev.features.append({"id": "client_list", "lock": 1})
        for action in (self.listing, lambda: self.apply("block")):
            with self.assertRaises(api.ProtocolError):
                action()
        self.assertFalse(self.dev.changes)

    def test_stale_priority_and_wrong_operation(self):
        self.dev.row["enable_priority"] = True
        with self.assertRaises(api.ProtocolError):
            self.apply("prioritize")
        for name in ("unblock", "unexpected"):
            with self.assertRaises(ValueError):
                self.apply(name)
        self.assertFalse(self.dev.changes)

    def test_lost_ack_and_failed_verification_never_retry(self):
        for effect in (None, EOFError):
            with patch.object(self.dev, "change", side_effect=effect) as call:
                self.assertEqual(self.apply("block"), "unknown")
                call.assert_called_once()
        with patch.object(self.dev, "change", side_effect=tmp.RouterError(-42)) as call:
            with self.assertRaises(api.RouterRejected):
                self.apply("block")
            call.assert_called_once()


class TransportTests(unittest.TestCase):
    def transport(self, body=b'{"error_code":0}', *, extra=0):
        obj = tmp.DecoTransport(Mock())
        obj._send = Mock()

        def respond():
            op, _, _, txid = obj._send.call_args.args[:4]
            return (
                tmp._BUSINESS.pack(
                    1, 2, op, tmp.PT_RESP, 0, txid, 0, len(body) + extra, 0
                )
                + body
            )

        obj._read_tmp5 = respond
        return obj

    def test_fixed_reads_and_network_quality_filter(self):
        obj = self.transport()
        for code in (0x4009, 0x401A, 0x4219, 0x4267, 0x4018, 0x4012, 0x4265, 0x4099):
            obj.read(code)
            req = json.loads(obj._send.call_args.args[2])
            self.assertNotIn("operation", req)
            self.assertEqual(
                req.get("params"),
                {"scan_type": ["network_quality"]} if code == 0x4265 else None,
            )
        with self.assertRaises(ValueError):
            obj.read(0x4017)
        with self.assertRaises(ValueError):
            obj.read(0x4265, {"scan_type": ["network_security"]})
        self.assertEqual(obj._send.call_count, 8)

    def test_exact_operation_one_submission_per_session(self):
        for opcode, operation, params in [
            (0x4017, "block", {"client_list": [CLIENT]}),
            (0x4019, "unblock", {"client_list": [MAC]}),
            (
                0x4013,
                "set",
                {
                    "client_list": [
                        dict(
                            CLIENT,
                            enable_priority=True,
                            time_period=3600,
                            remain_time=3600,
                            space_id=1,
                        )
                    ]
                },
            ),
            (0x401B, "set", {"enable": True}),
            (0x4008, "set", {"band5_1": {"guest": {"enable": False}}}),
            (0x4263, None, {"scan_type": ["network_quality"]}),
            (0x4266, None, {}),
        ]:
            with self.subTest(opcode=opcode):
                obj = self.transport()
                obj.change(opcode, params)
                payload = json.loads(obj._send.call_args.args[2])
                self.assertIsInstance(payload.pop("config_version"), int)
                self.assertEqual(payload.pop("params", {}), params)
                self.assertEqual(payload, {"operation": operation} if operation else {})
                with self.assertRaises(ValueError):
                    obj.change(0x401B, {"enable": False})
                with self.assertRaises(ValueError):
                    obj.submit_sms({"to": "+12025550129", "content": "QQ==", "time": 0})
                obj._send.assert_called_once()
                obj.read(0x4018)  # Readback remains possible.
                self.assertEqual(obj._send.call_count, 2)

    def test_priority_wire_units_are_seconds_and_no_other_durations_are_allowed(self):
        obj = self.transport()
        for period, remaining in (
            (60, 60),
            (3600, 60),
            (-1, -1),
            (3600.0, 3600),
            (7200, 7200),
        ):
            row = dict(
                CLIENT, enable_priority=True, time_period=period, remain_time=remaining
            )
            with self.assertRaises(ValueError):
                obj.change(0x4013, {"client_list": [row]})
        obj._send.assert_not_called()
        obj.change(
            0x4013,
            {
                "client_list": [
                    dict(
                        CLIENT, enable_priority=True, time_period=3600, remain_time=3600
                    )
                ]
            },
        )
        payload = json.loads(obj._send.call_args.args[2])["params"]["client_list"][0]
        self.assertEqual((payload["time_period"], payload["remain_time"]), (3600, 3600))

    def test_empty_oversized_or_malformed_ack_blocks_resubmit(self):
        for body, extra in [(b"", 0), (b"[]", 0), (b"{}", 4), (b"{}", 2**21)]:
            obj = self.transport(body, extra=extra)
            with self.assertRaises(tmp.BadFrame):
                obj.change(0x401B, {"enable": True})
            with self.assertRaises(ValueError):
                obj.change(0x401B, {"enable": True})
            obj._send.assert_called_once()

    def test_router_error_and_cross_operation_guard(self):
        obj = self.transport(body=b'{"error_code":-133,"msg":"router detail"}')
        with self.assertRaises(tmp.RouterError) as err:
            obj.change(0x401B, {"enable": False})
        self.assertEqual(err.exception.code, -133)
        self.assertNotIn("router detail", str(err.exception))
        obj = self.transport()
        obj.submit_sms({"to": "+12025550129", "content": "QQ==", "time": 0})
        with self.assertRaises(ValueError):
            obj.change(0x401B, {"enable": False})
        obj._send.assert_called_once()

    def test_unknown_or_mixed_changes_blocked_before_send(self):
        for opcode, params in [
            (tmp.OP_SEND, {}),
            (0x401A, {}),
            (0x4017, {"client_list": []}),
            (0x4017, {"client_list": [CLIENT] * 2}),
            (0x4017, {"client_list": [dict(CLIENT, other="unexpected")]}),
            (0x4019, {"client_list": [CLIENT]}),
            (0x4013, {"client_list": [dict(CLIENT, extra="wrong")]}),
            (0x401B, {"enable": True, "other": 1}),
            (0x401B, {"enable": True, "schedule": {"custom": 9}}),
            (0x4008, {"band5": {"host": {"enable": False}}}),
            (0x4008, {"band5": {"guest": {"enable": 1}}}),
            (
                0x4008,
                {
                    "band2_4": {"guest": {"enable": True}},
                    "band5": {"guest": {"enable": True}},
                },
            ),
            (0x4263, {"scan_type": ["other"]}),
            (0x4266, {"arbitrary": 1}),
        ]:
            with self.subTest(opcode=opcode, params=params):
                obj = self.transport()
                with self.assertRaises(ValueError):
                    obj.change(opcode, params)
                obj._send.assert_not_called()


class AdminActionTests(unittest.IsolatedAsyncioTestCase):
    """Call the actual Core admin wrapper and the registered action schemas."""

    async def asyncSetUp(self):
        self.user = SimpleNamespace(id="owner", is_admin=True, is_active=True)
        self.coord = SimpleNamespace(
            closing=False, execute=AsyncMock(side_effect=self.execute)
        )
        self.entry = SimpleNamespace(
            entry_id="gateway",
            options={"router_controls": True},
            runtime_data=self.coord,
            state=ConfigEntryState.LOADED,
        )
        self.handlers, self.writes = {}, []
        self.during_lock = None

        def register(domain, service, func, schema, *args, **kwargs):
            self.handlers[service] = (func, schema)

        self.hass = SimpleNamespace(
            auth=SimpleNamespace(async_get_user=AsyncMock(return_value=self.user)),
            services=SimpleNamespace(async_register=register),
            config_entries=SimpleNamespace(async_entries=lambda _: [self.entry]),
            async_run_hass_job=lambda job, call: job.target(call),
        )
        services.register(self.hass)

    async def execute(self, fn, *args, guard=None):
        if self.during_lock is not None:
            self.during_lock()
        if guard is not None:
            guard()
        if fn is clients.listing:
            return [{"name": "Radio", "ref": "token"}], {"token": TARGET}
        self.writes.append((fn, args))
        return {"status": "verified"}

    async def action(self, service="router_command", who="owner", **data):
        handler, schema = self.handlers[service]
        call = ServiceCall(
            self.hass,
            services.DOMAIN,
            service,
            schema({"entry_id": "gateway", **data}),
            Context(user_id=who),
            True,
        )
        return await handler(call)

    async def test_no_anonymous_or_non_admin_access(self):
        for who, active, admin in [
            (None, True, True),
            ("owner", True, False),
            ("owner", False, True),
        ]:
            self.user.is_active, self.user.is_admin = active, admin
            with self.subTest(who=who, active=active, admin=admin):
                with self.assertRaises(HomeAssistantError):
                    await self.action("client_controls", who)
                with self.assertRaises(HomeAssistantError):
                    await self.action(who=who, command="scan", confirm=True)
        self.coord.execute.assert_not_awaited()

    async def test_action_schemas_require_known_command_and_explicit_boolean(self):
        for data in [
            {"command": "scan"},
            {"command": "scan", "confirm": 1},
            {"command": "scan", "confirm": "true"},
            {"command": "unexpected", "confirm": True},
            {"command": "block", "target": {"client": "token"}, "confirm": True},
        ]:
            with self.assertRaises(services.vol.Invalid):
                await self.action(**data)
        with self.assertRaises(ServiceValidationError):
            await self.action(
                entry_id="different-gateway", command="scan", confirm=True
            )
        self.coord.execute.assert_not_awaited()

    async def test_opt_in_and_confirmation_required(self):
        with self.assertRaises(ServiceValidationError):
            await self.action(command="led_off", confirm=False)
        self.entry.options["router_controls"] = False
        with self.assertRaises(ServiceValidationError):
            await self.action("client_controls")
        with self.assertRaises(ServiceValidationError):
            await self.action(command="led_off", confirm=True)
        self.coord.execute.assert_not_awaited()

    async def test_recheck_opt_in_after_waiting(self):
        self.during_lock = lambda: self.entry.options.update(router_controls=False)
        with self.assertRaises(ServiceValidationError):
            await self.action(command="led_on", confirm=True)
        self.assertFalse(self.writes)

    async def test_no_client_listing_after_revocation_while_waiting(self):
        self.during_lock = lambda: self.entry.options.update(router_controls=False)
        with self.assertRaises(ServiceValidationError):
            await self.action("client_controls")
        self.assertFalse(self.writes)

    async def test_single_use_refs_and_scope(self):
        response = await self.action("client_controls")
        self.assertEqual(response, {"clients": [{"name": "Radio", "ref": "token"}]})
        for wrong in ("forged", MAC, None):
            with self.assertRaises(ServiceValidationError):
                args = {} if wrong is None else {"target": wrong}
                await self.action(command="block", confirm=True, **args)
        self.user.id = "second"
        with self.assertRaises(ServiceValidationError):
            await self.action(
                who="second", command="block", target="token", confirm=True
            )
        self.user.id = "owner"
        self.assertEqual(
            await self.action(command="block", target="token", confirm=True),
            {"status": "verified"},
        )
        with self.assertRaises(ServiceValidationError):
            await self.action(command="block", target="token", confirm=True)
        self.assertEqual(self.writes, [(clients.apply, ("block", TARGET))])

    async def test_reference_consumed_even_on_transport_failure(self):
        await self.action("client_controls")
        self.coord.execute.side_effect = api.CannotConnect()
        with self.assertRaises(HomeAssistantError):
            await self.action(command="block", target="token", confirm=True)
        self.coord.execute.side_effect = self.execute
        with self.assertRaises(ServiceValidationError):
            await self.action(command="block", target="token", confirm=True)
        self.assertFalse(self.writes)

    async def test_expired_refs(self):
        with patch.object(services, "monotonic", return_value=100):
            await self.action("client_controls")
        with (
            patch.object(services, "monotonic", return_value=221),
            self.assertRaises(ServiceValidationError),
        ):
            await self.action(command="block", target="token", confirm=True)
        self.assertFalse(self.writes)

    async def test_router_commands_pass_only_after_confirmation(self):
        await self.action(command="guest_off", target="band5_1", confirm=True)
        self.assertEqual(self.writes, [(router.apply, ("guest_off", "band5_1"))])


if __name__ == "__main__":
    unittest.main()
