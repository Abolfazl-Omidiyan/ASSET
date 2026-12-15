"""Shared pytest fixtures.

Environment variables are set *before* importing the app so ``Settings`` picks
up an isolated test database and a deterministic secret.

Tests use httpx's ASGI transport (async) because the starlette version pinned
by FastAPI 0.110 is incompatible with httpx >= 0.28's sync TestClient.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import httpx
import pytest

_TEST_DB = Path(tempfile.gettempdir()) / "asset_test.db"
# Respect an externally provided DATABASE_URL (e.g. PostgreSQL in CI); otherwise
# fall back to an isolated SQLite file for local runs.
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TEST_DB.as_posix()}")
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["AI_API_KEY"] = ""  # keep agent calls disabled in tests
# Fail tests quickly instead of waiting the production SSE tail timeout.
os.environ.setdefault("STUDIO_JOB_STREAM_TIMEOUT_SECONDS", "30")

from app.db.base import Base
from app.db.session import engine
from app.main import app

BASE_URL = "http://test"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session", autouse=True)
def _fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as test_client:
        yield test_client


async def _signup_and_login(client: httpx.AsyncClient, email: str, role: str = "learner") -> str:
    await client.post(
        "/api/v1/auth/signup",
        json={"name": f"{role} user", "email": email, "password": "password123", "role": role},
    )
    res = await client.post("/api/v1/auth/login", json={"email": email, "password": "password123"})
    return res.json()["tokens"]["access_token"]


@pytest.fixture
async def teacher_token(client) -> str:
    return await _signup_and_login(client, "teacher@test.io", "teacher")


@pytest.fixture
async def learner_token(client) -> str:
    return await _signup_and_login(client, "learner@test.io", "learner")
