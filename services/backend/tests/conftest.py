import os
import socket
import sys
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest

from tests.fakes import CatalogStore, script_source


def pytest_configure(config: pytest.Config) -> None:
    isolation = ExitStack()
    config.add_cleanup(isolation.close)
    isolation.enter_context(patch.dict(os.environ, {"SENTRY_ENABLED": "false", "DEBUG": "false"}, clear=True))
    isolation.enter_context(patch("pydantic_settings.sources.DotEnvSettingsSource._read_env_files", return_value={}))
    isolation.enter_context(
        patch.object(socket.socket, "connect", side_effect=AssertionError("Внешняя сеть запрещена"))
    )
    isolation.enter_context(patch("sentry_sdk.init", side_effect=AssertionError("Настоящий Sentry запрещён")))
    isolation.enter_context(
        patch("sqlalchemy.ext.asyncio.create_async_engine", return_value=Mock(dispose=AsyncMock()))
    )

    from tests.fakes import make_script_module

    modules = {f"scripts.script_{number}": make_script_module(number) for number in range(1, 4)}
    isolation.enter_context(patch.dict(sys.modules, modules))


@pytest.fixture
def catalog_store() -> CatalogStore:
    return CatalogStore()


@pytest.fixture(autouse=True)
def isolated_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, catalog_store: CatalogStore) -> Iterator[Path]:
    from depends.repositories import get_scripts_repository
    from main import app

    catalog = tmp_path / "catalog"
    catalog.mkdir()
    for number in reversed(range(1, 4)):
        name = f"script_{number}"
        (catalog / f"{name}.py").write_text(script_source(name, "This is a test script"))
    monkeypatch.setattr("depends.services.SCRIPTS_DIRECTORY", catalog)
    app.dependency_overrides[get_scripts_repository] = catalog_store.as_repository
    try:
        yield catalog
    finally:
        app.dependency_overrides.clear()
