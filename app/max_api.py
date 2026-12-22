"""Клиент Bot API MAX. Домен platform-api2.max.ru, токен только в заголовке Authorization."""

from __future__ import annotations

import httpx

from app.flow import Outgoing

API_ROOT = "https://platform-api2.max.ru"
UPDATE_TYPES = "message_created,message_callback,bot_started"


class MaxApiError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"MAX API {status}: {body[:300]}")
        self.status = status


class MaxClient:
    def __init__(self, token: str):
        self._http = httpx.Client(
            base_url=API_ROOT,
            headers={"Authorization": token},
            timeout=httpx.Timeout(10.0, read=40.0),
        )

    def close(self) -> None:
        self._http.close()

    def get_updates(self, marker: int | None, timeout: int = 25) -> dict:
        params: dict[str, str | int] = {
            "limit": 100,
            "timeout": timeout,
            "types": UPDATE_TYPES,
        }
        if marker is not None:
            params["marker"] = marker
        return self._request("GET", "/updates", params=params)

    def send_message(self, user_id: int, outgoing: Outgoing) -> dict:
        return self._request(
            "POST",
            "/messages",
            params={"user_id": user_id},
            json=_body(outgoing),
        )

    def answer_callback(self, callback_id: str, outgoing: Outgoing) -> dict:
        payload: dict = {"message": _body(outgoing)}
        if outgoing.toast:
            payload["notification"] = outgoing.toast[:400]
        return self._request(
            "POST",
            "/answers",
            params={"callback_id": callback_id},
            json=payload,
        )

    def subscriptions(self) -> list[dict]:
        data = self._request("GET", "/subscriptions")
        items = data.get("subscriptions") or []
        return items if isinstance(items, list) else []

    def unsubscribe(self, url: str) -> dict:
        return self._request("DELETE", "/subscriptions", params={"url": url})

    def subscribe(self, url: str, secret: str) -> dict:
        return self._request(
            "POST",
            "/subscriptions",
            json={
                "url": url,
                "secret": secret,
                "update_types": ["message_created", "message_callback", "bot_started"],
            },
        )

    def _request(self, method: str, path: str, **kwargs) -> dict:
        response = self._http.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise MaxApiError(response.status_code, response.text)
        if not response.content:
            return {}
        data = response.json()
        return data if isinstance(data, dict) else {"result": data}


def _body(outgoing: Outgoing) -> dict:
    # Пустой список вложений снимает старые кнопки при правке сообщения.
    return {
        "text": outgoing.text[:4000],
        "attachments": [
            {
                "type": "inline_keyboard",
                "payload": {
                    "buttons": [
                        [
                            {"type": "callback", "text": label[:128], "payload": payload[:1024]}
                            for label, payload in row
                        ]
                        for row in outgoing.buttons
                    ]
                },
            }
        ]
        if outgoing.buttons
        else [],
    }
