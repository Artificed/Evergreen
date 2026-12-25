from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from evergreen.clock import Clock
from evergreen.domain.changes import AlreadyDoneError, Change, OldVersionError, OwnEvent, own_change
from evergreen.domain.customers import Customer

TRIES = 5

type Decide = Callable[[Customer, datetime], OwnEvent]


class SaveOutcome(StrEnum):
    NO_CUSTOMER = "no_customer"
    REPEAT = "repeat"
    SAVED = "saved"


@dataclass(frozen=True, slots=True)
class SaveResult:
    outcome: SaveOutcome
    change: Change[OwnEvent] | None = None


class OwnEventStore(Protocol):
    def customer(self, customer_id: str, now: datetime) -> Customer | None: ...
    def save_own(self, change: Change[OwnEvent]) -> None: ...


def save_own_event(
    customer_id: str, decide: Decide, store: OwnEventStore, clock: Clock
) -> SaveResult:
    for _ in range(TRIES):
        now = clock()
        customer = store.customer(customer_id, now)
        if customer is None:
            return SaveResult(SaveOutcome.NO_CUSTOMER)
        change = own_change(decide(customer, now), customer, now)
        try:
            store.save_own(change)
        except AlreadyDoneError:
            return SaveResult(SaveOutcome.REPEAT, change)
        except OldVersionError:
            continue
        return SaveResult(SaveOutcome.SAVED, change)
    raise OldVersionError
