from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import ModuleType
from typing import cast
from uuid import UUID

from core.entities import Script
from core.protocols.repositories import ScriptsRepositoryProtocol
from scripts.base_script import BaseScript


def make_script_module(number: int) -> ModuleType:
    module = ModuleType(f"scripts.script_{number}")

    class TestScript(BaseScript):
        def __init__(self) -> None:
            super().__init__(f"script_{number}", "This is a test script")

        def run(self) -> dict[str, str | int]:
            print(f"Script script_{number} is running")
            return {"script_name": self.script_name, "value": 42}

    TestScript.__module__ = module.__name__
    setattr(module, f"Script{number}", TestScript)
    return module


def script_source(title: str | None, description: str | None = None) -> str:
    return f"""from .base_script import BaseScript

class TestScript(BaseScript):
    def __init__(self):
        super().__init__({title!r}, {description!r})

    def run(self):
        raise AssertionError('Indexing must not execute a script')
"""


class CatalogStore:
    def __init__(self) -> None:
        self.rows: dict[UUID, Script] = {}
        self.snapshot_hash: str | None = None
        self.events: list[str] = []
        self.fail_commit = False

    def as_repository(self) -> ScriptsRepositoryProtocol:
        return cast(ScriptsRepositoryProtocol, self)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        rows = {script_id: entry.model_copy() for script_id, entry in self.rows.items()}
        snapshot_hash = self.snapshot_hash
        self.events.append("begin")
        try:
            yield
            if self.fail_commit:
                raise RuntimeError("private commit failure")
        except Exception:
            self.rows = rows
            self.snapshot_hash = snapshot_hash
            self.events.append("rollback")
            raise
        else:
            self.events.append("commit")

    async def lock_snapshot(self) -> str | None:
        self.events.append("lock")
        return self.snapshot_hash

    async def save_snapshot(self, snapshot_hash: str) -> None:
        self.events.append("save")
        self.snapshot_hash = snapshot_hash

    async def get_all(self) -> list[Script]:
        self.events.append("all")
        return list(self.rows.values())

    async def create(self, script: Script) -> Script:
        self.events.append("create")
        self.rows[script.id] = script
        return script

    async def update(self, script: Script) -> Script:
        self.events.append("update")
        self.rows[script.id] = script
        return script

    async def soft_delete(self, script_id: UUID) -> None:
        self.events.append("delete")
        self.rows[script_id].is_deleted = True
        self.rows[script_id].deleted_at = datetime.now(UTC)

    async def restore(self, script_id: UUID) -> None:
        self.events.append("restore")
        self.rows[script_id].is_deleted = False
        self.rows[script_id].deleted_at = None

    async def list_active(self) -> list[Script]:
        self.events.append("list_active")
        return sorted(
            (entry for entry in self.rows.values() if not entry.is_deleted), key=lambda entry: entry.script_file_name
        )

    async def get_active(self, script_id: UUID) -> Script | None:
        self.events.append("get_active")
        entry = self.rows.get(script_id)
        return entry if entry is not None and not entry.is_deleted else None
