import runpy
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from core.entities import Entity, TimeStampMixin
from core.schemas.base import Schema
from core.schemas.baseschema import BaseSchema
from depends.services import get_script_run_reader
from repositories.script_loader import load_script, run_script
from settings import CelerySettings, Settings
from utils import configure_sentry as sentry_module
from utils import database
from utils.basemodel import metadata

SOURCE = Path(__file__).resolve().parents[1] / "src"


def isolated_settings(**values: Any) -> Settings:
    return Settings(**{"_env_file": None, **values})


def test_settings_defaults_and_database_url() -> None:
    celery_options: dict[str, Any] = {"_env_file": None}
    settings = isolated_settings(celery=CelerySettings(**celery_options))

    assert settings.database_url == "postgresql+asyncpg://app:app@localhost:5432/app"
    assert settings.sentry_enabled is False
    assert settings.celery.broker_url == "redis://localhost:6379/0"


def test_settings_require_sentry_dsn_and_validate_sample_rate() -> None:
    with pytest.raises(ValidationError, match="SENTRY_DSN is required"):
        isolated_settings(sentry_enabled=True)
    for sample_rate in (-0.01, 1.01):
        with pytest.raises(ValidationError):
            isolated_settings(sentry_traces_sample_rate=sample_rate)
    assert isolated_settings(sentry_enabled=True, sentry_dsn="https://test@example.invalid/1").sentry_enabled


def test_sentry_configure_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    initialize = Mock()
    monkeypatch.setattr(sentry_module.sentry_sdk, "init", initialize)
    monkeypatch.setattr(sentry_module.settings, "sentry_enabled", False)

    sentry_module.configure_sentry()

    initialize.assert_not_called()


def test_sentry_configure_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    initialize = Mock()
    monkeypatch.setattr(sentry_module.sentry_sdk, "init", initialize)
    monkeypatch.setattr(sentry_module.settings, "sentry_enabled", True)
    monkeypatch.setattr(sentry_module.settings, "sentry_dsn", "https://test@example.invalid/1")
    monkeypatch.setattr(sentry_module.settings, "sentry_environment", "unit-test")
    monkeypatch.setattr(sentry_module.settings, "sentry_release", "unit-version")
    monkeypatch.setattr(sentry_module.settings, "sentry_traces_sample_rate", 0.25)

    sentry_module.configure_sentry()

    kwargs = initialize.call_args.kwargs
    assert kwargs["dsn"] == "https://test@example.invalid/1"
    assert kwargs["environment"] == "unit-test"
    assert kwargs["release"] == "unit-version"
    assert kwargs["traces_sample_rate"] == 0.25
    assert len(kwargs["integrations"]) == 2


@pytest.mark.parametrize("failure", [False, True])
async def test_database_session_transaction(failure: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    session = Mock(commit=AsyncMock(), rollback=AsyncMock())
    context = AsyncMock()
    context.__aenter__.return_value = session
    monkeypatch.setattr(database, "SessionFactory", Mock(return_value=context))
    sessions = database.get_session()

    assert await anext(sessions) is session
    if failure:
        with pytest.raises(ValueError, match="unit failure"):
            await sessions.athrow(ValueError("unit failure"))
        session.rollback.assert_awaited_once()
        session.commit.assert_not_awaited()
    else:
        with pytest.raises(StopAsyncIteration):
            await anext(sessions)
        session.commit.assert_awaited_once()
        session.rollback.assert_not_awaited()
    context.__aexit__.assert_awaited_once()


async def test_database_commit_failure_rolls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    session = Mock(commit=AsyncMock(side_effect=RuntimeError("commit failed")), rollback=AsyncMock())
    context = AsyncMock()
    context.__aenter__.return_value = session
    monkeypatch.setattr(database, "SessionFactory", Mock(return_value=context))
    sessions = database.get_session()
    await anext(sessions)

    with pytest.raises(RuntimeError, match="commit failed"):
        await anext(sessions)

    session.rollback.assert_awaited_once()


async def test_database_close(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = Mock(dispose=AsyncMock())
    monkeypatch.setattr(database, "engine", engine)

    await database.close_database()

    engine.dispose.assert_awaited_once()


@pytest.mark.parametrize("offline", [False, True])
def test_migrations_without_database(offline: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    import logging.config

    import alembic
    import sqlalchemy.ext.asyncio

    configuration = Mock(config_file_name="unit-alembic.ini", config_ini_section="alembic")
    configuration.get_section.return_value = {"sqlalchemy.url": "unit-url"}
    context = Mock(config=configuration)
    context.is_offline_mode.return_value = offline
    context.begin_transaction.side_effect = nullcontext
    monkeypatch.setattr(alembic, "context", context)
    configure_logging = Mock()
    monkeypatch.setattr(logging.config, "fileConfig", configure_logging)
    connection = Mock()

    async def run_sync(callback) -> None:
        callback(connection)

    connection.run_sync = AsyncMock(side_effect=run_sync)
    connection_context = AsyncMock()
    connection_context.__aenter__.return_value = connection
    engine = Mock(connect=Mock(return_value=connection_context), dispose=AsyncMock())
    engine_factory = Mock(return_value=engine)
    monkeypatch.setattr(sqlalchemy.ext.asyncio, "async_engine_from_config", engine_factory)

    runpy.run_path(str(SOURCE / "migration" / "env.py"))

    configuration.set_main_option.assert_called_once_with("sqlalchemy.url", database.settings.database_url)
    configure_logging.assert_called_once_with("unit-alembic.ini")
    context.run_migrations.assert_called_once()
    if offline:
        engine_factory.assert_not_called()
        context.configure.assert_called_once_with(
            url=database.settings.database_url, target_metadata=metadata, literal_binds=True
        )
    else:
        engine_factory.assert_called_once()
        context.configure.assert_called_once_with(connection=connection, target_metadata=metadata)
        engine.dispose.assert_awaited_once()


def test_initial_migration() -> None:
    migration = runpy.run_path(str(SOURCE / "migration" / "versions" / "20260710_0001_initial.py"))

    assert migration["revision"] == "20260710_0001"
    assert migration["down_revision"] is None
    assert migration["upgrade"]() is None
    assert migration["downgrade"]() is None


def test_entities_and_schemas() -> None:
    assert Entity().id != Entity().id
    assert TimeStampMixin().created_at.tzinfo == UTC
    assert TimeStampMixin().updated_at is None
    assert Schema.model_config["from_attributes"]
    assert BaseSchema.model_config["populate_by_name"]
    assert get_script_run_reader().__class__.__name__ == "CeleryScriptRunReader"


def test_loader_ignores_empty_module(monkeypatch: pytest.MonkeyPatch) -> None:
    empty_module = ModuleType("scripts.empty")
    monkeypatch.setattr("repositories.script_loader.importlib.import_module", Mock(return_value=empty_module))

    assert load_script(script_name="empty.py") is None
    with pytest.raises(ValueError, match="No BaseScript subclass"):
        run_script(script_name="empty.py")


def test_loader_ignores_imported_and_abstract_classes(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.base_script import BaseScript
    from tests.fakes import make_script_module

    empty_module = ModuleType("scripts.empty")
    empty_module.__dict__["BaseScript"] = BaseScript
    empty_module.__dict__["ImportedScript"] = make_script_module(1).Script1
    empty_module.__dict__["not_class"] = "text"
    monkeypatch.setattr("repositories.script_loader.importlib.import_module", Mock(return_value=empty_module))

    assert load_script(script_name="empty.py") is None


def test_loader_propagates_import_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "repositories.script_loader.importlib.import_module", Mock(side_effect=ImportError("unit missing"))
    )

    with pytest.raises(ImportError, match="unit missing"):
        load_script(script_name="empty.py")


def test_task_uses_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    from tasks import scripts

    moment = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(scripts, "datetime", Mock(now=Mock(return_value=moment)))
    monkeypatch.setattr(scripts.run_script_task, "update_state", Mock())
    monkeypatch.setattr(scripts, "run_script", Mock(return_value={"nested": {"value": 1}}))

    payload = scripts.run_script_task.run(script_name="script_1.py")

    assert payload["started_at"] == payload["finished_at"] == moment.isoformat()
    assert payload["result"] == {"nested": {"value": 1}}
