from runpy import run_module
from typing import cast
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.exceptions import ClientError, NotFoundError
from depends.services import get_script_runs
from main import app
from settings import Settings
from tasks.script_runs import run_tracked_script
from tests.fakes import CatalogStore, FakeScriptRuns
from utils.celery_app import celery_app

SECRET = "private-password-token"
TASK_ID = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def application() -> FastAPI:
    return cast(FastAPI, run_module("main")["app"])


@pytest.mark.parametrize(("error_class", "status_code"), [(ClientError, 400), (NotFoundError, 404)])
def test_exception_contract(application: FastAPI, error_class: type[Exception], status_code: int) -> None:
    detail = "  Сообщение вызывающего кода: /пример  "

    @application.get("/failure")
    def failure() -> None:
        raise error_class(detail)

    response = TestClient(application).get("/failure")

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}


@pytest.mark.parametrize("debug", ["false", "true"])
def test_unexpected_exception_is_safe(debug: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEBUG", debug)
    configured_settings = Settings()
    assert configured_settings.debug is (debug == "true")
    monkeypatch.setattr("settings.settings", configured_settings)
    application = cast(FastAPI, run_module("main")["app"])

    @application.get("/failure")
    def failure() -> None:
        raise RuntimeError(SECRET)

    response = TestClient(application, raise_server_exceptions=False).get("/failure", headers={"Accept": "text/html"})

    assert response.status_code == 500
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"detail": "На сервере произошла ошибка"}
    assert SECRET not in response.text
    assert "Traceback" not in response.text


@pytest.mark.parametrize("exception_class", [HTTPException, StarletteHTTPException])
@pytest.mark.parametrize("status_code", [400, 404, 405, 409, 422, 500, 503])
def test_framework_exception(
    application: FastAPI, exception_class: type[StarletteHTTPException], status_code: int
) -> None:
    @application.get("/failure")
    def failure() -> None:
        raise exception_class(status_code, detail=SECRET, headers={"x-secret": SECRET})

    response = TestClient(application).get("/failure")

    if status_code not in {404, 405}:
        assert response.status_code == status_code
        assert response.json() == {"detail": SECRET}
        assert response.headers["x-secret"] == SECRET
        return

    assert response.status_code == (404 if status_code == 404 else 400)
    assert response.json() == {
        "detail": "Ресурс не найден" if status_code == 404 else "Запрос не может быть выполнен",
    }
    assert "x-secret" not in response.headers
    assert SECRET not in response.text


@pytest.mark.parametrize("status_code", [400, 404, 405, 422, 500, 503])
def test_manual_responses_are_not_rewritten(application: FastAPI, status_code: int) -> None:
    @application.get("/failure")
    def failure() -> PlainTextResponse:
        return PlainTextResponse(SECRET, status_code=status_code, headers={"x-secret": SECRET})

    response = TestClient(application).get("/failure")

    assert response.status_code == status_code
    assert response.text == SECRET
    assert response.headers["x-secret"] == SECRET


def test_response_validation_is_safe(application: FastAPI) -> None:
    @application.get("/failure", response_model=dict[str, int])
    def failure() -> dict[str, str]:
        return {"value": SECRET}

    response = TestClient(application, raise_server_exceptions=False).get("/failure")

    assert response.status_code == 500
    assert response.json() == {"detail": "На сервере произошла ошибка"}


@pytest.mark.parametrize("status_code", [200, 202])
def test_success_is_not_rewritten(application: FastAPI, status_code: int) -> None:
    @application.get("/success")
    def success() -> JSONResponse:
        return JSONResponse({"original": [1, "text", None]}, status_code=status_code, headers={"x-original": "yes"})

    response = TestClient(application).get("/success")

    assert response.status_code == status_code
    assert response.content == b'{"original":[1,"text",null]}'
    assert response.headers["x-original"] == "yes"


@pytest.mark.parametrize(
    ("method", "url", "status_code", "detail"),
    [
        ("GET", "/unknown", 404, "Ресурс не найден"),
        ("POST", "/health", 400, "Запрос не может быть выполнен"),
        ("GET", f"/scripts/script_1.py/runs/{SECRET}", 400, "Проверьте параметры запроса"),
        ("POST", "/scripts/missing.py/run", 400, "Проверьте параметры запроса"),
    ],
)
def test_real_routes(method: str, url: str, status_code: int, detail: str, caplog: pytest.LogCaptureFixture) -> None:
    response = TestClient(app).request(method, url)

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    assert SECRET not in response.text + caplog.text


@pytest.mark.parametrize("outage", [OperationalError(SECRET), RedisConnectionError(SECRET)])
def test_real_dispatcher_error(
    outage: Exception,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    catalog_store: CatalogStore,
) -> None:

    monkeypatch.setattr(run_tracked_script, "apply_async", Mock(side_effect=outage))
    runs = FakeScriptRuns(catalog_store)
    app.dependency_overrides[get_script_runs] = lambda: runs
    client = TestClient(app)
    script_id = client.get("/scripts").json()[0]["id"]
    response = client.post(f"/scripts/{script_id}/run")
    app.dependency_overrides.pop(get_script_runs, None)

    assert response.status_code == 400
    assert response.json() == {"detail": "Сервис выполнения временно недоступен"}
    assert SECRET not in response.text + caplog.text


@pytest.mark.parametrize("state", ["PENDING", "STARTED", "SUCCESS", "FAILURE", "REVOKED", "mismatch", "redis"])
def test_real_reader_states(state: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    payload: object = None
    if state in {"STARTED", "SUCCESS", "mismatch"}:
        payload = {"script_name": "script_2.py" if state == "mismatch" else "script_1.py"}
    elif state in {"FAILURE", "REVOKED"}:
        payload = RuntimeError(SECRET)
    task = Mock(state=state, result=payload)
    result = Mock(return_value=task)
    if state == "redis":
        result.side_effect = RedisConnectionError(SECRET)
    monkeypatch.setattr(celery_app, "AsyncResult", result)

    response = TestClient(app).get(f"/scripts/script_1.py/runs/{TASK_ID}")

    if state in {"PENDING", "STARTED", "SUCCESS"}:
        assert response.status_code == 200
        assert response.json() == {
            "task_id": TASK_ID,
            "script_name": "script_1.py",
            "started_at": None,
            "finished_at": None,
            "result": {},
        }
    else:
        assert response.status_code == 400
        detail = "Выполнение скрипта завершилось ошибкой или отменено"
        if state == "mismatch":
            detail = "Запуск не относится к указанному скрипту"
        if state == "redis":
            detail = "Сервис выполнения временно недоступен"
        assert response.json() == {"detail": detail}
    assert SECRET not in response.text + caplog.text


def test_openapi_only_documents_supported_errors() -> None:
    schema = TestClient(app).get("/openapi.json").json()
    post = schema["paths"]["/scripts/{script_id}/run"]["post"]
    assert [(param["name"], param["schema"]["format"]) for param in post["parameters"]] == [("script_id", "uuid")]

    for path in schema["paths"].values():
        for operation in path.values():
            errors = {status for status in operation["responses"] if int(status) >= 400}
            assert errors == {"400", "404", "500"}
            for status in errors:
                assert operation["responses"][status]["content"]["application/json"]["schema"] == {
                    "type": "object",
                    "properties": {"detail": {"type": "string"}},
                    "required": ["detail"],
                    "additionalProperties": False,
                }
    assert "ErrorDto" not in schema["components"]["schemas"]
