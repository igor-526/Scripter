from unittest.mock import Mock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from core.exceptions import ClientError, ScriptRunFailedError, ServiceUnavailableError
from utils.celery_app import celery_app
from utils.script_run_reader import CeleryScriptRunReader


@pytest.fixture
def task(monkeypatch: pytest.MonkeyPatch) -> Mock:
    task = Mock(state="PENDING", result=None)
    monkeypatch.setattr(celery_app, "AsyncResult", Mock(return_value=task))
    return task


def test_pending_run_has_no_execution_metadata(task: Mock) -> None:
    run = CeleryScriptRunReader().get_run(script_name="script_1.py", task_id="test-task-id")

    assert run.started_at is None
    assert run.finished_at is None
    assert run.result == {}


def test_running_task_has_started_at(task: Mock) -> None:
    task.state = "STARTED"
    task.result = {"script_name": "script_1.py", "started_at": "2026-12-11T12:00:00+00:00"}

    run = CeleryScriptRunReader().get_run(script_name="script_1.py", task_id="test-task-id")

    assert run.started_at is not None
    assert run.finished_at is None
    assert run.result == {}


def test_successful_task_returns_timestamps_and_result(task: Mock) -> None:
    task.state = "SUCCESS"
    task.result = {
        "script_name": "script_1.py",
        "started_at": "2026-12-11T12:00:00+00:00",
        "finished_at": "2026-12-11T12:00:01+00:00",
        "result": {"value": 42, "nested": {"values": [1, "text", True]}},
    }

    run = CeleryScriptRunReader().get_run(script_name="script_1.py", task_id="test-task-id")

    assert run.task_id == "test-task-id"
    assert run.started_at is not None
    assert run.finished_at is not None
    assert run.finished_at >= run.started_at
    assert run.result == task.result["result"]


@pytest.mark.parametrize("state", ["FAILURE", "REVOKED"])
def test_failed_task_returns_execution_error(state: str, task: Mock) -> None:
    task.state = state

    with pytest.raises(ScriptRunFailedError):
        CeleryScriptRunReader().get_run(script_name="script_1.py", task_id="test-task-id")


def test_task_cannot_be_read_as_another_script(task: Mock) -> None:
    task.state = "STARTED"
    task.result = {"script_name": "script_2.py", "started_at": "2026-12-11T12:00:00+00:00"}

    with pytest.raises(ClientError, match="Запуск не относится к указанному скрипту"):
        CeleryScriptRunReader().get_run(script_name="script_1.py", task_id="test-task-id")


def test_result_backend_outage_returns_service_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(celery_app, "AsyncResult", Mock(side_effect=RedisConnectionError("Redis unavailable")))

    with pytest.raises(ServiceUnavailableError, match="Сервис выполнения временно недоступен"):
        CeleryScriptRunReader().get_run(script_name="script_1.py", task_id="test-task-id")
