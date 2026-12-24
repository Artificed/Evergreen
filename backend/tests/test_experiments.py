from collections.abc import Iterator
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from memory_store import MemoryStore
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, START, subscribed
from tables import Table, create_table

from evergreen.domain.customers import Customer, FailingCard
from evergreen.domain.experiments import EXPERIMENT_LASTS, Experiment, ExperimentKind, Part
from evergreen.domain.plans import TEAM
from evergreen.domain.refusals import Refusal, RefusedError
from evergreen.processor.experiments import CrashedOnPurposeError
from evergreen.processor.process import Delivery, Outcome, process


class ExperimentHarness:
    def __init__(self, store: MemoryStore | Table) -> None:
        self.stripe = subscribed()
        self.store = store
        self.store.register(Customer("customer-1", CUSTOMER, CLOCK), START)
        self.received = 0
        self.ticks = 0
        for event_id in self.receive():
            self.deliver(event_id)

    def clock(self) -> datetime:
        self.ticks += 1
        return self.stripe.clock() + timedelta(milliseconds=self.ticks)

    def receive(self) -> list[str]:
        news = self.stripe.events[self.received :]
        self.store.receive(news)
        self.received = len(self.stripe.events)
        return [event.id for event in news]

    @property
    def events(self) -> list[str]:
        return [event.id for event in self.stripe.events]

    @property
    def customer(self) -> Customer:
        customer = self.store.account("customer-1", self.stripe.clock())
        assert customer
        return customer

    @property
    def experiment(self) -> Experiment:
        assert self.customer.experiment
        return self.customer.experiment

    def start(
        self,
        kind: ExperimentKind,
        sent: int,
        name: str = "experiment-1",
        started_at: datetime = START,
    ) -> None:
        self.store.save_experiment(self.customer, Experiment(name, kind, started_at, sent))

    def deliver(self, event_id: str, tries: int = 1, part: Part | None = None) -> Outcome:
        delivery = Delivery(tries, part)
        return process(event_id, self.store, self.stripe, self.clock, delivery).outcome

    def part(self, number: int, name: str = "experiment-1", *, again: bool = False) -> Part:
        return Part("customer-1", name, number, again)


@pytest.fixture(params=[MemoryStore, Table])
def harness(request: pytest.FixtureRequest) -> Iterator[ExperimentHarness]:
    with mock_aws():
        create_table()
        yield ExperimentHarness(request.param())


def test_a_webhook_that_arrives_ten_more_times_changes_nothing(harness: ExperimentHarness) -> None:
    before = harness.customer
    harness.start(ExperimentKind.RESEND, sent=10)

    outcomes = {
        harness.deliver(harness.events[-1], part=harness.part(number)) for number in range(1, 11)
    }

    assert outcomes == {Outcome.REPEAT}
    assert (harness.experiment.handled, harness.experiment.changed) == (10, 0)
    assert replace(harness.customer, experiment=None) == before
    assert not harness.experiment.is_running(harness.stripe.clock())


def test_a_part_that_arrives_twice_counts_once(harness: ExperimentHarness) -> None:
    harness.start(ExperimentKind.RESEND, sent=10)

    for _ in range(2):
        harness.deliver(harness.events[-1], part=harness.part(1))

    assert harness.experiment.handled == 1
    assert harness.experiment.is_running(harness.stripe.clock())


def test_a_part_of_an_earlier_experiment_does_not_count(harness: ExperimentHarness) -> None:
    harness.start(ExperimentKind.RESEND, sent=10)
    harness.start(ExperimentKind.SHUFFLE, sent=10, name="experiment-2")
    version = harness.customer.version

    harness.deliver(harness.events[-1], part=harness.part(1))
    late = harness.deliver(harness.events[-1], part=harness.part(2, again=True))

    assert late is Outcome.REPEAT
    assert (harness.experiment.id, harness.experiment.handled) == ("experiment-2", 0)
    assert harness.customer.version == version


def test_every_event_again_is_really_applied_and_changes_nothing(
    harness: ExperimentHarness,
) -> None:
    before, events = harness.customer, harness.events
    harness.start(ExperimentKind.SHUFFLE, sent=len(events))

    outcomes = {
        harness.deliver(event_id, part=harness.part(number, again=True))
        for number, event_id in enumerate(reversed(events), start=1)
    }

    assert outcomes == {Outcome.APPLIED}
    assert (harness.experiment.handled, harness.experiment.changed) == (len(events), 0)
    after = replace(harness.customer, version=before.version, experiment=None)
    assert after == before
    again = harness.store.timeline[len(events) :]
    assert [entry["id"] for entry in again] == list(reversed(events))
    assert [(entry["changed"], entry["invoices"]) for entry in again] == [([], [])] * len(events)
    marks = [entry["again"] for entry in harness.store.timeline]
    assert marks == [False] * len(events) + [True] * len(events)


def test_an_event_that_is_applied_again_is_applied_once_for_every_part(
    harness: ExperimentHarness,
) -> None:
    harness.start(ExperimentKind.SHUFFLE, sent=2)
    version = harness.customer.version

    outcomes = [
        harness.deliver(harness.events[0], part=harness.part(1, again=True)) for _ in range(2)
    ]

    assert outcomes == [Outcome.APPLIED, Outcome.REPEAT]
    assert (harness.experiment.handled, harness.customer.version) == (1, version + 1)


def test_news_at_stripe_shows_up_when_an_event_is_applied_again(harness: ExperimentHarness) -> None:
    harness.start(ExperimentKind.SHUFFLE, sent=2)
    harness.stripe.change_plan(TEAM)

    for number in (1, 2):
        harness.deliver(harness.events[0], part=harness.part(number, again=True))

    assert harness.customer.state.access.plan is TEAM
    assert (harness.experiment.handled, harness.experiment.changed) == (2, 1)


def test_an_old_card_does_not_count_as_a_new_one_again() -> None:
    store = MemoryStore()
    harness = ExperimentHarness(store)
    harness.stripe.use_card(works=True)
    [card] = harness.receive()
    harness.deliver(card)
    failing = FailingCard("pm_bad", "sub_1", since=START - timedelta(days=1))
    store.customers["customer-1"] = replace(harness.customer, failing_card=failing)
    harness.start(ExperimentKind.SHUFFLE, sent=1)

    harness.deliver(card, part=harness.part(1, again=True))

    assert [entry["event"]["new_card"] for entry in harness.store.timeline[-2:]] == [True, False]
    assert harness.customer.failing_card == failing


def test_a_crash_saves_nothing_and_the_next_try_finishes_the_event(
    harness: ExperimentHarness,
) -> None:
    harness.start(ExperimentKind.CRASH, sent=1)
    before = harness.customer
    harness.stripe.change_plan(TEAM)
    first, second, *_ = harness.receive()

    with pytest.raises(CrashedOnPurposeError):
        harness.deliver(first)

    crashed = harness.experiment
    assert (crashed.crashed_event_id, crashed.event_type) == (first, harness.stripe.events[-2].type)
    assert crashed.crashed_at
    assert crashed.is_running(harness.stripe.clock())
    assert replace(harness.customer, experiment=before.experiment) == before

    assert harness.deliver(second) is Outcome.APPLIED
    assert harness.experiment.handled == 0
    assert harness.deliver(first, tries=2) is Outcome.APPLIED

    assert harness.experiment.handled == 1
    assert not harness.experiment.is_running(harness.stripe.clock())
    assert harness.customer.state.access.plan is TEAM
    assert [(entry["id"], entry["tries"]) for entry in harness.store.timeline[-2:]] == [
        (second, 1),
        (first, 2),
    ]


def test_an_event_that_already_failed_is_never_crashed(harness: ExperimentHarness) -> None:
    harness.start(ExperimentKind.CRASH, sent=1)
    harness.stripe.change_plan(TEAM)
    first, second, *_ = harness.receive()

    assert harness.deliver(first, tries=2) is Outcome.APPLIED

    assert harness.experiment.crashed_at is None
    with pytest.raises(CrashedOnPurposeError):
        harness.deliver(second)


def test_only_one_of_two_events_at_the_same_time_crashes(
    harness: ExperimentHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness.start(ExperimentKind.CRASH, sent=1)
    harness.stripe.change_plan(TEAM)
    first, second, *_ = harness.receive()
    latest = harness.stripe.latest

    def let_the_second_go_first(customer: Customer) -> object:
        monkeypatch.setattr(harness.stripe, "latest", latest)
        with suppress(CrashedOnPurposeError):
            harness.deliver(second)
        return latest(customer)

    monkeypatch.setattr(harness.stripe, "latest", let_the_second_go_first)

    assert harness.deliver(first) is Outcome.APPLIED

    assert harness.experiment.crashed_event_id == second


def test_a_crash_that_nobody_needed_for_ten_minutes_is_forgotten(
    harness: ExperimentHarness,
) -> None:
    harness.start(ExperimentKind.CRASH, sent=1, started_at=START - EXPERIMENT_LASTS)
    harness.stripe.change_plan(TEAM)

    [first, *_] = harness.receive()

    assert harness.deliver(first) is Outcome.APPLIED


def test_an_experiment_only_replaces_the_one_that_was_read(harness: ExperimentHarness) -> None:
    before = harness.customer
    harness.start(ExperimentKind.RESEND, sent=10)
    first = harness.customer
    harness.start(ExperimentKind.RESEND, sent=10, name="experiment-2")

    for read in (before, first):
        with pytest.raises(RefusedError) as refused:
            harness.store.save_experiment(
                read, Experiment("experiment-3", ExperimentKind.CRASH, START, sent=1)
            )
        assert refused.value.reason is Refusal.EXPERIMENT_RUNNING

    assert harness.experiment.id == "experiment-2"


def test_an_experiment_that_was_given_up_is_not_running(harness: ExperimentHarness) -> None:
    harness.start(ExperimentKind.CRASH, sent=0)

    assert not harness.experiment.is_running(START)
    assert not harness.experiment.is_recent(START)
    assert not harness.experiment.wants_a_crash(START)
