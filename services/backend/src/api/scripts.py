from typing import Annotated

from fastapi import APIRouter, Depends

from core.schemas.api import ScriptOutDto
from core.services import ScriptsService
from depends.services import get_run_scripts_service

router = APIRouter()


@router.get("", response_model=list[ScriptOutDto])
async def list_scripts(
    service: Annotated[ScriptsService, Depends(get_run_scripts_service)],
) -> list[ScriptOutDto]:
    return service.list_scripts()


@router.post("/{script_name}/run")
async def run_script(
    script_name: str,
    service: Annotated[ScriptsService, Depends(get_run_scripts_service)],
) -> None:
    service.run_script(script_name=script_name)