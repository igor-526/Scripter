import asyncio
import json
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from stat import S_ISREG
from typing import Any
from uuid import UUID

from celery import Task
from celery.exceptions import Ignore
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from core.exceptions import ScriptUnavailableError
from core.services.script_catalog import ScriptCatalog
from repositories.script_loader import SCRIPTS_DIRECTORY, run_script
from repositories.script_runs import ScriptRuns, utc_now
from repositories.scripts_repository import ScriptsRepository
from settings import settings
from utils.celery_app import celery_app
from utils.script_dispatcher import CeleryScriptDispatcher

logger = logging.getLogger(__name__)


@asynccontextmanager
async def worker_sessions() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    finally:
        await engine.dispose()


def available(script_name: str) -> bool:
    path = Path(script_name)
    if path.name != script_name or path.suffix != ".py" or script_name.startswith(("_", "base_")):
        return False
    try:
        return S_ISREG((SCRIPTS_DIRECTORY / path).lstat().st_mode)
    except OSError, ValueError:
        return False


def json_result(value: Mapping[str, Any]) -> dict[str, Any]:
    data = json.dumps(dict(value), allow_nan=False, ensure_ascii=False)
    data.encode("utf-8")
    result: dict[str, Any] = json.loads(data)
    validate_jsonb_strings(result)
    return result


def validate_jsonb_strings(value: Any) -> None:
    if isinstance(value, str) and "\0" in value:
        raise ValueError("JSONB не поддерживает нулевой символ")
    if isinstance(value, dict):
        for key, item in value.items():
            validate_jsonb_strings(key)
            validate_jsonb_strings(item)
    elif isinstance(value, list):
        for item in value:
            validate_jsonb_strings(item)


async def execute(task: Task, task_id: UUID) -> dict[str, Any]:
    async with worker_sessions() as sessions:
        runs = ScriptRuns(sessions)
        claimed = await runs.claim(task_id, available)
        if claimed is None or claimed.status == "skipped":
            raise Ignore()
        if claimed.started_at is None:
            raise ScriptUnavailableError("Скрипт недоступен")
        metadata = {"script_name": claimed.script_name, "started_at": claimed.started_at.isoformat()}
        try:
            task.update_state(state="STARTED", meta=metadata)
        except Exception:
            logger.warning("Не удалось записать STARTED для %s", task_id)
        try:
            result = json_result(run_script(script_name=claimed.script_name))
        except Exception:
            await runs.finish(task_id, None)
            raise
        finished_at = await runs.finish(task_id, result)
        return {**metadata, "finished_at": finished_at.isoformat(), "result": result}


@celery_app.task(bind=True, name="scripts.run_tracked_script", track_started=False)
def run_tracked_script(self: Task, task_id: str) -> dict[str, Any]:
    if self.request.id != task_id:
        raise Ignore()
    try:
        key = UUID(task_id)
    except ValueError as error:
        raise Ignore() from error
    return asyncio.run(execute(self, key))


async def dispatch() -> None:
    slot = utc_now().replace(second=0, microsecond=0)
    async with worker_sessions() as sessions:
        async with sessions() as session:
            catalog = ScriptCatalog(SCRIPTS_DIRECTORY, ScriptsRepository(session=session))
            scripts = await catalog.list_scripts()
        runs = ScriptRuns(sessions)
        for script in scripts:
            await runs.reserve(script.id, slot)
        lease_id, pending = await runs.lease()
        publisher = CeleryScriptDispatcher()
        for task_id in pending:
            try:
                await asyncio.to_thread(publisher.enqueue, task_id=task_id)
            except Exception:
                logger.warning("Не удалось опубликовать плановый запуск %s", task_id)
            else:
                await runs.confirm(task_id, lease_id)


@celery_app.task(name="run-dispatcher", ignore_result=True)
def run_dispatcher() -> None:
    asyncio.run(dispatch())
