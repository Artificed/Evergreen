from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from evergreen.domain.access import PAID_STATUSES
from evergreen.domain.invoices import Line
from evergreen.domain.plans import PRO, Plan
from evergreen.domain.subscriptions import Status, Subscription

PREVIEW_LASTS = timedelta(minutes=15)
TRIAL_DAYS = 7
ENDED = frozenset({Status.CANCELED, Status.INCOMPLETE_EXPIRED})


class Refusal(StrEnum):
    ALREADY_SUBSCRIBED = "already-subscribed"
    CHANGE_IN_PROGRESS = "change-in-progress"
    CLOCK_MOVING = "clock-moving"
    EXPERIMENT_LIMIT = "experiment-limit"
    EXPERIMENT_RUNNING = "experiment-running"
    NOT_ALLOWED = "not-allowed"
    NO_EVENTS = "no-events"
    NO_SUBSCRIPTION = "no-subscription"
    PAYMENT_OVERDUE = "payment-overdue"
    PREVIEW_GONE = "preview-gone"
    PREVIEW_OUTDATED = "preview-outdated"
    QUESTION_ANSWERED = "question-answered"
    QUESTION_LIMIT = "question-limit"
    QUESTION_NOT_FOUND = "question-not-found"
    QUESTION_WAITING = "question-waiting"
    REFUND_DECIDED = "refund-decided"
    REFUND_NOT_FOUND = "refund-not-found"
    REFUND_TOO_MUCH = "refund-too-much"
    SAME_PLAN = "same-plan"
    SET_TO_CANCEL = "set-to-cancel"


class RefusedError(Exception):
    def __init__(self, reason: Refusal) -> None:
        super().__init__(reason.value)
        self.reason = reason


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
    return renews
