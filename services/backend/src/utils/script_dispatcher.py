from uuid import UUID

from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from core.exceptions import ServiceUnavailableError


class CeleryScriptDispatcher:
    def enqueue(self, *, task_id: UUID) -> None:
        from tasks.script_runs import run_tracked_script

        key = str(task_id)
        try:
            run_tracked_script.apply_async(kwargs={"task_id": key}, task_id=key)
        except (OperationalError, RedisError) as error:
            raise ServiceUnavailableError("Сервис выполнения временно недоступен") from error
        except RuntimeError as error:
            if isinstance(error.__cause__, RedisError):
                raise ServiceUnavailableError("Сервис выполнения временно недоступен") from error
            raise
