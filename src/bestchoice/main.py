from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.core.config import settings
from bestchoice.core.db import check_db_connection, engine, get_db
from bestchoice.core.errors import register_error_handlers
from bestchoice.core.logging import configure_logging, register_request_logging_middleware
from bestchoice.core.security import register_rate_limiting
from bestchoice.modules.catalog.router import router as catalog_router
from bestchoice.modules.compatibility.router import router as compatibility_router
from bestchoice.modules.ingestion.router import router as admin_router
from bestchoice.modules.optimizer.router import router as optimizer_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="2.0.0",
        lifespan=lifespan,
    )
    register_error_handlers(app)
    register_rate_limiting(app)
    register_request_logging_middleware(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(catalog_router)
    app.include_router(compatibility_router)
    app.include_router(optimizer_router)
    app.include_router(admin_router)

    @app.get("/health/live", tags=["health"])
    async def health_live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    async def health_ready(db: Annotated[AsyncSession, Depends(get_db)]) -> JSONResponse:
        try:
            is_ready = await check_db_connection(db)
        except Exception:
            is_ready = False

        if not is_ready:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "unavailable", "database": "down"},
            )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ready", "database": "up"},
        )

    return app


app = create_app()
