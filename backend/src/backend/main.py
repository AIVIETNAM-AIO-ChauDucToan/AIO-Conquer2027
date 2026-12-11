import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from .auth.router import router as auth_router
from .core.db import create_engine_from_url, create_session_factory
from .core.exceptions import register_exception_handlers
from .core.schemas import ErrorResponse
from .core.status_codes import SystemStatus
from .health.router import router as health_router
from .reviews.ai_client import AiClient
from .reviews.router import admin_router
from .reviews.router import router as reviews_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_engine_from_url() if os.environ.get("DATABASE_URL") else None
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine) if engine is not None else None
    app.state.active_ai_model = None
    ai_base_url = os.environ.get("AI_SERVICE_URL", "").strip()
    ai_http = httpx.AsyncClient(base_url=ai_base_url.rstrip("/")) if ai_base_url else None
    app.state.ai_client = AiClient(ai_base_url or None, http_client=ai_http)
    try:
        yield
    finally:
        if ai_http is not None:
            await ai_http.aclose()
        app.state.ai_client = None
        app.state.active_ai_model = None
        if engine is not None:
            await engine.dispose()
        app.state.session_factory = None
        app.state.engine = None


app = FastAPI(
    title="AIO-Conquer2027 API",
    lifespan=lifespan,
    responses={
        SystemStatus.INTERNAL_ERROR.http_status: {"model": ErrorResponse},
    },
)
register_exception_handlers(app)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(reviews_router)
app.include_router(admin_router)
