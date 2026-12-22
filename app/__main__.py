import logging
import re

from app.config import load_settings
from app.db import init_database, make_engine, make_session

_SECRET = re.compile(r"^[A-Za-z0-9_-]{5,256}$")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = load_settings()
    if not settings.token:
        raise SystemExit("Укажите MAX_BOT_TOKEN в файле .env")
    if settings.webhook_url and not _SECRET.fullmatch(settings.webhook_secret):
        raise SystemExit(
            "Для webhook задайте WEBHOOK_SECRET: 5–256 символов, только латиница, цифры, _ и -"
        )
    engine = make_engine(settings.database_url)
    init_database(engine)
    factory = make_session(engine)
    if settings.webhook_url:
        from app.web import run_web

        run_web(settings, factory)
        return
    from app.polling import run_polling

    run_polling(settings, factory)


if __name__ == "__main__":
    main()
