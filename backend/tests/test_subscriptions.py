import pytest

from accounts import on, plan
from evergreen.domain.plans import PRO


@pytest.mark.parametrize(
    ("start", "end", "months", "renewal"),
    [
        ("2027-01-08", "2027-02-08", 0, "2027-02-08"),
        ("2027-01-08", "2027-02-08", 3, "2027-05-08"),
        ("2027-01-08", "2027-02-08", 11, "2028-01-08"),
        ("2027-10-08", "2027-11-08", 1, "2027-12-08"),
        ("2027-01-31", "2027-02-28", 1, "2027-03-31"),
        ("2027-02-28", "2027-03-31", 1, "2027-04-30"),
        ("2026-12-30", "2027-01-30", 1, "2027-02-28"),
        ("2027-12-30", "2028-01-30", 1, "2028-02-29"),
    ],
)
def test_a_plan_renews_on_the_same_day_of_every_month(
    start: str, end: str, months: int, renewal: str
) -> None:
    assert plan(PRO, start, end).renewal(months) == on(renewal)
