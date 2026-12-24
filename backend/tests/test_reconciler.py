import json
from collections.abc import Callable, Container, Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from io import StringIO
from itertools import count
from types import ModuleType
from typing import Any

import boto3
import pytest
from api_tools import KEY, save_parameter
from fake_stripe import FakeStripe
from lambda_tools import context, create_bus, from_stream, heard, listen, load
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, SimulatedStripe, subscribed
from tables import MODULE, TABLE, Table, create_table, read_rows

from evergreen.adapters import comparison_table, stripe_client
from evergreen.adapters.demo_table import DemoTable
from evergreen.domain.changes import OldVersionError
from evergreen.domain.customers import ClockMove, Customer, Latest
from evergreen.domain.plans import FREE, PRO, TEAM
from evergreen.processor.process import process

PROCESSOR_KEY = "/evergreen/test/stripe/processor-key"
ME = Customer("customer-1", CUSTOMER, CLOCK)
ABOUT_ME = {"CUSTOMER#customer-1", f"STRIPE#{CUSTOMER}", f"STRIPE#{CLOCK}"}
NEW_WITH_EVERY_ENTRY = {"version", "saved_at", "event_id"}
DAY = timedelta(days=1)


class Night:
    def __init__(self, module: ModuleType, patch: pytest.MonkeyPatch) -> None:
        self.module = module
        self.table = Table()
        self.stripe = SimulatedStripe(on_a_test_clock=True)
        self.others: list[Customer] = []
        self.handled = 0
        self.ticks = count()
        self.pauses: list[float] = []
        self.meanwhile: Callable[[], None] = lambda: None
        self.output = StringIO()
        for handler in module.logger.handlers:
            patch.setattr(handler, "stream", self.output)
        patch.setattr(module, "sleep", self.pause)
        ours = replace(module.comparison, billing=self, subscribers=self, clock=self.clock)
        patch.setattr(module, "comparison", ours)

    def clock(self) -> datetime:
        return self.stripe.clock() + timedelta(microseconds=next(self.ticks))

    def pause(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.meanwhile()

    def latest(self, customer: Customer) -> Latest:
        return self.stripe.latest(customer)

    def unknown(self, known: Container[str], _now: datetime) -> list[Customer]:
        return [each for each in self.others if each.id not in known]

    def handle_events(self) -> None:
        waiting = self.stripe.events[self.handled :]
        self.table.receive(waiting)
        for event in waiting:
            process(event.id, self.table, self.stripe, self.clock)
        self.handled += len(waiting)

    def run(self) -> dict[str, Any]:
        self.pauses.clear()
        report: dict[str, Any] = self.module.handler({}, context())
        return report

    def found(self) -> dict[str, list[str]]:
        return {each["customer_id"]: each["fields"] for each in self.run()["differences"]}

    def rows(self) -> dict[tuple[str, str], dict[str, Any]]:
        return {
            (row["pk"], row["sk"]): {
                name: value for name, value in row.items() if name not in NEW_WITH_EVERY_ENTRY
            }
            for row in read_rows()
            if row["pk"] in ABOUT_ME and not row["sk"].startswith("TIMELINE#")
        }

    def delete(self, partition: str, sort: str) -> None:
        [row] = [
            row for row in read_rows() if row["pk"] == partition and row["sk"].startswith(sort)
        ]
        boto3.client("dynamodb").delete_item(
            TableName=TABLE, Key={"pk": {"S": row["pk"]}, "sk": {"S": row["sk"]}}
        )

    @property
    def me(self) -> Customer:
        customer = self.table.account(ME.id, self.clock())
        assert customer
        return customer

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch, stripe: FakeStripe) -> Iterator[ModuleType]:
    monkeypatch.setattr(stripe_client, "RequestsClient", lambda **_: stripe)
    stripe_client.client_for.cache_clear()
    with mock_aws():
        create_table()
        save_parameter(PROCESSOR_KEY, KEY)
        monkeypatch.setenv("STRIPE_KEY_PARAMETER", PROCESSOR_KEY)
        monkeypatch.setenv("TABLE_NAME", TABLE)
        yield load("reconciler")
    stripe_client.client_for.cache_clear()


@pytest.fixture
def night(module: ModuleType, monkeypatch: pytest.MonkeyPatch) -> Night:
    night = Night(module, monkeypatch)
    night.stripe = subscribed()
    night.table.register(ME, night.clock())
    night.handle_events()
    return night


def test_nothing_changes_when_everything_is_the_same(night: Night) -> None:
    before = night.table.timeline

    report = night.run()

    assert (report["compared"], report["differences"], report["failed"]) == (1, [], [])
    assert night.pauses == []
    assert night.table.timeline == before


@pytest.mark.parametrize(
    ("partition", "sort", "fields"),
    [
        ("CUSTOMER#customer-1", "NOW#PROFILE", ["profile"]),
        ("CUSTOMER#customer-1", "NOW#SUBSCRIPTION", ["subscription"]),
        ("CUSTOMER#customer-1", "NOW#ACCESS", ["access"]),
        ("CUSTOMER#customer-1", "INVOICE#", ["invoice in_1"]),
        (f"STRIPE#{CUSTOMER}", "STRIPE", [f"lookup {CUSTOMER}"]),
        (f"STRIPE#{CLOCK}", "STRIPE", [f"lookup {CLOCK}"]),
    ],
)
def test_a_deleted_row_is_found_and_fixed(
    night: Night, partition: str, sort: str, fields: list[str]
) -> None:
    night.others = [replace(ME, created_at=night.me.created_at)]
    before, version = night.rows(), night.me.version
    night.delete(partition, sort)

    assert night.found() == {"customer-1": fields}

    assert night.rows() == before
    assert night.me.version == version + 1
    newest = night.table.timeline[-1]
    assert newest["event"]["source"] == "reconciliation"
    assert newest["version"] == version + 1
    assert newest["changed"] == []
    assert night.found() == {}


def test_everything_about_a_customer_can_be_rebuilt(night: Night) -> None:
    night.others = [replace(ME, created_at=night.me.created_at)]
    before = night.rows()
    for partition, sort in before:
        night.delete(partition, sort)

    [fields] = night.found().values()

    assert {"profile", "subscription", "access", "invoice in_1"} < set(fields)
    assert night.rows() == before
    assert night.me.state.access.plan is PRO


def test_a_missed_event_is_corrected(night: Night) -> None:
    night.stripe.cancel()

    [fields] = night.found().values()

    assert fields[:2] == ["subscription.cancel_reason", "subscription.ended_at"]
    assert night.me.state.access.plan is FREE
    assert night.pauses == [90]
    assert night.found() == {}


def test_the_listeners_hear_about_a_correction(
    night: Night, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_bus()
    monkeypatch.setenv("EVENT_BUS_NAME", "evergreen-test-billing")
    patterns = json.loads((MODULE / "listeners.json").read_text())
    queues = {name: listen(pattern, name) for name, pattern in patterns.items()}
    publisher = load("publisher")
    publisher.handler(from_stream(), context())
    for queue in queues.values():
        heard(queue)

    night.stripe.fail_the_next_payment()
    night.run()
    publisher.handler(from_stream(), context())

    sources = {
        name: {event["detail"]["event"]["source"] for event in heard(queue)}
        for name, queue in queues.items()
    }
    assert {name for name, found in sources.items() if "reconciliation" in found} == {
        "notifier",
        "watcher",
    }


def test_events_on_their_way_are_not_a_difference(night: Night) -> None:
    night.stripe.change_plan(TEAM)
    night.meanwhile = night.handle_events

    assert night.found() == {}

    assert night.me.state.access.plan is TEAM
    assert {entry["event"]["source"] for entry in night.table.timeline} == {"stripe"}


def test_a_customer_who_keeps_changing_is_left_alone(night: Night) -> None:
    def change_again() -> None:
        night.handle_events()
        night.stripe.change_plan(PRO if night.me.state.access.plan is TEAM else TEAM)

    night.meanwhile = change_again
    night.stripe.change_plan(TEAM)

    report = night.run()

    assert (report["differences"], report["failed"]) == ([], [])
    assert night.pauses == [90, 90]


def test_a_clock_that_still_moves_is_left_alone(night: Night) -> None:
    now = night.clock()
    move = ClockMove(to=now + DAY, given_up_at=now + timedelta(minutes=10))
    DemoTable(boto3.client("dynamodb"), TABLE).save_move(night.me, move)
    night.stripe.skip(DAY)

    assert night.found() == {}


def test_an_event_that_arrives_during_the_correction_wins(
    night: Night, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = night.module.comparison.table
    correct = table.correct

    def too_late(*asked: object) -> None:
        night.handle_events()
        correct(*asked)

    monkeypatch.setattr(type(table), "correct", lambda _, *asked: too_late(*asked))
    night.stripe.cancel()

    assert night.found() == {}

    assert night.me.state.access.plan is FREE
    assert {entry["event"]["source"] for entry in night.table.timeline} == {"stripe"}


def test_a_customer_that_can_not_be_compared_does_not_stop_the_rest(
    night: Night, monkeypatch: pytest.MonkeyPatch
) -> None:
    night.table.register(Customer("customer-2", "cus_2", "clock_2"), night.clock())
    night.stripe.cancel()
    latest = night.stripe.latest

    def busy(customer: Customer) -> Latest:
        if customer.id == "customer-2":
            raise OldVersionError("StripeFailedError: APIError 500 req_1")
        return latest(customer)

    monkeypatch.setattr(night, "latest", busy)

    report = night.run()

    assert [each["customer_id"] for each in report["differences"]] == ["customer-1"]
    assert report["failed"] == ["customer-2"]
    assert night.pauses == [90, 90]
    *_, last = night.log
    assert last["message"] == "Compared with Stripe"
    assert (last["compared"], last["differences"], last["failed"]) == (2, 1, 1)
    assert [line["message"] for line in night.log].count("Corrected a customer") == 1
    assert {line["level"] for line in night.log} == {"INFO", "WARNING"}


def test_a_short_problem_is_not_a_failure(night: Night, monkeypatch: pytest.MonkeyPatch) -> None:
    latest, problems = night.stripe.latest, [OldVersionError()]

    def busy(customer: Customer) -> Latest:
        if problems:
            raise problems.pop()
        return latest(customer)

    monkeypatch.setattr(night, "latest", busy)

    report = night.run()

    assert (report["differences"], report["failed"]) == ([], [])
    assert night.pauses == [90]


@pytest.mark.parametrize(
    ("failing", "corrected"), [({1}, True), ({2}, True), ({3}, True), ({1, 2}, False)]
)
def test_a_difference_is_not_lost_when_a_look_fails(
    night: Night, monkeypatch: pytest.MonkeyPatch, failing: set[int], *, corrected: bool
) -> None:
    latest, looks = night.stripe.latest, count(1)

    def busy(customer: Customer) -> Latest:
        if next(looks) in failing:
            raise OldVersionError
        return latest(customer)

    monkeypatch.setattr(night, "latest", busy)
    night.stripe.cancel()

    report = night.run()

    names = [each["customer_id"] for each in report["differences"]]
    assert (names, report["failed"]) == (["customer-1"], []) if corrected else ([], ["customer-1"])


def test_a_new_account_without_events_is_fine(module: ModuleType, monkeypatch: Any) -> None:  # noqa: ANN401
    night = Night(module, monkeypatch)
    night.table.register(ME, night.clock())

    assert night.found() == {}

    night.stripe.skip(DAY)
    assert night.found() == {"customer-1": ["clock"]}
    assert night.me.state.clock == night.stripe.time


def test_everybody_is_compared(night: Night, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(comparison_table, "CUSTOMERS_AT_ONCE", 2)
    names = [f"customer-{number}" for number in range(2, 7)]
    for name in names:
        night.table.register(Customer(name, f"cus_{name}", f"clock_{name}"), night.clock())

    report = night.run()

    assert report["compared"] == 6
    assert {each["customer_id"] for each in report["differences"]} == set(names)


def test_accounts_that_ended_are_not_compared(night: Night) -> None:
    ends = night.clock() - DAY
    night.table.register(Customer("customer-2", "cus_2", "clock_2", expires_at=ends), ends - DAY)
    night.others = [Customer("customer-3", "cus_3", "clock_3", ends - DAY, ends)]

    report = night.run()

    assert (report["compared"], report["differences"], report["failed"]) == (2, [], [])


def test_the_report_is_kept_for_a_month(night: Night) -> None:
    night.stripe.cancel()

    report = night.run()

    [row] = [row for row in read_rows() if row["pk"] == "RECONCILIATION"]
    started = datetime.fromisoformat(report["started_at"])
    assert row["sk"] == report["started_at"]
    assert row["expires_at"] == int((started + 30 * DAY).timestamp())
    assert {name: row[name] for name in report} == report


def test_stripe_knows_the_subscribers_of_an_environment(
    module: ModuleType, stripe: FakeStripe
) -> None:
    now = datetime.now().astimezone()

    def add(name: str, *, age: float = 0, subscribes: bool = True) -> str:
        clock = stripe.add(stripe.clocks, "clock", "test_helpers.test_clock", {"name": name})
        clock["created"] -= int(age)
        customer = stripe.add(stripe.customers, "cus", "customer", {"test_clock": clock["id"]})
        if subscribes:
            stripe.subscribe(customer["id"])
        clock_id: str = clock["id"]
        return clock_id

    add("evergreen/test/demo-known")
    lost = add("evergreen/test/demo-lost", age=3600)
    add("evergreen/test/demo-old", age=25 * 3600)
    add("evergreen/test/demo-free", subscribes=False)
    add("evergreen/staging/demo-other")
    add("My own test")

    [found] = module.comparison.subscribers.unknown({"demo-known"}, now)

    assert (found.id, found.stripe_id, found.clock_id) == ("demo-lost", "cus_2", lost)
    assert found.created_at
    assert found.expires_at == found.created_at + DAY
    assert abs(now - found.created_at - timedelta(hours=1)) < timedelta(seconds=10)


def test_a_customer_is_compared_with_the_real_client(
    module: ModuleType, stripe: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = module.now()
    clock = stripe.add(
        stripe.clocks, "clock", "test_helpers.test_clock", {"name": "evergreen/test/demo-1"}
    )
    clock["frozen_time"] = int(now.timestamp())
    customer = stripe.add(stripe.customers, "cus", "customer", {"test_clock": clock["id"]})
    stripe.subscribe(customer["id"])
    monkeypatch.setattr(module, "sleep", lambda _: None)

    report = module.handler({}, context())

    [difference] = report["differences"]
    assert difference["customer_id"] == "demo-1"
    saved = Table().account("demo-1", now)
    assert saved
    assert saved.state.access.plan is PRO
