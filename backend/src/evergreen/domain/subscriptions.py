from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from evergreen.domain.invoices import LateInvoice
from evergreen.domain.plans import Plan


class Status(StrEnum):
    ACTIVE = "active"
    CANCELED = "canceled"
    INCOMPLETE = "incomplete"
    INCOMPLETE_EXPIRED = "incomplete_expired"
    PAST_DUE = "past_due"
    PAUSED = "paused"
    TRIALING = "trialing"
    UNPAID = "unpaid"


@dataclass(frozen=True, slots=True)
class Subscription:
    id: str
    status: Status
    plan: Plan
    seats: int
    created: datetime
    period_start: datetime
    period_end: datetime
    trial_end: datetime | None = None
    cancel_at: datetime | None = None
    cancel_reason: str | None = None
    ended_at: datetime | None = None
    late_invoice: LateInvoice | None = None
