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
    "ask_the_assistant": {"text": "When do I pay?"},
    "answer_own_question": {"text": "It's paid."},
    "decide_own_refund": {"approved": True},
    "decide_refund": {"approved": True},
    "answer_question": {"text": "It's fixed."},
}
IDS = {
    "feature": "export",
    "customer_id": "demo-1",
    "question_id": "question-1",
    "invoice_id": "invoice-1",
}


@dataclass(frozen=True)
class Operation:
    name: str
    method: str
    route: str
    roles: frozenset[str]

    def path(self, **ids: str) -> str:
        return self.route.format(**IDS | ids)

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
