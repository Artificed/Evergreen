from dataclasses import dataclass, field
from datetime import datetime

from evergreen.domain.access import FREE_ACCESS, PAID_STATUSES, Access, current, decide
from evergreen.domain.experiments import Experiment
from evergreen.domain.invoices import Invoice
from evergreen.domain.plan_changes import next_payment
from evergreen.domain.plans import Feature
from evergreen.domain.subscriptions import Subscription
from evergreen.domain.time_travel import MOVE_LASTS


class ExpiredCustomerError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Latest:
    subscriptions: tuple[Subscription, ...] = ()
    entitled: frozenset[Feature] = frozenset()
    clock: datetime | None = None
    invoices: tuple[Invoice, ...] = ()


@dataclass(frozen=True, slots=True)
class State:
    subscription: Subscription | None = None
    entitled: frozenset[Feature] = frozenset()
    clock: datetime | None = None
    access: Access = FREE_ACCESS

    def time(self, now: datetime) -> datetime:
        return self.clock or now


@dataclass(frozen=True, slots=True)
class FailingCard:
    id: str
    subscription_id: str
    since: datetime


@dataclass(frozen=True, slots=True)
class ClockMove:
    to: datetime
    given_up_at: datetime

    @property
    def started_at(self) -> datetime:
        return self.given_up_at - MOVE_LASTS


@dataclass(frozen=True, slots=True)
class Customer:
    id: str
    stripe_id: str
    clock_id: str | None = None
    created_at: datetime | None = None
    expires_at: datetime | None = None
    version: int = 0
    state: State = State()
    credit: int = 0
    invoice_fingerprints: dict[str, str] = field(default_factory=dict)
    failing_card: FailingCard | None = None
    move: ClockMove | None = None
    experiment: Experiment | None = None

    @property
    def next_payment_fails(self) -> bool:
        card, subscription = self.failing_card, self.state.subscription
        if card is None or subscription is None or subscription.status not in PAID_STATUSES:
            return False
        is_charged = next_payment(subscription, self.credit) > 0
        return is_charged and card.subscription_id == subscription.id

    def moving_to(self, now: datetime) -> datetime | None:
        if self.move is None or now >= self.move.given_up_at:
            return None
        clock = self.state.clock
        return self.move.to if clock is None or clock < self.move.to else None

    def shown_experiment(self, now: datetime) -> Experiment | None:
        last, move = self.experiment, self.move
        if last is None or not last.is_recent(now):
            return None
        return None if move and last.was_over_before(move.started_at) else last


def next_state(latest: Latest, now: datetime) -> State:
    time = latest.clock or now
    subscription = current(latest.subscriptions, time)
    return State(
        subscription=subscription,
        entitled=latest.entitled,
        clock=latest.clock,
        access=decide(subscription, latest.entitled, time),
    )


def access_now(state: State, now: datetime) -> Access:
    return decide(state.subscription, state.entitled, state.time(now))
