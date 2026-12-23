from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from evergreen.domain.changes import AlreadyDoneError, Change, OldVersionError, StoredEvent
from evergreen.domain.customers import Customer, ExpiredCustomerError, Latest, next_state

TRIES = 5


class Outcome(StrEnum):
    APPLIED = "applied"
    EXPIRED_CUSTOMER = "expired_customer"
    REPEAT = "repeat"
    UNKNOWN_CUSTOMER = "unknown_customer"


@dataclass(frozen=True, slots=True)
class Result:
    outcome: Outcome
    change: Change[StoredEvent] | None = None


class Billing(Protocol):
    def latest(self, customer: Customer) -> Latest: ...
    def customer_of_charge(self, charge_id: str) -> str | None: ...


class Store(Protocol):
    def event(self, event_id: str) -> StoredEvent: ...
    def customer(self, stripe_id: str, now: datetime) -> Customer | None: ...
    def save(self, change: Change[StoredEvent]) -> None: ...
    def skip(self, event: StoredEvent, reason: str, now: datetime) -> None: ...
    def count_repeat(self, event: StoredEvent) -> None: ...


type Clock = Callable[[], datetime]


def process(event_id: str, store: Store, billing: Billing, clock: Clock, tries: int = 1) -> Result:
    event = store.event(event_id)
    if not event.done:
        with suppress(AlreadyDoneError):
            return apply(event, store, billing, clock, tries)
    store.count_repeat(event)
    return Result(Outcome.REPEAT)


def skip(event: StoredEvent, outcome: Outcome, store: Store, clock: Clock) -> Result:
    store.skip(event, outcome, clock())
    return Result(outcome)


def apply(event: StoredEvent, store: Store, billing: Billing, clock: Clock, tries: int) -> Result:
    charged = billing.customer_of_charge(event.charge_id) if event.charge_id else None
    for _ in range(TRIES):
        try:
            customer = store.customer(charged or event.group, clock())
        except ExpiredCustomerError:
            return skip(event, Outcome.EXPIRED_CUSTOMER, store, clock)
        if customer is None:
            return skip(event, Outcome.UNKNOWN_CUSTOMER, store, clock)
        latest = billing.latest(customer)
        now = clock()
        change = Change(event, customer, next_state(latest, now), now, latest.invoices, tries)
        with suppress(OldVersionError):
            store.save(change)
            return Result(Outcome.APPLIED, change)
    raise OldVersionError
