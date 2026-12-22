"""Локальный прогон сценария без токена MAX: python -m app.demo"""

from datetime import datetime

from app.config import Settings
from app.db import init_database, make_engine, make_session
from app.flow import Incoming, Outgoing, handle


def main() -> None:
    engine = make_engine("sqlite:///./oootdyh-demo.db")
    init_database(engine)
    factory = make_session(engine)
    settings = Settings(
        token="",
        database_url="sqlite:///./oootdyh-demo.db",
        admin_ids=frozenset(),
        webhook_url="",
        webhook_secret="",
        webhook_host="127.0.0.1",
        webhook_port=8080,
        create_limit=5,
        create_window_sec=3600,
    )
    print("ОООтдых, учебный прогон. Команды: номер кнопки, свой текст, «выход».")
    print("Дата в этом окне заморожена: 10 декабря 2026, 15:00 по Ростову.")
    incoming = Incoming(max_user_id=1, first_name="Захар", kind="start")
    buttons: list[tuple[str, str]] = []
    now = datetime(2026, 12, 10, 12, 0, 0)
    with factory() as session:
        buttons = _show(handle(session, incoming, settings, now=now))
    while True:
        raw = input("\n> ").strip()
        if raw.lower() in {"выход", "exit", "quit"}:
            print("Окно закрыто. База пробного прогона: oootdyh-demo.db")
            return
        if raw.isdigit() and buttons:
            index = int(raw)
            if not 1 <= index <= len(buttons):
                print("Такой кнопки нет.")
                continue
            label, payload = buttons[index - 1]
            print(f"кнопка: {label}")
            incoming = Incoming(max_user_id=1, first_name="Захар", kind="callback", payload=payload)
        else:
            incoming = Incoming(max_user_id=1, first_name="Захар", kind="text", text=raw)
        with factory() as session:
            buttons = _show(handle(session, incoming, settings, now=now))


def _show(outgoing: Outgoing) -> list[tuple[str, str]]:
    print()
    print(outgoing.text)
    if outgoing.toast:
        print(f"[всплывающее] {outgoing.toast}")
    for user_id, text in outgoing.also:
        print(f"[сообщение пользователю {user_id}] {text}")
    flat = [(label, payload) for row in outgoing.buttons for label, payload in row]
    for index, (label, _payload) in enumerate(flat, start=1):
        print(f"  {index}. {label}")
    return flat


if __name__ == "__main__":
    main()
