from io import StringIO
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Table
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.schema import CreateTable

from core.entities import Script
from depends.repositories import get_scripts_repository
from models import script_catalog_state, scripts
from repositories import ScriptsRepository


def test_alembic_catalog_upgrade_and_downgrade_sql() -> None:
    output = StringIO()
    cfg = Config(Path(__file__).resolve().parents[1] / "src" / "alembic.ini", output_buffer=output)
    command.upgrade(cfg, "20260710_0001:head", sql=True)
    upgrade = output.getvalue()
    for table in (scripts, script_catalog_state):
        ddl = str(CreateTable(table).compile(dialect=postgresql.dialect())).strip()
        assert " ".join(ddl.split()) in " ".join(upgrade.split())
    assert "UNIQUE (script_file_name)" in upgrade
    assert "INSERT INTO script_catalog_state (id, snapshot_hash) VALUES (1, NULL)" in upgrade

    output.seek(0)
    output.truncate()
    command.downgrade(cfg, "head:20260710_0001", sql=True)
    assert [line for line in output.getvalue().splitlines() if line.startswith("DROP TABLE")] == [
        "DROP TABLE script_runs;",
        "DROP TABLE script_schedules;",
        "DROP TABLE script_catalog_state;",
        "DROP TABLE scripts;",
    ]


async def test_catalog_sql_scopes_lock_and_active_filters() -> None:
    session = Mock(spec=AsyncSession)
    repo = ScriptsRepository(session)
    assert repo.transaction() is session.begin.return_value
    active = Script(script_file_name="a.py", script_name=None, script_description=None, version="1", content_hash="a")
    deleted = active.model_copy(update={"is_deleted": True, "id": uuid4(), "script_file_name": "d.py"})
    result = session.execute.return_value = Mock()
    result.scalar_one.return_value = None
    assert await repo.lock_snapshot() is None
    assert "WHERE script_catalog_state.id = 1 FOR UPDATE" in sql_for(session)
    await repo.save_snapshot("hash")
    assert "SET snapshot_hash='hash' WHERE script_catalog_state.id = 1" in sql_for(session)

    result.mappings.return_value.all.return_value = [deleted.model_dump(), active.model_dump()]
    assert await repo.get_all() == [deleted, active]
    assert "WHERE" not in sql_for(session)
    result.mappings.return_value.all.return_value = [active.model_dump()]
    assert await repo.list_active() == [active]
    assert "WHERE scripts.is_deleted IS false" in sql_for(session)
    result.mappings.return_value.one_or_none.side_effect = [active.model_dump(), None]
    assert await repo.get_active(active.id) == active
    assert f"WHERE scripts.id = '{active.id}' AND scripts.is_deleted IS false" in sql_for(session)
    assert await repo.get_active(deleted.id) is None
    session.commit.assert_not_called()


async def test_repository_writes_full_catalog_rows_without_commit() -> None:
    session = Mock(spec=AsyncSession)
    result = session.execute.return_value = Mock()
    repo = ScriptsRepository(session)
    entry = Script(script_file_name="new.py", script_name=None, script_description=None, version="1", content_hash="a")
    assert await repo.create(entry) is entry
    assert sql_for(session).startswith("INSERT INTO scripts")
    assert "new.py" in sql_for(session)

    entry.version = "2"
    entry.content_hash = "b"
    assert await repo.update(entry) is entry
    assert f"WHERE scripts.id = '{entry.id}'" in sql_for(session)
    assert "version='2', content_hash='b'" in sql_for(session)
    assert entry.updated_at is not None

    result.mappings.return_value.first.side_effect = [entry.model_dump(), None]
    assert await repo.get_by_id(entry.id) == entry
    assert await repo.get_by_id(uuid4()) is None
    result.mappings.return_value.all.return_value = [entry.model_dump()]
    assert await repo.get_all(limit=2, offset=1) == [entry]
    assert "LIMIT 2 OFFSET 1" in sql_for(session)
    session.commit.assert_not_called()


def sql_for(session: Mock) -> str:
    return str(
        session.execute.call_args.args[0].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )


async def test_soft_delete_and_restore_are_guarded_atomic_updates() -> None:
    session = Mock(spec=AsyncSession)
    repo = ScriptsRepository(session)
    script_id = uuid4()
    for _ in range(2):
        await repo.soft_delete(script_id)
        sql = sql_for(session)
        assert sql.startswith("UPDATE scripts SET updated_at=now(), is_deleted=true, deleted_at=")
        assert "+00:00" in sql
        assert f"WHERE scripts.id = '{script_id}' AND scripts.is_deleted IS false" in sql
    for _ in range(2):
        await repo.restore(script_id)
        assert (
            "UPDATE scripts SET updated_at=now(), is_deleted=false, deleted_at=NULL "
            f"WHERE scripts.id = '{script_id}' AND scripts.is_deleted IS true"
        ) == sql_for(session)
    repo.table = cast(Table, script_catalog_state)
    with pytest.raises(NotImplementedError):
        await repo.soft_delete(script_id)
    with pytest.raises(NotImplementedError):
        await repo.restore(script_id)
    assert session.execute.await_count == 4
    session.commit.assert_not_called()


async def test_catalog_dependency_yields_session_without_own_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    context = AsyncMock()
    session = context.__aenter__.return_value
    monkeypatch.setattr("depends.repositories.SessionFactory", Mock(return_value=context))
    async for repository in get_scripts_repository():
        assert isinstance(repository, ScriptsRepository)
        assert repository.session is session
    context.__aexit__.assert_awaited_once()
    session.commit.assert_not_called()
