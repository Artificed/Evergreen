from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from evergreen.api.app import app

PUBLIC = {"hello", "start_demo", "refresh_session"}
BODIES: dict[str, dict[str, Any]] = {
    "skip_time": {"skip": "day"},
    "start_checkout": {"plan": "team"},
    "preview_change": {"plan": "team"},
    "change_plan": {"preview_id": str(uuid4())},
}


@dataclass(frozen=True)
class Operation:
    name: str
    method: str
    route: str
    public: bool

    @property
    def path(self) -> str:
        path = self.route.replace("{feature}", "export")
        assert "{" not in path, f"{self.name} needs an example of its path in tests/operations.py"
        return path

    @property
    def body(self) -> dict[str, Any] | None:
        return BODIES.get(self.name)


OPERATIONS = {
    operation["operationId"]: Operation(
        operation["operationId"], method.upper(), route, operation.get("security") == []
    )
    for route, methods in app.openapi()["paths"].items()
    for method, operation in methods.items()
}
