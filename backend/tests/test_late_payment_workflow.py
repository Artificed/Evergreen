import json
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from io import StringIO
from types import ModuleType
from typing import Any

import boto3
import pytest
from lambda_tools import BUS, context, create_bus, heard, listen, load
from simulated_stripe import CLOCK, CUSTOMER, DRAFT, MONTH, SimulatedStripe, subscribed
from tables import TABLE, Table, create_table
from workflows import (
    REMINDER,
    TIMER,
    Execution,
    create_workflow,
    definition,
    executions,
    lambda_functions,
    patterns,
)

from evergreen.adapters.eventbridge import EventBus, Message
from evergreen.adapters.wait_table import WaitTable
from evergreen.domain import late_payments
from evergreen.domain.customers import Customer
from evergreen.domain.late_payments import COMES_AFTER, Step
from evergreen.domain.plans import PRO
from evergreen.processor.process import process

SETTINGS = {
    "EVENT_BUS_NAME": BUS,
    "STRIPE_KEY_PARAMETER": "/evergreen/test/stripe/api-key",
    "TABLE_NAME": TABLE,
}
FIRST_EMAIL = ["First email", "Still late on day 0?"]
DAY_3 = ["Wait for day 3", "Reminder", "Still late on day 3?"]
DAY_7 = ["Wait for day 7", "Last email", "Still late on day 7?"]
DAY = timedelta(days=1)
LONG_ENOUGH = timedelta(seconds=20)


def now() -> datetime:
    return datetime.now(UTC)


class World:
    def __init__(self, stripe: SimulatedStripe, workflow: str) -> None:
        self.stripe = stripe
        self.workflow = workflow
        self.table = Table()
        self.waits = WaitTable(boto3.client("dynamodb"), TABLE)
        self.bus = EventBus(boto3.client("events"), BUS)
        self.queues = {name: listen(pattern, name) for name, pattern in patterns().items()}
        self.modules: dict[str, ModuleType] = {}
        self.output = StringIO()
        self.processed = self.published = 0

    def call(self, function: str, event: dict[str, Any]) -> object:
        return self.modules[function].handler(event, context())

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    @property
    def customer(self) -> Customer:
        found = self.table.customer("customer-1", now())
        assert found
        return found

    @property
    def emails(self) -> list[tuple[str, int]]:
        failed_at = self.stripe.subscriptions[0].invoices[0].finalized_at
        inbox = self.table.newest("customer-1", "INBOX", 50).items
        days = [round((datetime.fromisoformat(email["at"]) - failed_at) / DAY) for email in inbox]
        return [(email["kind"], day) for email, day in zip(inbox, days, strict=True)][::-1]

    @property
    def own_steps(self) -> list[str]:
        entries = [entry["event"] for entry in self.table.timeline]
        return [entry["type"] for entry in entries if entry["source"] == "evergreen"]

    @property
    def execution(self) -> Execution:
        return executions(self.workflow)["in_2"]

    def settle(self) -> None:
        while self.apply() or self.publish() or self.work():
            pass

    def apply(self) -> bool:
        waiting = self.stripe.events[self.processed :]
        self.table.receive(waiting)
        for event in waiting:
            process(event.id, self.table, self.stripe, now)
        self.processed += len(waiting)
        return bool(waiting)

    def publish(self) -> bool:
        messages = self.table.outbox[self.published :]
        self.bus.publish([Message(message) for message in messages])
        self.published += len(messages)
        for name, queue in self.queues.items():
            for event in heard(queue):
                self.call(name, event)
        return bool(messages)

    def work(self) -> bool:
        before = len(self.table.outbox)
        until = now() + LONG_ENOUGH
        while any(self.is_busy(name, each) for name, each in executions(self.workflow).items()):
            assert now() < until
            time.sleep(0.01)
        return len(self.table.outbox) > before

    def is_busy(self, invoice_id: str, execution: Execution) -> bool:
        if execution.status != "RUNNING":
            return False
        waits = {wait.invoice_id for wait in self.waits.waiting("customer-1")}
        return not (execution.is_waiting and invoice_id in waits)

    def skip(self, days: int) -> None:
        self.stripe.skip(timedelta(days=days))
        self.settle()


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    stripe = subscribed()
    functions: dict[str, Callable[[dict[str, Any]], object]] = {
        REMINDER: lambda event: here.call("reminder", event),
        TIMER: lambda event: here.call("timer", event),
    }
    with lambda_functions(functions):
        create_table()
        create_bus()
        workflow = create_workflow()
        for name, value in (SETTINGS | {"LATE_PAYMENTS_ARN": workflow}).items():
            monkeypatch.setenv(name, value)
        here = World(stripe, workflow)
        for name in ("collector", "notifier", "reminder", "timer", "watcher"):
            monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", name)
            here.modules[name] = load(name)
            for handler in here.modules[name].logger.handlers:
                monkeypatch.setattr(handler, "stream", here.output)
        monkeypatch.setattr(here.modules["collector"], "payments", Payments(stripe))
        demo = Customer("customer-1", CUSTOMER, CLOCK, expires_at=now() + timedelta(hours=24))
        here.table.register(demo, now())
        yield here
        for execution in executions(workflow).values():
            if execution.status == "RUNNING":
                boto3.client("stepfunctions").stop_execution(executionArn=execution.arn)


class Payments:
    def __init__(self, stripe: SimulatedStripe) -> None:
        self.late_invoices = stripe.late_invoices
        self.pay = stripe.pay_invoice


def test_a_payment_that_never_succeeds_goes_through_all_seven_days(world: World) -> None:
    world.stripe.fail_the_next_payment()
    world.settle()
    assert world.emails == [("payment_received", -30), ("payment_failed", 0)]
    assert world.customer.state.access.banner == "payment_failed"
    assert world.execution.is_waiting

    world.skip(2)
    assert len(world.emails) == 2

    world.skip(1)
    assert world.emails[2:] == [("payment_reminder", 3)]
    assert not world.customer.state.access.read_only

    world.skip(4)
    assert world.emails[3:] == [("read_only", 7)]
    assert world.customer.state.access.read_only
    assert world.execution.status == "SUCCEEDED"
    assert world.execution.path == [*FIRST_EMAIL, *DAY_3, *DAY_7, "Read only"]

    world.skip(8)
    assert world.emails[4:] == [("subscription_ended", 14)]
    assert world.customer.state.access.plan.id == "free"


@pytest.mark.parametrize(
    ("days", "path", "steps"),
    [
        (0, FIRST_EMAIL + DAY_3, ["first_email", "paid"]),
        (5, FIRST_EMAIL + DAY_3 + DAY_7, ["first_email", "reminder", "paid"]),
    ],
    ids=["right away", "on day 5"],
)
def test_a_card_that_works_stops_the_workflow_early(
    world: World, days: int, path: list[str], steps: list[str]
) -> None:
    world.stripe.fail_the_next_payment()
    world.settle()
    for _ in range(days):
        world.skip(1)

    world.stripe.use_card(works=True)
    world.settle()

    assert world.customer.state.access.banner is None
    assert [kind for kind, _ in world.emails][-1] == "payment_received"
    assert "read_only" not in {kind for kind, _ in world.emails}
    late = [step.removeprefix("late_payment.") for step in world.own_steps if "late" in step]
    assert late == steps
    assert world.execution.status == "SUCCEEDED"
    assert world.execution.path == [*path, "Stopped early"]


def test_one_search_finds_everything_about_a_customer(world: World) -> None:
    world.stripe.fail_the_next_payment()
    world.settle()
    world.stripe.use_card(works=True)
    world.settle()

    log = world.log
    assert {line["customer_id"] for line in log} == {"customer-1"}
    steps = [
        (line["step"], line["outcome"], line.get("event_id"))
        for line in log
        if line.get("invoice_id") == "in_2" and "step" in line
    ]
    assert steps == [
        ("first_email", "saved", "late_payment_first_email_in_2"),
        ("reminder", "waiting", None),
        ("reminder", "saved", "late_payment_paid_in_2"),
    ]
    assert {line["event_id"] for line in log if "resumed" in line} <= {
        event.id for event in world.stripe.events
    }
    assert "token" not in world.output.getvalue().lower()


def test_a_jump_over_two_steps_sends_both_emails_with_their_own_day(
    world: World,
) -> None:
    world.stripe.fail_the_next_payment()
    world.settle()

    world.skip(9)

    assert world.emails[1:] == [("payment_failed", 0), ("payment_reminder", 3), ("read_only", 7)]
    assert world.execution.status == "SUCCEEDED"


def test_a_workflow_that_starts_late_catches_up(world: World) -> None:
    world.stripe.fail_the_next_payment()
    world.stripe.skip(timedelta(days=4))

    world.settle()

    assert world.emails[1:] == [("payment_failed", 0), ("payment_reminder", 3)]
    assert world.execution.is_waiting


def test_messages_that_come_again_change_nothing(world: World) -> None:
    world.stripe.fail_the_next_payment()
    world.settle()
    world.skip(3)
    before = world.table.timeline

    for _ in range(2):
        world.published = 0
        world.settle()

    assert world.table.timeline == before
    assert len(executions(world.workflow)) == 1

    world.skip(5)
    world.published = 0
    world.settle()
    assert [kind for kind, _ in world.emails].count("read_only") == 1
    assert world.execution.status == "SUCCEEDED"


@pytest.mark.parametrize("function", ["reminder", "timer"])
def test_a_function_that_fails_is_called_again(
    world: World, function: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    works, tries = world.modules[function].handler, []

    def fail_first(event: dict[str, Any], lambda_context: object) -> object:
        tries.append(event)
        answer = works(event, lambda_context)
        if len(tries) == 1:
            raise ConnectionError
        return answer

    monkeypatch.setattr(world.modules[function], "handler", fail_first)
    world.stripe.fail_the_next_payment()
    world.settle()
    world.skip(3)

    assert world.emails[1:] == [("payment_failed", 0), ("payment_reminder", 3)]
    assert len(tries) == 3


def test_a_wait_that_nobody_ends_is_over_with_the_demo_account(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(late_payments, "SPARE_TIME", timedelta(seconds=1))
    soon = int(now().timestamp()) + 4
    boto3.client("dynamodb").update_item(
        TableName=TABLE,
        Key={"pk": {"S": "CUSTOMER#customer-1"}, "sk": {"S": "NOW#PROFILE"}},
        UpdateExpression="SET expires_at = :soon",
        ExpressionAttributeValues={":soon": {"N": str(soon)}},
    )
    world.stripe.fail_the_next_payment()
    world.settle()
    assert world.execution.is_waiting

    until = now() + LONG_ENOUGH
    while world.execution.status == "RUNNING" and now() < until:
        time.sleep(0.05)

    assert world.execution.status == "SUCCEEDED"
    assert world.execution.path == [*FIRST_EMAIL, *DAY_3, "Stopped early"]
    assert "payment_reminder" not in {kind for kind, _ in world.emails}


def test_the_reminder_goes_out_without_a_test_clock(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(late_payments, "SPARE_TIME", timedelta(seconds=1))
    monkeypatch.setitem(COMES_AFTER, Step.REMINDER, DRAFT + timedelta(seconds=3))
    boto3.client("dynamodb").update_item(
        TableName=TABLE,
        Key={"pk": {"S": "CUSTOMER#customer-1"}, "sk": {"S": "NOW#PROFILE"}},
        UpdateExpression="SET clock_id = :none REMOVE expires_at",
        ExpressionAttributeValues={":none": {"NULL": True}},
    )
    world.stripe = SimulatedStripe(on_a_test_clock=False)
    world.stripe.time = now() - MONTH - 2 * DRAFT
    world.stripe.subscribe(PRO)
    world.stripe.fail_the_next_payment()
    world.settle()
    assert world.execution.path == [*FIRST_EMAIL, "Wait for day 3"]

    until = now() + LONG_ENOUGH
    while "Wait for day 7" not in world.execution.path and now() < until:
        time.sleep(0.05)

    assert world.execution.path == [*FIRST_EMAIL, *DAY_3, "Wait for day 7"]
    assert "late_payment.reminder" in world.own_steps


def test_each_listener_only_hears_what_it_needs(world: World) -> None:
    heard_by: dict[str, list[str]] = {name: [] for name in world.queues}

    def note(function: str) -> Callable[[dict[str, Any], object], None]:
        return lambda event, _: heard_by[function].append(event["detail"]["event"]["type"])

    for name in world.queues:
        world.modules[name] = type("Fake", (), {"handler": staticmethod(note(name))})  # type: ignore[assignment]
    world.stripe.fail_the_next_payment()
    world.stripe.use_card(works=True)
    world.stripe.pay()
    everything = [event.type for event in world.stripe.events]
    world.settle()

    assert heard_by["notifier"] == everything
    assert heard_by["collector"] == []
    assert heard_by["watcher"] == []


def test_the_steps_of_the_workflow_have_the_right_days() -> None:
    states = json.loads(definition())["States"]

    named = {
        name: state["Arguments"]["Payload"]["step"]
        for name, state in states.items()
        if state["Type"] == "Task"
    }
    assert {name: COMES_AFTER[Step(step)].days for name, step in named.items()} == {
        "First email": 0,
        "Wait for day 3": 3,
        "Reminder": 3,
        "Wait for day 7": 7,
        "Last email": 7,
    }


def test_a_wait_that_took_too_long_goes_on_and_never_starts_again() -> None:
    waits = [
        state
        for state in json.loads(definition())["States"].values()
        if "seconds_to_wait" in str(state.get("TimeoutSeconds"))
    ]

    first_rules = [wait["Retry"][0] for wait in waits]
    assert [(rule["ErrorEquals"], rule["MaxAttempts"]) for rule in first_rules] == [
        (["States.Timeout"], 0),
        (["States.Timeout"], 0),
    ]
    assert [wait["Catch"][0]["Next"] for wait in waits] == [wait["Next"] for wait in waits]
