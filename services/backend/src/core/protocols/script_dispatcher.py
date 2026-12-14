from typing import Protocol
from uuid import UUID


class ScriptDispatcher(Protocol):
    def enqueue(self, *, task_id: UUID) -> None: ...
