from __future__ import annotations

from collections.abc import AsyncGenerator

import httpx
import pytest_asyncio

from app.main import create_app
from app.services.session_store import session_store


@pytest_asyncio.fixture(autouse=True)
async def _reset_store() -> AsyncGenerator[None, None]:
    await session_store.clear()
    yield
    await session_store.clear()


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[httpx.AsyncClient, None]:
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
