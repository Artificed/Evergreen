from dataclasses import dataclass
from enum import Enum, auto
from typing import Any
from uuid import uuid4

from evergreen.api.app import app

PUBLIC = {"hello", "start_demo", "refresh_session"}
OPERATORS_ONLY: set[str] = set()
BODIES: dict[str, dict[str, Any]] = {
    "skip_time": {"skip": "day"},
    "start_checkout": {"plan": "team"},
    "preview_change": {"plan": "team"},
    "change_plan": {"preview_id": str(uuid4())},
}


class Audience(Enum):
    ANYBODY = auto()
    GUESTS = auto()
    OPERATORS = auto()
    BOTH = auto()


@dataclass(frozen=True)
class Operation:
    name: str
    method: str
    route: str
    public: bool

    @property
    def audience(self) -> Audience:
        if self.public:
            return Audience.ANYBODY
        if self.name in OPERATORS_ONLY:
            return Audience.OPERATORS
        return Audience.BOTH if self.route.startswith("/v1/admin/") else Audience.GUESTS

    def path(self, customer_id: str = "demo-1") -> str:
        path = self.route.replace("{feature}", "export").replace("{customer_id}", customer_id)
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
