"""Shared pytest fixtures with isolated per-test SQLite database and ASGI client."""

from __future__ import annotations

import os
import tempfile
from typing import AsyncGenerator

import httpx
import pytest_asyncio

# Configure isolated test environment before importing app modules
_TEST_DIR = tempfile.mkdtemp(prefix="devpilot_test_")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DIR}/test_devpilot.db"
os.environ["SECRET_KEY"] = "test-secret-key-at-least-32-characters-long-12345"
os.environ["GITHUB_WEBHOOK_SECRET"] = "test-webhook-secret"
os.environ["GITHUB_CLIENT_ID"] = "test-client-id"
os.environ["GITHUB_CLIENT_SECRET"] = "test-client-secret"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""

from app.core.rate_limit import rate_limiter  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import close_db, get_engine, init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def reset_database() -> AsyncGenerator[None, None]:
    rate_limiter.reset()
    await init_db()
    yield
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await close_db()


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[httpx.AsyncClient, None]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def register_and_login(
    client: httpx.AsyncClient,
    email: str = "dev1@example.com",
    username: str = "dev1",
    password: str = "StrongPass123!",
) -> tuple[str, dict]:
    resp = await client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": password, "full_name": "Dev One"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["access_token"], data["user"]
