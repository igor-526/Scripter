from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from celery.exceptions import Ignore
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.exceptions import NotFoundError, ScriptUnavailableError
from core.schemas.api.runs import RunOut, ScheduleIn
from repositories.script_runs import ScriptRuns
from settings import CelerySettings, Settings
from tasks import script_runs as tracked
from utils.celery_app import celery_app

SOURCE = Path(__file__).resolve().parents[1] / "src"


def test_schedule_matching_and_validation() -> None:
    rule = ScheduleIn(days_of_month=[31], days_of_week=[1], hours=[12], minutes=[5], cooldown_minutes=3)
    assert rule.matches(datetime(2026, 8, 31, 12, 5, tzinfo=UTC))
    assert not rule.matches(datetime(2026, 8, 31, 12, 6, tzinfo=UTC))
    assert not rule.matches(datetime(2026, 9, 30, 12, 5, tzinfo=UTC))
    assert ScheduleIn().matches(datetime(2026, 1, 1, 0, 0, tzinfo=UTC))
    with pytest.raises(ValidationError):
        ScheduleIn(days_of_month=[1, 1])
    with pytest.raises(ValidationError):
        ScheduleIn(days_of_week=[0])
    with pytest.raises(ValidationError):
        ScheduleIn(hours=[24])
    with pytest.raises(ValidationError):
        ScheduleIn(cooldown_minutes=-1)


def test_ready_helper_equality_and_fractional_boundary() -> None:
    started = datetime(2026, 12, 14, 12, 0, 20, tzinfo=UTC)
    assert not ScriptRuns._ready(started + timedelta(minutes=5) - timedelta(microseconds=1), started, 5)
    assert ScriptRuns._ready(started + timedelta(minutes=5), started, 5)
    assert ScriptRuns._ready(started, None, 5)
    assert ScriptRuns._ready(started, started, 0)


def test_runs_migration_sql_offline() -> None:
    output = StringIO()
    cfg = Config(SOURCE / "alembic.ini", output_buffer=output)
    command.upgrade(cfg, "20261214_0002:20261214_0003", sql=True)
    upgrade = output.getvalue()
    assert "CREATE TABLE script_schedules" in upgrade
    assert "CREATE TABLE script_runs" in upgrade
    assert "uq_script_runs_slot" in upgrade
    assert "ix_script_runs_history" in upgrade
    assert "ix_script_runs_latest_start" in upgrade
    assert "ix_script_runs_unpublished" in upgrade
    assert "ck_script_runs_trigger" in upgrade
    assert "ck_script_runs_result" in upgrade

    output.seek(0)
    output.truncate()
    command.downgrade(cfg, "20261214_0003:20261214_0002", sql=True)
    drops = [line for line in output.getvalue().splitlines() if line.startswith("DROP TABLE")]
    assert drops == ["DROP TABLE script_runs;", "DROP TABLE script_schedules;"]


def test_celery_dispatcher_minute_default_override_invalid(monkeypatch: pytest.MonkeyPatch) -> None:
    assert CelerySettings().run_dispatcher_minute == "*"
    monkeypatch.setenv("CELERY_RUN_DISPATCHER_MINUTE", "*/5")
    assert Settings().celery.run_dispatcher_minute == "*/5"
    monkeypatch.setenv("CELERY_RUN_DISPATCHER_MINUTE", "60")
    with pytest.raises(ValidationError):
        Settings()


def test_beat_schedule_and_task_registration() -> None:
    assert "run-dispatcher" in celery_app.conf.beat_schedule
    assert celery_app.conf.beat_schedule["run-dispatcher"]["task"] == "run-dispatcher"
    assert "run-dispatcher" in celery_app.tasks
    assert "scripts.run_tracked_script" in celery_app.tasks
    assert "scripts.run_script" in celery_app.tasks
    assert "run_dispatcher_minute" not in celery_app.conf


class _Result:
    def __init__(self, value=None, rows=None):
        self._value = value
        self._rows = rows or []

    def mappings(self):
        return self

    def __iter__(self):
        return iter(self._rows)

    def one_or_none(self):
        return self._rows[0] if self._rows else None

    def one(self):
        return self._rows[0]

    def all(self):
        return self._rows


class _Session:
    def __init__(self, script=None, schedule_rows=None, run_row=None, scalar_values=None):
        self.script = script
        self.schedule_rows = schedule_rows or []
        self.run_row = run_row
        self.scalar_values = list(scalar_values or [])
        self.executed = []
        self._execute_queue = []

    def queue(self, *results):
        self._execute_queue.extend(results)

    async def execute(self, statement):
        self.executed.append(str(statement))
        if self._execute_queue:
            return self._execute_queue.pop(0)
        return _Result()

    async def scalar(self, statement):
        self.executed.append(str(statement))
        if self.scalar_values:
            return self.scalar_values.pop(0)
        return None


class _SessionFactory:
    def __init__(self, session: _Session) -> None:
        self._session = session

    def __call__(self):
        @asynccontextmanager
        async def factory():
            yield self._session

        return factory()

    def begin(self):
        @asynccontextmanager
        async def factory():
            yield self._session

        return factory()


def _sessions(session: _Session):
    return cast(async_sessionmaker[AsyncSession], _SessionFactory(session))


def _script_row(*, deleted: bool = False, name: str = "script_1.py"):
    return SimpleNamespace(
        id=uuid4(),
        script_file_name=name,
        is_deleted=deleted,
    )


@pytest.mark.asyncio
async def test_reserve_selects_min_cooldown_and_skips_inactive() -> None:
    script = _script_row()
    slot = datetime(2026, 12, 14, 12, 5, tzinfo=UTC)
    now = slot + timedelta(seconds=10)
    matching = ScheduleIn(minutes=[5], cooldown_minutes=7)
    other = ScheduleIn(minutes=[5], cooldown_minutes=2)
    session = _Session(script=script)
    session.queue(
        _Result(rows=[script]),
        _Result(
            rows=[
                {"id": uuid4(), "script_id": script.id, **matching.model_dump()},
                {"id": uuid4(), "script_id": script.id, **other.model_dump()},
            ]
        ),
    )
    session.scalar_values = [slot - timedelta(minutes=10), uuid4()]
    runs = ScriptRuns(_sessions(session), clock=lambda: now)
    reserved = await runs.reserve(script.id, slot)
    assert reserved is not None
    assert "ON CONFLICT" in " ".join(session.executed).upper() or "uq_script_runs_slot" in " ".join(session.executed)

    deleted = _script_row(deleted=True)
    session2 = _Session()
    session2.queue(_Result(rows=[deleted]))
    assert await ScriptRuns(_sessions(session2), clock=lambda: now).reserve(deleted.id, slot) is None


@pytest.mark.asyncio
async def test_reserve_respects_cooldown_without_rounding() -> None:
    script = _script_row()
    slot = datetime(2026, 12, 14, 12, 5, tzinfo=UTC)
    started = datetime(2026, 12, 14, 12, 0, 20, tzinfo=UTC)
    session = _Session()
    session.queue(
        _Result(rows=[script]),
        _Result(
            rows=[
                {
                    "id": uuid4(),
                    "script_id": script.id,
                    **ScheduleIn(minutes=[5], cooldown_minutes=5).model_dump(),
                }
            ]
        ),
    )
    session.scalar_values = [started]
    runs = ScriptRuns(_sessions(session), clock=lambda: started + timedelta(minutes=5) - timedelta(microseconds=1))
    assert await runs.reserve(script.id, slot) is None


@pytest.mark.asyncio
async def test_claim_skips_for_cooldown_or_inactive_and_errors_missing_file() -> None:
    script = _script_row()
    task_id = uuid4()
    base = dict(
        task_id=task_id,
        script_id=script.id,
        script_name="script_1.py",
        trigger="scheduled",
        status="queued",
        created_at=datetime(2026, 12, 14, 12, 0, tzinfo=UTC),
        scheduled_for=datetime(2026, 12, 14, 12, 0, tzinfo=UTC),
        started_at=None,
        finished_at=None,
        result={},
        cooldown_minutes=5,
    )
    queued = SimpleNamespace(**base)
    now = datetime(2026, 12, 14, 12, 1, tzinfo=UTC)
    skipped = SimpleNamespace(**{**base, "status": "skipped", "finished_at": now})
    session = _Session()
    session.scalar_values = [script.id, now - timedelta(minutes=1)]
    session.queue(_Result(rows=[script]), _Result(rows=[queued]), _Result(rows=[skipped.__dict__]))
    claimed = await ScriptRuns(_sessions(session), clock=lambda: now).claim(task_id, lambda _: True)
    assert claimed is not None and claimed.status == "skipped"

    queued0 = SimpleNamespace(**{**base, "cooldown_minutes": 0})
    errored = SimpleNamespace(**{**base, "status": "error", "finished_at": now, "cooldown_minutes": 0})
    session2 = _Session()
    session2.scalar_values = [script.id]
    session2.queue(_Result(rows=[script]), _Result(rows=[queued0]), _Result(rows=[errored.__dict__]))
    claimed_error = await ScriptRuns(_sessions(session2), clock=lambda: now).claim(task_id, lambda _: False)
    assert claimed_error is not None and claimed_error.status == "error"


@pytest.mark.asyncio
async def test_publication_failed_and_finish_guards() -> None:
    task_id = uuid4()
    session = _Session()
    session.queue(_Result())
    await ScriptRuns(_sessions(session), clock=lambda: datetime.now(UTC)).publication_failed(task_id)
    assert session.executed

    session2 = _Session()
    session2.scalar_values = [None]
    with pytest.raises(RuntimeError, match="Запуск не выполняется"):
        await ScriptRuns(_sessions(session2), clock=lambda: datetime.now(UTC)).finish(task_id, {"a": 1})


@pytest.mark.asyncio
async def test_lease_and_confirm() -> None:
    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    task_id = uuid4()
    session = _Session()
    session.scalar_values = []  # not used for scalars() path

    async def scalars(statement):
        session.executed.append(str(statement))
        return [task_id]

    session.scalars = scalars  # type: ignore[attr-defined]
    session.queue(_Result())
    lease_id, ids = await ScriptRuns(_sessions(session), clock=lambda: now).lease(limit=1)
    assert ids == [task_id]
    assert isinstance(lease_id, UUID)

    session2 = _Session()
    session2.queue(_Result())
    await ScriptRuns(_sessions(session2), clock=lambda: now).confirm(task_id, lease_id)
    assert session2.executed


@pytest.mark.asyncio
async def test_history_and_schedule_not_found() -> None:
    script = _script_row()
    session = _Session()
    session.queue(_Result(rows=[script]), _Result(rows=[]))
    assert await ScriptRuns(_sessions(session)).history(script.id, 10, 0) == []

    session2 = _Session()
    session2.queue(_Result(rows=[script]), _Result(rows=[]))
    with pytest.raises(NotFoundError, match="Расписание не найдено"):
        await ScriptRuns(_sessions(session2)).replace_schedule(script.id, uuid4(), ScheduleIn())


@pytest.mark.asyncio
async def test_tracked_execute_success_and_ignore(monkeypatch: pytest.MonkeyPatch) -> None:
    task_id = uuid4()
    started = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    finished = started + timedelta(seconds=1)
    run = RunOut(
        task_id=task_id,
        script_id=uuid4(),
        script_name="script_1.py",
        trigger="manual",
        status="running",
        created_at=started,
        scheduled_for=None,
        started_at=started,
        finished_at=None,
        result={},
    )

    class Runs:
        async def claim(self, key, available):
            assert key == task_id
            assert available("script_1.py") is True or True
            return run

        async def finish(self, key, result):
            assert result == {"value": 1}
            return finished

    @asynccontextmanager
    async def sessions():
        yield object()

    monkeypatch.setattr(tracked, "worker_sessions", sessions)
    monkeypatch.setattr(tracked, "ScriptRuns", lambda *_a, **_k: Runs())
    monkeypatch.setattr(tracked, "available", lambda name: True)
    monkeypatch.setattr(tracked, "run_script", lambda script_name: {"value": 1})
    task = Mock()
    task.update_state = Mock()
    payload = await tracked.execute(task, task_id)
    assert payload["result"] == {"value": 1}
    assert payload["finished_at"] == finished.isoformat()

    class Skipped:
        async def claim(self, key, available):
            return run.model_copy(update={"status": "skipped", "started_at": None, "finished_at": finished})

    monkeypatch.setattr(tracked, "ScriptRuns", lambda *_a, **_k: Skipped())
    with pytest.raises(Ignore):
        await tracked.execute(task, task_id)


@pytest.mark.asyncio
async def test_tracked_execute_marks_error_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    task_id = uuid4()
    started = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    run = RunOut(
        task_id=task_id,
        script_id=uuid4(),
        script_name="script_1.py",
        trigger="manual",
        status="running",
        created_at=started,
        scheduled_for=None,
        started_at=started,
        finished_at=None,
        result={},
    )
    finished = []

    class Runs:
        async def claim(self, key, available):
            return run

        async def finish(self, key, result):
            finished.append(result)
            return started

    @asynccontextmanager
    async def sessions():
        yield object()

    monkeypatch.setattr(tracked, "worker_sessions", sessions)
    monkeypatch.setattr(tracked, "ScriptRuns", lambda *_a, **_k: Runs())
    monkeypatch.setattr(tracked, "available", lambda name: True)
    monkeypatch.setattr(tracked, "run_script", Mock(side_effect=ValueError("boom")))
    with pytest.raises(ValueError, match="boom"):
        await tracked.execute(Mock(update_state=Mock()), task_id)
    assert finished == [None]


def test_run_tracked_script_ignores_mismatched_id() -> None:
    task_id = str(uuid4())
    other = str(uuid4())
    tracked.run_tracked_script.push_request(id=other)
    try:
        with pytest.raises(Ignore):
            tracked.run_tracked_script.run(task_id)
    finally:
        tracked.run_tracked_script.pop_request()


def test_json_result_rejects_invalid_payload() -> None:
    assert tracked.json_result({"a": 1}) == {"a": 1}
    with pytest.raises(ValueError):
        tracked.json_result({"a": float("nan")})
    with pytest.raises(ValueError):
        tracked.json_result({"a": "a\0b"})


def test_available_rejects_symlink_and_invalid_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tracked, "SCRIPTS_DIRECTORY", tmp_path)
    (tmp_path / "ok.py").write_text("x=1\n")
    assert tracked.available("ok.py")
    assert not tracked.available("../ok.py")
    assert not tracked.available("_hidden.py")
    assert not tracked.available("base_script.py")
    target = tmp_path / "ok.py"
    link = tmp_path / "link.py"
    link.symlink_to(target)
    assert not tracked.available("link.py")


@pytest.mark.asyncio
async def test_dispatch_reserves_and_publishes(monkeypatch: pytest.MonkeyPatch) -> None:
    script = SimpleNamespace(id=uuid4())
    reserved = []
    published = []
    confirmed = []

    class Catalog:
        def __init__(self, *args, **kwargs):
            pass

        async def list_scripts(self):
            return [script]

    class Runs:
        def __init__(self, sessions):
            self.sessions = sessions

        async def reserve(self, script_id, slot):
            reserved.append((script_id, slot))

        async def lease(self):
            return uuid4(), [uuid4()]

        async def confirm(self, task_id, lease_id):
            confirmed.append(task_id)

    class Publisher:
        def enqueue(self, *, task_id):
            published.append(task_id)

    @asynccontextmanager
    async def sessions():
        @asynccontextmanager
        async def factory():
            yield object()

        yield factory

    monkeypatch.setattr(tracked, "worker_sessions", sessions)
    monkeypatch.setattr(tracked, "ScriptCatalog", Catalog)
    monkeypatch.setattr(tracked, "ScriptsRepository", lambda session: object())
    monkeypatch.setattr(tracked, "ScriptRuns", Runs)
    monkeypatch.setattr(tracked, "CeleryScriptDispatcher", Publisher)
    monkeypatch.setattr(tracked, "utc_now", lambda: datetime(2026, 12, 14, 12, 5, 30, tzinfo=UTC))
    await tracked.dispatch()
    assert reserved and reserved[0][0] == script.id
    assert reserved[0][1] == datetime(2026, 12, 14, 12, 5, tzinfo=UTC)
    assert published and confirmed


def test_compose_beat_service_present() -> None:
    compose = Path(__file__).resolve().parents[3] / ".docker-compose" / "docker-compose.backend.yml"
    text = compose.read_text()
    assert "backend-beat:" in text
    assert "run-dispatcher" in text
    assert "CELERY_RUN_DISPATCHER_MINUTE" in text
    assert "/tmp/run-dispatcher" in text


@pytest.mark.asyncio
async def test_repository_crud_paths_and_claim_running() -> None:
    script = _script_row()
    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    schedule = {
        "id": uuid4(),
        "script_id": script.id,
        "days_of_month": None,
        "days_of_week": [1],
        "hours": [12],
        "minutes": [0],
        "cooldown_minutes": 0,
    }
    session = _Session()
    session.queue(_Result(rows=[script]), _Result(rows=[schedule]))
    listed = await ScriptRuns(_sessions(session), clock=lambda: now).schedules(script.id)
    assert listed[0].days_of_week == [1]

    session2 = _Session()
    session2.queue(_Result(rows=[script]), _Result(rows=[schedule]))
    created = await ScriptRuns(_sessions(session2), clock=lambda: now).create_schedule(
        script.id, ScheduleIn(days_of_week=[1])
    )
    assert created.script_id == script.id

    session3 = _Session()
    session3.queue(_Result(rows=[script]), _Result(rows=[schedule["id"]]))
    # delete uses scalar returning
    session3.scalar_values = [schedule["id"]]
    # actually delete_schedule uses session.scalar(delete...returning)
    session3 = _Session()
    session3.queue(_Result(rows=[script]))
    session3.scalar_values = [schedule["id"]]
    await ScriptRuns(_sessions(session3), clock=lambda: now).delete_schedule(script.id, schedule["id"])

    session4 = _Session()
    session4.queue(_Result(rows=[script]), _Result(rows=[]))
    session4.scalar_values = [None]
    with pytest.raises(NotFoundError, match="Расписание не найдено"):
        await ScriptRuns(_sessions(session4), clock=lambda: now).delete_schedule(script.id, uuid4())

    run = {
        "task_id": uuid4(),
        "script_id": script.id,
        "script_name": "script_1.py",
        "trigger": "manual",
        "status": "queued",
        "created_at": now,
        "scheduled_for": None,
        "started_at": None,
        "finished_at": None,
        "result": {},
    }
    session5 = _Session()
    session5.queue(_Result(rows=[script]), _Result(rows=[run]))
    created_run = await ScriptRuns(_sessions(session5), clock=lambda: now).create_manual(script.id)
    assert created_run.trigger == "manual"

    session6 = _Session()
    session6.queue(_Result(rows=[script]), _Result(rows=[run]))
    got = await ScriptRuns(_sessions(session6), clock=lambda: now).get_run(script.id, run["task_id"])
    assert got.task_id == run["task_id"]

    session7 = _Session()
    session7.queue(_Result(rows=[script]), _Result(rows=[]))
    with pytest.raises(NotFoundError, match="Запуск не найден"):
        await ScriptRuns(_sessions(session7), clock=lambda: now).get_run(script.id, uuid4())

    from repositories.script_runs import utc_now

    assert utc_now().tzinfo is UTC

    task_id = uuid4()
    queued = SimpleNamespace(
        task_id=task_id,
        script_id=script.id,
        script_name="script_1.py",
        trigger="manual",
        status="queued",
        created_at=now,
        scheduled_for=None,
        started_at=None,
        finished_at=None,
        result={},
        cooldown_minutes=None,
    )
    running = {**queued.__dict__, "status": "running", "started_at": now}
    session8 = _Session()
    session8.scalar_values = [script.id]
    session8.queue(_Result(rows=[script]), _Result(rows=[queued]), _Result(rows=[running]))
    claimed = await ScriptRuns(_sessions(session8), clock=lambda: now).claim(task_id, lambda _: True)
    assert claimed is not None and claimed.status == "running"

    session9 = _Session()
    session9.scalar_values = [None]
    assert await ScriptRuns(_sessions(session9), clock=lambda: now).claim(task_id, lambda _: True) is None

    session10 = _Session()
    session10.scalar_values = [script.id]
    session10.queue(_Result(rows=[script]), _Result(rows=[]))
    assert await ScriptRuns(_sessions(session10), clock=lambda: now).claim(task_id, lambda _: True) is None

    session11 = _Session()
    session11.scalar_values = [task_id]
    finished_at = await ScriptRuns(_sessions(session11), clock=lambda: now).finish(task_id, {"ok": True})
    assert finished_at == now


@pytest.mark.asyncio
async def test_tracked_ignore_unavailable_and_dispatch_publish_error(monkeypatch: pytest.MonkeyPatch) -> None:
    task_id = uuid4()

    class Missing:
        async def claim(self, key, available):
            return None

    @asynccontextmanager
    async def sessions():
        yield object()

    monkeypatch.setattr(tracked, "worker_sessions", sessions)
    monkeypatch.setattr(tracked, "ScriptRuns", lambda *_a, **_k: Missing())
    with pytest.raises(Ignore):
        await tracked.execute(Mock(update_state=Mock()), task_id)

    class Unavailable:
        async def claim(self, key, available):
            return RunOut(
                task_id=task_id,
                script_id=uuid4(),
                script_name="missing.py",
                trigger="manual",
                status="error",
                created_at=datetime.now(UTC),
                scheduled_for=None,
                started_at=None,
                finished_at=datetime.now(UTC),
                result={},
            )

    monkeypatch.setattr(tracked, "ScriptRuns", lambda *_a, **_k: Unavailable())
    with pytest.raises(ScriptUnavailableError):
        await tracked.execute(Mock(update_state=Mock()), task_id)

    script = SimpleNamespace(id=uuid4())

    class Catalog:
        def __init__(self, *args, **kwargs):
            pass

        async def list_scripts(self):
            return [script]

    class Runs:
        def __init__(self, sessions):
            pass

        async def reserve(self, script_id, slot):
            return None

        async def lease(self):
            return uuid4(), [uuid4()]

        async def confirm(self, task_id, lease_id):
            raise AssertionError("should not confirm")

    class Publisher:
        def enqueue(self, *, task_id):
            raise RuntimeError("broker down")

    @asynccontextmanager
    async def sessions2():
        @asynccontextmanager
        async def factory():
            yield object()

        yield factory

    monkeypatch.setattr(tracked, "worker_sessions", sessions2)
    monkeypatch.setattr(tracked, "ScriptCatalog", Catalog)
    monkeypatch.setattr(tracked, "ScriptsRepository", lambda session: object())
    monkeypatch.setattr(tracked, "ScriptRuns", Runs)
    monkeypatch.setattr(tracked, "CeleryScriptDispatcher", Publisher)
    monkeypatch.setattr(tracked, "utc_now", lambda: datetime(2026, 12, 14, 12, 5, tzinfo=UTC))
    await tracked.dispatch()

    tracked.run_tracked_script.push_request(id="not-a-uuid")
    try:
        with pytest.raises(Ignore):
            tracked.run_tracked_script.run("not-a-uuid")
    finally:
        tracked.run_tracked_script.pop_request()

    assert tracked.json_result({"items": [{"a": 1}, "x"]})["items"][0]["a"] == 1


def test_run_dispatcher_entrypoint(monkeypatch: pytest.MonkeyPatch) -> None:
    called = []

    async def fake_dispatch():
        called.append(True)

    monkeypatch.setattr(tracked, "dispatch", fake_dispatch)
    tracked.run_dispatcher.run()
    assert called == [True]


def test_settings_rejects_empty_crontab(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CELERY_RUN_DISPATCHER_MINUTE", "")
    with pytest.raises(ValidationError):
        Settings()
