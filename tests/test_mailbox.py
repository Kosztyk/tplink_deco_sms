"""Simulate the Deco SMS v1 mailbox including stale pages and lost replies."""

from __future__ import annotations

import json
import unittest
from unittest.mock import Mock, patch

from custom_components.tplink_deco_sms import _transport as tmp
from custom_components.tplink_deco_sms import api, mailbox

_GATEWAY = ("192.168.10.1", "demo@example.invalid", "synthetic", "A" * 64)


def _row(i, unread=True):
    return {"id": i, "time": 12000 + i, "unread": unread, "content": "U2FtcGxl"}


class _Client:
    def __init__(self):
        self.features = [{"id": "sms", "ver_code": 1, "lock": 0}]
        self.backup = []
        self.rows = {
            "inbox": [_row(42), _row(41), _row(40, False)],
            "outbox": [_row(7, False)],
        }
        self.writes = []
        self.after = None
        self.reject = None
        self.ignore = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, opcode, params=None):
        if opcode == tmp.OP_NEGOTIATE:
            return {"component_list": self.features}
        if opcode == tmp.OP_MODE:
            return {
                "mode": "router",
                "backup_list": [
                    {
                        "mode": "router",
                        "type": "lte",
                        "enable": True,
                        "backup_component_list": self.backup,
                    }
                ],
            }
        if opcode == tmp.OP_OVERVIEW:
            return {"unread_messages": sum(r["unread"] for r in self.rows["inbox"])}
        if opcode == tmp.OP_LIST:
            messages = self.rows[params["box"]]
            start = 0
            if (cursor := params.get("from_id")) is not None:
                start = next(
                    (i + 1 for i, r in enumerate(messages) if r["id"] == cursor),
                    len(messages),
                )
            return {
                "sum": len(messages),
                "message_list": [
                    dict(r) for r in messages[start : start + params["amount"]]
                ],
                "more": start + params["amount"] < len(messages),
            }
        raise AssertionError("Unexpected read")

    def change(self, opcode, params):
        self.writes.append((opcode, params))
        if self.reject is not None:
            raise tmp.RouterError(self.reject)
        if not self.ignore:
            if opcode == tmp.OP_MARK_READ:
                for row in self.rows["inbox"]:
                    if row["id"] in params["mark_read_messages"]:
                        row["unread"] = False
            elif opcode == tmp.OP_DELETE_SMS:
                old = self.rows[params["box"]]
                self.rows[params["box"]] = [
                    r for r in old if r["id"] not in params["delete_messages"]
                ]
            else:
                raise AssertionError("Unexpected change")
        if self.after is not None:
            self.after(self)


class MailboxTest(unittest.TestCase):
    def setUp(self):
        self.client = _Client()
        self.session = self.enterContext(
            patch.object(tmp, "session", return_value=self.client)
        )

    def apply(self, *args):
        return mailbox.apply(*_GATEWAY, *args, port=22)

    def test_require_exact_arguments(self):
        for args in (
            ("other",),
            ("delete",),
            ("delete", "inbox", 42),
            ("read", "inbox", True, 12042),
            ("read", "inbox", 42, False),
            ("read", "inbox", -1, 12042),
            ("read", "inbox", 42, 12042, -1),
            ("read", "inbox", "42", 12042),
            ("read", "outbox", 7, 12007),
            ("read_all", "outbox"),
            ("read_all", "inbox", 42, 12042),
            ("delete", "unknown", 42, 12042),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.apply(*args)
        self.session.assert_not_called()

    def test_guard_unusable_capability(self):
        for version, lock in ((1, 1), (2, 0), (0, 0)):
            self.client.features = [{"id": "sms", "ver_code": version, "lock": lock}]
            with (
                self.subTest(version=version, lock=lock),
                self.assertRaises(api.UnsupportedSMS),
            ):
                self.apply("read", "inbox", 42, 12042)
        self.assertEqual(self.client.writes, [])

    def test_old_id_reuse_or_duplicate(self):
        with self.assertRaises(api.ProtocolError):
            self.apply("delete", "inbox", 42, 11999)
        self.client.rows["inbox"].append(_row(42))
        with self.assertRaises(api.ProtocolError):
            self.apply("read", "inbox", 42, 12042)
        self.assertEqual(self.client.writes, [])

    def test_already_read(self):
        result = self.apply("read", "inbox", 40, 12040)
        self.assertEqual(
            result, {"status": "unchanged", "unread_messages": 2, "affected": 0}
        )
        self.assertEqual(self.client.writes, [])

    def test_poll_or_list_never_marks_read(self):
        self.assertTrue(api.list_messages(*_GATEWAY, port=22)["messages"][0]["unread"])
        self.assertTrue(api._recent(self.client, None)["messages"][0]["unread"])
        self.assertEqual(self.client.writes, [])

    def test_lte_backup_exposes_verified_mailbox(self):
        self.client.backup = self.client.features
        self.client.features = [
            {"id": "operation_mode", "ver_code": 2},
            {"id": "cellular_data", "ver_code": 1},
        ]
        result = self.apply("read", "inbox", 42, 12042)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(self.client.writes, [(0x42CE, {"mark_read_messages": [42]})])

    def test_id_only_backup_cannot_enable_deletion(self):
        self.client.backup = [{"id": "sms"}]
        self.client.features = [{"id": "operation_mode", "ver_code": 2}]
        with self.assertRaises(api.UnsupportedSMS):
            self.apply("delete", "inbox", 42, 12042)
        self.assertFalse(self.client.writes)

    def test_selected_read(self):
        result = self.apply("read", "inbox", 42, 12042)
        self.assertEqual(self.client.writes, [(0x42CE, {"mark_read_messages": [42]})])
        self.assertEqual(
            result, {"status": "verified", "affected": 1, "unread_messages": 1}
        )
        self.assertFalse(self.client.rows["inbox"][0]["unread"])
        self.assertTrue(self.client.rows["inbox"][1]["unread"])

    def test_selection_on_second_page(self):
        self.client.rows["inbox"] = [_row(i) for i in range(13, 0, -1)]
        with self.assertRaises(api.ProtocolError):
            self.apply("read", "inbox", 4, 12004)
        result = self.apply("read", "inbox", 4, 12004, 6)
        self.assertEqual(self.client.writes, [(0x42CE, {"mark_read_messages": [4]})])
        self.assertEqual(
            result, {"status": "verified", "affected": 1, "unread_messages": 12}
        )

    def test_only_one_deletion_and_correct_folder(self):
        result = self.apply("delete", "outbox", 7, 12007)
        self.assertEqual(
            self.client.writes, [(0x42CD, {"box": "outbox", "delete_messages": [7]})]
        )
        self.assertEqual(
            result, {"status": "verified", "affected": 1, "unread_messages": 2}
        )
        self.assertEqual(len(self.client.rows["inbox"]), 3)
        result = self.apply("delete", "inbox", 41, 12041)
        self.assertEqual(
            result, {"status": "verified", "affected": 1, "unread_messages": 1}
        )

    def test_read_all_enumerates_only_current_unread_ids(self):
        self.client.rows["inbox"] = [_row(i, i % 2 == 1) for i in range(21, 0, -1)]
        result = self.apply("read_all")
        self.assertEqual(
            self.client.writes,
            [(0x42CE, {"mark_read_messages": list(range(21, 0, -2))})],
        )
        self.assertEqual(
            result, {"status": "verified", "affected": 11, "unread_messages": 0}
        )
        self.assertEqual(self.apply("read_all")["status"], "unchanged")
        self.assertEqual(len(self.client.writes), 1)

    def test_over_limit_or_repeated_page_refused(self):
        self.client.rows["inbox"] = [_row(i) for i in range(tmp.MAX_MARK_IDS + 1)]
        with self.assertRaises(api.ProtocolError):
            self.apply("read_all")
        self.client.rows["inbox"] = [_row(i) for i in range(8)] * 2
        with self.assertRaises(api.ProtocolError):
            self.apply("read_all")
        self.assertFalse(self.client.writes)

    def test_concurrent_arrival_during_read_all(self):
        self.client.after = lambda client: client.rows["inbox"].insert(0, _row(43))
        result = self.apply("read_all")
        self.assertEqual(
            result, {"status": "unknown", "affected": 0, "unread_messages": 1}
        )
        self.assertTrue(self.client.rows["inbox"][0]["unread"])
        self.assertEqual(len(self.client.writes), 1)

    def test_unchanged_router_state_never_falsely_verified(self):
        self.client.ignore = True
        for args in (
            ("read", "inbox", 42, 12042),
            ("delete", "inbox", 42, 12042),
            ("read_all",),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.apply(*args)["status"], "unknown")
        self.assertEqual(len(self.client.writes), 3)

    def test_command_error_propagates_but_no_retry(self):
        self.client.reject = -5
        with self.assertRaises(api.RouterRejected):
            self.apply("delete", "inbox", 42, 12042)
        self.assertEqual(len(self.client.writes), 1)

    def test_lost_reply_never_retries(self):
        self.client.after = Mock(side_effect=EOFError)
        result = self.apply("delete", "inbox", 42, 12042)
        self.assertEqual(
            result, {"status": "unknown", "affected": 0, "unread_messages": None}
        )
        self.assertEqual(len(self.client.writes), 1)


class TransportTests(unittest.TestCase):
    def transport(self, body=b'{"error_code":0,"result":true}'):
        obj = tmp.DecoTransport(Mock())
        obj._send = Mock()

        def respond():
            op, _, _, txid = obj._send.call_args.args[:4]
            return (
                tmp._BUSINESS.pack(1, 2, op, tmp.PT_RESP, 0, txid, 0, len(body), 0)
                + body
            )

        obj._read_tmp5 = respond
        return obj

    def test_exact_arguments_ever_only_one_change(self):
        for op, params in (
            (0x42CE, {"mark_read_messages": [42, 41]}),
            (0x42CD, {"box": "inbox", "delete_messages": [41]}),
        ):
            obj = self.transport()
            obj.change(op, params)
            req = json.loads(obj._send.call_args.args[2])
            self.assertIsInstance(req.pop("config_version"), int)
            self.assertEqual(req, {"params": params})
            with self.assertRaises(ValueError):
                obj.change(op, params)
            with self.assertRaises(ValueError):
                obj.read(op)
            obj._send.assert_called_once()

    def test_validation(self):
        for op, params in (
            (0x42CD, {"box": "inbox", "delete_messages": [1, 2]}),
            (0x42CD, {"box": "all", "delete_messages": [1]}),
            (0x42CD, {"delete_messages": [1]}),
            (0x42CD, {"box": "inbox", "delete_messages": [-1]}),
            (0x42CE, {"mark_read_messages": [42, 42]}),
            (0x42CE, {"mark_read_messages": [False]}),
            (0x42CE, {"mark_read_messages": []}),
            (0x42CE, {"mark_read_messages": "all"}),
            (0x42CE, {"mark_read_messages": [1], "box": "outbox"}),
            (0x42CE, {"mark_read_messages": list(range(tmp.MAX_MARK_IDS + 1))}),
        ):
            obj = self.transport()
            with self.subTest(op=op, params=params), self.assertRaises(ValueError):
                obj.change(op, params)
            obj._send.assert_not_called()

    def test_negative_ack_never_replayed(self):
        for body in (b'{"result":false}', b"null", b""):
            obj = self.transport(body)
            with self.assertRaises(tmp.BadFrame):
                obj.change(0x42CE, {"mark_read_messages": [4]})
            with self.assertRaises(ValueError):
                obj.change(0x42CE, {"mark_read_messages": [4]})
            obj._send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
