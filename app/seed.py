from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Kind, Location, Subkind

CATALOG: list[tuple[str, str, list[tuple[str, str]]]] = [
    (
        "sport",
        "Спорт",
        [
            ("football", "Футбол"),
            ("volleyball", "Волейбол"),
            ("gym", "Тренажёрный зал"),
            ("run", "Пробежка"),
            ("tennis", "Настольный теннис"),
        ],
    ),
    (
        "culture",
        "Культура",
        [
            ("cinema", "Кино"),
            ("theatre", "Театр"),
            ("concert", "Концерт"),
            ("museum", "Музей"),
        ],
    ),
    (
        "study",
        "Учёба",
        [
            ("exam", "Подготовка к сессии"),
            ("language", "Языковой клуб"),
            ("library", "Библиотека"),
        ],
    ),
    (
        "walk",
        "Прогулки",
        [
            ("park", "Парк"),
            ("embankment", "Набережная"),
            ("city", "По городу"),
        ],
    ),
    (
        "food",
        "Еда",
        [
            ("coffee", "Кофе"),
            ("lunch", "Обед"),
            ("cafe", "Настолки в кафе"),
        ],
    ),
    (
        "games",
        "Игры",
        [
            ("mafia", "Мафия"),
            ("board", "Настольные игры"),
            ("quiz", "Квиз"),
        ],
    ),
]

LOCATIONS: list[tuple[str, str]] = [
    ("gagarina", "ДГТУ, пл. Гагарина"),
    ("dorm", "Общежития ДГТУ"),
    ("gorky", "Парк Горького"),
    ("don", "Набережная Дона"),
    ("center", "Центр Ростова"),
    ("online", "Онлайн"),
]


def seed(session: Session) -> None:
    existing = session.scalar(select(func.count()).select_from(Kind))
    if existing:
        return
    for code, name, children in CATALOG:
        kind = Kind(code=code, name=name)
        session.add(kind)
        session.flush()
        for child_code, child_name in children:
            session.add(Subkind(kind_id=kind.id, code=child_code, name=child_name))
    for code, name in LOCATIONS:
        session.add(Location(code=code, name=name))
