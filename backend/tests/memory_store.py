from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime
from threading import Lock

from evergreen.domain.changes import (
    AlreadyDoneError,
    Change,
    OldVersionError,
    StoredEvent,
    change_record,
)
from evergreen.domain.customers import Customer, ExpiredCustomerError
from evergreen.domain.invoices import Invoice
from evergreen.domain.records import Record


class MemoryStore:
    def __init__(self) -> None:
        self.events: dict[str, StoredEvent] = {}
        self.outcomes: dict[str, str] = {}
        self.repeats: Counter[str] = Counter()
        self.customers: dict[str, Customer] = {}
        self.lookup: dict[str, str] = {}
        self.invoices: dict[str, Invoice] = {}
        self.timeline: list[Record] = []
        self.outbox: list[Record] = []
        self._lock = Lock()

    @property
    def invoice_statuses(self) -> dict[str, str]:
        return {invoice.id: invoice.status.value for invoice in self.invoices.values()}

    def register(self, customer: Customer, _now: datetime) -> None:
        self.customers[customer.id] = customer
        self.lookup[customer.stripe_id] = customer.id
        if customer.clock_id:
            self.lookup[customer.clock_id] = customer.id

    def receive(self, events: Iterable[StoredEvent]) -> None:
        self.events |= {event.id: event for event in events}

    def event(self, event_id: str) -> StoredEvent:
        return replace(self.events[event_id], done=event_id in self.outcomes)

    def customer(self, stripe_id: str, now: datetime) -> Customer | None:
        customer_id = self.lookup.get(stripe_id)
        if customer_id is None:
            return None
        customer = self.customers[customer_id]
        if customer.expires_at and customer.expires_at <= now:
            raise ExpiredCustomerError
        return customer

    def finish(self, event: StoredEvent, outcome: str) -> None:
        if event.id in self.outcomes:
            raise AlreadyDoneError
        self.outcomes[event.id] = outcome

    def save(self, change: Change) -> None:
        with self._lock:
            if change.event.id in self.outcomes:
                raise AlreadyDoneError
            if self.customers[change.customer.id].version != change.customer.version:
                raise OldVersionError
            self.finish(change.event, "applied")
            self.customers[change.customer.id] = replace(
                change.customer,
                version=change.version,
                state=change.after,
                invoices=change.fingerprints,
            )
            self.invoices |= {invoice.id: invoice for invoice in change.invoices}
            self.timeline.append(change_record(change))
            self.outbox.append(change_record(change))

    def skip(self, event: StoredEvent, reason: str, _now: datetime) -> None:
        with self._lock:
            self.finish(event, reason)

    def count_repeat(self, event: StoredEvent) -> None:
        with self._lock:
            self.repeats[event.id] += 1
