from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from evergreen.domain.access import PAID_STATUSES
from evergreen.domain.invoices import Invoice, Line, charged
from evergreen.domain.plans import PRO, Plan
from evergreen.domain.refusals import Refusal, RefusedError
from evergreen.domain.subscriptions import Status, Subscription

PREVIEW_LASTS = timedelta(minutes=15)
TRIAL_DAYS = 7
ALREADY_REFUNDED = "Already refunded"
YOUR_CREDIT = "Your credit"
STILL_OPEN = "Still open from an earlier invoice"
ENDED = frozenset({Status.CANCELED, Status.INCOMPLETE_EXPIRED})


@dataclass(frozen=True, slots=True)
class Choice:
    plan: Plan
    seats: int

    @property
    def monthly_cents(self) -> int:
        return self.plan.monthly_cents * -(-self.seats // self.plan.seats_per_price)


@dataclass(frozen=True, slots=True)
class Live:
    subscription: Subscription
    item_id: str
    fingerprint: str
    time: datetime
    held_credit: int

    @property
    def choice(self) -> Choice:
        return Choice(self.subscription.plan, self.subscription.seats)

    @property
    def on_trial(self) -> bool:
        return self.subscription.status is Status.TRIALING


@dataclass(frozen=True, slots=True)
class Price:
    price_id: str
    currency: str
    due_today: int
    credit: int
    lines: tuple[Line, ...]
    already_refunded: int = 0

    @property
    def unused(self) -> int:
        return -sum(min(line.amount, 0) for line in self.lines)

    @property
    def all_lines(self) -> tuple[Line, ...]:
        before = self.credit + sum(line.amount for line in self.lines) - self.due_today
        if not before:
            return self.lines
        return *self.lines, Line(YOUR_CREDIT if before > 0 else STILL_OPEN, -before)


@dataclass(frozen=True, slots=True)
class Preview:
    id: str
    choice: Choice
    price: Price
    subscription_id: str
    item_id: str
    fingerprint: str
    time: datetime
    ends_trial: bool
    expires_at: datetime

    def is_outdated(self, live: Live) -> bool:
        moved_on = live.time - self.time >= PREVIEW_LASTS
        return moved_on or live.fingerprint != self.fingerprint


@dataclass(frozen=True, slots=True)
class CheckoutPage:
    url: str
    expires_at: datetime
    trial_days: int | None


def next_payment(subscription: Subscription, credit: int) -> int:
    if due := subscription.due_invoice:
        return due.amount_due
    return charged(Choice(subscription.plan, subscription.seats).monthly_cents - credit)


def of_this_period(subscription: Subscription, invoices: Iterable[Invoice]) -> list[Invoice]:
    return [
        each
        for each in invoices
        if each.subscription_id == subscription.id
        and each.finalized_at >= subscription.period_start
    ]


def still_running(subscriptions: Iterable[Subscription]) -> list[Subscription]:
    return [each for each in subscriptions if each.status not in ENDED]


def trial_days(choice: Choice, subscriptions: Iterable[Subscription]) -> int | None:
    had_one = any(each.status is not Status.INCOMPLETE_EXPIRED for each in subscriptions)
    return TRIAL_DAYS if choice.plan is PRO and not had_one else None


def check_paid(live: Live | None) -> Live:
    if live is None or live.subscription.status not in PAID_STATUSES:
        raise RefusedError(Refusal.NO_SUBSCRIPTION)
    return live


def check_renews(live: Live | None) -> Live:
    paid = check_paid(live)
    if paid.subscription.status is Status.PAST_DUE:
        raise RefusedError(Refusal.PAYMENT_OVERDUE)
    if paid.subscription.cancel_at:
        raise RefusedError(Refusal.SET_TO_CANCEL)
    return paid


def check_change(live: Live | None, choice: Choice) -> Live:
    renews = check_renews(live)
    if renews.choice == choice:
        raise RefusedError(Refusal.SAME_PLAN)
    if renews.subscription.due_invoice:
        raise RefusedError(Refusal.PAYMENT_DUE)
    return renews
