from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from evergreen.clock import Clock
from evergreen.domain.customers import Customer
from evergreen.domain.late_payments import Step, Wait, is_over, late_payment


@dataclass(frozen=True, slots=True)
class Report:
    resumed: list[Step]
    late_invoice: str | None = None
    started: bool = False


class Customers(Protocol):
    def customer(self, customer_id: str, now: datetime) -> Customer | None: ...


class Waits(Protocol):
    def waiting(self, customer_id: str) -> list[Wait]: ...
    def finish(self, wait: Wait) -> None: ...


class Steps(Protocol):
    def resume(self, token: str) -> bool: ...


class Workflow(Protocol):
    def start(self, customer_id: str, invoice_id: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class Watcher:
    customers: Customers
    waits: Waits
    steps: Steps
    workflow: Workflow
    clock: Clock

    def check(self, customer_id: str) -> Report:
        waiting = self.waits.waiting(customer_id)
        now = self.clock()
        customer = self.customers.customer(customer_id, now)
        over = [wait for wait in waiting if is_over(wait, customer, now)]
        for wait in over:
            self.steps.resume(wait.token)
            self.waits.finish(wait)

        resumed = [wait.step for wait in over]
        late = late_payment(customer, now)
        if late is None:
            return Report(resumed)
        started = self.workflow.start(customer_id, late.invoice.id)
        return Report(resumed, late.invoice.id, started)
