from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.config import Settings
from app.db import init_database, make_engine, make_session
from app.flow import Incoming, handle
from app.max_api import _body
from app.models import Event, Kind, Location, Response, Subkind
from app.updates import from_update

NOW = datetime(2026, 12, 10, 12, 0, 0)


def _settings(**kwargs) -> Settings:
    values = dict(
        token="",
        database_url="sqlite://",
        admin_ids=frozenset({7}),
        webhook_url="",
        webhook_secret="",
        webhook_host="127.0.0.1",
        webhook_port=8080,
        create_limit=5,
        create_window_sec=3600,
    )
    values.update(kwargs)
    return Settings(**values)


def _db():
    engine = make_engine("sqlite://")
    init_database(engine)
    return make_session(engine)()


def _press(session, user_id, name, payload, settings=None, now=NOW):
    return handle(
        session,
        Incoming(max_user_id=user_id, first_name=name, kind="callback", payload=payload),
        settings or _settings(),
        now=now,
    )


def _say(session, user_id, name, text, settings=None, now=NOW):
    return handle(
        session,
        Incoming(max_user_id=user_id, first_name=name, kind="text", text=text),
        settings or _settings(),
        now=now,
    )


def _publish(session, user_id, name, title, place="gorky", moment=NOW, settings=None):
    _press(session, user_id, name, "new", settings, moment)
    _press(session, user_id, name, "k:sport", settings, moment)
    _press(session, user_id, name, "s:football", settings, moment)
    _press(session, user_id, name, f"l:{place}", settings, moment)
    _say(session, user_id, name, title, settings, moment)
    _say(session, user_id, name, "После пар у главного входа", settings, moment)
    preview = _press(session, user_id, name, "w:tonight", settings, moment)
    published = _press(session, user_id, name, "ok", settings, moment)
    return preview, published


def test_create_stores_links_not_repeated_names():
    session = _db()
    preview, published = _publish(session, 1, "Захар", "Футбол после пар")
    assert "Спорт — Футбол" in preview.text
    assert "Парк Горького" in preview.text
    assert "10 декабря, 19:00" in preview.text
    assert "опубликована" in published.text
    event = session.scalar(select(Event))
    assert event.title == "Футбол после пар"
    assert session.get(Kind, event.kind_id).code == "sport"
    assert session.get(Subkind, event.subkind_id).code == "football"
    assert session.get(Location, event.location_id).code == "gorky"


def test_title_is_stored_as_text():
    session = _db()
    nasty = "Матч '; DROP TABLE events; --"
    _publish(session, 1, "Захар", nasty)
    assert session.scalar(select(func.count()).select_from(Event)) == 1
    assert session.scalar(select(Event).where(Event.title == nasty)) is not None


def test_subkind_from_another_kind_is_rejected():
    session = _db()
    _press(session, 1, "Захар", "new")
    _press(session, 1, "Захар", "k:sport")
    answer = _press(session, 1, "Захар", "s:cinema")
    assert "не относится" in answer.text
    labels = [label for row in answer.buttons for label, _payload in row]
    assert "Футбол" in labels
    assert session.scalar(select(func.count()).select_from(Event)) == 0


def test_next_advances_and_again_repeats():
    session = _db()
    _publish(session, 1, "Захар", "Первый матч", moment=NOW)
    _publish(session, 1, "Захар", "Второй матч", moment=NOW + timedelta(hours=1))
    first = _press(session, 2, "Виталий", "see:all", now=NOW + timedelta(hours=1))
    assert "Второй матч" in first.text
    assert "1 из 2" in first.text
    again = _press(session, 2, "Виталий", "again", now=NOW + timedelta(hours=1))
    assert "Второй матч" in again.text
    assert "1 из 2" in again.text
    nxt = _press(session, 2, "Виталий", "next", now=NOW + timedelta(hours=1))
    assert "Первый матч" in nxt.text
    assert "2 из 2" in nxt.text
    end = _press(session, 2, "Виталий", "next", now=NOW + timedelta(hours=1))
    assert "последнее" in end.text
    rewind = _press(session, 2, "Виталий", "rewind", now=NOW + timedelta(hours=1))
    assert "Второй матч" in rewind.text


def test_location_filter_shows_only_that_place():
    session = _db()
    _publish(session, 1, "Захар", "Матч в парке", place="gorky")
    _publish(session, 1, "Захар", "Прогулка у Дона", place="don", moment=NOW + timedelta(minutes=5))
    card = _press(session, 2, "Виталий", "fl:don")
    assert "Прогулка у Дона" in card.text
    assert "Матч в парке" not in card.text
    assert "1 из 1" in card.text


def test_respond_once_and_not_to_yourself():
    session = _db()
    _publish(session, 1, "Захар", "Футбол после пар")
    event = session.scalar(select(Event))
    _press(session, 1, "Захар", "see:all")
    own = _press(session, 1, "Захар", f"go:{event.id}")
    assert own.toast == "На свою заявку откликнуться нельзя"
    guest = _press(session, 2, "Виталий", "see:all")
    assert "Откликнуться" in [label for row in guest.buttons for label, _payload in row]
    joined = _press(session, 2, "Виталий", f"go:{event.id}")
    assert joined.toast == "Отклик отправлен"
    assert joined.also == [(1, "Виталий откликнулся на «Футбол после пар».")]
    assert "Вы в списке" in joined.text
    repeat = _press(session, 2, "Виталий", f"go:{event.id}")
    assert repeat.toast == "Вы уже откликнулись"
    assert session.scalar(select(func.count()).select_from(Response)) == 1


def test_closed_event_leaves_the_feed():
    session = _db()
    _publish(session, 1, "Захар", "Футбол после пар")
    event = session.scalar(select(Event))
    closed = _press(session, 1, "Захар", f"shut:{event.id}")
    assert "закрыта" in closed.text
    feed = _press(session, 2, "Виталий", "see:all")
    assert "нет открытых заявок" in feed.text


def test_create_limit():
    session = _db()
    settings = _settings(create_limit=1)
    _publish(session, 1, "Захар", "Первый матч", settings=settings)
    _press(session, 1, "Захар", "new", settings)
    _press(session, 1, "Захар", "k:sport", settings)
    _press(session, 1, "Захар", "s:football", settings)
    _press(session, 1, "Захар", "l:gorky", settings)
    _say(session, 1, "Захар", "Второй матч", settings)
    _say(session, 1, "Захар", "-", settings)
    _press(session, 1, "Захар", "w:none", settings)
    denied = _press(session, 1, "Захар", "ok", settings)
    assert "не больше 1" in denied.text
    assert session.scalar(select(func.count()).select_from(Event)) == 1


def test_block_and_unblock():
    session = _db()
    blocked = _say(session, 7, "Владимир", "/block 55")
    assert "закрыт" in blocked.text
    guest = handle(
        session,
        Incoming(max_user_id=55, first_name="Оля", kind="start"),
        _settings(),
        now=NOW,
    )
    assert "закрыт" in guest.text
    _say(session, 7, "Владимир", "/unblock 55")
    opened = handle(
        session,
        Incoming(max_user_id=55, first_name="Оля", kind="start"),
        _settings(),
        now=NOW,
    )
    assert "ОООтдых" in opened.text


def test_stranger_cannot_block():
    session = _db()
    answer = _say(session, 3, "Оля", "/block 1")
    assert "только для организаторов" in answer.text


def test_update_parser_reads_callback_payload():
    incoming = from_update(
        {
            "update_type": "message_callback",
            "callback": {
                "callback_id": "cb-1",
                "payload": "see:all",
                "user": {"user_id": 42, "first_name": "Оля"},
            },
        }
    )
    assert incoming is not None
    assert incoming.max_user_id == 42
    assert incoming.kind == "callback"
    assert incoming.payload == "see:all"
    assert incoming.callback_id == "cb-1"


def test_keyboard_uses_callback_buttons():
    body = _body(
        handle(
            _db(),
            Incoming(max_user_id=1, first_name="Захар", kind="start"),
            _settings(),
            now=NOW,
        )
    )
    buttons = body["attachments"][0]["payload"]["buttons"]
    assert body["attachments"][0]["type"] == "inline_keyboard"
    assert buttons[0][0]["type"] == "callback"
    assert buttons[0][0]["payload"] == "new"
