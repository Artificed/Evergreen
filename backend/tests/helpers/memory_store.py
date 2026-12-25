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
from evergreen.domain.experiments import Experiment, Part
from evergreen.domain.invoices import Invoice
from evergreen.domain.records import Page, Record, invoice_record
from evergreen.domain.refusals import Refusal, RefusedError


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
        self.handled_parts: set[Part] = set()
        self._lock = Lock()

    @property
    def invoice_statuses(self) -> dict[str, str]:
        return {invoice.id: invoice.status.value for invoice in self.invoices.values()}

    def register(self, customer: Customer, now: datetime) -> None:
        self.customers[customer.id] = replace(customer, created_at=now)
        self.lookup[customer.stripe_id] = customer.id
        if customer.clock_id:
            self.lookup[customer.clock_id] = customer.id

    def receive(self, events: Iterable[StoredEvent]) -> None:
        self.events |= {event.id: event for event in events}

    def event(self, event_id: str) -> StoredEvent:
        return replace(self.events[event_id], done=event_id in self.outcomes)

    def by_stripe_id(self, stripe_id: str, now: datetime) -> Customer | None:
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

    def customer(self, customer_id: str, now: datetime) -> Customer | None:
        customer = self.customers.get(customer_id)
        if customer and customer.expires_at and customer.expires_at <= now:
            return None
        return customer

    def newest(
        self, _customer_id: str, kind: str, limit: int, _after: str | None = None
    ) -> Page[Record]:
        assert kind == "INVOICE"
        newest_first = sorted(
            self.invoices.values(), key=lambda each: each.finalized_at, reverse=True
        )
        return Page([invoice_record(invoice) for invoice in newest_first[:limit]])

    def save(self, change: Change[StoredEvent]) -> None:
        with self._lock:
            part = change.part
            again = part is not None and part.again
            if part and again and not self._is_open(part):
                raise AlreadyDoneError
            if change.event.id in self.outcomes and not again:
                raise AlreadyDoneError
            self._apply(change)
            if not again:
                self.finish(change.event, "applied")
            if part:
                self._handle(part, change.saved_at, news=bool(change.changed or change.invoices))
            self.invoices |= {invoice.id: invoice for invoice in change.invoices}

    def _is_open(self, part: Part) -> bool:
        experiment = self.customers[part.customer_id].experiment
        same = experiment is not None and experiment.id == part.experiment_id
        return same and part not in self.handled_parts

    def _handle(self, part: Part, now: datetime, *, news: bool) -> None:
        customer = self.customers[part.customer_id]
        assert customer.experiment
        self.handled_parts.add(part)
        experiment = replace(
            customer.experiment,
            handled=customer.experiment.handled + 1,
            changed=customer.experiment.changed + news,
            handled_at=now,
        )
        self.customers[customer.id] = replace(customer, experiment=experiment)

    def save_experiment(self, customer: Customer, experiment: Experiment) -> None:
        with self._lock:
            saved = self.customers[customer.id]
            if (saved.experiment and saved.experiment.id) != (
                customer.experiment and customer.experiment.id
            ):
                raise RefusedError(Refusal.EXPERIMENT_RUNNING)
            self.customers[customer.id] = replace(saved, experiment=experiment)

    def count_part(self, part: Part, now: datetime) -> None:
        with self._lock:
            if self._is_open(part):
                self._handle(part, now, news=False)

    def note_crash(self, part: Part, event: StoredEvent, now: datetime) -> bool:
        with self._lock:
            customer = self.customers[part.customer_id]
            experiment = customer.experiment
            if experiment is None or experiment.id != part.experiment_id or experiment.crashed_at:
                return False
            crashed = replace(
                experiment, crashed_at=now, crashed_event_id=event.id, event_type=event.type
            )
            self.customers[customer.id] = replace(customer, experiment=crashed)
            return True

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
            invoice_fingerprints=change.fingerprints,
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
