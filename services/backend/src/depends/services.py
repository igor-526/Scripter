from pathlib import Path
from typing import Annotated

from fastapi import Depends

from core.protocols.repositories import ScriptsRepositoryProtocol
from core.protocols.script_dispatcher import ScriptDispatcher
from core.protocols.script_run_reader import ScriptRunReader
from core.services import ScriptsService
from core.services.script_catalog import ScriptCatalog
from depends.repositories import get_scripts_repository
from repositories.script_runs import ScriptRuns
from utils.database import SessionFactory
from utils.script_dispatcher import CeleryScriptDispatcher
from utils.script_run_reader import CeleryScriptRunReader

SCRIPTS_DIRECTORY = Path(__file__).resolve().parents[1] / "scripts"


def get_run_scripts_service() -> ScriptsService:
    return ScriptsService(scripts_directory=SCRIPTS_DIRECTORY)


async def get_script_catalog(
    repository: Annotated[ScriptsRepositoryProtocol, Depends(get_scripts_repository)],
) -> ScriptCatalog:
    return ScriptCatalog(SCRIPTS_DIRECTORY, repository)


def get_script_dispatcher() -> ScriptDispatcher:
    return CeleryScriptDispatcher()


def get_script_runs() -> ScriptRuns:
    return ScriptRuns(SessionFactory)


def get_script_run_reader() -> ScriptRunReader:
    return CeleryScriptRunReader()
