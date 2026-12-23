from calendar import monthrange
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

    def renewal(self, months_later: int) -> datetime:
        years, month = divmod(self.period_end.month - 1 + months_later, 12)
        year, month = self.period_end.year + years, month + 1
        same_day = max(self.period_start.day, self.period_end.day)
        longest = monthrange(year, month)[1]
        return self.period_end.replace(year=year, month=month, day=min(same_day, longest))
