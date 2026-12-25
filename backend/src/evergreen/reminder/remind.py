from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from evergreen.clock import Clock
from evergreen.domain.changes import Change, OwnEvent
from evergreen.domain.customers import Customer
from evergreen.domain.late_payments import NEXT, Step, max_wait, step_event, still_late
from evergreen.domain.records import Page, Record
from evergreen.own_events import SaveResult, save_own_event

NEWEST_INVOICES = 50


class Store(Protocol):
    def customer(self, customer_id: str, now: datetime) -> Customer | None: ...
    def newest(
        self, customer_id: str, kind: str, limit: int, after: str | None = None
    ) -> Page[Record]: ...
    def save_own(self, change: Change[OwnEvent]) -> None: ...


@dataclass(frozen=True, slots=True)
class Reminder:
    customer_id: str
    invoice_id: str
    step: Step


def remind(reminder: Reminder, store: Store, clock: Clock) -> SaveResult:
    def decide(customer: Customer, now: datetime) -> OwnEvent:
        page = store.newest(customer.id, "INVOICE", NEWEST_INVOICES)
        invoice = next(each for each in page.items if each["id"] == reminder.invoice_id)
        late = still_late(reminder.invoice_id, customer, now)
        return step_event(reminder.step, invoice, late, customer, now)

    return save_own_event(reminder.customer_id, decide, store, clock)


def is_late(reminder: Reminder, result: SaveResult) -> bool:
    change = result.change
    return change is not None and change.event.type == f"late_payment.{reminder.step}"


def seconds_to_wait(reminder: Reminder, result: SaveResult) -> int:
    change, next_step = result.change, NEXT.get(reminder.step)
    if change is None or next_step is None:
        return 0
    late = still_late(reminder.invoice_id, change.customer, change.saved_at)
    if late is None:
        return 0
    return int(max_wait(late, next_step, change.customer, change.saved_at).total_seconds())
