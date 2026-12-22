"""Схема в третьей нормальной форме.

Справочники вида, подвида и локации лежат отдельно: заявка хранит только
ссылки. Имя подвида зависит от своего id, а не от заявки. Отклик — своя
строка, а не список имён внутри мероприятия. Имя автора живёт в users.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.clock import utcnow


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    max_user_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    first_name: Mapped[str] = mapped_column(String(128), default="")
    last_name: Mapped[str] = mapped_column(String(128), default="")
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    events: Mapped[list["Event"]] = relationship(back_populates="author")


class Kind(Base):
    __tablename__ = "kinds"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(80))

    subkinds: Mapped[list["Subkind"]] = relationship(back_populates="kind")


class Subkind(Base):
    __tablename__ = "subkinds"
    __table_args__ = (UniqueConstraint("kind_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind_id: Mapped[int] = mapped_column(ForeignKey("kinds.id"))
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(80))

    kind: Mapped[Kind] = relationship(back_populates="subkinds")


class Location(Base):
    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(80))


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind_id: Mapped[int] = mapped_column(ForeignKey("kinds.id"))
    subkind_id: Mapped[int] = mapped_column(ForeignKey("subkinds.id"))
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    details: Mapped[str] = mapped_column(String(1000), default="")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    author: Mapped[User] = relationship(back_populates="events")
    kind: Mapped[Kind] = relationship()
    subkind: Mapped[Subkind] = relationship()
    location: Mapped[Location] = relationship()
    responses: Mapped[list["Response"]] = relationship(back_populates="event")


class Response(Base):
    __tablename__ = "responses"
    __table_args__ = (UniqueConstraint("event_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    event: Mapped[Event] = relationship(back_populates="responses")
    user: Mapped[User] = relationship()


class Dialog(Base):
    """Черновик заявки и место в ленте. Это состояние диалога, не карточка мероприятия."""

    __tablename__ = "dialogs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    step: Mapped[str] = mapped_column(String(32), default="menu")
    kind_id: Mapped[int | None] = mapped_column(ForeignKey("kinds.id"), nullable=True)
    subkind_id: Mapped[int | None] = mapped_column(ForeignKey("subkinds.id"), nullable=True)
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), nullable=True)
    title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    details: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    browse_kind_id: Mapped[int | None] = mapped_column(nullable=True)
    browse_location_id: Mapped[int | None] = mapped_column(nullable=True)
    browse_ids: Mapped[str] = mapped_column(Text, default="[]")
    browse_index: Mapped[int] = mapped_column(default=0)


class CreateHit(Base):
    __tablename__ = "create_hits"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
