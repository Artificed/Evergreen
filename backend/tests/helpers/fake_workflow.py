from dataclasses import dataclass
from datetime import datetime
from itertools import count

from evergreen.domain.customers import Customer
from evergreen.domain.late_payments import Step, Wait

OWNER = "customer-1"


@dataclass
class Execution:
    invoice_id: str
    step: Step = Step.FIRST_EMAIL
    phase: str = "email"
    token: str = ""


class Workflows:
    def __init__(self) -> None:
        self.executions: dict[str, Execution] = {}
        self.numbers = count(1)

    def start(self, customer_id: str, invoice_id: str) -> bool:
        assert customer_id == OWNER
        return self.executions.setdefault(invoice_id, Execution(invoice_id)).phase != "over"

    def wait(self, execution: Execution) -> Wait:
        execution.phase, execution.token = "waiting", f"token-{next(self.numbers)}"
        return Wait(OWNER, execution.invoice_id, execution.step, execution.token)

    def resume(self, token: str) -> bool:
        for execution in self.executions.values():
            if (execution.phase, execution.token) == ("waiting", token):
                execution.phase = "email"
                return True
        return False


class Waits:
    def __init__(self) -> None:
        self.rows: dict[str, Wait] = {}

    def save(self, wait: Wait, _customer: Customer, _now: datetime) -> None:
        self.rows[wait.invoice_id] = wait

    def waiting(self, _customer_id: str) -> list[Wait]:
        return list(self.rows.values())

    def finish(self, wait: Wait) -> None:
        if self.rows.get(wait.invoice_id) == wait:
            del self.rows[wait.invoice_id]


class Schedules:
    def __init__(self) -> None:
        self.calls: dict[str, datetime] = {}

    def wake_up(self, wait: Wait, due: datetime, _now: datetime) -> None:
        self.calls.setdefault(f"{wait.invoice_id}-{wait.step}", due)
