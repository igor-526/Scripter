import pytest

from settings import CelerySettings, Settings


def test_celery_settings_read_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CELERY_BROKER_URL", "redis://broker:6379/3")
    monkeypatch.setenv("CELERY_RESULT_BACKEND", "redis://results:6379/4")
    monkeypatch.setenv("CELERY_TASK_DEFAULT_QUEUE", "test-scripts")

    settings = Settings()

    assert isinstance(settings.celery, CelerySettings)
    assert settings.celery.broker_url == "redis://broker:6379/3"
    assert settings.celery.result_backend == "redis://results:6379/4"
    assert settings.celery.task_default_queue == "test-scripts"
