from collections.abc import Mapping

from redis.exceptions import RedisError

from core.exceptions import ScriptMismatchError, ScriptRunFailedError, ServiceUnavailableError
from core.schemas.api import ScriptRunOutDto
from utils.celery_app import celery_app


class CeleryScriptRunReader:
    def get_run(self, *, script_name: str, task_id: str) -> ScriptRunOutDto:
        try:
            task = celery_app.AsyncResult(task_id)
            state = task.state
            if state in {"FAILURE", "REVOKED"}:
                raise ScriptRunFailedError("Выполнение скрипта завершилось ошибкой или отменено")
            payload = task.result
            if isinstance(payload, Mapping) and "script_name" in payload:
                if payload["script_name"] != script_name:
                    raise ScriptMismatchError("Запуск не относится к указанному скрипту")
                return ScriptRunOutDto.model_validate({**payload, "task_id": task_id})
            return ScriptRunOutDto(task_id=task_id, script_name=script_name)
        except RedisError as error:
            raise ServiceUnavailableError("Сервис выполнения временно недоступен") from error
