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


def days_later(skip: Skip, time: datetime) -> datetime:
    return time + timedelta(days=1 if skip is Skip.DAY else 7)


def after_the_next_payment(subscription: Subscription, due: DueInvoice | None) -> datetime:
    if due and not subscription.cancel_at:
        return due.charged_at + PAYMENT_LASTS
    return subscription.period_end + DRAFT_LASTS + PAYMENT_LASTS
