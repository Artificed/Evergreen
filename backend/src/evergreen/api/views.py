from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from evergreen.domain.customers import Customer, ExpiredCustomerError
from evergreen.domain.records import Page


class Customers(Protocol):
    def account(self, customer_id: str, now: datetime) -> Customer | None: ...
    def accounts(self, customer_ids: list[str], now: datetime) -> list[Customer]: ...
    def customer(self, stripe_id: str, now: datetime) -> Customer | None: ...


class Lists(Protocol):
    def customer_ids(self, now: datetime, limit: int, after: str | None = None) -> Page[str]: ...


class View(Protocol):
    def customers(self, limit: int, after: str | None) -> Page[Customer]: ...
    def customer(self, customer_id: str) -> Customer | None: ...
    def search(self, text: str) -> Customer | None: ...


@dataclass(frozen=True, slots=True)
class Everybody:
    store: Customers
    lists: Lists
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


@dataclass(frozen=True, slots=True)
class OnlyMe:
    me: Customer

    def customers(self, _limit: int, _after: str | None) -> Page[Customer]:
        return Page([self.me])

    def customer(self, customer_id: str) -> Customer | None:
        return self.me if customer_id == self.me.id else None

    def search(self, text: str) -> Customer | None:
        return self.me if text in {self.me.id, self.me.stripe_id, self.me.clock_id} else None
