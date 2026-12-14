import importlib
import sys
from collections.abc import Callable, Mapping
from hashlib import sha256
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from inspect import getmembers, isabstract, isclass
from os import fsencode
from pathlib import Path
from threading import RLock
from types import ModuleType
from typing import Any, cast
from uuid import uuid4

from scripts.base_script import BaseScript

SCRIPTS_DIRECTORY = Path(__file__).resolve().parents[1] / "scripts"
_dotted_import_lock = RLock()


def load_script(*, script_name: str) -> BaseScript | None:
    filename = Path(script_name)
    if filename.name != script_name or filename.suffix != ".py" or "\x00" in script_name:
        return None
    if "." in filename.stem:
        script = _load_dotted_script(script_name)
        if script is None:
            return None
    else:
        script = importlib.import_module(f"scripts.{filename.stem}")
    return _instantiate_script(script)


def _load_dotted_script(script_name: str) -> ModuleType | None:
    root = SCRIPTS_DIRECTORY.resolve()
    path = root / script_name
    name = f"scripts._dotted_{sha256(fsencode(path)).hexdigest()}"
    with _dotted_import_lock:
        if name in sys.modules:
            return sys.modules[name]
        resolved = path.resolve()
        if not resolved.is_relative_to(root) or not resolved.is_file():
            return None
        spec = spec_from_file_location(name, resolved, loader=SourceFileLoader(name, str(resolved)))
        if spec is None or spec.loader is None:
            return None
        script = module_from_spec(spec)
        sys.modules[name] = script
        try:
            spec.loader.exec_module(script)
        except BaseException:
            sys.modules.pop(name, None)
            raise
        return script


def load_script_source(path: Path, source: bytes) -> BaseScript | None:
    name = f"scripts._catalog_{uuid4().hex}"
    module = ModuleType(name)
    module.__file__ = str(path)
    module.__package__ = "scripts"
    sys.modules[name] = module
    try:
        exec(compile(source, str(path), "exec", dont_inherit=True), module.__dict__)
        return _instantiate_script(module)
    finally:
        sys.modules.pop(name, None)


def _instantiate_script(script: ModuleType) -> BaseScript | None:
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
