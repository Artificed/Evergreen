from collections.abc import Iterator
from dataclasses import replace

import boto3
import pytest
from moto import mock_aws
from saved_customers import DAY, NOW, make_customer
from tables import TABLE, create_table, read_rows

from evergreen.adapters.wait_table import KEEP_WAITS, WaitTable
from evergreen.domain.late_payments import Step, Wait

WAIT = Wait("demo-1", "in_2", Step.REMINDER, "token-1")
CUSTOMER = make_customer()


@pytest.fixture
def waits() -> Iterator[WaitTable]:
    with mock_aws():
        create_table()
        yield WaitTable(boto3.client("dynamodb"), TABLE)


def test_a_wait_is_saved_until_it_is_finished(waits: WaitTable) -> None:
    waits.save(WAIT, CUSTOMER, NOW)
    waits.save(replace(WAIT, invoice_id="in_3"), CUSTOMER, NOW)
    waits.save(replace(WAIT, customer_id="demo-2"), CUSTOMER, NOW)

    waits.finish(WAIT)

    assert waits.waiting("demo-1") == [replace(WAIT, invoice_id="in_3")]
    assert waits.waiting("demo-2") == [replace(WAIT, customer_id="demo-2")]
    assert waits.waiting("demo-3") == []
    assert waits.steps("demo-1") == {"in_3": Step.REMINDER}
    assert waits.steps("demo-3") == {}


def test_an_older_token_never_removes_a_newer_one(waits: WaitTable) -> None:
    newer = Wait("demo-1", "in_2", Step.READ_ONLY, "token-2")
    waits.save(WAIT, CUSTOMER, NOW)
    waits.save(newer, CUSTOMER, NOW)

    waits.finish(WAIT)

    assert waits.waiting("demo-1") == [newer]


def test_a_wait_can_be_finished_twice(waits: WaitTable) -> None:
    waits.save(WAIT, CUSTOMER, NOW)

    for _ in range(2):
        waits.finish(WAIT)

    assert waits.waiting("demo-1") == []


def test_the_row_goes_away_with_the_account(waits: WaitTable) -> None:
    waits.save(WAIT, CUSTOMER, NOW)
    [row] = read_rows()
    assert row["expires_at"] == int((NOW + DAY).timestamp())

    waits.save(WAIT, replace(CUSTOMER, expires_at=None), NOW)
    [row] = read_rows()
    assert row["expires_at"] == int((NOW + KEEP_WAITS).timestamp())
