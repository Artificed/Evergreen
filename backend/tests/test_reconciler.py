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
CUSTOMER_1 = Customer("customer-1", CUSTOMER, CLOCK)
ABOUT_THE_CUSTOMER = {"CUSTOMER#customer-1", f"STRIPE#{CUSTOMER}", f"STRIPE#{CLOCK}"}
NEW_WITH_EVERY_ENTRY = {"version", "saved_at", "event_id"}
DAY = timedelta(days=1)


class Reconciler:
    def __init__(self, module: ModuleType, patch: pytest.MonkeyPatch) -> None:
        self.module = module
        self.table = Table()
        self.stripe = SimulatedStripe(on_a_test_clock=True)
        self.others: list[Customer] = []
        self.handled = 0
        self.ticks = count()
        self.pauses: list[float] = []
        self.on_pause: Callable[[], None] = lambda: None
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
        self.on_pause()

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
            if row["pk"] in ABOUT_THE_CUSTOMER and not row["sk"].startswith("TIMELINE#")
        }

    def delete(self, partition: str, sort: str) -> None:
        [row] = [
            row for row in read_rows() if row["pk"] == partition and row["sk"].startswith(sort)
        ]
        boto3.client("dynamodb").delete_item(
            TableName=TABLE, Key={"pk": {"S": row["pk"]}, "sk": {"S": row["sk"]}}
        )

    @property
    def customer(self) -> Customer:
        customer = self.table.customer(CUSTOMER_1.id, self.clock())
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
def reconciler(module: ModuleType, monkeypatch: pytest.MonkeyPatch) -> Reconciler:
    reconciler = Reconciler(module, monkeypatch)
    reconciler.stripe = subscribed()
    reconciler.table.register(CUSTOMER_1, reconciler.clock())
    reconciler.handle_events()
    return reconciler


def test_nothing_changes_when_everything_is_the_same(reconciler: Reconciler) -> None:
    before = reconciler.table.timeline

    report = reconciler.run()

    assert (report["compared"], report["differences"], report["failed"]) == (1, [], [])
    assert reconciler.pauses == []
    assert reconciler.table.timeline == before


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
    reconciler: Reconciler, partition: str, sort: str, fields: list[str]
) -> None:
    reconciler.others = [replace(CUSTOMER_1, created_at=reconciler.customer.created_at)]
    before, version = reconciler.rows(), reconciler.customer.version
    reconciler.delete(partition, sort)

    assert reconciler.found() == {"customer-1": fields}

    assert reconciler.rows() == before
    assert reconciler.customer.version == version + 1
    newest = reconciler.table.timeline[-1]
    assert newest["event"]["source"] == "reconciliation"
    assert newest["version"] == version + 1
    assert newest["changed"] == []
    assert reconciler.found() == {}


def test_everything_about_a_customer_can_be_rebuilt(reconciler: Reconciler) -> None:
    reconciler.others = [replace(CUSTOMER_1, created_at=reconciler.customer.created_at)]
    before = reconciler.rows()
    for partition, sort in before:
        reconciler.delete(partition, sort)

    [fields] = reconciler.found().values()

    assert {"profile", "subscription", "access", "invoice in_1"} < set(fields)
    assert reconciler.rows() == before
    assert reconciler.customer.state.access.plan is PRO


def test_a_missed_event_is_corrected(reconciler: Reconciler) -> None:
    reconciler.stripe.cancel()

    [fields] = reconciler.found().values()

    assert fields[:2] == ["subscription.cancel_reason", "subscription.ended_at"]
    assert reconciler.customer.state.access.plan is FREE
    assert reconciler.pauses == [90]
    assert reconciler.found() == {}


def test_the_listeners_hear_about_a_correction(
    reconciler: Reconciler, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_bus()
    monkeypatch.setenv("EVENT_BUS_NAME", "evergreen-test-billing")
    patterns = json.loads((MODULE / "listeners.json").read_text())
    queues = {name: listen(pattern, name) for name, pattern in patterns.items()}
    publisher = load("publisher")
    publisher.handler(from_stream(), context())
    for queue in queues.values():
        heard(queue)

    reconciler.stripe.fail_the_next_payment()
    reconciler.run()
    publisher.handler(from_stream(), context())

    sources = {
        name: {event["detail"]["event"]["source"] for event in heard(queue)}
        for name, queue in queues.items()
    }
    assert {name for name, found in sources.items() if "reconciliation" in found} == {
        "notifier",
        "watcher",
    }


def test_events_on_their_way_are_not_a_difference(reconciler: Reconciler) -> None:
    reconciler.stripe.change_plan(TEAM)
    reconciler.on_pause = reconciler.handle_events

    assert reconciler.found() == {}

    assert reconciler.customer.state.access.plan is TEAM
    assert {entry["event"]["source"] for entry in reconciler.table.timeline} == {"stripe"}


def test_a_customer_who_keeps_changing_is_left_alone(reconciler: Reconciler) -> None:
    def change_again() -> None:
        reconciler.handle_events()
        reconciler.stripe.change_plan(
            PRO if reconciler.customer.state.access.plan is TEAM else TEAM
        )

    reconciler.on_pause = change_again
    reconciler.stripe.change_plan(TEAM)

    report = reconciler.run()

    assert (report["differences"], report["failed"]) == ([], [])
    assert reconciler.pauses == [90, 90]


def test_a_clock_that_still_moves_is_left_alone(reconciler: Reconciler) -> None:
    now = reconciler.clock()
    move = ClockMove(to=now + DAY, given_up_at=now + timedelta(minutes=10))
    DemoTable(boto3.client("dynamodb"), TABLE).save_move(reconciler.customer, move)
    reconciler.stripe.skip(DAY)

    assert reconciler.found() == {}


def test_an_event_that_arrives_during_the_correction_wins(
    reconciler: Reconciler, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = reconciler.module.comparison.table
    correct = table.correct

    def too_late(*asked: object) -> None:
        reconciler.handle_events()
        correct(*asked)

    monkeypatch.setattr(type(table), "correct", lambda _, *asked: too_late(*asked))
    reconciler.stripe.cancel()

    assert reconciler.found() == {}

    assert reconciler.customer.state.access.plan is FREE
    assert {entry["event"]["source"] for entry in reconciler.table.timeline} == {"stripe"}


def test_a_customer_that_can_not_be_compared_does_not_stop_the_rest(
    reconciler: Reconciler, monkeypatch: pytest.MonkeyPatch
) -> None:
    reconciler.table.register(Customer("customer-2", "cus_2", "clock_2"), reconciler.clock())
    reconciler.stripe.cancel()
    latest = reconciler.stripe.latest

    def busy(customer: Customer) -> Latest:
        if customer.id == "customer-2":
            raise OldVersionError("StripeFailedError: APIError 500 req_1")
        return latest(customer)

    monkeypatch.setattr(reconciler, "latest", busy)

    report = reconciler.run()

    assert [each["customer_id"] for each in report["differences"]] == ["customer-1"]
    assert report["failed"] == ["customer-2"]
    assert reconciler.pauses == [90, 90]
    *_, last = reconciler.log
    assert last["message"] == "Compared with Stripe"
    assert (last["compared"], last["differences"], last["failed"]) == (2, 1, 1)
    assert [line["message"] for line in reconciler.log].count("Corrected a customer") == 1
    assert {line["level"] for line in reconciler.log} == {"INFO", "WARNING"}


def test_a_customer_is_compared_again_after_an_error(
    reconciler: Reconciler, monkeypatch: pytest.MonkeyPatch
) -> None:
    latest, problems = reconciler.stripe.latest, [OldVersionError()]

    def busy(customer: Customer) -> Latest:
        if problems:
            raise problems.pop()
        return latest(customer)

    monkeypatch.setattr(reconciler, "latest", busy)

    report = reconciler.run()

    assert (report["differences"], report["failed"]) == ([], [])
    assert reconciler.pauses == [90]


@pytest.mark.parametrize(
    ("failing", "corrected"), [({1}, True), ({2}, True), ({3}, True), ({1, 2}, False)]
)
def test_a_difference_survives_one_failed_comparison(
    reconciler: Reconciler, monkeypatch: pytest.MonkeyPatch, failing: set[int], *, corrected: bool
) -> None:
    latest, looks = reconciler.stripe.latest, count(1)

    def busy(customer: Customer) -> Latest:
        if next(looks) in failing:
            raise OldVersionError
        return latest(customer)

    monkeypatch.setattr(reconciler, "latest", busy)
    reconciler.stripe.cancel()

    report = reconciler.run()

    names = [each["customer_id"] for each in report["differences"]]
    assert (names, report["failed"]) == (["customer-1"], []) if corrected else ([], ["customer-1"])


def test_a_new_account_without_events_is_fine(module: ModuleType, monkeypatch: Any) -> None:  # noqa: ANN401
    reconciler = Reconciler(module, monkeypatch)
    reconciler.table.register(CUSTOMER_1, reconciler.clock())

    assert reconciler.found() == {}

    reconciler.stripe.skip(DAY)
    assert reconciler.found() == {"customer-1": ["clock"]}
    assert reconciler.customer.state.clock == reconciler.stripe.time


def test_every_customer_is_compared(
    reconciler: Reconciler, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(comparison_table, "PAGE_SIZE", 2)
    names = [f"customer-{number}" for number in range(2, 7)]
    for name in names:
        reconciler.table.register(
            Customer(name, f"cus_{name}", f"clock_{name}"), reconciler.clock()
        )

    report = reconciler.run()

    assert report["compared"] == 6
    assert {each["customer_id"] for each in report["differences"]} == set(names)


def test_accounts_that_ended_are_not_compared(reconciler: Reconciler) -> None:
    ends = reconciler.clock() - DAY
    reconciler.table.register(
        Customer("customer-2", "cus_2", "clock_2", expires_at=ends), ends - DAY
    )
    reconciler.others = [Customer("customer-3", "cus_3", "clock_3", ends - DAY, ends)]

    report = reconciler.run()

    assert (report["compared"], report["differences"], report["failed"]) == (2, [], [])


def test_the_report_is_kept_for_a_month(reconciler: Reconciler) -> None:
    reconciler.stripe.cancel()

    report = reconciler.run()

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
    saved = Table().customer("demo-1", now)
    assert saved
    assert saved.state.access.plan is PRO
