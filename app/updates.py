"""Разбор объекта Update из Bot API MAX."""

from app.flow import Incoming


def from_update(data: dict) -> Incoming | None:
    kind = data.get("update_type")
    if kind == "bot_started":
        user = data.get("user") or {}
        if "user_id" not in user:
            return None
        return _person(user, kind="start")
    if kind == "message_created":
        message = data.get("message") or {}
        sender = message.get("sender") or {}
        if sender.get("is_bot") or "user_id" not in sender:
            return None
        body = message.get("body") or {}
        incoming = _person(sender, kind="text")
        incoming.text = body.get("text") or ""
        return incoming
    if kind == "message_callback":
        callback = data.get("callback") or {}
        user = callback.get("user") or {}
        if "user_id" not in user:
            return None
        incoming = _person(user, kind="callback")
        incoming.payload = str(callback.get("payload") or "")
        incoming.callback_id = str(callback.get("callback_id") or "")
        return incoming
    return None


def _person(user: dict, kind: str) -> Incoming:
    return Incoming(
        max_user_id=int(user["user_id"]),
        first_name=str(user.get("first_name") or user.get("name") or ""),
        last_name=str(user.get("last_name") or ""),
        username=user.get("username") or None,
        kind=kind,
    )
