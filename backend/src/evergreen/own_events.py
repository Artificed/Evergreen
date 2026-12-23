from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from evergreen.domain.changes import (
    AlreadyDoneError,
    Change,
    OldVersionError,
    OwnEvent,
    own_change,
)
from evergreen.domain.customers import Customer

TRIES = 5

type Clock = Callable[[], datetime]
type Decide = Callable[[Customer, datetime], OwnEvent]


class Outcome(StrEnum):
    NO_CUSTOMER = "no_customer"
    REPEAT = "repeat"
    SAVED = "saved"


@dataclass(frozen=True, slots=True)
class Result:
    outcome: Outcome
    change: Change[OwnEvent] | None = None


class Store(Protocol):
    def account(self, customer_id: str, now: datetime) -> Customer | None: ...
    def save_own(self, change: Change[OwnEvent]) -> None: ...


def save_own_event(customer_id: str, decide: Decide, store: Store, clock: Clock) -> Result:
    for _ in range(TRIES):
        now = clock()
        customer = store.account(customer_id, now)
        if customer is None:
            return Result(Outcome.NO_CUSTOMER)
        change = own_change(decide(customer, now), customer, now)
        try:
            store.save_own(change)
        except AlreadyDoneError:
            return Result(Outcome.REPEAT, change)
        except OldVersionError:
            continue
        return Result(Outcome.SAVED, change)
    raise OldVersionError
