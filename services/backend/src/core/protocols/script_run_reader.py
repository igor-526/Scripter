from typing import Protocol

from core.schemas.api import ScriptRunOutDto


class ScriptRunReader(Protocol):
    def get_run(self, *, script_name: str, task_id: str) -> ScriptRunOutDto: ...
