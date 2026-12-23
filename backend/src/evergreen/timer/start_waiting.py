from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from evergreen.domain.customers import Customer
from evergreen.domain.late_payments import Wait, is_over, still_late


class Outcome(StrEnum):
    OVER = "over"
    SCHEDULED = "scheduled"
    WAITS_FOR_CLOCK = "waits_for_clock"


class Customers(Protocol):
    def account(self, customer_id: str, now: datetime) -> Customer | None: ...


class Waits(Protocol):
    def save(self, wait: Wait, customer: Customer, now: datetime) -> None: ...
    def finish(self, wait: Wait) -> None: ...


class Steps(Protocol):
    def go_on(self, token: str) -> bool: ...


class Schedules(Protocol):
    def wake_up(self, wait: Wait, due: datetime, now: datetime) -> None: ...


@dataclass(frozen=True, slots=True)
class Timer:
    customers: Customers
    waits: Waits
    steps: Steps
    schedules: Schedules
    clock: Callable[[], datetime]

    def start(self, wait: Wait) -> Outcome:
        now = self.clock()
        customer = self.customers.account(wait.customer_id, now)
        if customer and not is_over(wait, customer, now):
            self.waits.save(wait, customer, now)
            now = self.clock()
            customer = self.customers.account(wait.customer_id, now)

        late = still_late(wait.invoice_id, customer, now)
        if customer is None or late is None or is_over(wait, customer, now):
            self.steps.go_on(wait.token)
            self.waits.finish(wait)
            return Outcome.OVER
        if customer.clock_id:
            return Outcome.WAITS_FOR_CLOCK
        self.schedules.wake_up(wait, late.due_at(wait.step), now)
        return Outcome.SCHEDULED
