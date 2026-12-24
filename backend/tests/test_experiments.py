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
from evergreen.domain.plan_changes import Refusal, RefusedError
from evergreen.domain.plans import TEAM
from evergreen.processor.experiments import CrashedOnPurposeError
from evergreen.processor.process import Delivery, Outcome, process


class Lab:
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
def lab(request: pytest.FixtureRequest) -> Iterator[Lab]:
    with mock_aws():
        create_table()
        yield Lab(request.param())


def test_a_webhook_that_arrives_ten_more_times_changes_nothing(lab: Lab) -> None:
    before = lab.customer
    lab.start(ExperimentKind.RESEND, sent=10)

    outcomes = {lab.deliver(lab.events[-1], part=lab.part(number)) for number in range(1, 11)}

    assert outcomes == {Outcome.REPEAT}
    assert (lab.experiment.handled, lab.experiment.changed) == (10, 0)
    assert replace(lab.customer, experiment=None) == before
    assert not lab.experiment.is_running(lab.stripe.clock())


def test_a_part_that_arrives_twice_counts_once(lab: Lab) -> None:
    lab.start(ExperimentKind.RESEND, sent=10)

    for _ in range(2):
        lab.deliver(lab.events[-1], part=lab.part(1))

    assert lab.experiment.handled == 1
    assert lab.experiment.is_running(lab.stripe.clock())


def test_a_part_of_an_earlier_experiment_does_not_count(lab: Lab) -> None:
    lab.start(ExperimentKind.RESEND, sent=10)
    lab.start(ExperimentKind.SHUFFLE, sent=10, name="experiment-2")
    version = lab.customer.version

    lab.deliver(lab.events[-1], part=lab.part(1))
    late = lab.deliver(lab.events[-1], part=lab.part(2, again=True))

    assert late is Outcome.REPEAT
    assert (lab.experiment.id, lab.experiment.handled) == ("experiment-2", 0)
    assert lab.customer.version == version


def test_every_event_again_is_really_applied_and_changes_nothing(lab: Lab) -> None:
    before, events = lab.customer, lab.events
    lab.start(ExperimentKind.SHUFFLE, sent=len(events))

    outcomes = {
        lab.deliver(event_id, part=lab.part(number, again=True))
        for number, event_id in enumerate(reversed(events), start=1)
    }

    assert outcomes == {Outcome.APPLIED}
    assert (lab.experiment.handled, lab.experiment.changed) == (len(events), 0)
    after = replace(lab.customer, version=before.version, experiment=None)
    assert after == before
    again = lab.store.timeline[len(events) :]
    assert [entry["id"] for entry in again] == list(reversed(events))
    assert [(entry["changed"], entry["invoices"]) for entry in again] == [([], [])] * len(events)
    marks = [entry["again"] for entry in lab.store.timeline]
    assert marks == [False] * len(events) + [True] * len(events)


def test_an_event_that_is_applied_again_is_applied_once_for_every_part(lab: Lab) -> None:
    lab.start(ExperimentKind.SHUFFLE, sent=2)
    version = lab.customer.version

    outcomes = [lab.deliver(lab.events[0], part=lab.part(1, again=True)) for _ in range(2)]

    assert outcomes == [Outcome.APPLIED, Outcome.REPEAT]
    assert (lab.experiment.handled, lab.customer.version) == (1, version + 1)


def test_news_at_stripe_shows_up_when_an_event_is_applied_again(lab: Lab) -> None:
    lab.start(ExperimentKind.SHUFFLE, sent=2)
    lab.stripe.change_plan(TEAM)

    for number in (1, 2):
        lab.deliver(lab.events[0], part=lab.part(number, again=True))

    assert lab.customer.state.access.plan is TEAM
    assert (lab.experiment.handled, lab.experiment.changed) == (2, 1)


def test_an_old_card_does_not_count_as_a_new_one_again() -> None:
    store = MemoryStore()
    lab = Lab(store)
    lab.stripe.use_card(works=True)
    [card] = lab.receive()
    lab.deliver(card)
    failing = FailingCard("pm_bad", "sub_1", since=START - timedelta(days=1))
    store.customers["customer-1"] = replace(lab.customer, failing_card=failing)
    lab.start(ExperimentKind.SHUFFLE, sent=1)

    lab.deliver(card, part=lab.part(1, again=True))

    assert [entry["event"]["new_card"] for entry in lab.store.timeline[-2:]] == [True, False]
    assert lab.customer.failing_card == failing


def test_a_crash_saves_nothing_and_the_next_try_finishes_the_event(lab: Lab) -> None:
    lab.start(ExperimentKind.CRASH, sent=1)
    before = lab.customer
    lab.stripe.change_plan(TEAM)
    first, second, *_ = lab.receive()

    with pytest.raises(CrashedOnPurposeError):
        lab.deliver(first)

    crashed = lab.experiment
    assert (crashed.crashed_event_id, crashed.event_type) == (first, lab.stripe.events[-2].type)
    assert crashed.crashed_at
    assert crashed.is_running(lab.stripe.clock())
    assert replace(lab.customer, experiment=before.experiment) == before

    assert lab.deliver(second) is Outcome.APPLIED
    assert lab.experiment.handled == 0
    assert lab.deliver(first, tries=2) is Outcome.APPLIED

    assert lab.experiment.handled == 1
    assert not lab.experiment.is_running(lab.stripe.clock())
    assert lab.customer.state.access.plan is TEAM
    assert [(entry["id"], entry["tries"]) for entry in lab.store.timeline[-2:]] == [
        (second, 1),
        (first, 2),
    ]


def test_an_event_that_already_failed_is_never_crashed(lab: Lab) -> None:
    lab.start(ExperimentKind.CRASH, sent=1)
    lab.stripe.change_plan(TEAM)
    first, second, *_ = lab.receive()

    assert lab.deliver(first, tries=2) is Outcome.APPLIED

    assert lab.experiment.crashed_at is None
    with pytest.raises(CrashedOnPurposeError):
        lab.deliver(second)


def test_only_one_of_two_events_at_the_same_time_crashes(
    lab: Lab, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab.start(ExperimentKind.CRASH, sent=1)
    lab.stripe.change_plan(TEAM)
    first, second, *_ = lab.receive()
    latest = lab.stripe.latest

    def let_the_second_go_first(customer: Customer) -> object:
        monkeypatch.setattr(lab.stripe, "latest", latest)
        with suppress(CrashedOnPurposeError):
            lab.deliver(second)
        return latest(customer)

    monkeypatch.setattr(lab.stripe, "latest", let_the_second_go_first)

    assert lab.deliver(first) is Outcome.APPLIED

    assert lab.experiment.crashed_event_id == second


def test_a_crash_that_nobody_needed_for_ten_minutes_is_forgotten(lab: Lab) -> None:
    lab.start(ExperimentKind.CRASH, sent=1, started_at=START - EXPERIMENT_LASTS)
    lab.stripe.change_plan(TEAM)

    [first, *_] = lab.receive()

    assert lab.deliver(first) is Outcome.APPLIED


def test_an_experiment_only_replaces_the_one_that_was_read(lab: Lab) -> None:
    before = lab.customer
    lab.start(ExperimentKind.RESEND, sent=10)
    first = lab.customer
    lab.start(ExperimentKind.RESEND, sent=10, name="experiment-2")

    for read in (before, first):
        with pytest.raises(RefusedError) as refused:
            lab.store.save_experiment(
                read, Experiment("experiment-3", ExperimentKind.CRASH, START, sent=1)
            )
        assert refused.value.reason is Refusal.EXPERIMENT_RUNNING

    assert lab.experiment.id == "experiment-2"


def test_an_experiment_that_was_given_up_is_not_running(lab: Lab) -> None:
    lab.start(ExperimentKind.CRASH, sent=0)

    assert not lab.experiment.is_running(START)
    assert not lab.experiment.is_recent(START)
    assert not lab.experiment.wants_a_crash(START)
