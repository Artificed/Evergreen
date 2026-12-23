from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from evergreen.domain.customers import ClockMove, Customer, FailingCard
from evergreen.domain.plan_changes import Live, Refusal, RefusedError, check_renews
from evergreen.domain.time_travel import MOVE_LASTS, DemoClock, Skip, after


class Clocks(Protocol):
    def read(self, clock_id: str) -> DemoClock: ...
    def move(self, clock_id: str, to: datetime) -> None: ...


class Cards(Protocol):
    def use_failing_card(self, customer: Customer) -> str: ...


class Billing(Protocol):
    def live(self, customer: Customer, now: datetime) -> Live | None: ...


class Changes(Protocol):
    def one_at_a_time(self, customer_id: str, now: datetime) -> AbstractContextManager[None]: ...


class Store(Protocol):
    def save_move(self, customer: Customer, move: ClockMove) -> None: ...
    def save_failing_card(self, customer: Customer, card: FailingCard) -> None: ...


@dataclass(frozen=True, slots=True)
class DemoControls:
    clocks: Clocks
    cards: Cards
    billing: Billing
    changes: Changes
    store: Store
    clock: Callable[[], datetime]

    def skip(self, customer: Customer, skip: Skip) -> datetime:
        now = self.clock()
        with self.changes.one_at_a_time(customer.id, now):
            clock_id, time = self._clock_of(customer)
            live = self.billing.live(customer, now) if skip is Skip.RENEWAL else None
            target = after(skip, time, live)
            self.clocks.move(clock_id, target)
            self.store.save_move(customer, ClockMove(target, given_up_at=now + MOVE_LASTS))
            return target

    def fail_the_next_payment(self, customer: Customer) -> None:
        now = self.clock()
        with self.changes.one_at_a_time(customer.id, now):
            self._clock_of(customer)
            live = check_renews(self.billing.live(customer, now))
            card = self.cards.use_failing_card(customer)
            failing = FailingCard(card, live.subscription.id, since=now)
            self.store.save_failing_card(customer, failing)

    def _clock_of(self, customer: Customer) -> tuple[str, datetime]:
        if customer.clock_id is None:
            raise RefusedError(Refusal.NOT_ALLOWED)
        clock = self.clocks.read(customer.clock_id)
        if clock.is_moving:
            raise RefusedError(Refusal.CLOCK_MOVING)
        return customer.clock_id, clock.time
