from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

import boto3
import pytest
from moto import mock_aws
from tables import LISTED_VALUES, TABLE, Table, create_table

from evergreen.adapters.event_store import FailedEvents
from evergreen.adapters.lists import Lists
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer
from evergreen.domain.events import Failure
from evergreen.domain.records import Page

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


def every_page(read: Callable[..., Page[Any]], limit: int = 2) -> list[list[Any]]:
    pages, position = [], None
    while True:
        page = read(NOW, limit, position)
        pages.append([item if isinstance(item, str) else item["id"] for item in page.items])
        position = page.next_position
        if position is None:
            return pages


def sign_up(table: Table, number: int, lasts: timedelta = 24 * HOUR) -> None:
    created = NOW - timedelta(minutes=100 - number)
    customer = Customer(f"demo-{number}", f"cus_{number}", expires_at=created + lasts)
    table.register(customer, created)


def test_the_newest_customer_comes_first(table: Table, lists: Lists) -> None:
    for number in (1, 3, 2):
        sign_up(table, number)

    assert every_page(lists.customer_ids) == [["demo-3", "demo-2"], ["demo-1"]]
    assert every_page(lists.customer_ids, limit=3) == [["demo-3", "demo-2", "demo-1"]]


def test_customers_whose_account_ended_leave_no_gaps(table: Table, lists: Lists) -> None:
    for number in range(9):
        sign_up(table, number, lasts=24 * HOUR if number in {1, 5, 6} else HOUR)

    assert every_page(lists.customer_ids) == [["demo-6", "demo-5"], ["demo-1"]]


def test_a_list_can_be_empty(lists: Lists) -> None:
    assert every_page(lists.customer_ids) == [[]]
    assert every_page(lists.failed_events) == [[]]


def fail(table: Table, event_id: str, group: str, at: datetime) -> None:
    table.receive([StoredEvent(event_id, "invoice.paid", group, NOW, NOW, "in_1")])
    failures = FailedEvents(boto3.client("dynamodb"), TABLE)
    failures.note(Failure(event_id, group, "StripeFailedError", 3, at))


def test_the_newest_failed_event_comes_first(table: Table, lists: Lists) -> None:
    table.register(Customer("demo-1", "cus_1", clock_id="clock_1"), NOW)
    table.register(Customer("demo-10", "cus_10"), NOW)
    fail(table, "evt_1", "cus_1", NOW)
    fail(table, "evt_2", "cus_10", NOW + HOUR)
    fail(table, "evt_3", "clock_1", NOW + 2 * HOUR)
    fail(table, "evt_4", "cus_2", NOW + 3 * HOUR)

    mine = partial(lists.failed_events_of, "demo-1")
    assert every_page(lists.failed_events) == [["evt_4", "evt_3"], ["evt_2", "evt_1"]]
    assert every_page(mine) == [["evt_3", "evt_1"]]
    assert every_page(mine, limit=1) == [["evt_3"], ["evt_1"]]
    assert every_page(partial(lists.failed_events_of, "demo-2")) == [[]]
    assert every_page(partial(lists.failed_events_of, "")) == [[]]


def test_failed_events_of_others_only_take_a_few_queries(table: Table) -> None:
    client, queries = boto3.client("dynamodb"), []
    client.meta.events.register("before-call.dynamodb.Query", lambda **call: queries.append(call))
    table.register(Customer("demo-1", "cus_1"), NOW)
    fail(table, "evt_0", "cus_1", NOW)
    for number in range(1, 41):
        fail(table, f"evt_{number}", "cus_2", NOW + number * HOUR)

    assert every_page(partial(Lists(client, TABLE).failed_events_of, "demo-1")) == [["evt_0"]]
    assert len(queries) == 4


def test_a_failed_event_only_shows_a_few_values(table: Table, lists: Lists) -> None:
    table.register(Customer("demo-1", "cus_1"), NOW)
    fail(table, "evt_1", "cus_1", NOW)
    fail(table, "evt_1", "cus_1", NOW + HOUR)

    [row] = lists.failed_events(NOW, 10).items

    assert row.keys() == {*LISTED_VALUES, "pk", "sk", "id", "listed_in", "listed_by"}
    assert (row["type"], row["customer_id"], row["tries"]) == ("invoice.paid", "demo-1", 3)
    assert row["failed_at"] == (NOW + HOUR).isoformat()
    assert "body" not in LISTED_VALUES


def test_an_event_of_somebody_unknown_is_listed_too(table: Table, lists: Lists) -> None:
    fail(table, "evt_1", "cus_1", NOW)

    [row] = lists.failed_events(NOW, 10).items

    assert (row["id"], row["customer_id"]) == ("evt_1", None)


def test_an_event_that_nobody_stored_is_not_listed(lists: Lists) -> None:
    failures = FailedEvents(boto3.client("dynamodb"), TABLE)
    failures.note(Failure("evt_1", "cus_1", "MissingEventError", 3, NOW))

    assert every_page(lists.failed_events) == [[]]
