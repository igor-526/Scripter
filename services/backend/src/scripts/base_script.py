from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any


class BaseScript(ABC):
    script_name: str
    description: str | None

    def __init__(self, script_name: str, description: str | None):
        self.script_name = script_name
        self.description = description

    @abstractmethod
    def run(self) -> Mapping[str, Any]: ...
