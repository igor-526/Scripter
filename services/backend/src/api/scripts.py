from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from starlette.concurrency import run_in_threadpool

from core.exceptions import NotFoundError
from core.protocols.script_dispatcher import ScriptDispatcher
from core.protocols.script_run_reader import ScriptRunReader
from core.schemas.api import ScriptOutDto, ScriptRunOutDto
from core.schemas.api.runs import RunOut, ScheduleIn, ScheduleOut
from core.services import ScriptsService
from core.services.script_catalog import ScriptCatalog
from depends.services import (
    get_run_scripts_service,
    get_script_catalog,
    get_script_dispatcher,
    get_script_run_reader,
    get_script_runs,
)
from repositories.script_runs import ScriptRuns

router = APIRouter()
Runs = Annotated[ScriptRuns, Depends(get_script_runs)]


@router.get("", response_model=list[ScriptOutDto])
async def list_scripts(
    catalog: Annotated[ScriptCatalog, Depends(get_script_catalog)],
) -> list[ScriptOutDto]:
    return [
        ScriptOutDto(
            id=script.id,
            file_name=script.script_file_name,
            script_name=script.script_name,
            description=script.script_description,
            is_active=True,
            created_at=script.created_at,
            version=script.version,
        )
        for script in await catalog.list_scripts()
    ]


@router.post("/{script_id}/run", response_model=ScriptRunOutDto, status_code=202)
async def run_script(
    script_id: UUID,
    catalog: Annotated[ScriptCatalog, Depends(get_script_catalog)],
    dispatcher: Annotated[ScriptDispatcher, Depends(get_script_dispatcher)],
    runs: Runs,
) -> ScriptRunOutDto:
    script = await catalog.find_script(script_id)
    if script is None:
        raise NotFoundError("Скрипт не найден")
    run = await runs.create_manual(script_id)
    try:
        await run_in_threadpool(dispatcher.enqueue, task_id=run.task_id)
    except Exception:
        await runs.publication_failed(run.task_id)
        raise
    return ScriptRunOutDto(task_id=str(run.task_id), script_name=run.script_name)


@router.get("/{script_name}/runs/{task_id}", response_model=ScriptRunOutDto)
def get_script_run(
    script_name: str,
    task_id: UUID,
    service: Annotated[ScriptsService, Depends(get_run_scripts_service)],
    reader: Annotated[ScriptRunReader, Depends(get_script_run_reader)],
) -> ScriptRunOutDto:
    service.validate_script_name(script_name=script_name)
    return reader.get_run(script_name=script_name, task_id=str(task_id))


@router.get("/{script_id}/schedules")
async def list_schedules(script_id: UUID, runs: Runs) -> list[ScheduleOut]:
    return await runs.schedules(script_id)


@router.post("/{script_id}/schedules", status_code=201)
async def create_schedule(script_id: UUID, rule: ScheduleIn, runs: Runs) -> ScheduleOut:
    return await runs.create_schedule(script_id, rule)


@router.put("/{script_id}/schedules/{schedule_id}")
async def replace_schedule(script_id: UUID, schedule_id: UUID, rule: ScheduleIn, runs: Runs) -> ScheduleOut:
    return await runs.replace_schedule(script_id, schedule_id, rule)


@router.delete("/{script_id}/schedules/{schedule_id}", status_code=204)
async def delete_schedule(script_id: UUID, schedule_id: UUID, runs: Runs) -> None:
    await runs.delete_schedule(script_id, schedule_id)


@router.get("/{script_id}/run-history")
async def list_run_history(
    script_id: UUID,
    runs: Runs,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[RunOut]:
    return await runs.history(script_id, limit, offset)


@router.get("/{script_id}/run-history/{task_id}")
async def get_run_history(script_id: UUID, task_id: UUID, runs: Runs) -> RunOut:
    return await runs.get_run(script_id, task_id)
