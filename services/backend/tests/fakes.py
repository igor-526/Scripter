from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import ModuleType
from typing import cast
from uuid import UUID, uuid4

from core.entities import Script
from core.exceptions import NotFoundError
from core.protocols.repositories import ScriptsRepositoryProtocol
from core.schemas.api.runs import RunOut, ScheduleIn, ScheduleOut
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


class FakeScriptRuns:
    def __init__(self, catalog: CatalogStore | None = None) -> None:
        self.catalog = catalog or CatalogStore()
        self.schedules_by_script: dict[UUID, list[ScheduleOut]] = {}
        self.runs: dict[UUID, RunOut] = {}
        self.fail_create: Exception | None = None
        self.events: list[str] = []

    async def schedules(self, script_id: UUID) -> list[ScheduleOut]:
        self._script(script_id)
        return list(self.schedules_by_script.get(script_id, []))

    async def create_schedule(self, script_id: UUID, rule: ScheduleIn) -> ScheduleOut:
        self._script(script_id, active=True)
        entry = ScheduleOut(id=uuid4(), script_id=script_id, **rule.model_dump())
        self.schedules_by_script.setdefault(script_id, []).append(entry)
        self.events.append("create_schedule")
        return entry

    async def replace_schedule(self, script_id: UUID, schedule_id: UUID, rule: ScheduleIn) -> ScheduleOut:
        self._script(script_id, active=True)
        for index, entry in enumerate(self.schedules_by_script.get(script_id, [])):
            if entry.id == schedule_id:
                updated = ScheduleOut(id=schedule_id, script_id=script_id, **rule.model_dump())
                self.schedules_by_script[script_id][index] = updated
                self.events.append("replace_schedule")
                return updated
        raise NotFoundError("Расписание не найдено")

    async def delete_schedule(self, script_id: UUID, schedule_id: UUID) -> None:
        self._script(script_id)
        entries = self.schedules_by_script.get(script_id, [])
        for index, entry in enumerate(entries):
            if entry.id == schedule_id:
                del entries[index]
                self.events.append("delete_schedule")
                return
        raise NotFoundError("Расписание не найдено")

    async def history(self, script_id: UUID, limit: int, offset: int) -> list[RunOut]:
        self._script(script_id)
        rows = sorted(
            (run for run in self.runs.values() if run.script_id == script_id),
            key=lambda run: (run.created_at, run.task_id),
            reverse=True,
        )
        return rows[offset : offset + limit]

    async def get_run(self, script_id: UUID, task_id: UUID) -> RunOut:
        self._script(script_id)
        run = self.runs.get(task_id)
        if run is None or run.script_id != script_id:
            raise NotFoundError("Запуск не найден")
        return run

    async def create_manual(self, script_id: UUID) -> RunOut:
        if self.fail_create is not None:
            raise self.fail_create
        script = self._script(script_id, active=True)
        run = RunOut(
            task_id=uuid4(),
            script_id=script_id,
            script_name=script.script_file_name,
            trigger="manual",
            status="queued",
            created_at=datetime.now(UTC),
            scheduled_for=None,
            started_at=None,
            finished_at=None,
            result={},
        )
        self.runs[run.task_id] = run
        self.events.append("create_manual")
        return run

    async def publication_failed(self, task_id: UUID) -> None:
        self.events.append("publication_failed")
        run = self.runs.get(task_id)
        if run is not None and run.status == "queued" and run.trigger == "manual":
            self.runs[task_id] = run.model_copy(update={"status": "error", "finished_at": datetime.now(UTC)})

    def _script(self, script_id: UUID, *, active: bool = False) -> Script:
        script = self.catalog.rows.get(script_id)
        if script is None or (active and script.is_deleted):
            raise NotFoundError("Скрипт не найден")
        return script
