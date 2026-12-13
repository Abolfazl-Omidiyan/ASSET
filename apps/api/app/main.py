"""ASSET API — application factory.

Run from ``apps/api`` with:

    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.agents.providers import AgentError, AgentNotConfigured, is_configured
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.base import Base
from app.db.session import engine

configure_logging()
logger = logging.getLogger("asset.health")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Convenience for local dev: ensure tables exist. Production uses Alembic.
    if settings.is_sqlite:
        Base.metadata.create_all(bind=engine)
        _ensure_sqlite_columns()
    # Recover abandoned running jobs after a restart.
    try:
        from app.db.session import SessionLocal
        from app.models.content_job import ContentJob
        with SessionLocal() as db:
            for cj in db.query(ContentJob).filter(ContentJob.status == "running").all():
                cj.status = "failed"
                cj.error = "Server restarted while job was running."
                cj.stage = "error"
            db.commit()
    except Exception:
        pass
    try:
        from app.services import studio_job_service

        studio_job_service.recover_jobs()
    except Exception:
        pass
    yield


def _ensure_sqlite_columns() -> None:
    """Add columns introduced after a dev DB was first created.

    ``create_all`` never alters existing tables, so fresh columns land as
    ``OperationalError`` on startup. Dev drift stays tiny and additive
    (production runs Alembic, which owns real migrations), so a guarded
    ``ALTER TABLE`` per new column is the honest fix.
    """
    from sqlalchemy import inspect as sql_inspect
    from sqlalchemy import text as sql_text

    stamp: dict[str, dict[str, str]] = {
        "chat_history": {
            "kind": "VARCHAR(20)",
            "quiz_group": "VARCHAR(64)",
            "quiz_title": "VARCHAR(200)",
            "quiz_kind": "VARCHAR(20)",
            "plan_json": "TEXT",
        },
        "practice_questions": {"quiz_group": "VARCHAR(64)"},
    }
    inspector = sql_inspect(engine)
    with engine.begin() as conn:
        for table, columns in stamp.items():
            if not inspector.has_table(table):
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    conn.execute(sql_text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    # Outermost middleware: assign a request id and log every request.
    app.add_middleware(RequestContextMiddleware)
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
        """Liveness probe — intentionally exposes no secrets."""
        return {
            "status": "ok",
            "version": settings.version,
            "environment": settings.environment,
            "database": "sqlite" if settings.is_sqlite else "server",
            "agent_configured": is_configured(),
        }

    @app.get("/health/ready", tags=["system"])
    def ready() -> JSONResponse:
        """Readiness probe — verifies the database is reachable."""
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # pragma: no cover - exercised via integration
            logger.exception("Database readiness check failed")
            return JSONResponse(
                status_code=503,
                content={"status": "unavailable", "database": "down"},
            )
        return JSONResponse(
            status_code=200, content={"status": "ok", "database": "up"}
        )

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
