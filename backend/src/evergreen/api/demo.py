from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import uuid4

from evergreen.domain.customers import Customer
from evergreen.domain.demo import DEMO_LASTS, DEMO_PREFIX


class Limits(Protocol):
    def take(self, visitor: str, now: datetime) -> None: ...
    def give_back(self, visitor: str, now: datetime) -> None: ...


class DemoCustomers(Protocol):
    def create(self, customer_id: str, now: datetime) -> tuple[str, str]: ...


class Store(Protocol):
    def register(self, customer: Customer, now: datetime) -> None: ...


class Users(Protocol):
    def create_guest(self, customer_id: str) -> None: ...


@dataclass(frozen=True, slots=True)
class DemoAccounts:
    limits: Limits
    stripe: DemoCustomers
    store: Store
    users: Users
    clock: Callable[[], datetime]

    def create(self, visitor: str) -> Customer:
        now = self.clock()
        self.limits.take(visitor, now)
        try:
            customer_id = f"{DEMO_PREFIX}{uuid4()}"
            stripe_id, clock_id = self.stripe.create(customer_id, now)
            customer = Customer(customer_id, stripe_id, clock_id, expires_at=now + DEMO_LASTS)
            self.store.register(customer, now)
            self.users.create_guest(customer_id)
        except Exception:
            self.limits.give_back(visitor, now)
            raise
        return customer
