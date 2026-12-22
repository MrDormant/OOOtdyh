"""Сценарии бота: меню, заявка, лента «следующий / ещё раз», отклик."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clock import fmt_when, parse_when, tonight, tomorrow_evening, utcnow, weekend_noon
from app.config import Settings
from app.models import CreateHit, Dialog, Event, Kind, Location, Response, Subkind, User

Buttons = list[list[tuple[str, str]]]


@dataclass
class Incoming:
    max_user_id: int
    first_name: str = ""
    last_name: str = ""
    username: str | None = None
    kind: str = "text"
    text: str = ""
    payload: str = ""
    callback_id: str = ""


@dataclass
class Outgoing:
    text: str
    buttons: Buttons = field(default_factory=list)
    toast: str | None = None
    also: list[tuple[int, str]] = field(default_factory=list)


def handle(
    session: Session,
    incoming: Incoming,
    settings: Settings,
    now: datetime | None = None,
) -> Outgoing:
    moment = now or utcnow()
    try:
        outgoing = _dispatch(session, incoming, settings, moment)
        session.commit()
        return outgoing
    except Exception:
        session.rollback()
        raise


def _dispatch(session: Session, incoming: Incoming, settings: Settings, now: datetime) -> Outgoing:
    user = _user(session, incoming)
    dialog = _dialog(session, user)
    if user.is_blocked:
        return Outgoing("Доступ к боту закрыт. Если это ошибка, напишите организаторам.")

    command = _command(incoming.text)
    if incoming.kind == "start" or command in {"/start", "старт", "меню", "начать"}:
        _clear(dialog)
        return _menu(user)
    if command in {"/cancel", "отмена"}:
        _clear(dialog)
        return _menu(user, "Черновик сброшен.")
    if command in {"/block", "/unblock"}:
        return _admin(session, incoming, settings, command)

    if incoming.kind == "callback":
        return _payload(session, user, dialog, incoming.payload.strip(), settings, now)
    return _text(session, user, dialog, incoming.text.strip(), settings, now)


def _user(session: Session, incoming: Incoming) -> User:
    user = session.scalar(select(User).where(User.max_user_id == incoming.max_user_id))
    if user is None:
        user = User(max_user_id=incoming.max_user_id)
        session.add(user)
        session.flush()
    if incoming.first_name:
        user.first_name = incoming.first_name[:128]
    if incoming.last_name:
        user.last_name = incoming.last_name[:128]
    if incoming.username:
        user.username = incoming.username[:64]
    return user


def _dialog(session: Session, user: User) -> Dialog:
    dialog = session.get(Dialog, user.id)
    if dialog is None:
        dialog = Dialog(user_id=user.id, step="menu")
        session.add(dialog)
        session.flush()
    return dialog


def _clear(dialog: Dialog) -> None:
    dialog.step = "menu"
    dialog.kind_id = None
    dialog.subkind_id = None
    dialog.location_id = None
    dialog.title = None
    dialog.details = None
    dialog.starts_at = None
    dialog.browse_kind_id = None
    dialog.browse_location_id = None
    dialog.browse_ids = "[]"
    dialog.browse_index = 0


def _command(text: str) -> str:
    chunk = text.strip().split()
    if not chunk:
        return ""
    word = chunk[0].lower()
    if word.startswith("/"):
        word = word.split("@", 1)[0]
    return word


def _menu(user: User, prefix: str = "") -> Outgoing:
    name = user.first_name or "друг"
    body = (
        "ОООтдых\n\n"
        f"{name}, здесь студенты ДГТУ собирают компанию: спорт, учёба, прогулки, еда, игры.\n\n"
        "Создайте заявку или листайте уже открытые мероприятия."
    )
    if prefix:
        body = prefix + "\n\n" + body
    return Outgoing(
        body,
        [
            [("Создать заявку", "new")],
            [("Смотреть мероприятия", "browse")],
            [("Мои заявки", "mine")],
            [("Мои отклики", "replies")],
        ],
    )


def _menu_row() -> Buttons:
    return [[("В меню", "menu")]]


def _admin(session: Session, incoming: Incoming, settings: Settings, command: str) -> Outgoing:
    if incoming.max_user_id not in settings.admin_ids:
        return Outgoing("Эта команда только для организаторов.", [[("В меню", "menu")]])
    parts = incoming.text.strip().split()
    if len(parts) != 2 or not parts[1].isdigit():
        return Outgoing("Формат: /block 123456 или /unblock 123456")
    target_id = int(parts[1])
    target = session.scalar(select(User).where(User.max_user_id == target_id))
    if target is None:
        target = User(max_user_id=target_id, is_blocked=command == "/block")
        session.add(target)
    else:
        target.is_blocked = command == "/block"
    verb = "закрыт" if command == "/block" else "снова открыт"
    return Outgoing(f"Доступ пользователя {target_id} {verb}.", [[("В меню", "menu")]])


def _payload(
    session: Session,
    user: User,
    dialog: Dialog,
    payload: str,
    settings: Settings,
    now: datetime,
) -> Outgoing:
    action, arg = (payload.split(":", 1) + [""])[:2] if payload else ("", "")
    if payload == "menu":
        _clear(dialog)
        return _menu(user)
    if payload == "new":
        _clear(dialog)
        dialog.step = "kind"
        return _kinds()
    if action == "k" and dialog.step == "kind":
        return _pick_kind(session, dialog, arg)
    if action == "s" and dialog.step == "subkind":
        return _pick_subkind(session, dialog, arg)
    if action == "l" and dialog.step == "location":
        return _pick_location(session, dialog, arg)
    if action == "w" and dialog.step == "when":
        return _pick_when(session, dialog, arg, now)
    if payload == "ok" and dialog.step == "confirm":
        return _publish(session, user, dialog, settings, now)
    if payload == "browse":
        dialog.step = "browse_pick"
        return _browse_pick()
    if payload == "see:all":
        return _load_browse(session, dialog, None, None)
    if payload == "see:kind":
        dialog.step = "filter_kind"
        return _filter_kinds()
    if payload == "see:loc":
        dialog.step = "filter_location"
        return _filter_locations(session)
    if action == "fk":
        kind = _kind(session, arg)
        if kind is None:
            return _browse_pick()
        return _load_browse(session, dialog, kind.id, None)
    if action == "fl":
        location = _location(session, arg)
        if location is None:
            return _browse_pick()
        return _load_browse(session, dialog, None, location.id)
    if payload == "next" and dialog.step == "browse":
        return _next(session, user, dialog)
    if payload == "again" and dialog.step == "browse":
        return _card(session, user, dialog)
    if payload == "rewind":
        return _load_browse(session, dialog, dialog.browse_kind_id, dialog.browse_location_id)
    if action == "go":
        return _respond(session, user, dialog, arg)
    if action == "shut":
        return _close(session, user, dialog, arg)
    if payload == "mine":
        return _mine(session, user)
    if payload == "replies":
        return _replies(session, user)
    return _wrong_step(session, user, dialog)


def _text(
    session: Session,
    user: User,
    dialog: Dialog,
    text: str,
    settings: Settings,
    now: datetime,
) -> Outgoing:
    if dialog.step == "title":
        return _take_title(session, dialog, text)
    if dialog.step == "details":
        return _take_details(session, dialog, text)
    if dialog.step == "when_text":
        parsed = parse_when(text, now)
        if parsed is None:
            return Outgoing(
                "Не разобрал дату. Напишите её так: 15.12 18:00 или 15.12.2026 18:00. "
                "Время должно быть впереди. Чтобы выйти, напишите «отмена».",
                _menu_row(),
            )
        dialog.starts_at = parsed
        dialog.step = "confirm"
        return _confirm(session, dialog)
    if not text:
        return _screen(session, user, dialog)
    screen = _screen(session, user, dialog)
    screen.text = "Сейчас нужна кнопка под сообщением.\n\n" + screen.text
    return screen


def _wrong_step(session: Session, user: User, dialog: Dialog) -> Outgoing:
    screen = _screen(session, user, dialog)
    screen.text = "Эта кнопка сейчас не подходит. Продолжите текущий шаг.\n\n" + screen.text
    return screen


def _screen(session: Session, user: User, dialog: Dialog) -> Outgoing:
    step = dialog.step
    if step == "kind":
        return _kinds()
    if step == "subkind":
        return _subkinds(session, dialog)
    if step == "location":
        return _locations(session)
    if step == "title":
        return Outgoing(
            "Напишите название заявки, от 3 до 120 символов. Например: «Футбол после пар».",
            _menu_row(),
        )
    if step == "details":
        return Outgoing(
            "Напишите, кого зовёте и куда подходить. Если подробности не нужны, отправьте «-».",
            _menu_row(),
        )
    if step == "when":
        return _when_screen()
    if step == "when_text":
        return Outgoing("Напишите дату: 15.12 18:00 или 15.12.2026 18:00.", _menu_row())
    if step == "confirm":
        return _confirm(session, dialog)
    if step == "browse_pick":
        return _browse_pick()
    if step == "filter_kind":
        return _filter_kinds()
    if step == "filter_location":
        return _filter_locations(session)
    if step == "browse":
        return _card(session, user, dialog)
    return _menu(user)


def _kinds() -> Outgoing:
    return Outgoing("Выберите вид мероприятия.", _catalog_buttons("k"))


def _catalog_buttons(prefix: str) -> Buttons:
    from app.seed import CATALOG

    rows = [[(name, f"{prefix}:{code}")] for code, name, _children in CATALOG]
    rows.append([("В меню", "menu")])
    return rows


def _pick_kind(session: Session, dialog: Dialog, code: str) -> Outgoing:
    kind = session.scalar(select(Kind).where(Kind.code == code))
    if kind is None:
        return _kinds()
    dialog.kind_id = kind.id
    dialog.subkind_id = None
    dialog.step = "subkind"
    return _subkinds(session, dialog)


def _subkinds(session: Session, dialog: Dialog) -> Outgoing:
    kind = session.get(Kind, dialog.kind_id) if dialog.kind_id else None
    if kind is None:
        dialog.step = "kind"
        return _kinds()
    children = session.scalars(
        select(Subkind).where(Subkind.kind_id == kind.id).order_by(Subkind.id)
    ).all()
    rows = [[(child.name, f"s:{child.code}")] for child in children]
    rows.append([("В меню", "menu")])
    return Outgoing(f"Вид: {kind.name}. Выберите подвид.", rows)


def _pick_subkind(session: Session, dialog: Dialog, code: str) -> Outgoing:
    child = session.scalar(
        select(Subkind).where(Subkind.kind_id == dialog.kind_id, Subkind.code == code)
    )
    if child is None:
        screen = _subkinds(session, dialog)
        screen.text = "Этот подвид не относится к выбранному виду.\n\n" + screen.text
        return screen
    dialog.subkind_id = child.id
    dialog.step = "location"
    return _locations(session)


def _locations(session: Session) -> Outgoing:
    places = session.scalars(select(Location).order_by(Location.id)).all()
    rows = [[(place.name, f"l:{place.code}")] for place in places]
    rows.append([("В меню", "menu")])
    return Outgoing("Где встречаетесь?", rows)


def _pick_location(session: Session, dialog: Dialog, code: str) -> Outgoing:
    place = session.scalar(select(Location).where(Location.code == code))
    if place is None:
        return _locations(session)
    dialog.location_id = place.id
    dialog.step = "title"
    return Outgoing(
        "Напишите название заявки, от 3 до 120 символов. Например: «Футбол после пар».\n"
        "Чтобы выйти, напишите «отмена».",
        _menu_row(),
    )


def _take_title(session: Session, dialog: Dialog, text: str) -> Outgoing:
    title = " ".join(text.split())
    if len(title) < 3 or len(title) > 120:
        return Outgoing("Название должно быть от 3 до 120 символов.", _menu_row())
    dialog.title = title
    dialog.step = "details"
    return Outgoing(
        "Напишите, кого зовёте и куда подходить. Если подробности не нужны, отправьте «-».",
        _menu_row(),
    )


def _take_details(session: Session, dialog: Dialog, text: str) -> Outgoing:
    details = "" if text == "-" else " ".join(text.split())
    if len(details) > 1000:
        return Outgoing("Описание длиннее 1000 символов. Сократите его.", _menu_row())
    dialog.details = details
    dialog.step = "when"
    return _when_screen()


def _when_screen() -> Outgoing:
    return Outgoing(
        "Когда встреча?",
        [
            [("Сегодня вечером", "w:tonight")],
            [("Завтра", "w:tomorrow")],
            [("В выходные", "w:weekend")],
            [("Без даты", "w:none")],
            [("Напишу сам", "w:custom")],
            [("В меню", "menu")],
        ],
    )


def _pick_when(session: Session, dialog: Dialog, code: str, now: datetime) -> Outgoing:
    if code == "custom":
        dialog.step = "when_text"
        dialog.starts_at = None
        return Outgoing(
            "Напишите дату и время по Ростову: 15.12 18:00 или 15.12.2026 18:00.",
            _menu_row(),
        )
    if code == "none":
        dialog.starts_at = None
    elif code == "tonight":
        dialog.starts_at = tonight(now)
    elif code == "tomorrow":
        dialog.starts_at = tomorrow_evening(now)
    elif code == "weekend":
        dialog.starts_at = weekend_noon(now)
    else:
        return _when_screen()
    dialog.step = "confirm"
    return _confirm(session, dialog)


def _confirm(session: Session, dialog: Dialog) -> Outgoing:
    kind = session.get(Kind, dialog.kind_id) if dialog.kind_id else None
    child = session.get(Subkind, dialog.subkind_id) if dialog.subkind_id else None
    place = session.get(Location, dialog.location_id) if dialog.location_id else None
    if kind is None or child is None or place is None or not dialog.title:
        dialog.step = "kind"
        return _kinds()
    details = dialog.details or "без подробностей"
    text = (
        "Проверьте заявку.\n\n"
        f"{dialog.title}\n"
        f"Вид: {kind.name} — {child.name}\n"
        f"Где: {place.name}\n"
        f"Когда: {fmt_when(dialog.starts_at)}\n"
        f"{details}"
    )
    return Outgoing(
        text,
        [
            [("Опубликовать", "ok")],
            [("Заново", "new")],
            [("В меню", "menu")],
        ],
    )


def _publish(
    session: Session,
    user: User,
    dialog: Dialog,
    settings: Settings,
    now: datetime,
) -> Outgoing:
    kind = session.get(Kind, dialog.kind_id) if dialog.kind_id else None
    child = session.get(Subkind, dialog.subkind_id) if dialog.subkind_id else None
    place = session.get(Location, dialog.location_id) if dialog.location_id else None
    if (
        kind is None
        or child is None
        or place is None
        or child.kind_id != kind.id
        or not dialog.title
    ):
        dialog.step = "kind"
        return _kinds()
    since = now - timedelta(seconds=settings.create_window_sec)
    made = session.scalar(
        select(func.count())
        .select_from(CreateHit)
        .where(CreateHit.user_id == user.id, CreateHit.created_at >= since)
    )
    if (made or 0) >= settings.create_limit:
        return Outgoing(
            f"За последний час можно опубликовать не больше {settings.create_limit} заявок. "
            "Черновик сохранён, попробуйте позже.",
            [
                [("Опубликовать", "ok")],
                [("В меню", "menu")],
            ],
        )
    event = Event(
        author_id=user.id,
        kind_id=kind.id,
        subkind_id=child.id,
        location_id=place.id,
        title=dialog.title,
        details=dialog.details or "",
        starts_at=dialog.starts_at,
        status="open",
        created_at=now,
    )
    session.add(event)
    session.add(CreateHit(user_id=user.id, created_at=now))
    session.flush()
    title = event.title
    _clear(dialog)
    return _menu(user, f"Заявка «{title}» опубликована. Её видно в просмотре мероприятий.")


def _browse_pick() -> Outgoing:
    return Outgoing(
        "Как показать мероприятия?\n"
        "Бот открывает их по одному. «Следующий» листает дальше, «Ещё раз» повторяет текущее.",
        [
            [("Все подряд", "see:all")],
            [("По виду", "see:kind")],
            [("По локации", "see:loc")],
            [("В меню", "menu")],
        ],
    )


def _filter_kinds() -> Outgoing:
    from app.seed import CATALOG

    rows = [[(name, f"fk:{code}")] for code, name, _children in CATALOG]
    rows.append([("Назад", "browse"), ("В меню", "menu")])
    return Outgoing("Показать мероприятия этого вида.", rows)


def _filter_locations(session: Session) -> Outgoing:
    places = session.scalars(select(Location).order_by(Location.id)).all()
    rows = [[(place.name, f"fl:{place.code}")] for place in places]
    rows.append([("Назад", "browse"), ("В меню", "menu")])
    return Outgoing("Показать мероприятия в этой локации.", rows)


def _kind(session: Session, code: str) -> Kind | None:
    return session.scalar(select(Kind).where(Kind.code == code))


def _location(session: Session, code: str) -> Location | None:
    return session.scalar(select(Location).where(Location.code == code))


def _load_browse(
    session: Session,
    dialog: Dialog,
    kind_id: int | None,
    location_id: int | None,
) -> Outgoing:
    dialog.step = "browse"
    dialog.browse_kind_id = kind_id
    dialog.browse_location_id = location_id
    dialog.browse_index = 0
    stmt = select(Event.id).where(Event.status == "open")
    if kind_id is not None:
        stmt = stmt.where(Event.kind_id == kind_id)
    if location_id is not None:
        stmt = stmt.where(Event.location_id == location_id)
    stmt = stmt.order_by(Event.created_at.desc(), Event.id.desc())
    dialog.browse_ids = json.dumps(list(session.scalars(stmt)))
    return _card(session, _owner(session, dialog), dialog)


def _owner(session: Session, dialog: Dialog) -> User:
    user = session.get(User, dialog.user_id)
    if user is None:
        raise RuntimeError("диалог без пользователя")
    return user


def _ids(dialog: Dialog) -> list[int]:
    try:
        raw = json.loads(dialog.browse_ids or "[]")
    except json.JSONDecodeError:
        raw = []
    return [item for item in raw if isinstance(item, int)]


def _open_at(session: Session, dialog: Dialog) -> Event | None:
    ids = _ids(dialog)
    while 0 <= dialog.browse_index < len(ids):
        event = session.get(Event, ids[dialog.browse_index])
        if event is not None and event.status == "open":
            return event
        dialog.browse_index += 1
    return None


def _card(session: Session, user: User, dialog: Dialog) -> Outgoing:
    ids = _ids(dialog)
    event = _open_at(session, dialog)
    if event is None:
        return Outgoing(
            "В этой подборке пока нет открытых заявок. Создайте первую или выберите другой фильтр.",
            [
                [("Создать заявку", "new")],
                [("Другой фильтр", "browse")],
                [("В меню", "menu")],
            ],
        )
    people = session.execute(
        select(User.first_name, User.username)
        .join(Response, Response.user_id == User.id)
        .where(Response.event_id == event.id)
        .order_by(Response.created_at)
    ).all()
    responded = session.scalar(
        select(Response.id).where(Response.event_id == event.id, Response.user_id == user.id)
    )
    if event.author_id == user.id:
        if people:
            shown = ", ".join(_person(first, username) for first, username in people)
            crowd = f"Откликнулись: {shown}"
        else:
            crowd = "Откликнулись: пока никто"
    else:
        crowd = f"Откликов: {len(people)}"
        if responded:
            crowd += ". Вы в списке"
    author = session.get(User, event.author_id)
    host = _person(author.first_name if author else "", author.username if author else None)
    details = event.details or "без подробностей"
    position = f"{dialog.browse_index + 1} из {len(ids)}"
    text = (
        f"{event.title}\n\n"
        f"Вид: {event.kind.name} — {event.subkind.name}\n"
        f"Где: {event.location.name}\n"
        f"Когда: {fmt_when(event.starts_at)}\n"
        f"Кто зовёт: {host}\n"
        f"{crowd}\n\n"
        f"{details}\n\n"
        f"{position}"
    )
    nav: list[tuple[str, str]] = [("Ещё раз", "again")]
    if len(ids) > 1:
        nav.append(("Следующий", "next"))
    rows: Buttons = [nav]
    if event.author_id == user.id:
        rows.append([("Закрыть заявку", f"shut:{event.id}")])
    elif not responded:
        rows.append([("Откликнуться", f"go:{event.id}")])
    rows.append([("Другой фильтр", "browse"), ("В меню", "menu")])
    return Outgoing(text, rows)


def _person(first_name: str | None, username: str | None) -> str:
    if first_name:
        return first_name
    if username:
        return username
    return "участник"


def _next(session: Session, user: User, dialog: Dialog) -> Outgoing:
    ids = _ids(dialog)
    if dialog.browse_index + 1 >= len(ids):
        return Outgoing(
            "Это последнее мероприятие в подборке.",
            [
                [("С начала", "rewind")],
                [("Другой фильтр", "browse")],
                [("В меню", "menu")],
            ],
        )
    dialog.browse_index += 1
    return _card(session, user, dialog)


def _respond(session: Session, user: User, dialog: Dialog, raw_id: str) -> Outgoing:
    if not raw_id.isdigit():
        return _card(session, user, dialog)
    event = session.get(Event, int(raw_id))
    if event is None or event.status != "open":
        screen = _card(session, user, dialog)
        screen.toast = "Заявка уже закрыта"
        return screen
    if event.author_id == user.id:
        screen = _card(session, user, dialog)
        screen.toast = "На свою заявку откликнуться нельзя"
        return screen
    exists = session.scalar(
        select(Response.id).where(Response.event_id == event.id, Response.user_id == user.id)
    )
    if exists:
        screen = _card(session, user, dialog)
        screen.toast = "Вы уже откликнулись"
        return screen
    session.add(Response(event_id=event.id, user_id=user.id))
    session.flush()
    author = session.get(User, event.author_id)
    notice = []
    if author is not None:
        who = _person(user.first_name, user.username)
        notice.append((author.max_user_id, f"{who} откликнулся на «{event.title}»."))
    if event.id not in _ids(dialog):
        return Outgoing(
            f"Вы откликнулись на «{event.title}».",
            [[("Смотреть мероприятия", "browse")], [("В меню", "menu")]],
            toast="Отклик отправлен",
            also=notice,
        )
    screen = _card(session, user, dialog)
    screen.toast = "Отклик отправлен"
    screen.also.extend(notice)
    return screen


def _close(session: Session, user: User, dialog: Dialog, raw_id: str) -> Outgoing:
    if not raw_id.isdigit():
        return _menu(user)
    event = session.get(Event, int(raw_id))
    if event is None or event.author_id != user.id:
        return Outgoing("Эту заявку может закрыть только автор.", _menu_row())
    event.status = "closed"
    _clear(dialog)
    return _menu(user, f"Заявка «{event.title}» закрыта. Новые отклики не принимаются.")


def _mine(session: Session, user: User) -> Outgoing:
    events = session.scalars(
        select(Event).where(Event.author_id == user.id).order_by(Event.created_at.desc()).limit(10)
    ).all()
    if not events:
        return Outgoing(
            "У вас пока нет заявок.",
            [[("Создать заявку", "new")], [("В меню", "menu")]],
        )
    lines = ["Ваши заявки:"]
    rows: Buttons = []
    for event in events:
        count = session.scalar(
            select(func.count()).select_from(Response).where(Response.event_id == event.id)
        )
        state = "открыта" if event.status == "open" else "закрыта"
        lines.append(f"• {event.title} — {state}, откликов: {count or 0}")
        if event.status == "open":
            rows.append([(f"Закрыть: {event.title[:40]}", f"shut:{event.id}")])
    rows.append([("В меню", "menu")])
    return Outgoing("\n".join(lines), rows)


def _replies(session: Session, user: User) -> Outgoing:
    events = session.scalars(
        select(Event)
        .join(Response, Response.event_id == Event.id)
        .where(Response.user_id == user.id)
        .order_by(Response.created_at.desc())
        .limit(10)
    ).all()
    if not events:
        return Outgoing(
            "Вы ещё никуда не откликались.",
            [[("Смотреть мероприятия", "browse")], [("В меню", "menu")]],
        )
    lines = ["Ваши отклики:"]
    for event in events:
        state = "открыта" if event.status == "open" else "закрыта"
        lines.append(f"• {event.title} — {event.location.name}, {state}")
    return Outgoing("\n".join(lines), [[("Смотреть мероприятия", "browse")], [("В меню", "menu")]])
