from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.services import ScriptsService
from depends.services import get_run_scripts_service
from main import app
from scripts.script_1 import Script1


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


def test_script_discovery_ignores_support_files(tmp_path: Path) -> None:
    for file_name in ("__init__.py", "base_script.py", "notes.txt", "script_2.py", "script_1.py"):
        (tmp_path / file_name).touch()
    (tmp_path / "directory.py").mkdir()

    service = ScriptsService(scripts_directory=tmp_path)

    assert service._get_scripts_names() == ["script_1.py", "script_2.py"]


@pytest.mark.parametrize("number", [1, 2, 3])
def test_run_script(number: int, capsys: pytest.CaptureFixture[str]) -> None:
    response = TestClient(app).post(f"/scripts/script_{number}.py/run")

    assert response.status_code == 200
    assert capsys.readouterr().out == f"Script script_{number} is running\n"


def test_run_script_preserves_execution_error(monkeypatch: pytest.MonkeyPatch) -> None:
    error = ValueError("Script execution failed")

    def fail_run(self: Script1) -> None:
        raise error

    monkeypatch.setattr(Script1, "run", fail_run)

    with pytest.raises(RuntimeError, match=r"Failed to run script script_1\.py") as caught:
        get_run_scripts_service().run_script(script_name="script_1.py")

    assert caught.value.__cause__ is error


def test_list_scripts_does_not_run_scripts(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_run(self: Script1) -> None:
        pytest.fail("Listing must not execute scripts")

    monkeypatch.setattr(Script1, "run", fail_run)

    response = TestClient(app).get("/scripts")

    assert response.status_code == 200
    assert len(response.json()) == 3
