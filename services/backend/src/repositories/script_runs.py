from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import RowMapping, delete, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.exceptions import NotFoundError
from core.schemas.api.runs import RunOut, ScheduleIn, ScheduleOut
from models import script_runs, script_schedules, scripts
from models.runs import pending_publication, scheduled_only


def utc_now() -> datetime:
    return datetime.now(UTC)


class ScriptRuns:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], clock: Callable[[], datetime] = utc_now):
        self.sessions = sessions
        self.clock = clock

    @staticmethod
    async def _script(
        session: AsyncSession, script_id: UUID, *, lock: bool = False, active: bool = False
    ) -> RowMapping:
        query = select(scripts).where(scripts.c.id == script_id)
        row = (await session.execute(query.with_for_update() if lock else query)).mappings().one_or_none()
        if row is None or (active and row.is_deleted):
            raise NotFoundError("Скрипт не найден")
        return row

    async def schedules(self, script_id: UUID) -> list[ScheduleOut]:
        async with self.sessions() as session:
            await self._script(session, script_id)
            rows = await session.execute(
                select(script_schedules)
                .where(script_schedules.c.script_id == script_id)
                .order_by(script_schedules.c.id)
            )
            return [ScheduleOut.model_validate(row) for row in rows.mappings()]

    async def create_schedule(self, script_id: UUID, rule: ScheduleIn) -> ScheduleOut:
        async with self.sessions.begin() as session:
            await self._script(session, script_id, lock=True, active=True)
            row = await session.execute(
                insert(script_schedules)
                .values(id=uuid4(), script_id=script_id, **rule.model_dump())
                .returning(script_schedules)
            )
            return ScheduleOut.model_validate(row.mappings().one())

    async def replace_schedule(self, script_id: UUID, schedule_id: UUID, rule: ScheduleIn) -> ScheduleOut:
        async with self.sessions.begin() as session:
            await self._script(session, script_id, lock=True, active=True)
            row = (
                (
                    await session.execute(
                        update(script_schedules)
                        .where(script_schedules.c.script_id == script_id, script_schedules.c.id == schedule_id)
                        .values(**rule.model_dump())
                        .returning(script_schedules)
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise NotFoundError("Расписание не найдено")
            return ScheduleOut.model_validate(row)

    async def delete_schedule(self, script_id: UUID, schedule_id: UUID) -> None:
        async with self.sessions.begin() as session:
            await self._script(session, script_id, lock=True)
            deleted = await session.scalar(
                delete(script_schedules)
                .where(script_schedules.c.script_id == script_id, script_schedules.c.id == schedule_id)
                .returning(script_schedules.c.id)
            )
            if deleted is None:
                raise NotFoundError("Расписание не найдено")

    async def history(self, script_id: UUID, limit: int, offset: int) -> list[RunOut]:
        async with self.sessions() as session:
            await self._script(session, script_id)
            rows = await session.execute(
                select(script_runs)
                .where(script_runs.c.script_id == script_id)
                .order_by(script_runs.c.created_at.desc(), script_runs.c.task_id.desc())
                .limit(limit)
                .offset(min(offset, 2**63 - 1))
            )
            return [RunOut.model_validate(row) for row in rows.mappings()]

    async def get_run(self, script_id: UUID, task_id: UUID) -> RunOut:
        async with self.sessions() as session:
            await self._script(session, script_id)
            row = (
                (
                    await session.execute(
                        select(script_runs).where(
                            script_runs.c.script_id == script_id, script_runs.c.task_id == task_id
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise NotFoundError("Запуск не найден")
            return RunOut.model_validate(row)

    async def create_manual(self, script_id: UUID) -> RunOut:
        async with self.sessions.begin() as session:
            script = await self._script(session, script_id, lock=True, active=True)
            row = await session.execute(
                insert(script_runs)
                .values(
                    task_id=uuid4(),
                    script_id=script_id,
                    script_name=script.script_file_name,
                    trigger="manual",
                    status="queued",
                    created_at=self.clock(),
                )
                .returning(script_runs)
            )
            return RunOut.model_validate(row.mappings().one())

    async def publication_failed(self, task_id: UUID) -> None:
        async with self.sessions.begin() as session:
            await session.execute(
                update(script_runs)
                .where(
                    script_runs.c.task_id == task_id,
                    script_runs.c.status == "queued",
                    script_runs.c.trigger == "manual",
                )
                .values(status="error", finished_at=self.clock())
            )

    @staticmethod
    async def _latest_start(session: AsyncSession, script_id: UUID) -> datetime | None:
        return await session.scalar(
            select(func.max(script_runs.c.started_at)).where(
                script_runs.c.script_id == script_id, script_runs.c.started_at.is_not(None)
            )
        )

    @staticmethod
    def _ready(now: datetime, last: datetime | None, cooldown: int) -> bool:
        return cooldown == 0 or last is None or now - last >= timedelta(minutes=cooldown)

    async def reserve(self, script_id: UUID, slot: datetime) -> UUID | None:
        async with self.sessions.begin() as session:
            script = await self._script(session, script_id, lock=True)
            if script.is_deleted:
                return None
            rows = await session.execute(select(script_schedules).where(script_schedules.c.script_id == script_id))
            rules = (ScheduleOut.model_validate(row) for row in rows.mappings())
            cooldown = min((rule.cooldown_minutes for rule in rules if rule.matches(slot)), default=None)
            if cooldown is None:
                return None
            last = await self._latest_start(session, script_id) if cooldown else None
            now = self.clock()
            if not self._ready(now, last, cooldown):
                return None
            insert_stmt = (
                pg_insert(script_runs)
                .values(
                    task_id=uuid4(),
                    script_id=script_id,
                    script_name=script.script_file_name,
                    status="queued",
                    trigger="scheduled",
                    scheduled_for=slot,
                    cooldown_minutes=cooldown,
                    created_at=now,
                )
                .on_conflict_do_nothing(
                    index_elements=[script_runs.c.script_id, script_runs.c.scheduled_for],
                    index_where=scheduled_only,
                )
            )
            return await session.scalar(insert_stmt.returning(script_runs.c.task_id))

    async def claim(self, task_id: UUID, available: Callable[[str], bool]) -> RunOut | None:
        async with self.sessions.begin() as session:
            script_id = await session.scalar(select(script_runs.c.script_id).where(script_runs.c.task_id == task_id))
            if script_id is None:
                return None
            script = await self._script(session, script_id, lock=True)
            row = (
                (
                    await session.execute(
                        select(script_runs)
                        .where(script_runs.c.task_id == task_id, script_runs.c.status == "queued")
                        .with_for_update()
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            needs_last = bool(row.cooldown_minutes) and not script.is_deleted
            last = await self._latest_start(session, script_id) if needs_last else None
            if row.trigger == "scheduled" and (
                script.is_deleted
                or not self._ready(
                    self.clock(),
                    last,
                    row.cooldown_minutes,
                )
            ):
                changes = {"status": "skipped", "finished_at": self.clock()}
            elif not available(row.script_name):
                changes = {"status": "error", "finished_at": self.clock()}
            else:
                changes = {"status": "running", "started_at": self.clock()}
            updated = await session.execute(
                update(script_runs)
                .where(script_runs.c.task_id == task_id, script_runs.c.status == "queued")
                .values(**changes)
                .returning(script_runs)
            )
            return RunOut.model_validate(updated.mappings().one())

    async def finish(self, task_id: UUID, result: dict[str, Any] | None) -> datetime:
        async with self.sessions.begin() as session:
            finished_at = self.clock()
            updated = await session.scalar(
                update(script_runs)
                .where(script_runs.c.task_id == task_id, script_runs.c.status == "running")
                .values(
                    status="error" if result is None else "success",
                    finished_at=finished_at,
                    result=result if result is not None else {},
                )
                .returning(script_runs.c.task_id)
            )
            if updated is None:
                raise RuntimeError("Запуск не выполняется")
            return finished_at

    async def lease(self, limit: int = 32) -> tuple[UUID, list[UUID]]:
        async with self.sessions.begin() as session:
            now, lease_id = self.clock(), uuid4()
            candidates = (
                select(script_runs.c.task_id)
                .where(pending_publication, or_(script_runs.c.lease_until.is_(None), script_runs.c.lease_until <= now))
                .order_by(script_runs.c.created_at, script_runs.c.task_id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            ids = list(await session.scalars(candidates))
            if ids:
                await session.execute(
                    update(script_runs)
                    .where(script_runs.c.task_id.in_(ids))
                    .values(lease_id=lease_id, lease_until=now + timedelta(minutes=1))
                )
            return lease_id, ids

    async def confirm(self, task_id: UUID, lease_id: UUID) -> None:
        async with self.sessions.begin() as session:
            await session.execute(
                update(script_runs)
                .where(
                    script_runs.c.task_id == task_id,
                    script_runs.c.lease_id == lease_id,
                )
                .values(published_at=self.clock(), lease_id=None, lease_until=None)
            )
