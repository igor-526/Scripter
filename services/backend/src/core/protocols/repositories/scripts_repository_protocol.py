from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID

from core.entities import Script

from .base_repository import BaseRepositoryProtocol


class ScriptsRepositoryProtocol(BaseRepositoryProtocol[Script], Protocol):
    def transaction(self) -> AbstractAsyncContextManager[object]: ...

    async def lock_snapshot(self) -> str | None: ...

    async def save_snapshot(self, snapshot_hash: str) -> None: ...

    async def list_active(self) -> list[Script]: ...

    async def get_active(self, script_id: UUID) -> Script | None: ...
