from pathlib import Path

from core.protocols.script_run_reader import ScriptRunReader
from core.services import ScriptsService
from utils.script_dispatcher import CeleryScriptDispatcher
from utils.script_run_reader import CeleryScriptRunReader


def get_run_scripts_service() -> ScriptsService:
    return ScriptsService(
        scripts_directory=Path(__file__).resolve().parents[1] / "scripts",
        dispatcher=CeleryScriptDispatcher(),
    )


def get_script_run_reader() -> ScriptRunReader:
    return CeleryScriptRunReader()
