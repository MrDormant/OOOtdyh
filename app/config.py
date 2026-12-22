import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    token: str
    database_url: str
    admin_ids: frozenset[int]
    webhook_url: str
    webhook_secret: str
    webhook_host: str
    webhook_port: int
    create_limit: int
    create_window_sec: int


def _admins(raw: str) -> frozenset[int]:
    found: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise SystemExit(f"ADMIN_MAX_IDS: «{part}» не похоже на числовой id MAX")
        found.append(int(part))
    return frozenset(found)


def load_settings() -> Settings:
    limit = int(os.environ.get("CREATE_LIMIT", "5"))
    window = int(os.environ.get("CREATE_WINDOW_SEC", "3600"))
    if limit < 1 or window < 1:
        raise SystemExit("CREATE_LIMIT и CREATE_WINDOW_SEC должны быть больше нуля")
    return Settings(
        token=os.environ.get("MAX_BOT_TOKEN", "").strip(),
        database_url=os.environ.get("DATABASE_URL", "sqlite:///./oootdyh.db").strip(),
        admin_ids=_admins(os.environ.get("ADMIN_MAX_IDS", "")),
        webhook_url=os.environ.get("WEBHOOK_URL", "").strip(),
        webhook_secret=os.environ.get("WEBHOOK_SECRET", "").strip(),
        webhook_host=os.environ.get("WEBHOOK_HOST", "0.0.0.0").strip() or "0.0.0.0",
        webhook_port=int(os.environ.get("WEBHOOK_PORT", "8080")),
        create_limit=limit,
        create_window_sec=window,
    )
