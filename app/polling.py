import logging
import time

from app.config import Settings
from app.flow import Outgoing, handle
from app.max_api import MaxApiError, MaxClient
from app.updates import from_update

log = logging.getLogger(__name__)


def run_polling(settings: Settings, session_factory) -> None:
    client = MaxClient(settings.token)
    marker: int | None = None
    _drop_webhooks(client)
    log.info("ОООтдых слушает MAX длинным опросом")
    try:
        while True:
            try:
                page = client.get_updates(marker)
            except MaxApiError as exc:
                log.error("не удалось получить события: %s", exc)
                time.sleep(5 if exc.status != 401 else 30)
                continue
            except Exception:
                log.exception("сбой опроса")
                time.sleep(5)
                continue
            if page.get("marker") is not None:
                marker = page["marker"]
            for item in page.get("updates") or []:
                _deliver(client, session_factory, settings, item)
    finally:
        client.close()


def _drop_webhooks(client: MaxClient) -> None:
    # Пока висит webhook, длинный опрос для этого бота не работает.
    try:
        for item in client.subscriptions():
            url = item.get("url")
            if url:
                client.unsubscribe(url)
                log.info("снята webhook-подписка %s", url)
    except MaxApiError as exc:
        log.warning("не удалось проверить подписки: %s", exc)


def deliver_update(client: MaxClient, session_factory, settings: Settings, item: dict) -> None:
    _deliver(client, session_factory, settings, item)


def _deliver(client: MaxClient, session_factory, settings: Settings, item: dict) -> None:
    incoming = from_update(item)
    if incoming is None:
        return
    log.info("событие %s от пользователя %s", incoming.kind, incoming.max_user_id)
    with session_factory() as session:
        outgoing = handle(session, incoming, settings)
    _send(client, incoming, outgoing)


def _send(client: MaxClient, incoming, outgoing) -> None:
    try:
        if incoming.kind == "callback" and incoming.callback_id:
            client.answer_callback(incoming.callback_id, outgoing)
        else:
            client.send_message(incoming.max_user_id, outgoing)
    except MaxApiError as exc:
        log.error("не удалось ответить пользователю %s: %s", incoming.max_user_id, exc)
        if incoming.kind == "callback":
            try:
                client.send_message(incoming.max_user_id, outgoing)
            except MaxApiError as second:
                log.error("запасная отправка тоже не прошла: %s", second)
    for user_id, text in outgoing.also:
        try:
            client.send_message(user_id, Outgoing(text))
        except MaxApiError as exc:
            log.error("не удалось уведомить %s: %s", user_id, exc)
