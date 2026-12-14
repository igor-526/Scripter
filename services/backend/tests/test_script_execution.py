from datetime import datetime
from pathlib import Path
from sys import modules
from unittest.mock import Mock
from uuid import uuid4

import pytest
from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError

from core.exceptions import ServiceUnavailableError
from repositories.script_loader import load_script, run_script
from scripts.base_script import BaseScript
from tasks.script_runs import run_tracked_script
from tasks.scripts import run_script_task
from tests.fakes import script_source
from utils.script_dispatcher import CeleryScriptDispatcher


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


def test_dispatcher_publishes_tracked_task(monkeypatch: pytest.MonkeyPatch) -> None:
    publish = Mock()
    monkeypatch.setattr(run_tracked_script, "apply_async", publish)
    task_id = uuid4()

    CeleryScriptDispatcher().enqueue(task_id=task_id)
    publish.assert_called_once_with(kwargs={"task_id": str(task_id)}, task_id=str(task_id))


def test_dispatcher_handles_broker_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    publish = Mock(side_effect=OperationalError("Redis unavailable"))
    monkeypatch.setattr(run_tracked_script, "apply_async", publish)

    with pytest.raises(ServiceUnavailableError, match="Сервис выполнения временно недоступен"):
        CeleryScriptDispatcher().enqueue(task_id=uuid4())


def test_dispatcher_handles_result_backend_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    error = RuntimeError("Result backend reconnection failed")
    error.__cause__ = RedisConnectionError("Redis unavailable")
    monkeypatch.setattr(run_tracked_script, "apply_async", Mock(side_effect=error))

    with pytest.raises(ServiceUnavailableError, match="Сервис выполнения временно недоступен"):
        CeleryScriptDispatcher().enqueue(task_id=uuid4())


def test_dispatcher_does_not_mask_unrelated_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_tracked_script, "apply_async", Mock(side_effect=RuntimeError("Unexpected error")))

    with pytest.raises(RuntimeError, match="Unexpected error"):
        CeleryScriptDispatcher().enqueue(task_id=uuid4())


def test_dotted_import_is_cached_without_hot_reload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("repositories.script_loader.SCRIPTS_DIRECTORY", tmp_path)
    path = tmp_path / "report.v2.py"
    path.write_text(script_source("initial"))
    first = load_script(script_name=path.name)
    assert first is not None and first.script_name == "initial"

    path.write_text("raise AssertionError('Worker must not reload')")
    again = load_script(script_name=path.name)
    assert again is not None and again.script_name == "initial"
    assert again is not first and type(again) is type(first)


def test_dotted_import_does_not_follow_paths_outside_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "scripts"
    root.mkdir()
    monkeypatch.setattr("repositories.script_loader.SCRIPTS_DIRECTORY", root)
    outside = tmp_path / "report.v2.py"
    outside.write_text("raise AssertionError('Outside script must not be loaded')")
    (root / "linked.v2.py").symlink_to(outside)
    for name in ("../report.v2.py", "../script_1.py", str(outside), "linked.v2.py", "missing.v2.py"):
        assert load_script(script_name=name) is None


def test_dotted_import_failure_does_not_cache_partial_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("repositories.script_loader.SCRIPTS_DIRECTORY", tmp_path)
    path = tmp_path / "report.v2.py"
    path.write_text("raise ModuleNotFoundError('missing dependency')")
    with pytest.raises(ModuleNotFoundError, match="missing dependency"):
        load_script(script_name=path.name)
    path.write_text(script_source("repaired"))
    repaired = load_script(script_name=path.name)
    assert repaired is not None and repaired.script_name == "repaired"
