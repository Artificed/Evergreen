from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from evergreen.clock import Clock
from evergreen.domain.customers import Customer
from evergreen.domain.late_payments import Wait, is_over


class Outcome(StrEnum):
    OVER = "over"
    WAITING = "waiting"


class Customers(Protocol):
    def customer(self, customer_id: str, now: datetime) -> Customer | None: ...


class Waits(Protocol):
    def save(self, wait: Wait, customer: Customer, now: datetime) -> None: ...
    def finish(self, wait: Wait) -> None: ...


class Steps(Protocol):
    def resume(self, token: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class Timer:
    customers: Customers
    waits: Waits
    steps: Steps
    clock: Clock

    def start(self, wait: Wait) -> Outcome:
        now = self.clock()
        customer = self.customers.customer(wait.customer_id, now)
        if customer and not is_over(wait, customer, now):
            self.waits.save(wait, customer, now)
            now = self.clock()
            customer = self.customers.customer(wait.customer_id, now)

        if is_over(wait, customer, now):
            self.steps.resume(wait.token)
            self.waits.finish(wait)
            return Outcome.OVER
        return Outcome.WAITING
