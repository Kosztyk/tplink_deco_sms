"""Owner-authorized SMS mailbox actions for the original Inbox/Sent interface.

Only an explicit request may mutate a message. The normal polling and mailbox
listing paths never call this module. No sender, recipient or message body leaves
a mutation request.
"""

from __future__ import annotations

from . import _transport as tmp
from . import api


def _result(status: str, unread: int | None = None, affected: int = 0) -> dict:
    return {"status": status, "unread_messages": unread, "affected": affected}


def _count(client: tmp.DecoTransport) -> int | None:
    overview = client.read(tmp.OP_OVERVIEW)
    if not isinstance(overview, dict):
        return None
    return api._integer(overview.get("unread_messages"))


def _validate(command, box, message_id, timestamp, from_id):
    """Refuse unspecified targets or any attempt to delete more than one SMS."""
    if command not in ("read", "read_all", "delete"):
        raise ValueError("Invalid SMS command")
    if box not in ("inbox", "outbox") or (box == "outbox" and command != "delete"):
        raise ValueError("Invalid SMS box")
    if command == "read_all":
        if any(v is not None for v in (message_id, timestamp, from_id)):
            raise ValueError("Cannot combine one message with all messages")
        return
    if type(message_id) is not int or api._integer(message_id) is None:
        raise ValueError("Invalid SMS ID")
    if type(timestamp) is not int or api._integer(timestamp, 0xFFFFFFFF) is None:
        raise ValueError("Invalid SMS timestamp")
    if from_id is not None and (
        type(from_id) is not int or api._integer(from_id) is None
    ):
        raise ValueError("Invalid SMS cursor")


def _match(page: dict, message_id: int, timestamp: int):
    rows = [r for r in page["messages"] if r["id"] == message_id]
    if len(rows) != 1 or rows[0]["time"] != timestamp:
        raise api.ProtocolError
    return rows[0]


def _unread_ids(client, count: int) -> list[int]:
    """Collect only explicit unread IDs, fail closed on ambiguous pagination."""
    if count > tmp.MAX_MARK_IDS:
        raise api.ProtocolError
    seen: set[int] = set()
    unread: list[int] = []
    cursor = None
    for _ in range(32):
        page = api._page(client, api._mailbox_params("inbox", 8, None, cursor))
        rows = page["messages"]
        for row in rows:
            mid = row["id"]
            if mid in seen:
                raise api.ProtocolError
            seen.add(mid)
            if row["unread"]:
                unread.append(mid)
        if len(unread) == count:
            return unread
        if not rows or not page["more"] or len(unread) > count:
            break
        cursor = rows[-1]["id"]
    raise api.ProtocolError


def apply(
    host: str,
    email: str,
    password: str,
    fingerprint: str,
    command: str,
    box: str = "inbox",
    message_id: int | None = None,
    timestamp: int | None = None,
    from_id: int | None = None,
    *,
    port: int = tmp.TMP_PORT,
) -> dict:
    """Reread targets, change once and verify with a fresh mailbox read."""
    _validate(command, box, message_id, timestamp, from_id)
    params = api._mailbox_params(box, 8, None, from_id)
    attempted = acknowledged = False
    count = None
    try:
        with api._connection(host, email, password, fingerprint, port) as client:
            features = api._mailbox_features(client)
            # Never guess a write format from an ID-only backup capability.
            if features["sms"].get("version") != 1:
                raise api.UnsupportedSMS
            if command == "read_all":
                expected = _count(client)
                if expected is None:
                    raise api.ProtocolError
                if not expected:
                    return _result("unchanged", 0)
                ids = _unread_ids(client, expected)
                if _count(client) != expected:
                    raise api.ProtocolError
            else:
                before = api._page(client, params)
                row = _match(before, message_id, timestamp)
                if command == "read" and not row["unread"]:
                    return _result("unchanged", _count(client))
                ids = [message_id]

            attempted = True
            if command == "delete":
                client.change(tmp.OP_DELETE_SMS, {"box": box, "delete_messages": ids})
            else:
                client.change(tmp.OP_MARK_READ, {"mark_read_messages": ids})
            acknowledged = True
            count = _count(client)
            if command == "read_all":
                verified = count == 0
            else:
                after = api._page(client, params)
                if command == "delete":
                    verified = (
                        before["sum"] is not None
                        and after["sum"] == before["sum"] - 1
                        and all(r["id"] != message_id for r in after["messages"])
                    )
                else:
                    verified = not _match(after, message_id, timestamp)["unread"]
            if verified:
                return _result("verified", count, len(ids))
    except api.RouterRejected:
        if not acknowledged:
            raise
    except (api.CannotConnect, api.ProtocolError):
        if not attempted:
            raise
    return _result("unknown", count)
