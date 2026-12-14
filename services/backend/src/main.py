from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from api import scripts_router
from core.exceptions import ClientError, NotFoundError
from settings import settings
from utils.configure_sentry import configure_sentry
from utils.database import close_database

configure_sentry()


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    yield
    await close_database()


class Application(FastAPI):
    def openapi(self) -> dict[str, Any]:
        schema = super().openapi()
        for path in schema["paths"].values():
            for operation in path.values():
                operation.get("responses", {}).pop("422", None)
        return schema


error_content = {
    "application/json": {
        "schema": {
            "type": "object",
            "properties": {"detail": {"type": "string"}},
            "required": ["detail"],
            "additionalProperties": False,
        }
    }
}

app = Application(
    title=settings.app_title,
    debug=False,
    lifespan=lifespan,
    responses={
        400: {"description": "Bad Request", "content": error_content},
        404: {"description": "Not Found", "content": error_content},
        500: {"description": "Internal Server Error", "content": error_content},
    },
)

app.include_router(scripts_router, prefix="/scripts", tags=["Scripts"])


@app.get("/health", tags=["Health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.exception_handler(ClientError)
async def client_error_handler(request: Request, exc: ClientError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(NotFoundError)
async def not_found_error_handler(request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": "Проверьте параметры запроса"})


@app.exception_handler(404)
async def route_not_found_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": "Ресурс не найден"})


@app.exception_handler(405)
async def method_not_allowed_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": "Запрос не может быть выполнен"})


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": "На сервере произошла ошибка"})
