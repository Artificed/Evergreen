from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime
from threading import Lock

from evergreen.domain.changes import (
    AlreadyDoneError,
    Change,
    OldVersionError,
    OwnEvent,
    StoredEvent,
    change_record,
)
from evergreen.domain.customers import Customer, ExpiredCustomerError
from evergreen.domain.invoices import Invoice
from evergreen.domain.records import Page, Record, invoice_record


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
        self.own_events: dict[str, OwnEvent] = {}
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

    def account(self, customer_id: str, now: datetime) -> Customer | None:
        customer = self.customers.get(customer_id)
        if customer and customer.expires_at and customer.expires_at <= now:
            return None
        return customer

    def newest(self, _customer_id: str, kind: str, limit: int, _after: str | None = None) -> Page:
        assert kind == "INVOICE"
        newest_first = sorted(
            self.invoices.values(), key=lambda each: each.finalized_at, reverse=True
        )
        return Page([invoice_record(invoice) for invoice in newest_first[:limit]])

    def save(self, change: Change[StoredEvent]) -> None:
        with self._lock:
            if change.event.id in self.outcomes:
                raise AlreadyDoneError
            self._apply(change)
            self.finish(change.event, "applied")
            self.invoices |= {invoice.id: invoice for invoice in change.invoices}

    def save_own(self, change: Change[OwnEvent]) -> None:
        with self._lock:
            if change.event.id in self.own_events:
                raise AlreadyDoneError
            self._apply(change)
            self.own_events[change.event.id] = change.event

    def _apply(self, change: Change[StoredEvent] | Change[OwnEvent]) -> None:
        customer = self.customers[change.customer.id]
        if customer.version != change.customer.version:
            raise OldVersionError
        if change.replaces_failing_card and customer.failing_card != change.customer.failing_card:
            raise OldVersionError
        self.customers[customer.id] = replace(
            customer,
            version=change.version,
            state=change.after,
            invoices=change.fingerprints,
            failing_card=None if change.replaces_failing_card else customer.failing_card,
        )
        self.timeline.append(change_record(change))
        self.outbox.append(change_record(change))

    def skip(self, event: StoredEvent, reason: str, _now: datetime) -> None:
        with self._lock:
            self.finish(event, reason)

    def count_repeat(self, event: StoredEvent) -> None:
        with self._lock:
            self.repeats[event.id] += 1
