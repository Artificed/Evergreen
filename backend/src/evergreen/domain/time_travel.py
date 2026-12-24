from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from evergreen.domain.invoices import DueInvoice
from evergreen.domain.subscriptions import Subscription

DRAFT_LASTS = timedelta(hours=1)
PAYMENT_LASTS = timedelta(minutes=5)
MOVE_LASTS = timedelta(minutes=10)


class Skip(StrEnum):
    DAY = "day"
    WEEK = "week"
    RENEWAL = "renewal"


@dataclass(frozen=True, slots=True)
class DemoClock:
    time: datetime
    is_moving: bool


def after_the_renewal(subscription: Subscription) -> datetime:
    return subscription.period_end + DRAFT_LASTS + PAYMENT_LASTS


def after_the_next_payment(subscription: Subscription, due: DueInvoice | None) -> datetime:
    if due and not subscription.cancel_at:
        return due.charged_at + PAYMENT_LASTS
    return after_the_renewal(subscription)


def days_later(skip: Skip, time: datetime, subscription: Subscription | None) -> datetime:
    target = time + timedelta(days=1 if skip is Skip.DAY else 7)
    if subscription and subscription.period_end <= target < after_the_renewal(subscription):
        return after_the_renewal(subscription)
    return target
