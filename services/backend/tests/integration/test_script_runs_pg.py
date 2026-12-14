"""PostgreSQL checks excluded from make test via infrastructure marker.

Note: session conftest clears env and mocks create_async_engine, so this module
may skip unless DSN is reconstructed and the engine mock is bypassed.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from repositories.script_runs import ScriptRuns

pytestmark = pytest.mark.infrastructure


def _database_url() -> str | None:
    url = os.environ.get("SCRIPTER_TEST_DATABASE_URL")
    if url:
        return url
    # Compose-mapped local defaults without printing secrets from .env files.
    user = os.environ.get("POSTGRES_USER")
    password = os.environ.get("POSTGRES_PASSWORD")
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5463")
    db = os.environ.get("POSTGRES_DB")
    if user and password and db:
        return f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{db}"
    return None


@pytest.fixture(scope="module")
def database_url() -> str:
    url = _database_url()
    if not url:
        pytest.skip("PostgreSQL DSN для infrastructure-проверки не задан")
    return url


@pytest.mark.asyncio
async def test_reserve_and_claim_single_winner(database_url: str) -> None:
    engine = create_async_engine(database_url, pool_pre_ping=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    script_id = uuid4()
    slot = datetime.now(UTC).replace(second=0, microsecond=0)
    try:
        async with sessions.begin() as session:
            await session.execute(
                text(
                    "INSERT INTO scripts (id, created_at, is_deleted, script_file_name, version, content_hash) "
                    "VALUES (:id, now(), false, :name, '1', :hash)"
                ),
                {"id": script_id, "name": f"infra_{script_id.hex}.py", "hash": script_id.hex},
            )
            await session.execute(
                text(
                    "INSERT INTO script_schedules (id, script_id, minutes, cooldown_minutes) "
                    "VALUES (:id, :script_id, :minutes, 0)"
                ),
                {"id": uuid4(), "script_id": script_id, "minutes": [slot.minute]},
            )

        async def reserve_once() -> UUID | None:
            return await ScriptRuns(sessions).reserve(script_id, slot)

        first, second = await asyncio.gather(reserve_once(), reserve_once())
        winners = [item for item in (first, second) if item is not None]
        assert len(winners) == 1

        task_id = winners[0]

        async def claim_once():
            return await ScriptRuns(sessions).claim(task_id, lambda _name: True)

        claimed = await asyncio.gather(claim_once(), claim_once())
        running = [item for item in claimed if item is not None and item.status == "running"]
        assert len(running) == 1
    finally:
        async with sessions.begin() as session:
            await session.execute(text("DELETE FROM script_runs WHERE script_id = :id"), {"id": script_id})
            await session.execute(text("DELETE FROM script_schedules WHERE script_id = :id"), {"id": script_id})
            await session.execute(text("DELETE FROM scripts WHERE id = :id"), {"id": script_id})
        await engine.dispose()
