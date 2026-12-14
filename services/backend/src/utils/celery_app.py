from celery import Celery
from celery.schedules import crontab

from settings import settings

celery_app = Celery("scripter", include=["tasks.scripts", "tasks.script_runs"])
celery_app.conf.update(
    **settings.celery.model_dump(exclude={"run_dispatcher_minute"}),
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "run-dispatcher": {
            "task": "run-dispatcher",
            "schedule": crontab(minute=settings.celery.run_dispatcher_minute),
        },
    },
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    result_expires=86400,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=3,
    broker_transport_options={"socket_connect_timeout": 3, "socket_timeout": 3},
    redis_socket_connect_timeout=3,
    redis_socket_timeout=3,
    redis_retry_on_timeout=False,
    result_backend_transport_options={"retry_policy": {"max_retries": 0}},
    task_publish_retry=False,
    worker_prefetch_multiplier=1,
)
