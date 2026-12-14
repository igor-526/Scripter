from datetime import UTC, datetime
from typing import Any

from celery import Task

from repositories.script_loader import run_script
from utils.celery_app import celery_app


@celery_app.task(bind=True, name="scripts.run_script")
def run_script_task(self: Task, script_name: str) -> dict[str, Any]:
    started_at = datetime.now(UTC)
    metadata = {"script_name": script_name, "started_at": started_at.isoformat()}
    self.update_state(state="STARTED", meta=metadata)
    result = run_script(script_name=script_name)
    return {
        **metadata,
        "finished_at": datetime.now(UTC).isoformat(),
        "result": dict(result),
    }
