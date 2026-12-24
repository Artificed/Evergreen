from collections.abc import Container, Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol
from uuid import uuid4

from evergreen.clock import Clock
from evergreen.domain.changes import AlreadyDoneError, Change, Correction, OldVersionError
from evergreen.domain.customers import Customer, Latest, next_state
from evergreen.domain.reconciliation import Difference, Saved, differences


class Billing(Protocol):
    def latest(self, customer: Customer) -> Latest: ...


class Subscribers(Protocol):
    def unknown(self, known: Container[str], now: datetime) -> Iterable[Customer]: ...


class Table(Protocol):
    def customer_ids(self, now: datetime) -> Iterable[str]: ...
    def saved(self, customer_id: str, lost: Customer | None, now: datetime) -> Saved | None: ...
    def correct(self, change: Change[Correction], missing: frozenset[str]) -> None: ...


@dataclass(frozen=True, slots=True)
class Suspect:
    customer_id: str
    lost: Customer | None = None
    version: int | None = None
    failed: bool = False


@dataclass(frozen=True, slots=True)
class Comparison:
    billing: Billing
    subscribers: Subscribers
    table: Table
    clock: Clock

    def everybody(self) -> list[Suspect]:
        now = self.clock()
        saved = list(self.table.customer_ids(now))
        lost = self.subscribers.unknown(set(saved), now)
        return [*map(Suspect, saved), *(Suspect(each.id, each) for each in lost)]

    def look(self, suspect: Suspect) -> Suspect | Difference | None:
        saved = self.table.saved(suspect.customer_id, suspect.lost, self.clock())
        if saved is None:
            return None
        customer, latest = saved.customer, self.billing.latest(saved.customer)
        now = self.clock()
        found = differences(saved, latest, now)
        if not found:
            return None
        if customer.version != suspect.version or customer.moving_to(now):
            return replace(suspect, version=customer.version)
        change = Change(
            event=Correction(f"correction_{uuid4().hex}"),
            customer=customer,
            after=next_state(latest, now),
            saved_at=now,
            latest_invoices=latest.invoices,
        )
        try:
            self.table.correct(change, saved.missing)
        except AlreadyDoneError, OldVersionError:
            return replace(suspect, version=None)
        return Difference(customer.id, found)
