from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from core.protocols.script_run_reader import ScriptRunReader
from core.schemas.api import ScriptOutDto, ScriptRunOutDto
from core.services import ScriptsService
from depends.services import get_run_scripts_service, get_script_run_reader

router = APIRouter()


@router.get("", response_model=list[ScriptOutDto])
async def list_scripts(
    service: Annotated[ScriptsService, Depends(get_run_scripts_service)],
) -> list[ScriptOutDto]:
    return service.list_scripts()


@router.post("/{script_name}/run", response_model=ScriptRunOutDto, status_code=202)
def run_script(
    script_name: str,
    service: Annotated[ScriptsService, Depends(get_run_scripts_service)],
) -> ScriptRunOutDto:
    task_id = service.run_script(script_name=script_name)
    return ScriptRunOutDto(task_id=task_id, script_name=script_name)


@router.get("/{script_name}/runs/{task_id}", response_model=ScriptRunOutDto)
def get_script_run(
    script_name: str,
    task_id: UUID,
    service: Annotated[ScriptsService, Depends(get_run_scripts_service)],
    reader: Annotated[ScriptRunReader, Depends(get_script_run_reader)],
) -> ScriptRunOutDto:
    service.validate_script_name(script_name=script_name)
    return reader.get_run(script_name=script_name, task_id=str(task_id))
