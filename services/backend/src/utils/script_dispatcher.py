from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from core.exceptions import ServiceUnavailableError
from tasks.scripts import run_script_task


class CeleryScriptDispatcher:
    def enqueue(self, *, script_name: str) -> str:
        try:
            task = run_script_task.delay(script_name=script_name)
        except (OperationalError, RedisError) as error:
            raise ServiceUnavailableError("Сервис выполнения временно недоступен") from error
        except RuntimeError as error:
            if isinstance(error.__cause__, RedisError):
                raise ServiceUnavailableError("Сервис выполнения временно недоступен") from error
            raise
        return str(task.id)
