from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from evergreen.adapters.table_rows import Row
from evergreen.domain.customers import Customer, ExpiredCustomerError
from evergreen.domain.dead_letters import Move, QueueState
from evergreen.domain.records import Page, Record


class Customers(Protocol):
    def account(self, customer_id: str, now: datetime) -> Customer | None: ...
    def accounts(self, customer_ids: list[str], now: datetime) -> list[Customer]: ...
    def customer(self, stripe_id: str, now: datetime) -> Customer | None: ...
    def requests(self, places: Iterable[Row]) -> Iterable[Record]: ...
    def own_requests(self, customer_id: str) -> list[Record]: ...


class Lists(Protocol):
    def customer_ids(self, now: datetime, limit: int, after: str | None = None) -> Page[str]: ...
    def failed_events(
        self, now: datetime, limit: int, after: str | None = None
    ) -> Page[Record]: ...
    def failed_events_of(
        self, customer_id: str, now: datetime, limit: int, after: str | None = None
    ) -> Page[Record]: ...
    def requests(self, now: datetime, limit: int, after: str | None = None) -> Page[Row]: ...


class DeadLetters(Protocol):
    def waiting(self) -> int: ...
    def last_move(self) -> Move | None: ...
    def send_back(self) -> None: ...


class View(Protocol):
    def customers(self, limit: int, after: str | None) -> Page[Customer]: ...
    def customer(self, customer_id: str) -> Customer | None: ...
    def search(self, text: str) -> Customer | None: ...
    def failed_events(self, limit: int, after: str | None) -> Page[Record]: ...
    def queue(self) -> QueueState | None: ...
    def requests(self, limit: int, after: str | None) -> Page[Record]: ...
    def may_see(self, customer_id: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class Everybody:
    store: Customers
    lists: Lists
    dead_letters: DeadLetters
    now: datetime

    def customers(self, limit: int, after: str | None) -> Page[Customer]:
        page = self.lists.customer_ids(self.now, limit, after)
        return Page(self.store.accounts(page.items, self.now), page.next_position)

    def customer(self, customer_id: str) -> Customer | None:
        return self.store.account(customer_id, self.now)

    def search(self, text: str) -> Customer | None:
        with suppress(ExpiredCustomerError):
            return self.customer(text) or self.store.customer(text, self.now)
        return None

    def failed_events(self, limit: int, after: str | None) -> Page[Record]:
        return self.lists.failed_events(self.now, limit, after)

    def queue(self) -> QueueState:
        return QueueState(self.dead_letters.waiting(), self.dead_letters.last_move())

    def requests(self, limit: int, after: str | None) -> Page[Record]:
        page = self.lists.requests(self.now, limit, after)
        return Page(list(self.store.requests(page.items)), page.next_position)

    def may_see(self, _customer_id: str) -> bool:
        return True


@dataclass(frozen=True, slots=True)
class OnlyMe:
    me: Customer
    store: Customers
    lists: Lists
    now: datetime

    def customers(self, _limit: int, _after: str | None) -> Page[Customer]:
        return Page([self.me])

    def customer(self, customer_id: str) -> Customer | None:
        return self.me if customer_id == self.me.id else None

    def search(self, text: str) -> Customer | None:
        return self.me if text in {self.me.id, self.me.stripe_id, self.me.clock_id} else None

    def failed_events(self, limit: int, after: str | None) -> Page[Record]:
        return self.lists.failed_events_of(self.me.id, self.now, limit, after)

    def queue(self) -> None:
        return None

    def requests(self, _limit: int, _after: str | None) -> Page[Record]:
        return Page(self.store.own_requests(self.me.id))

    def may_see(self, customer_id: str) -> bool:
        return customer_id == self.me.id
