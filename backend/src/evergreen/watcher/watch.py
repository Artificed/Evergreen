from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from evergreen.domain.customers import Customer
from evergreen.domain.late_payments import Step, Wait, is_over, late_payment


@dataclass(frozen=True, slots=True)
class Report:
    went_on: list[Step]
    late_invoice: str | None = None
    started: bool = False


class Customers(Protocol):
    def account(self, customer_id: str, now: datetime) -> Customer | None: ...


class Waits(Protocol):
    def waiting(self, customer_id: str) -> list[Wait]: ...
    def finish(self, wait: Wait) -> None: ...


class Steps(Protocol):
    def go_on(self, token: str) -> bool: ...


class Workflow(Protocol):
    def start(self, customer_id: str, invoice_id: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class Watcher:
    customers: Customers
    waits: Waits
    steps: Steps
    workflow: Workflow
    clock: Callable[[], datetime]

    def look(self, customer_id: str) -> Report:
        waiting = self.waits.waiting(customer_id)
        now = self.clock()
        customer = self.customers.account(customer_id, now)
        over = [wait for wait in waiting if is_over(wait, customer, now)]
        for wait in over:
            self.steps.go_on(wait.token)
            self.waits.finish(wait)

        went_on = [wait.step for wait in over]
        late = late_payment(customer, now)
        if late is None:
            return Report(went_on)
        started = self.workflow.start(customer_id, late.invoice.id)
        return Report(went_on, late.invoice.id, started)
