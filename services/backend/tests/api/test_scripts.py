from collections.abc import Iterator
from pathlib import Path
from sys import modules
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from core.exceptions import ScriptRunFailedError, ServiceUnavailableError
from core.protocols.script_dispatcher import ScriptDispatcher
from core.protocols.script_run_reader import ScriptRunReader
from core.schemas.api import ScriptRunOutDto
from core.services import ScriptsService
from depends.services import get_run_scripts_service, get_script_run_reader
from main import app
from scripts.base_script import BaseScript


@pytest.fixture
def dispatcher() -> Mock:
    dispatcher = Mock(spec=ScriptDispatcher)
    dispatcher.enqueue.return_value = "test-task-id"
    return dispatcher


@pytest.fixture
def script_service(dispatcher: Mock) -> ScriptsService:
    service = get_run_scripts_service()
    service.dispatcher = dispatcher
    return service


@pytest.fixture
def reader() -> Mock:
    reader = Mock(spec=ScriptRunReader)
    reader.get_run.return_value = ScriptRunOutDto(task_id="test-task-id", script_name="script_1.py")
    return reader


@pytest.fixture
def client(script_service: ScriptsService, reader: Mock) -> Iterator[TestClient]:
    app.dependency_overrides[get_run_scripts_service] = lambda: script_service
    app.dependency_overrides[get_script_run_reader] = lambda: reader
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_run_scripts_service)
        app.dependency_overrides.pop(get_script_run_reader)


def test_list_scripts() -> None:
    response = TestClient(app).get("/scripts")

    assert response.status_code == 200
    assert response.json() == [
        {
            "file_name": f"script_{number}.py",
            "script_name": f"script_{number}",
            "description": "This is a test script",
            "is_active": True,
            "created_at": None,
        }
        for number in range(1, 4)
    ]


def test_list_scripts_from_another_working_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    response = TestClient(app).get("/scripts")

    assert response.status_code == 200
    assert len(response.json()) == 3


def test_script_discovery_ignores_support_files(tmp_path: Path, dispatcher: Mock) -> None:
    for file_name in ("__init__.py", "base_script.py", "notes.txt", "script_2.py", "script_1.py"):
        (tmp_path / file_name).touch()
    (tmp_path / "directory.py").mkdir()

    service = ScriptsService(scripts_directory=tmp_path, dispatcher=dispatcher)

    assert service._get_scripts_names() == ["script_1.py", "script_2.py"]


@pytest.mark.parametrize("number", [1, 2, 3])
def test_run_script(number: int, client: TestClient, dispatcher: Mock, capsys: pytest.CaptureFixture[str]) -> None:
    response = client.post(f"/scripts/script_{number}.py/run")

    assert response.status_code == 202
    assert response.json() == {
        "task_id": "test-task-id",
        "script_name": f"script_{number}.py",
        "started_at": None,
        "finished_at": None,
        "result": {},
    }
    dispatcher.enqueue.assert_called_once_with(script_name=f"script_{number}.py")
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("script_name", ["missing.py", "base_script.py", "__init__.py", "script_1.txt"])
def test_invalid_script_is_not_queued(script_name: str, client: TestClient, dispatcher: Mock) -> None:
    response = client.post(f"/scripts/{script_name}/run")

    assert response.status_code == 400
    dispatcher.enqueue.assert_not_called()


def test_script_without_implementation_is_not_queued(
    client: TestClient, dispatcher: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("core.services.scripts_service.load_script", lambda **kwargs: None)

    response = client.post("/scripts/script_1.py/run")

    assert response.status_code == 400
    dispatcher.enqueue.assert_not_called()


def test_broker_outage_returns_service_unavailable(client: TestClient, dispatcher: Mock) -> None:
    dispatcher.enqueue.side_effect = ServiceUnavailableError("Сервис выполнения временно недоступен")

    response = client.post("/scripts/script_1.py/run")

    assert response.status_code == 400
    assert response.json() == {"detail": "Сервис выполнения временно недоступен"}


def test_list_scripts_does_not_run_scripts(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_run(self: BaseScript) -> None:
        pytest.fail("Listing must not execute scripts")

    monkeypatch.setattr(modules["scripts.script_1"].Script1, "run", fail_run)

    response = TestClient(app).get("/scripts")

    assert response.status_code == 200
    assert len(response.json()) == 3


def test_get_script_run(client: TestClient, reader: Mock) -> None:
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
