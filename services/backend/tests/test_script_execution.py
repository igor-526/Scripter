from datetime import datetime
from sys import modules
from unittest.mock import Mock

import pytest
from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError

from core.exceptions import ServiceUnavailableError
from scripts.base_script import BaseScript
from tasks.scripts import run_script_task
from utils.script_dispatcher import CeleryScriptDispatcher
from utils.scripts import run_script


@pytest.fixture
def update_state(monkeypatch: pytest.MonkeyPatch) -> Mock:
    update_state = Mock()
    monkeypatch.setattr(run_script_task, "update_state", update_state)
    return update_state


@pytest.mark.parametrize("number", [1, 2, 3])
def test_execute_script(number: int, capsys: pytest.CaptureFixture[str]) -> None:
    result = run_script(script_name=f"script_{number}.py")

    assert capsys.readouterr().out == f"Script script_{number} is running\n"
    assert result["script_name"] == f"script_{number}"
    assert 1 <= result["value"] <= 1000


def test_celery_task_executes_script(capsys: pytest.CaptureFixture[str], update_state: Mock) -> None:
    payload = run_script_task.run(script_name="script_1.py")

    assert capsys.readouterr().out == "Script script_1 is running\n"
    assert payload["script_name"] == "script_1.py"
    assert payload["result"]["script_name"] == "script_1"
    assert 1 <= payload["result"]["value"] <= 1000
    started_at = datetime.fromisoformat(payload["started_at"])
    finished_at = datetime.fromisoformat(payload["finished_at"])
    assert started_at.utcoffset() is not None
    assert finished_at >= started_at
    update_state.assert_called_once_with(
        state="STARTED", meta={"script_name": "script_1.py", "started_at": payload["started_at"]}
    )


def test_celery_task_propagates_execution_error(monkeypatch: pytest.MonkeyPatch, update_state: Mock) -> None:
    error = ValueError("Script execution failed")

    def fail_run(self: BaseScript) -> None:
        raise error

    monkeypatch.setattr(modules["scripts.script_1"].Script1, "run", fail_run)

    with pytest.raises(ValueError, match="Script execution failed") as caught:
        run_script_task.run(script_name="script_1.py")

    assert caught.value is error


def test_dispatcher_publishes_task(monkeypatch: pytest.MonkeyPatch) -> None:
    publish = Mock(return_value=Mock(id="queued-task-id"))
    monkeypatch.setattr(run_script_task, "delay", publish)

    task_id = CeleryScriptDispatcher().enqueue(script_name="script_1.py")

    assert task_id == "queued-task-id"
    publish.assert_called_once_with(script_name="script_1.py")


def test_dispatcher_handles_broker_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    publish = Mock(side_effect=OperationalError("Redis unavailable"))
    monkeypatch.setattr(run_script_task, "delay", publish)

    with pytest.raises(ServiceUnavailableError, match="Сервис выполнения временно недоступен"):
        CeleryScriptDispatcher().enqueue(script_name="script_1.py")


def test_dispatcher_handles_result_backend_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    error = RuntimeError("Result backend reconnection failed")
    error.__cause__ = RedisConnectionError("Redis unavailable")
    monkeypatch.setattr(run_script_task, "delay", Mock(side_effect=error))

    with pytest.raises(ServiceUnavailableError, match="Сервис выполнения временно недоступен"):
        CeleryScriptDispatcher().enqueue(script_name="script_1.py")


def test_dispatcher_does_not_mask_unrelated_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_script_task, "delay", Mock(side_effect=RuntimeError("Unexpected error")))

    with pytest.raises(RuntimeError, match="Unexpected error"):
        CeleryScriptDispatcher().enqueue(script_name="script_1.py")
