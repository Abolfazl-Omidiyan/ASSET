"""ASSET API — application factory.

Run from ``apps/api`` with:

    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agents.providers import AgentError, AgentNotConfigured, is_configured
from app.api.v1.router import api_router
from app.core.config import settings
from app.db.base import Base
from app.db.session import engine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Convenience for local dev: ensure tables exist. Production uses Alembic.
    if settings.is_sqlite:
        Base.metadata.create_all(bind=engine)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, object]:
        # Intentionally exposes no secrets (no key previews, no provider URLs).
        return {
            "status": "ok",
            "version": settings.version,
            "database": "sqlite" if settings.is_sqlite else "server",
            "agent_configured": is_configured(),
        }

    @app.get("/", tags=["system"])
    def root() -> dict[str, str]:
        return {"name": settings.app_name, "docs": "/docs", "api": settings.api_v1_prefix}

    # --- Error mapping: never mask failures as success -------------------------

    @app.exception_handler(AgentNotConfigured)
    async def _agent_not_configured(_req: Request, exc: AgentNotConfigured) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc), "code": "agent_unconfigured"})

    @app.exception_handler(AgentError)
    async def _agent_error(_req: Request, exc: AgentError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc), "code": "agent_error"})

    return app


app = create_app()
