class BaseScript:
    script_name: str
    description: str | None

    def __init__(self, script_name: str, description: str | None):
        self.script_name = script_name
        self.description = description

    def run(self) -> None:
        pass
