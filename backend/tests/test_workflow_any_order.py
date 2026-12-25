import json
from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import pairwise
from random import Random
from typing import Any

from fake_workflow import OWNER, Waits, Workflows
from hypothesis import event, example, given
from hypothesis import strategies as st
from memory_store import MemoryStore
from moto.events.models import EventPattern
from simulated_stripe import CLOCK, CUSTOMER, START, SimulatedStripe
from test_any_order import ACTIONS, SUBSCRIBE, CrashError, Interrupted
from workflows import patterns

from evergreen.domain.changes import OldVersionError, OwnEvent
from evergreen.domain.customers import Customer, FailingCard, access_now, next_state
from evergreen.domain.invoices import Invoice, InvoiceStatus
from evergreen.domain.late_payments import (
    COMES_AFTER,
    NEXT,
    SPARE_TIME,
    Step,
    Wait,
    is_over,
    late_payment,
)
from evergreen.domain.notifications import emails_in
from evergreen.own_events import Decide, save_own_event
from evergreen.processor.process import process
from evergreen.reminder.remind import Reminder, is_late, remind, seconds_to_wait
from evergreen.timer.start_waiting import Timer
from evergreen.watcher.watch import Watcher

TOO_MANY = 5_000
BUTTON = "press the button that makes the next payment fail"
LISTENERS = {name: EventPattern.load(json.dumps(each)) for name, each in patterns().items()}
STEPS = {"email", "timer", "timeout"}

type Task = tuple[str, str]


def always(own: OwnEvent) -> Decide:
    return lambda _customer, _now: own


class World:
    def __init__(self, history: list[str], clock_id: str | None, random: Random) -> None:
        self.random = random
        self.stripe = SimulatedStripe(on_a_test_clock=clock_id is not None)
        self.stripe.interrupt = self.interrupt
        self.memory = MemoryStore()
        self.memory.register(Customer(OWNER, CUSTOMER, clock_id), START)
        self.workflows, self.waits = Workflows(), Waits()
        self.actions = [
            self.press_the_button if name == BUTTON else ACTIONS[name] for name in reversed(history)
        ]
        self.done: set[Task] = set()
        self.running: list[Task] = []
        self.messages: list[Task] = []
        self.received = self.published = 0
        self.crashes, self.repeats = 50, 20
        self.tried = 0
        self.failing_card: str | None = None

        self.store: Any = Interrupted(self.memory, self.interrupt)
        self.billing: Any = Interrupted(self.stripe, self.interrupt)
        workflows: Any = Interrupted(self.workflows, self.interrupt)
        waits: Any = Interrupted(self.waits, self.interrupt)
        clock = self.stripe.clock
        self.watcher = Watcher(self.store, waits, workflows, workflows, clock)
        self.timer = Timer(self.store, waits, workflows, clock)
        self.work: dict[str, Callable[[str], None]] = {
            "stripe": self.apply,
            "notifier": self.notify,
            "collector": self.collect,
            "watcher": lambda _: self.check(),
            "email": self.send,
            "timer": self.start_waiting,
            "timeout": self.stop_waiting,
        }
        self.pause = random.choice((2, 20, 200))
        self.focus = random.choice(tuple(self.work))

    def press_the_button(self, stripe: SimulatedStripe) -> None:
        if stripe.live is None:
            return
        since = START + timedelta(seconds=len(stripe.events), milliseconds=500)
        stripe.use_card(works=False)
        card = FailingCard(str(stripe.card), stripe.live.now.id, since)
        self.failing_card = card.id
        customer = self.memory.customers[OWNER]
        self.memory.customers[OWNER] = replace(customer, failing_card=card)

    def act(self) -> None:
        self.actions.pop()(self.stripe)
        self.stripe.catch_up()
        self.memory.receive(self.stripe.events[self.received :])
        self.received = len(self.stripe.events)

    def publish(self) -> None:
        for number, message in enumerate(self.memory.outbox[self.published :], self.published):
            event = {"source": "evergreen.billing", "detail": message}
            self.messages += [
                (listener, str(number))
                for listener, pattern in LISTENERS.items()
                if pattern.matches_event(event)  # type: ignore[arg-type]
            ]
            self.published += 1

    @property
    def tasks(self) -> list[Task]:
        self.publish()
        executions = self.workflows.executions.values()
        steps = [
            (each.phase, each.invoice_id) for each in executions if each.phase in {"email", "timer"}
        ]
        now = self.stripe.clock()
        timeouts = [
            ("timeout", each.invoice_id)
            for each in executions
            if each.phase in {"timer", "waiting"} and each.ends_at and each.ends_at <= now
        ]
        events = [("stripe", sent.id) for sent in self.stripe.events]
        return events + self.messages + steps + timeouts

    def finish(self) -> None:
        while self.actions or self.waiting():
            if self.actions and (not self.waiting() or self.random.randrange(self.pause) == 0):
                self.act()
            else:
                self.take_one()

    def waiting(self) -> list[Task]:
        return [task for task in self.tasks if task not in self.done and task not in self.running]

    def take_one(self) -> None:
        tasks = self.waiting()
        if self.repeats and self.random.randrange(4) == 3:
            self.repeats -= 1
            tasks = [task for task in self.tasks if task[0] not in STEPS]
        if not tasks:
            return
        task = self.random.choice(tasks)
        self.tried += 1
        assert self.tried < TOO_MANY
        self.running.append(task)
        with suppress(CrashError, OldVersionError):
            kind, name = task
            self.work[kind](name)
            if kind not in STEPS:
                self.done.add(task)
        self.running.remove(task)

    def interrupt(self) -> None:
        focus = bool(self.running) and self.running[-1][0] == self.focus
        if self.random.randrange(2 if focus else 12):
            return
        may_act = focus or self.random.randrange(self.pause) < 2
        may_start = len(self.running) < 3
        match self.random.randrange(4):
            case 0 if self.crashes:
                self.crashes -= 1
                raise CrashError
            case 1 if may_act and self.actions:
                self.act()
            case 2 if may_start:
                self.take_one()
            case 3 if may_start and may_act:
                self.finish()

    def apply(self, event_id: str) -> None:
        process(event_id, self.store, self.billing, self.stripe.clock)

    def message(self, number: str) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(json.dumps(self.memory.outbox[int(number)]))
        return found

    def notify(self, number: str) -> None:
        for own in emails_in(self.message(number)):
            save_own_event(OWNER, always(own), self.store, self.stripe.clock)

    def collect(self, number: str) -> None:
        subscription = self.message(number)["after"]["subscription"]
        for invoice_id in self.stripe.late_invoices(subscription["id"]):
            self.interrupt()
            self.stripe.pay_invoice(invoice_id)
        self.memory.receive(self.stripe.events[self.received :])
        self.received = len(self.stripe.events)

    def check(self) -> None:
        self.watcher.check(OWNER)

    def send(self, invoice_id: str) -> None:
        execution = self.workflows.executions[invoice_id]
        reminder = Reminder(OWNER, invoice_id, execution.step)
        result = remind(reminder, self.store, self.stripe.clock)
        next_step = NEXT.get(execution.step)
        if next_step and result.change and is_late(reminder, result):
            execution.step, execution.phase = next_step, "timer"
            longest = timedelta(seconds=seconds_to_wait(reminder, result))
            execution.ends_at = result.change.saved_at + longest
        else:
            execution.phase = "over"

    def start_waiting(self, invoice_id: str) -> None:
        execution = self.workflows.executions[invoice_id]
        wait = self.workflows.wait(execution)
        try:
            self.timer.start(wait)
        except CrashError:
            if (execution.phase, execution.token) == ("waiting", wait.token):
                execution.phase = "timer"
            raise

    def stop_waiting(self, invoice_id: str) -> None:
        self.workflows.executions[invoice_id].phase = "email"

    def let_a_minute_pass(self) -> None:
        self.actions = [lambda stripe: stripe.skip(SPARE_TIME)]
        self.finish()


def steps_of(world: World, invoice: Invoice) -> list[str]:
    ids = [each for each in world.memory.own_events.values() if each.resource_id == invoice.id]
    return [each.type.removeprefix("late_payment.") for each in ids if "late" in each.type]


def check_timeline(world: World) -> None:
    timeline = world.memory.timeline
    assert world.memory.outbox == timeline
    assert [entry["version"] for entry in timeline] == list(range(1, len(timeline) + 1))
    for earlier, later in pairwise(timeline):
        assert later["before"] == earlier["after"]
    ids = [entry["id"] for entry in timeline]
    assert len(ids) == len(set(ids))
    from_stripe = [entry["id"] for entry in timeline if entry["event"]["source"] == "stripe"]
    assert sorted(from_stripe) == sorted(sent.id for sent in world.stripe.events)


def check_waits(world: World) -> None:
    now = world.stripe.clock()
    customer = world.memory.customers[OWNER]
    late = late_payment(customer, now)
    waiting = {
        each.invoice_id: Wait(OWNER, each.invoice_id, each.step, each.token)
        for each in world.workflows.executions.values()
        if each.phase == "waiting"
    }
    assert waiting.items() <= world.waits.rows.items()
    for wait in world.waits.rows.values():
        assert is_over(wait, customer, now) == (wait not in waiting.values())
    assert late is None or late.invoice.id in world.workflows.executions
    assert late is None or world.stripe.card_works is not True


def check_emails(world: World, invoice: Invoice, ended_at: datetime | None) -> None:
    steps = steps_of(world, invoice)
    late_until = min((each for each in (invoice.paid_at, ended_at) if each), default=None)
    sent = [step for step in Step if step in steps]
    assert steps[: len(sent)] == sent
    assert sent == list(Step)[: len(sent)]
    assert steps[len(sent) :] in ([], ["paid"], ["ended"])
    for step in sent:
        due = invoice.finalized_at + COMES_AFTER[step]
        assert due <= world.stripe.time
        if world.stripe.on_a_test_clock:
            assert late_until is None or due <= late_until
            assert world.memory.own_events[f"late_payment_{step}_{invoice.id}"].at == due
    if steps[len(sent) :] == ["paid"]:
        assert invoice.status is InvoiceStatus.PAID
    receipt = f"email_payment_received_{invoice.id}" in world.memory.own_events
    assert receipt == (invoice.status is InvoiceStatus.PAID)


def check_failing_card(world: World) -> None:
    card = world.memory.customers[OWNER].failing_card
    used = [sent.new_card for sent in world.stripe.events if sent.new_card]
    still_used = world.failing_card if used[-1:] == [world.failing_card] else None
    assert (card.id if card else None) == still_used


PAID_IN_THE_SECOND_OF_THE_EMAIL = [
    "start a trial",
    BUTTON,
    "skip a month",
    "start a trial",
    "skip an hour",
    "skip a week",
    "use a card that works",
]
WHILE_LATE = ("skip a day", "skip a week", "use a card that works", "pay", BUTTON) * 4
histories = st.builds(
    lambda first, before, late, after: [first, *before, *late, *after],
    st.sampled_from(SUBSCRIBE),
    st.lists(st.sampled_from(tuple(ACTIONS)), max_size=2),
    st.sampled_from((["fail the next payment"], [BUTTON, "skip a month"])),
    st.lists(st.sampled_from((*ACTIONS, *WHILE_LATE)), max_size=8),
)


@example(history=PAID_IN_THE_SECOND_OF_THE_EMAIL, clock_id=CLOCK, random=Random(0))  # noqa: S311
@given(
    history=histories,
    clock_id=st.sampled_from([None, CLOCK]),
    random=st.randoms(use_true_random=True),
)
def test_any_order_with_repeats_and_crashes_sends_every_email_once(
    history: list[str], clock_id: str | None, random: Random
) -> None:
    world = World(history, clock_id, random)

    world.finish()
    world.let_a_minute_pass()

    world.crashes = 0
    stripe, customer = world.stripe, world.memory.customers[OWNER]
    truth = next_state(stripe.latest(customer), stripe.clock())
    assert access_now(customer.state, stripe.clock()) == truth.access
    check_timeline(world)
    check_waits(world)
    check_failing_card(world)
    for each in stripe.subscriptions:
        for invoice in each.invoices:
            check_emails(world, invoice, each.now.ended_at)
    for execution in world.workflows.executions.values():
        event(f"workflow ends {execution.phase} at {execution.step}")
