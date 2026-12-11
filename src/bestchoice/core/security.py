from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import FastAPI, Header, Request, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from bestchoice.core.config import settings
from bestchoice.core.errors import AppError, ProblemDetail

limiter = Limiter(key_func=get_remote_address, default_limits=[settings.rate_limit_default])


def register_rate_limiting(app: FastAPI) -> None:
    app.state.limiter = limiter

    @app.exception_handler(RateLimitExceeded)
    async def handle_rate_limit(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        problem = ProblemDetail(
            type="https://bestchoicepc.dev/errors/rate-limit",
            title="Too Many Requests",
            status=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded: {exc.detail}",
            instance=str(request.url.path),
            code="rate_limit_exceeded",
        )
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content=problem.model_dump(exclude_none=True),
            media_type="application/problem+json",
        )


def require_admin_api_key(
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> str:
    if not x_api_key or not hmac.compare_digest(x_api_key, settings.admin_api_key):
        raise AppError(
            code="unauthorized",
            title="Unauthorized",
            detail="Valid X-API-Key header is required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return x_api_key
