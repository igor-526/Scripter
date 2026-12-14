from builtins import open as file_open
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from runpy import run_module
from typing import cast
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.exceptions import ScriptRunFailedError, ServiceUnavailableError
from core.protocols.script_dispatcher import ScriptDispatcher
from core.protocols.script_run_reader import ScriptRunReader
from core.schemas.api import ScriptRunOutDto
from core.services import ScriptsService, script_catalog
from depends.repositories import get_scripts_repository
from depends.services import get_script_dispatcher, get_script_run_reader, get_script_runs
from main import app
from settings import Settings
from tasks.script_runs import run_tracked_script
from tests.fakes import CatalogStore, FakeScriptRuns, script_source


@pytest.fixture
def dispatcher() -> Mock:
    dispatcher = Mock(spec=ScriptDispatcher)
    dispatcher.enqueue.return_value = None
    return dispatcher


@pytest.fixture
def reader() -> Mock:
    reader = Mock(spec=ScriptRunReader)
    reader.get_run.return_value = ScriptRunOutDto(task_id="test-task-id", script_name="script_1.py")
    return reader


@pytest.fixture
def script_runs(catalog_store: CatalogStore) -> FakeScriptRuns:
    return FakeScriptRuns(catalog_store)


@pytest.fixture
def client(dispatcher: Mock, reader: Mock, script_runs: FakeScriptRuns) -> Iterator[TestClient]:
    app.dependency_overrides[get_script_dispatcher] = lambda: dispatcher
    app.dependency_overrides[get_script_run_reader] = lambda: reader
    app.dependency_overrides[get_script_runs] = lambda: script_runs
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_script_dispatcher)
        app.dependency_overrides.pop(get_script_run_reader)
        app.dependency_overrides.pop(get_script_runs)


def test_list_scripts(catalog_store: CatalogStore) -> None:
    response = TestClient(app).get("/scripts")

    assert response.status_code == 200
    entries = response.json()
    assert len(entries) == 3
    for number, entry in enumerate(entries, 1):
        stored = catalog_store.rows[UUID(entry["id"])]
        assert datetime.fromisoformat(entry.pop("created_at")) == stored.created_at
        assert entry == {
            "id": str(stored.id),
            "file_name": f"script_{number}.py",
            "script_name": f"script_{number}",
            "description": "This is a test script",
            "is_active": True,
            "version": "1",
        }


def test_list_scripts_from_another_working_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    response = TestClient(app).get("/scripts")

    assert response.status_code == 200
    assert len(response.json()) == 3


def test_script_discovery_ignores_support_files(tmp_path: Path) -> None:
    for file_name in ("__init__.py", "base_script.py", "notes.txt", "script_2.py", "script_1.py"):
        (tmp_path / file_name).touch()
    (tmp_path / "directory.py").mkdir()

    service = ScriptsService(scripts_directory=tmp_path)

    assert service._get_scripts_names() == ["script_1.py", "script_2.py"]


@pytest.mark.parametrize("number", [1, 2, 3])
def test_run_script(
    number: int, client: TestClient, dispatcher: Mock, catalog_store: CatalogStore, script_runs: FakeScriptRuns
) -> None:
    script = client.get("/scripts").json()[number - 1]

    def enqueue(*, task_id: UUID) -> None:
        assert catalog_store.events[-2:] == ["get_active", "commit"]
        assert task_id in script_runs.runs
        assert script_runs.runs[task_id].script_name == script["file_name"]

    dispatcher.enqueue.side_effect = enqueue
    response = client.post(f"/scripts/{script['id']}/run")

    assert response.status_code == 202
    body = response.json()
    assert UUID(body["task_id"]) in script_runs.runs
    assert body == {
        "task_id": body["task_id"],
        "script_name": f"script_{number}.py",
        "started_at": None,
        "finished_at": None,
        "result": {},
    }
    dispatcher.enqueue.assert_called_once_with(task_id=UUID(body["task_id"]))


def test_dotted_catalog_entry_runs_worker_by_exact_filename(
    isolated_catalog: Path,
    monkeypatch: pytest.MonkeyPatch,
    catalog_store: CatalogStore,
) -> None:
    from repositories.script_loader import run_script
    from utils.script_dispatcher import CeleryScriptDispatcher

    script_name = "report.v2.py"
    source = script_source("Report v2").replace(
        "raise AssertionError('Indexing must not execute a script')", "return {'report': self.script_name}"
    )
    (isolated_catalog / script_name).write_text(source)
    monkeypatch.setattr("repositories.script_loader.SCRIPTS_DIRECTORY", isolated_catalog)
    runs = FakeScriptRuns(catalog_store)
    publish = Mock()
    monkeypatch.setattr(run_tracked_script, "apply_async", publish)
    app.dependency_overrides[get_script_dispatcher] = CeleryScriptDispatcher
    app.dependency_overrides[get_script_runs] = lambda: runs
    client = TestClient(app)

    listed = client.get("/scripts")
    assert listed.status_code == 200
    (entry,) = (item for item in listed.json() if item["file_name"] == script_name)
    queued = client.post("/scripts/{id}/run".format(**entry))
    assert queued.status_code == 202
    body = queued.json()
    assert body["script_name"] == script_name
    publish.assert_called_once_with(kwargs={"task_id": body["task_id"]}, task_id=body["task_id"])
    assert run_script(script_name=script_name) == {"report": "Report v2"}


def test_symlinks_are_not_read_indexed_or_queued(
    tmp_path: Path,
    isolated_catalog: Path,
    client: TestClient,
    dispatcher: Mock,
    catalog_store: CatalogStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = isolated_catalog / "linked.v2.py"
    original.write_text(script_source("Initial"))
    initial = client.get("/scripts")
    assert initial.status_code == 200
    (entry,) = (item for item in initial.json() if item["file_name"] == original.name)
    script_id = UUID(entry["id"])
    previous_hash = catalog_store.snapshot_hash

    external = tmp_path / "outside.py"
    external.write_text(script_source("External"))
    links = {
        "outside.v2.py": external,
        "inside.v2.py": isolated_catalog / "script_1.py",
        "broken.v2.py": tmp_path / "missing.py",
    }
    for name, target in links.items():
        (isolated_catalog / name).symlink_to(target)

    opened = Mock(wraps=file_open)
    loader = Mock(side_effect=AssertionError("Excluded scripts must not reach the loader"))
    monkeypatch.setattr(script_catalog, "open", opened, raising=False)
    monkeypatch.setattr(script_catalog, "load_script_source", loader)
    assert client.get("/scripts").json() == initial.json()
    assert catalog_store.snapshot_hash == previous_hash

    original.unlink()
    original.symlink_to(external)
    opened.reset_mock()
    response = client.post(f"/scripts/{script_id}/run")
    assert response.status_code == 404
    assert response.json() == {"detail": "Скрипт не найден"}
    tombstone = catalog_store.rows[script_id]
    assert tombstone.is_deleted and tombstone.deleted_at is not None and tombstone.version == "1"
    listed = client.get("/scripts")
    assert listed.status_code == 200
    assert {item["file_name"] for item in listed.json()} == {"script_1.py", "script_2.py", "script_3.py"}
    assert {call.args[0] for call in opened.call_args_list} == {"script_1.py", "script_2.py", "script_3.py"}
    loader.assert_not_called()
    dispatcher.enqueue.assert_not_called()


@pytest.mark.parametrize("script_name", ["script_1.py", "not-a-uuid"])
def test_invalid_script_is_not_queued(
    script_name: str, client: TestClient, dispatcher: Mock, catalog_store: CatalogStore
) -> None:
    response = client.post(f"/scripts/{script_name}/run")

    assert response.status_code == 400
    assert response.json() == {"detail": "Проверьте параметры запроса"}
    assert not catalog_store.events
    dispatcher.enqueue.assert_not_called()


def test_deleted_script_is_not_queued_and_deletion_commits(
    client: TestClient, dispatcher: Mock, catalog_store: CatalogStore, isolated_catalog: Path
) -> None:
    script_id = client.get("/scripts").json()[0]["id"]
    (isolated_catalog / "script_1.py").unlink()
    for missing_id in (script_id, str(uuid4())):
        response = client.post(f"/scripts/{missing_id}/run")
        assert response.status_code == 404
        assert response.json() == {"detail": "Скрипт не найден"}
        assert catalog_store.rows[UUID(script_id)].is_deleted
        assert catalog_store.events[-1] == "commit"
    dispatcher.enqueue.assert_not_called()


def test_broker_outage_returns_service_unavailable(
    client: TestClient, dispatcher: Mock, catalog_store: CatalogStore, isolated_catalog: Path
) -> None:
    script_id = client.get("/scripts").json()[0]["id"]
    path = isolated_catalog / "script_1.py"
    path.write_text(path.read_text() + "\n# changed\n")
    dispatcher.enqueue.side_effect = ServiceUnavailableError("Сервис выполнения временно недоступен")

    response = client.post(f"/scripts/{script_id}/run")

    assert response.status_code == 400
    assert response.json() == {"detail": "Сервис выполнения временно недоступен"}
    assert catalog_store.rows[UUID(script_id)].version == "2"
    assert catalog_store.events[-1] == "commit"


@pytest.mark.parametrize("debug", ["true", "false"])
@pytest.mark.parametrize("failure", ["sync", "commit"])
def test_catalog_failure_is_safe(
    debug: str,
    failure: str,
    isolated_catalog: Path,
    dispatcher: Mock,
    catalog_store: CatalogStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEBUG", debug)
    monkeypatch.setattr("settings.settings", Settings())
    application = cast(FastAPI, run_module("main")["app"])
    application.dependency_overrides[get_scripts_repository] = catalog_store.as_repository
    application.dependency_overrides[get_script_dispatcher] = lambda: dispatcher
    application.dependency_overrides[get_script_runs] = lambda: FakeScriptRuns(catalog_store)
    client = TestClient(application, raise_server_exceptions=False)
    script_id = client.get("/scripts").json()[0]["id"]
    recorded = catalog_store.snapshot_hash
    if failure == "commit":
        catalog_store.fail_commit = True
        (isolated_catalog / "script_2.py").unlink()
    else:
        (isolated_catalog / "script_3.py").write_text(
            "from core.exceptions import ClientError\nraise ClientError('secret')"
        )

    for response in (client.get("/scripts"), client.post(f"/scripts/{script_id}/run")):
        assert response.status_code == 500
        assert response.json() == {"detail": "На сервере произошла ошибка"}
    assert catalog_store.snapshot_hash == recorded
    assert all(not entry.is_deleted for entry in catalog_store.rows.values())
    dispatcher.enqueue.assert_not_called()


def test_get_script_run(client: TestClient, reader: Mock, catalog_store: CatalogStore) -> None:
    task_id = "00000000-0000-0000-0000-000000000001"
    run = ScriptRunOutDto.model_validate(
        {
            "task_id": task_id,
            "script_name": "script_1.py",
            "started_at": "2026-12-11T12:00:00Z",
            "finished_at": "2026-12-11T12:00:01Z",
            "result": {"value": 42, "nested": {"values": [1, "text", True]}},
        }
    )
    reader.get_run.return_value = run

    response = client.get(f"/scripts/script_1.py/runs/{task_id}")

    assert response.status_code == 200
    assert response.json() == run.model_dump(mode="json")
    reader.get_run.assert_called_once_with(script_name="script_1.py", task_id=task_id)
    assert not catalog_store.events


def test_get_script_run_rejects_invalid_script(client: TestClient, reader: Mock) -> None:
    response = client.get("/scripts/missing.py/runs/00000000-0000-0000-0000-000000000001")

    assert response.status_code == 400
    reader.get_run.assert_not_called()


def test_get_script_run_rejects_invalid_task_id(client: TestClient, reader: Mock) -> None:
    response = client.get("/scripts/script_1.py/runs/not-a-uuid")

    assert response.status_code == 400
    reader.get_run.assert_not_called()


@pytest.mark.parametrize(
    ("error_class", "detail"),
    [
        (ScriptRunFailedError, "Выполнение скрипта завершилось ошибкой или отменено"),
        (ServiceUnavailableError, "Сервис выполнения временно недоступен"),
    ],
)
def test_get_script_run_handles_errors(
    error_class: type[Exception], detail: str, client: TestClient, reader: Mock
) -> None:
    reader.get_run.side_effect = error_class(detail)

    response = client.get("/scripts/script_1.py/runs/00000000-0000-0000-0000-000000000001")

    assert response.status_code == 400
    assert response.json() == {"detail": detail}


def test_schedule_crud_and_run_history(client: TestClient, script_runs: FakeScriptRuns) -> None:
    script_id = client.get("/scripts").json()[0]["id"]
    created = client.post(
        f"/scripts/{script_id}/schedules",
        json={"days_of_week": [1], "hours": [12], "minutes": [5], "cooldown_minutes": 10},
    )
    assert created.status_code == 201
    schedule = created.json()
    assert schedule["script_id"] == script_id
    assert schedule["days_of_week"] == [1]
    assert schedule["cooldown_minutes"] == 10

    listed = client.get(f"/scripts/{script_id}/schedules")
    assert listed.status_code == 200
    assert listed.json() == [schedule]

    replaced = client.put(
        f"/scripts/{script_id}/schedules/{schedule['id']}",
        json={"minutes": [0, 30], "cooldown_minutes": 0},
    )
    assert replaced.status_code == 200
    assert replaced.json()["minutes"] == [0, 30]

    invalid = client.post(f"/scripts/{script_id}/schedules", json={"days_of_month": [1, 1]})
    assert invalid.status_code == 400
    assert invalid.json() == {"detail": "Проверьте параметры запроса"}

    missing = client.put(
        f"/scripts/{script_id}/schedules/{uuid4()}",
        json={"cooldown_minutes": 1},
    )
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Расписание не найдено"}

    deleted = client.delete(f"/scripts/{script_id}/schedules/{schedule['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/scripts/{script_id}/schedules").json() == []


def test_run_history_endpoints(client: TestClient, script_runs: FakeScriptRuns) -> None:
    from datetime import UTC, datetime

    from core.schemas.api.runs import RunOut

    scripts = client.get("/scripts").json()
    script_id = UUID(scripts[0]["id"])
    other_id = UUID(scripts[1]["id"])
    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    own = RunOut(
        task_id=uuid4(),
        script_id=script_id,
        script_name="script_1.py",
        trigger="manual",
        status="success",
        created_at=now,
        scheduled_for=None,
        started_at=now,
        finished_at=now,
        result={"ok": True},
    )
    foreign = own.model_copy(update={"task_id": uuid4(), "script_id": other_id, "script_name": "script_2.py"})
    script_runs.runs[own.task_id] = own
    script_runs.runs[foreign.task_id] = foreign

    listed = client.get(f"/scripts/{script_id}/run-history", params={"limit": 10, "offset": 0})
    assert listed.status_code == 200
    assert listed.json() == [own.model_dump(mode="json")]

    detail = client.get(f"/scripts/{script_id}/run-history/{own.task_id}")
    assert detail.status_code == 200
    assert detail.json() == own.model_dump(mode="json")

    missing = client.get(f"/scripts/{script_id}/run-history/{foreign.task_id}")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Запуск не найден"}

    unknown_script = client.get(f"/scripts/{uuid4()}/run-history")
    assert unknown_script.status_code == 404


def test_manual_publish_failure_marks_error(client: TestClient, dispatcher: Mock, script_runs: FakeScriptRuns) -> None:
    script_id = client.get("/scripts").json()[0]["id"]
    dispatcher.enqueue.side_effect = ServiceUnavailableError("Сервис выполнения временно недоступен")

    response = client.post(f"/scripts/{script_id}/run")

    assert response.status_code == 400
    assert response.json() == {"detail": "Сервис выполнения временно недоступен"}
    assert script_runs.events[-2:] == ["create_manual", "publication_failed"]
    (run,) = script_runs.runs.values()
    assert run.status == "error"
    assert run.finished_at is not None
