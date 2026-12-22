import logging

import uvicorn
from fastapi import FastAPI, HTTPException, Request

from app.config import Settings
from app.max_api import MaxClient
from app.polling import deliver_update

log = logging.getLogger(__name__)


def create_app(settings: Settings, session_factory) -> FastAPI:
    app = FastAPI(title="ОООтдых", docs_url=None, redoc_url=None)
    app.state.client = MaxClient(settings.token)
    app.state.sessions = session_factory
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/webhook")
    async def webhook(request: Request) -> dict:
        secret = request.headers.get("x-max-bot-api-secret", "")
        if secret != settings.webhook_secret:
            raise HTTPException(status_code=403)
        data = await request.json()
        items = data.get("updates") if isinstance(data, dict) and "updates" in data else [data]
        for item in items:
            if isinstance(item, dict):
                deliver_update(app.state.client, session_factory, settings, item)
        return {"ok": True}

    return app


def run_web(settings: Settings, session_factory) -> None:
    client = MaxClient(settings.token)
    try:
        client.subscribe(settings.webhook_url, settings.webhook_secret)
        log.info("webhook подписан: %s", settings.webhook_url)
    finally:
        client.close()
    uvicorn.run(
        create_app(settings, session_factory),
        host=settings.webhook_host,
        port=settings.webhook_port,
        log_level="info",
    )
