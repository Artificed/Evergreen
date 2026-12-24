from collections.abc import Iterator
from datetime import datetime, timedelta

import boto3
import pytest
from moto import mock_aws
from saved_customers import DAY, NOW
from tables import TABLE, create_table, read_rows

from evergreen.adapters.model_budget import ModelBudget
from evergreen.domain.questions import DAILY_BUDGET_MICRO_DOLLARS, MAX_ANSWER_MICRO_DOLLARS

TODAY = NOW.replace(hour=12)


@pytest.fixture
def budget() -> Iterator[ModelBudget]:
    with mock_aws():
        create_table()
        yield ModelBudget(boto3.client("dynamodb"), TABLE)


def used(day: datetime) -> int:
    [row] = [row for row in read_rows() if row["pk"] == f"LIMIT#ASSISTANT#{day.date()}"]
    return int(row["used"])


def test_the_rest_of_the_money_is_given_back(budget: ModelBudget) -> None:
    assert budget.hold(TODAY)
    assert used(TODAY) == MAX_ANSWER_MICRO_DOLLARS

    share = budget.settle(TODAY, 350)

    assert used(TODAY) == 350
    assert share == 350 / DAILY_BUDGET_MICRO_DOLLARS


def test_no_question_goes_over_the_money_of_a_day(budget: ModelBudget) -> None:
    held = 0
    while budget.hold(TODAY):
        held += 1

    assert held == DAILY_BUDGET_MICRO_DOLLARS // MAX_ANSWER_MICRO_DOLLARS
    assert used(TODAY) <= DAILY_BUDGET_MICRO_DOLLARS
    assert budget.hold(TODAY + DAY)


def test_an_answer_after_midnight_counts_for_the_day_of_the_question(budget: ModelBudget) -> None:
    late = TODAY.replace(hour=23, minute=59)
    budget.hold(late)
    budget.hold(late + timedelta(minutes=2))

    budget.settle(late, 100)

    assert used(late) == 100
    assert used(late + timedelta(minutes=2)) == MAX_ANSWER_MICRO_DOLLARS
