from collections.abc import Mapping
from pathlib import Path

from core.exceptions import ScriptUnavailableError
from core.protocols.script_dispatcher import ScriptDispatcher
from core.schemas.api import ScriptOutDto
from utils.scripts import load_script


class ScriptsService:
    def __init__(self, scripts_directory: Path, dispatcher: ScriptDispatcher):
        self.scripts_directory = scripts_directory
        self.dispatcher = dispatcher

    def _get_scripts_names(self) -> list[str]:
        return sorted(
            item.name
            for item in self.scripts_directory.iterdir()
            if item.is_file() and item.suffix == ".py" and not item.name.startswith(("base_", "_"))
        )

    def _get_scripts_info(self, *, script_names: list[str]) -> Mapping[str, dict[str, str | None]]:
        result: dict[str, dict[str, str | None]] = {}
        for script_name in script_names:
            instance = load_script(script_name=script_name)
            if instance is not None:
                result[script_name] = {
                    "script_name": instance.script_name,
                    "description": instance.description,
                }
        return result

    def list_scripts(self) -> list[ScriptOutDto]:
        script_names = self._get_scripts_names()
        scripts_info = self._get_scripts_info(script_names=script_names)
        return [
            ScriptOutDto(
                file_name=script_name,
                script_name=script_info["script_name"],
                description=script_info["description"],
                is_active=True,
                created_at=None,
            )
            for script_name, script_info in scripts_info.items()
        ]

    def validate_script_name(self, *, script_name: str) -> None:
        if script_name not in self._get_scripts_names() or load_script(script_name=script_name) is None:
            raise ScriptUnavailableError("Скрипт недоступен")

    def run_script(self, *, script_name: str) -> str:
        self.validate_script_name(script_name=script_name)
        return self.dispatcher.enqueue(script_name=script_name)
