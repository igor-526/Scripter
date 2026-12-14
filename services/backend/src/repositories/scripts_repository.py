from uuid import UUID

from sqlalchemy import Table, select, update
from sqlalchemy.ext.asyncio import AsyncSessionTransaction

from core.entities import Script
from models.scripts import script_catalog_state, scripts

from .abstract_repository import AbstractRepository


class ScriptsRepository(AbstractRepository[Script]):
    table: Table = scripts
    entity = Script

    def transaction(self) -> AsyncSessionTransaction:
        return self.session.begin()

    async def lock_snapshot(self) -> str | None:
        result = await self.session.execute(
            select(script_catalog_state.c.snapshot_hash).where(script_catalog_state.c.id == 1).with_for_update()
        )
        return result.scalar_one()

    async def save_snapshot(self, snapshot_hash: str) -> None:
        await self.session.execute(
            update(script_catalog_state).where(script_catalog_state.c.id == 1).values(snapshot_hash=snapshot_hash)
        )

    async def list_active(self) -> list[Script]:
        result = await self.session.execute(select(scripts).where(scripts.c.is_deleted.is_(False)))
        entries = [Script.model_validate(dict(row)) for row in result.mappings().all()]
        return sorted(entries, key=lambda entry: entry.script_file_name)

    async def get_active(self, script_id: UUID) -> Script | None:
        result = await self.session.execute(
            select(scripts).where(scripts.c.id == script_id, scripts.c.is_deleted.is_(False))
        )
        row = result.mappings().one_or_none()
        return Script.model_validate(dict(row)) if row is not None else None
