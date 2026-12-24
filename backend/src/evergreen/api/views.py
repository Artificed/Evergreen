from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from evergreen.adapters.lists import Lists
from evergreen.adapters.question_table import QuestionTable
from evergreen.adapters.sqs import DeadLetterQueue
from evergreen.domain.customers import Customer, ExpiredCustomerError
from evergreen.domain.dead_letters import QueueState
from evergreen.domain.records import Page, Record


class View(Protocol):
    def customers(self, limit: int, after: str | None) -> Page[Customer]: ...
    def customer(self, customer_id: str) -> Customer | None: ...
    def search(self, text: str) -> Customer | None: ...
    def failed_events(self, limit: int, after: str | None) -> Page[Record]: ...
    def queue(self) -> QueueState | None: ...
    def requests(self, limit: int, after: str | None) -> Page[Record]: ...
    def may_see(self, customer_id: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class OperatorView:
    store: QuestionTable
    lists: Lists
    dead_letters: DeadLetterQueue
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
class GuestView:
    guest: Customer
    store: QuestionTable
    lists: Lists
    now: datetime

    def customers(self, _limit: int, _after: str | None) -> Page[Customer]:
        return Page([self.guest])

    def customer(self, customer_id: str) -> Customer | None:
        return self.guest if customer_id == self.guest.id else None

    def search(self, text: str) -> Customer | None:
        ids = {self.guest.id, self.guest.stripe_id, self.guest.clock_id}
        return self.guest if text in ids else None

    def failed_events(self, limit: int, after: str | None) -> Page[Record]:
        return self.lists.failed_events_of(self.guest.id, self.now, limit, after)

    def queue(self) -> None:
        return None

    def requests(self, _limit: int, _after: str | None) -> Page[Record]:
        return Page(self.store.own_requests(self.guest.id))

    def may_see(self, customer_id: str) -> bool:
        return customer_id == self.guest.id
