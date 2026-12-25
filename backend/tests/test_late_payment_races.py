from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from fake_workflow import OWNER, Schedules, Waits, Workflows
from memory_store import MemoryStore
from simulated_stripe import CLOCK, CUSTOMER, START, subscribed

from evergreen.domain.customers import Customer
from evergreen.domain.emails import EmailKind
from evergreen.domain.late_payments import NEXT, Step
from evergreen.domain.plans import PRO
from evergreen.processor.process import process
from evergreen.reminder.remind import Reminder, is_late, remind
from evergreen.timer.start_waiting import Outcome, Timer
from evergreen.watcher.watch import Report, Watcher


class InterruptAfter:
    def __init__(self, target: object, method: str, act: Callable[[], object]) -> None:
        self._target = target
        self._method = method
        self._waiting = [act]

    def __getattr__(self, name: str) -> Callable[..., Any]:
        method = getattr(self._target, name)

        def call(*args: object) -> object:
            answer = method(*args)
            if name == self._method and self._waiting:
                self._waiting.pop()()
            return answer

        return call


class Race:
    def __init__(self, clock_id: str | None = CLOCK) -> None:
        self.stripe = subscribed(on_a_test_clock=clock_id is not None)
        self.memory = MemoryStore()
        self.memory.register(Customer(OWNER, CUSTOMER, clock_id), START)
        self.workflows, self.rows, self.schedules = Workflows(), Waits(), Schedules()
        self.store: Any = self.memory
        self.waits: Any = self.rows
        self.processed = 0
        self.stripe.fail_the_next_payment()
        self.process()

    def process(self) -> None:
        events = self.stripe.events[self.processed :]
        self.memory.receive(events)
        for event in events:
            process(event.id, self.memory, self.stripe, self.stripe.clock)
        self.processed += len(events)

    def skip(self, days: int) -> None:
        self.stripe.skip(timedelta(days=days))
        self.process()

    def pay(self) -> None:
        self.stripe.use_card(works=True)
        self.stripe.pay()
        self.process()

    def check(self) -> Report:
        steps, clock = self.workflows, self.stripe.clock
        return Watcher(self.store, self.waits, steps, steps, clock).check(OWNER)

    def pay_and_look(self) -> None:
        self.pay()
        Watcher(self.memory, self.rows, self.workflows, self.workflows, self.stripe.clock).check(
            OWNER
        )

    def wait(self, invoice_id: str = "in_2") -> Outcome:
        wait = self.workflows.wait(self.workflows.executions[invoice_id])
        steps, clock = self.workflows, self.stripe.clock
        return Timer(self.store, self.waits, steps, self.schedules, clock).start(wait)

    def take_step(self, invoice_id: str = "in_2") -> str:
        execution = self.workflows.executions[invoice_id]
        reminder = Reminder(OWNER, invoice_id, execution.step)
        result = remind(reminder, self.store, self.stripe.clock)
        next_step = NEXT.get(execution.step)
        if is_late(reminder, result) and next_step:
            execution.step = next_step
        assert result.change
        return result.change.event.type

    def phase(self, invoice_id: str = "in_2") -> str:
        return self.workflows.executions[invoice_id].phase

    @property
    def emails(self) -> list[EmailKind]:
        return [each.email.kind for each in self.memory.own_events.values() if each.email]


@pytest.fixture
def race() -> Race:
    race = Race()
    assert race.check() == Report([], "in_2", started=True)
    return race


def test_a_payment_before_the_workflow_starts_sends_no_email(race: Race) -> None:
    race.pay()

    assert race.take_step() == "late_payment.paid"
    assert race.emails == []


def test_a_payment_while_the_reminder_is_decided_sends_no_email(race: Race) -> None:
    race.take_step()
    race.skip(3)
    race.store = InterruptAfter(race.memory, "newest", race.pay)

    assert race.take_step() == "late_payment.paid"
    assert race.emails == [EmailKind.PAYMENT_FAILED]


def test_a_payment_right_after_the_reminder_ends_the_next_wait(race: Race) -> None:
    race.take_step()
    race.skip(3)
    race.store = InterruptAfter(race.memory, "save_own", race.pay)

    assert race.take_step() == "late_payment.reminder"
    assert race.wait() is Outcome.OVER
    assert (race.phase(), race.rows.rows) == ("email", {})
    assert race.take_step() == "late_payment.paid"
    assert race.emails == [EmailKind.PAYMENT_FAILED, EmailKind.PAYMENT_REMINDER]


@pytest.mark.parametrize("moment", ["before the token is saved", "after the token is saved"])
def test_a_payment_while_the_timer_starts_is_never_missed(race: Race, moment: str) -> None:
    race.take_step()
    if moment.startswith("before"):
        race.store = InterruptAfter(race.memory, "customer", race.pay_and_look)
    else:
        race.waits = InterruptAfter(race.rows, "save", race.pay_and_look)

    assert race.wait() is Outcome.OVER
    assert (race.phase(), race.rows.rows) == ("email", {})


@pytest.mark.parametrize("method", ["waiting", "customer"])
def test_the_watcher_never_ends_a_wait_that_is_newer_than_what_it_read(
    race: Race, method: str
) -> None:
    race.take_step()
    assert race.wait() is Outcome.WAITS_FOR_CLOCK

    def go_on_with_the_next_invoice() -> None:
        race.pay_and_look()
        race.stripe.fail_the_next_payment()
        race.process()
        race.store, race.waits = race.memory, race.rows
        race.check()
        race.take_step("in_3")
        assert race.wait("in_3") is Outcome.WAITS_FOR_CLOCK

    if method == "waiting":
        race.waits = InterruptAfter(race.rows, method, go_on_with_the_next_invoice)
    else:
        race.store = InterruptAfter(race.memory, method, go_on_with_the_next_invoice)
    race.check()

    assert race.phase("in_3") == "waiting"
    assert race.rows.rows.keys() == {"in_3"}


def test_a_token_that_was_used_before_changes_nothing(race: Race) -> None:
    race.take_step()
    race.wait()
    race.skip(3)
    [wait] = race.rows.rows.values()
    assert race.workflows.resume(wait.token)
    race.take_step()
    execution = replace(race.workflows.executions["in_2"])

    assert race.check() == Report([Step.REMINDER], "in_2", started=True)

    assert race.workflows.executions["in_2"] == execution
    assert race.rows.rows == {}


def test_a_wake_up_while_the_timer_is_called_again_is_never_missed() -> None:
    race = Race(clock_id=None)
    race.check()
    race.take_step()
    assert race.wait() is Outcome.SCHEDULED

    def wake_up() -> None:
        race.skip(3)
        race.check()

    race.store = InterruptAfter(race.memory, "customer", wake_up)

    assert race.wait() is Outcome.OVER
    assert (race.phase(), race.rows.rows) == ("email", {})


def test_a_timer_that_is_called_again_waits_with_the_new_token(race: Race) -> None:
    race.take_step()
    race.wait()
    [old] = race.rows.rows.values()
    race.wait()

    race.rows.finish(old)
    race.skip(3)

    assert not race.workflows.resume(old.token)
    assert race.check().resumed == [Step.REMINDER]
    assert race.phase() == "email"


def test_a_schedule_after_the_early_stop_does_nothing() -> None:
    race = Race(clock_id=None)
    race.check()
    race.take_step()
    assert race.wait() is Outcome.SCHEDULED
    assert race.schedules.calls.keys() == {"in_2-reminder"}
    race.pay_and_look()
    assert race.take_step() == "late_payment.paid"
    before = len(race.memory.timeline)

    race.skip(3)

    assert race.check() == Report([])
    assert len(race.memory.timeline) == before
    assert race.emails == [EmailKind.PAYMENT_FAILED]


def test_two_late_invoices_have_two_workflows(race: Race) -> None:
    race.take_step()
    race.wait()
    race.stripe.cancel()
    race.stripe.use_card(works=True)
    race.stripe.subscribe(PRO)
    race.stripe.fail_the_next_payment()
    race.process()

    assert race.check() == Report([Step.REMINDER], "in_4", started=True)

    assert race.take_step("in_2") == "late_payment.ended"
    assert race.take_step("in_4") == "late_payment.first_email"
    assert race.wait("in_4") is Outcome.WAITS_FOR_CLOCK
    assert race.emails == [EmailKind.PAYMENT_FAILED, EmailKind.PAYMENT_FAILED]
