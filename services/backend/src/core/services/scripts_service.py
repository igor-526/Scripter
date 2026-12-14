from pathlib import Path

from core.exceptions import ScriptUnavailableError
from repositories.script_loader import load_script


class ScriptsService:
    def __init__(self, scripts_directory: Path):
        self.scripts_directory = scripts_directory

    def _get_scripts_names(self) -> list[str]:
        return sorted(
            item.name
            for item in self.scripts_directory.iterdir()
            if item.is_file() and item.suffix == ".py" and not item.name.startswith(("base_", "_"))
        )

    def validate_script_name(self, *, script_name: str) -> None:
        if script_name not in self._get_scripts_names() or load_script(script_name=script_name) is None:
            raise ScriptUnavailableError("Скрипт недоступен")
