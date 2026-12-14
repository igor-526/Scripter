import os
import socket
import sys
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest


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


@pytest.fixture(autouse=True)
def isolated_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from core.services import ScriptsService
    from main import app

    original_init = ScriptsService.__init__
    catalog = tmp_path / "catalog"
    catalog.mkdir()

    def initialize(self: ScriptsService, scripts_directory: Path, dispatcher) -> None:
        default_directory = Path(__file__).resolve().parents[1] / "src" / "scripts"
        selected_directory = catalog if scripts_directory == default_directory else scripts_directory
        original_init(self, selected_directory, dispatcher)

    for number in range(1, 4):
        (catalog / f"script_{number}.py").touch()
    monkeypatch.setattr(ScriptsService, "__init__", initialize)
    yield
    app.dependency_overrides.clear()
