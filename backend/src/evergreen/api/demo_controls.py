from dataclasses import dataclass
from datetime import datetime

from evergreen.adapters.change_table import ChangeTable
from evergreen.adapters.demo_table import DemoTable
from evergreen.adapters.stripe_cards import StripeCards
from evergreen.adapters.stripe_clocks import StripeClocks
from evergreen.adapters.stripe_subscriptions import StripeSubscriptions
from evergreen.clock import Clock
from evergreen.domain.customers import ClockMove, Customer, FailingCard
from evergreen.domain.plan_changes import Refusal, RefusedError, check_renews
from evergreen.domain.time_travel import MOVE_LASTS, Skip, after


@dataclass(frozen=True, slots=True)
class DemoControls:
    clocks: StripeClocks
    cards: StripeCards
    billing: StripeSubscriptions
    changes: ChangeTable
    store: DemoTable
    clock: Clock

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
