from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MSK = ZoneInfo("Europe/Moscow")
MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def as_msk(moment: datetime) -> datetime:
    stamp = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    return stamp.astimezone(MSK)


def to_utc_naive(local: datetime) -> datetime:
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def fmt_when(moment: datetime | None) -> str:
    if moment is None:
        return "дата не указана"
    local = as_msk(moment)
    return f"{local.day} {MONTHS[local.month - 1]}, {local:%H:%M}"


def tonight(now: datetime) -> datetime:
    local = as_msk(now)
    target = local.replace(hour=19, minute=0, second=0, microsecond=0)
    if target <= local:
        target += timedelta(days=1)
    return to_utc_naive(target)


def tomorrow_evening(now: datetime) -> datetime:
    local = as_msk(now) + timedelta(days=1)
    target = local.replace(hour=18, minute=0, second=0, microsecond=0)
    return to_utc_naive(target)


def weekend_noon(now: datetime) -> datetime:
    local = as_msk(now)
    days = (5 - local.weekday()) % 7
    target = (local + timedelta(days=days)).replace(hour=12, minute=0, second=0, microsecond=0)
    if target <= local:
        target += timedelta(days=7)
    return to_utc_naive(target)


def parse_when(text: str, now: datetime) -> datetime | None:
    raw = " ".join(text.strip().split())
    local_now = as_msk(now)
    patterns = (
        ("%d.%m.%Y %H:%M", True, True),
        ("%d.%m.%Y", True, False),
        ("%d.%m %H:%M", False, True),
        ("%d.%m", False, False),
    )
    for pattern, has_year, has_time in patterns:
        try:
            parsed = datetime.strptime(raw, pattern)
        except ValueError:
            continue
        year = parsed.year if has_year else local_now.year
        hour = parsed.hour if has_time else 18
        minute = parsed.minute if has_time else 0
        try:
            local = datetime(
                year,
                parsed.month,
                parsed.day,
                hour,
                minute,
                tzinfo=MSK,
            )
        except ValueError:
            return None
        if not has_year and local <= local_now:
            try:
                local = local.replace(year=year + 1)
            except ValueError:
                return None
        if local <= local_now:
            return None
        return to_utc_naive(local)
    return None
