import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .auth.router import router as auth_router
from .core.db import create_engine_from_url, create_session_factory
from .core.exceptions import register_exception_handlers
from .core.schemas import ErrorResponse
from .core.status_codes import SystemStatus
from .health.router import router as health_router
from .reviews.router import admin_router
from .reviews.router import router as reviews_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_engine_from_url() if os.environ.get("DATABASE_URL") else None
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine) if engine is not None else None
    try:
        yield
    finally:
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
