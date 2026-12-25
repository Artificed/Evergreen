from dataclasses import dataclass
from datetime import datetime

from evergreen.adapters.demo_table import DemoTable
from evergreen.adapters.plan_change_table import PlanChangeTable
from evergreen.adapters.stripe_demo import StripeCards, StripeClocks
from evergreen.adapters.stripe_subscriptions import StripeSubscriptions
from evergreen.clock import Clock
from evergreen.domain.customers import ClockMove, Customer, FailingCard
from evergreen.domain.plan_changes import check_paid, check_renews, next_payment
from evergreen.domain.refusals import Refusal, RefusedError
from evergreen.domain.time_travel import MOVE_LASTS, Skip, after_the_next_payment, days_later


@dataclass(frozen=True, slots=True)
class DemoControls:
    clocks: StripeClocks
    cards: StripeCards
    billing: StripeSubscriptions
    changes: PlanChangeTable
    store: DemoTable
    clock: Clock

    def skip(self, customer: Customer, skip: Skip) -> datetime:
        now = self.clock()
        with self.changes.one_at_a_time(customer, now):
            clock_id, time = self._clock_of(customer)
            if skip is Skip.RENEWAL:
                target = self._next_payment(customer, now)
            else:
                target = days_later(skip, time, customer.state.subscription)
            self.clocks.move(clock_id, target)
            self.store.save_move(customer, ClockMove(target, given_up_at=now + MOVE_LASTS))
            return target

    def fail_the_next_payment(self, customer: Customer) -> None:
        now = self.clock()
        with self.changes.one_at_a_time(customer, now):
            self._clock_of(customer)
            live = check_renews(self.billing.live(customer, now))
            card, credit = self.cards.use_failing_card(customer)
            if not next_payment(live.subscription, credit):
                self.cards.use_up(customer, credit)
            failing = FailingCard(card, live.subscription.id, since=now)
            self.store.save_failing_card(customer, failing)

    def _next_payment(self, customer: Customer, now: datetime) -> datetime:
        live = check_paid(self.billing.live(customer, now))
        return after_the_next_payment(live.subscription)

    def _clock_of(self, customer: Customer) -> tuple[str, datetime]:
        if customer.clock_id is None:
            raise RefusedError(Refusal.NOT_ALLOWED)
        clock = self.clocks.read(customer.clock_id)
        if clock.is_moving:
            raise RefusedError(Refusal.CLOCK_MOVING)
        return customer.clock_id, clock.time
