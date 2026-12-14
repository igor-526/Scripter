from types import ModuleType

from scripts.base_script import BaseScript


def make_script_module(number: int) -> ModuleType:
    module = ModuleType(f"scripts.script_{number}")

    class TestScript(BaseScript):
        def __init__(self) -> None:
            super().__init__(f"script_{number}", "This is a test script")

        def run(self) -> dict[str, str | int]:
            print(f"Script script_{number} is running")
            return {"script_name": self.script_name, "value": 42}

    TestScript.__module__ = module.__name__
    setattr(module, f"Script{number}", TestScript)
    return module
