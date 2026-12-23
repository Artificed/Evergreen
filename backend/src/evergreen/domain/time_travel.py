from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from evergreen.domain.plan_changes import Live, check_paid

UNTIL_THE_INVOICE_IS_CHARGED = timedelta(hours=1, minutes=5)
MOVE_LASTS = timedelta(minutes=10)


class Skip(StrEnum):
    DAY = "day"
    WEEK = "week"
    RENEWAL = "renewal"


@dataclass(frozen=True, slots=True)
class DemoClock:
    time: datetime
    is_moving: bool


def after(skip: Skip, time: datetime, live: Live | None) -> datetime:
    if skip is Skip.RENEWAL:
        return check_paid(live).subscription.period_end + UNTIL_THE_INVOICE_IS_CHARGED
    return time + timedelta(days=1 if skip is Skip.DAY else 7)
