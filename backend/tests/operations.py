from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from evergreen.api.app import app

BODIES: dict[str, dict[str, Any]] = {
    "skip_time": {"skip": "day"},
    "start_checkout": {"plan": "team"},
    "preview_change": {"plan": "team"},
    "change_plan": {"preview_id": str(uuid4())},
    "finish_login": {"code": "a-code", "state": "a-state"},
}


@dataclass(frozen=True)
class Operation:
    name: str
    method: str
    route: str
    roles: frozenset[str]

    def path(self, customer_id: str = "demo-1") -> str:
        path = self.route.replace("{feature}", "export").replace("{customer_id}", customer_id)
        assert "{" not in path, f"{self.name} needs an example of its path in tests/operations.py"
        return path

    @property
    def body(self) -> dict[str, Any] | None:
        return BODIES.get(self.name)


def roles_of(operation: dict[str, Any]) -> frozenset[str]:
    return frozenset(role for need in operation["security"] for role in need)


OPERATIONS = {
    operation["operationId"]: Operation(
        operation["operationId"], method.upper(), route, roles_of(operation)
    )
    for route, methods in app.openapi()["paths"].items()
    for method, operation in methods.items()
}
