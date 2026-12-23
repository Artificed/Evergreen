from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from evergreen.domain.changes import AlreadyDoneError, Change, OldVersionError, StoredEvent
from evergreen.domain.customers import Customer, ExpiredCustomerError, Latest, next_state
from evergreen.domain.experiments import Part

TRIES = 5


class Outcome(StrEnum):
    APPLIED = "applied"
    EXPIRED_CUSTOMER = "expired_customer"
    REPEAT = "repeat"
    UNKNOWN_CUSTOMER = "unknown_customer"


class CrashedOnPurposeError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Delivery:
    tries: int = 1
    part: Part | None = None

    @property
    def again(self) -> bool:
        return self.part is not None and self.part.again


FIRST_DELIVERY = Delivery()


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
    def count_part(self, part: Part, now: datetime) -> None: ...
    def note_crash(self, part: Part, event: StoredEvent, now: datetime) -> bool: ...


type Clock = Callable[[], datetime]


def process(
    event_id: str,
    store: Store,
    billing: Billing,
    clock: Clock,
    delivery: Delivery = FIRST_DELIVERY,
) -> Result:
    event = store.event(event_id)
    if delivery.again:
        event = replace(event, new_card=None)
    if delivery.again or not event.done:
        with suppress(AlreadyDoneError):
            return apply(event, store, billing, clock, delivery)
    store.count_repeat(event)
    if delivery.part:
        store.count_part(delivery.part, clock())
    return Result(Outcome.REPEAT)


def skip(event: StoredEvent, outcome: Outcome, store: Store, clock: Clock) -> Result:
    store.skip(event, outcome, clock())
    return Result(outcome)


def crash_if_wanted(customer: Customer, event: StoredEvent, store: Store, now: datetime) -> None:
    experiment = customer.experiment
    if experiment is None or not experiment.wants_a_crash(now):
        return
    if store.note_crash(Part(customer.id, experiment.id, number=1), event, now):
        raise CrashedOnPurposeError


def part_of(customer: Customer, event: StoredEvent, delivery: Delivery) -> Part | None:
    experiment = customer.experiment
    if experiment and experiment.crashed_event_id == event.id:
        return Part(customer.id, experiment.id, number=1)
    return delivery.part if delivery.again else None


def apply(
    event: StoredEvent, store: Store, billing: Billing, clock: Clock, delivery: Delivery
) -> Result:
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
        if delivery.tries == 1:
            crash_if_wanted(customer, event, store, now)
        change = Change(
            event=event,
            customer=customer,
            after=next_state(latest, now),
            saved_at=now,
            latest_invoices=latest.invoices,
            tries=delivery.tries,
            part=part_of(customer, event, delivery),
        )
        with suppress(OldVersionError):
            store.save(change)
            return Result(Outcome.APPLIED, change)
    raise OldVersionError
