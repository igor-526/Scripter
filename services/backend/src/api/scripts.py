from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from starlette.concurrency import run_in_threadpool

from core.exceptions import NotFoundError
from core.protocols.script_dispatcher import ScriptDispatcher
from core.protocols.script_run_reader import ScriptRunReader
from core.schemas.api import ScriptOutDto, ScriptRunOutDto
from core.services import ScriptsService
from core.services.script_catalog import ScriptCatalog
from depends.services import get_run_scripts_service, get_script_catalog, get_script_dispatcher, get_script_run_reader

router = APIRouter()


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
) -> ScriptRunOutDto:
    script = await catalog.find_script(script_id)
    if script is None:
        raise NotFoundError("Скрипт не найден")
    task_id = await run_in_threadpool(dispatcher.enqueue, script_name=script.script_file_name)
    return ScriptRunOutDto(task_id=task_id, script_name=script.script_file_name)


@router.get("/{script_name}/runs/{task_id}", response_model=ScriptRunOutDto)
def get_script_run(
    script_name: str,
    task_id: UUID,
    service: Annotated[ScriptsService, Depends(get_run_scripts_service)],
    reader: Annotated[ScriptRunReader, Depends(get_script_run_reader)],
) -> ScriptRunOutDto:
    service.validate_script_name(script_name=script_name)
    return reader.get_run(script_name=script_name, task_id=str(task_id))
