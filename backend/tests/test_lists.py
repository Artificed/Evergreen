from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import boto3
import pytest
from moto import mock_aws
from tables import LISTED_VALUES, TABLE, Table, create_table

from evergreen.adapters.failed_events import FailedEvents
from evergreen.adapters.lists import List, Lists
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer
from evergreen.domain.events import Failure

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


def fail(table: Table, event_id: str, group: str, at: datetime) -> None:
    table.receive([StoredEvent(event_id, "invoice.paid", group, NOW, NOW, "in_1")])
    failures = FailedEvents(boto3.client("dynamodb"), TABLE)
    failures.note(Failure(event_id, group, "StripeFailedError", 3, at))


def test_failed_events_are_together_for_each_customer(table: Table, lists: Lists) -> None:
    fail(table, "evt_1", "cus_1", NOW)
    fail(table, "evt_2", "cus_2", NOW + HOUR)
    fail(table, "evt_3", "cus_1", NOW + 2 * HOUR)
    fail(table, "evt_4", "cus_10", NOW + 3 * HOUR)

    everyone = ids(lists, List.FAILED_EVENTS)
    assert sorted(each for page in everyone for each in page) == [
        "evt_1",
        "evt_2",
        "evt_3",
        "evt_4",
    ]
    assert ids(lists, List.FAILED_EVENTS, start="cus_1#") == [["evt_3", "evt_1"]]
    assert ids(lists, List.FAILED_EVENTS, limit=1, start="cus_1#") == [["evt_3"], ["evt_1"]]
    assert ids(lists, List.FAILED_EVENTS, start="cus_3#") == [[]]


def test_an_event_that_fails_again_is_listed_once(table: Table, lists: Lists) -> None:
    fail(table, "evt_1", "cus_1", NOW)
    fail(table, "evt_1", "cus_1", NOW + HOUR)

    [row] = lists.newest(List.FAILED_EVENTS, 10).items

    assert row["failed_at"] == (NOW + HOUR).isoformat()
    assert (row["type"], row["group"], row["tries"]) == ("invoice.paid", "cus_1", 3)
    assert "body" not in row


def test_an_event_that_nobody_stored_is_not_listed(lists: Lists) -> None:
    failures = FailedEvents(boto3.client("dynamodb"), TABLE)
    failures.note(Failure("evt_1", "cus_1", "MissingEventError", 3, NOW))

    assert ids(lists, List.FAILED_EVENTS) == [[]]
