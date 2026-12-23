from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import boto3
import pytest
from moto import mock_aws
from tables import LISTED_VALUES, TABLE, Table, create_table

from evergreen.adapters.lists import List, Lists
from evergreen.domain.customers import Customer

NOW = datetime(2026, 12, 23, 10, 30, 0, 123456, tzinfo=UTC)
HOUR = timedelta(hours=1)


@pytest.fixture
def table() -> Iterator[Table]:
    with mock_aws():
        create_table()
        yield Table()


@pytest.fixture
def lists(table: Table) -> Lists:  # noqa: ARG001
    return Lists(boto3.client("dynamodb"), TABLE)


def ids(lists: Lists, which: List, limit: int = 2, start: str = "") -> list[list[str]]:
    pages, position = [], None
    while True:
        page = lists.newest(which, limit, position, start)
        pages.append([row["pk"].partition("#")[2] for row in page.items])
        position = page.next_position
        if position is None:
            return pages


def test_the_newest_customer_comes_first(table: Table, lists: Lists) -> None:
    for number in (1, 3, 2):
        customer = Customer(f"demo-{number}", f"cus_{number}", expires_at=NOW + 24 * HOUR)
        table.register(customer, NOW + number * HOUR)

    assert ids(lists, List.CUSTOMERS) == [["demo-3", "demo-2"], ["demo-1"]]
    assert ids(lists, List.CUSTOMERS, limit=3) == [["demo-3", "demo-2", "demo-1"]]


def test_a_list_can_be_empty(lists: Lists) -> None:
    assert ids(lists, List.CUSTOMERS) == [[]]


def test_a_list_only_shows_a_few_values(table: Table, lists: Lists) -> None:
    table.register(Customer("demo-1", "cus_1", expires_at=NOW + 24 * HOUR), NOW)

    [row] = lists.newest(List.CUSTOMERS, 10).items

    assert "body" not in LISTED_VALUES
    assert row.keys() == {"pk", "sk", "listed_in", "listed_by", "expires_at"}
