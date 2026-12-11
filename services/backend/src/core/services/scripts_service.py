import importlib
from collections.abc import Callable, Mapping
from inspect import getmembers, isclass
from pathlib import Path
from typing import cast

from core.schemas.api import ScriptOutDto
from scripts.base_script import BaseScript


class ScriptsService:
    def __init__(self, scripts_directory: Path):
        self.scripts_directory = scripts_directory

    def _get_scripts_names(self) -> list[str]:
        return sorted(
            item.name
            for item in self.scripts_directory.iterdir()
            if item.is_file() and item.suffix == ".py" and not item.name.startswith(("base_", "_"))
        )

    def _load_script(self, *, script_name: str) -> BaseScript | None:
        script = importlib.import_module(f"scripts.{Path(script_name).stem}")
        for _, script_class in getmembers(script, isclass):
            if issubclass(script_class, BaseScript) and script_class.__module__ == script.__name__:
                return cast(Callable[[], BaseScript], script_class)()
        return None

    def _get_scripts_info(self, *, script_names: list[str]) -> Mapping[str, dict[str, str | None]]:
        result: dict[str, dict[str, str | None]] = {}
        for script_name in script_names:
            instance = self._load_script(script_name=script_name)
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

    def run_script(self, *, script_name: str) -> None:
        try:
            script_instance = self._load_script(script_name=script_name)
            if script_instance is None:
                raise ValueError(f"No BaseScript subclass found in {script_name}")
            script_instance.run()
        except Exception as error:
            raise RuntimeError(f"Failed to run script {script_name}") from error
