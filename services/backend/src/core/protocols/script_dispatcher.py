from typing import Protocol


class ScriptDispatcher(Protocol):
    def enqueue(self, *, script_name: str) -> str: ...
