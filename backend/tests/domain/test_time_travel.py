from datetime import timedelta

import pytest
from saved_customers import DAY, NOW, make_subscription

from evergreen.domain.time_travel import Skip, days_later


@pytest.mark.parametrize(("skip", "days"), [(Skip.DAY, 1), (Skip.WEEK, 7)])
@pytest.mark.parametrize(
    ("minutes", "expected"), [(-1, -1), (0, 65), (30, 65), (64, 65), (65, 65), (90, 90)]
)
def test_the_clock_never_stops_between_a_new_month_and_its_payment(
    skip: Skip, days: int, minutes: int, expected: int
) -> None:
    ends = NOW + days * DAY - timedelta(minutes=minutes)
    target = days_later(skip, NOW, make_subscription(period_end=ends))
    assert target == ends + timedelta(minutes=expected)


def test_without_a_subscription_the_clock_moves_by_whole_days() -> None:
    assert days_later(Skip.WEEK, NOW, None) == NOW + 7 * DAY
