import importlib
from collections.abc import Callable, Mapping
from inspect import getmembers, isabstract, isclass
from pathlib import Path
from typing import Any, cast

from scripts.base_script import BaseScript


def load_script(*, script_name: str) -> BaseScript | None:
    script = importlib.import_module(f"scripts.{Path(script_name).stem}")
    for _, script_class in getmembers(script, isclass):
        if (
            issubclass(script_class, BaseScript)
            and not isabstract(script_class)
            and script_class.__module__ == script.__name__
        ):
            return cast(Callable[[], BaseScript], script_class)()
    return None


def run_script(*, script_name: str) -> Mapping[str, Any]:
    instance = load_script(script_name=script_name)
    if instance is None:
        raise ValueError(f"No BaseScript subclass found in {script_name}")
    return instance.run()
