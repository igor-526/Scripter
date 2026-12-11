from pathlib import Path

from core.services import ScriptsService


def get_run_scripts_service() -> ScriptsService:
    return ScriptsService(scripts_directory=Path(__file__).resolve().parents[1] / "scripts")
