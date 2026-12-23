from collections.abc import Callable
from contextlib import suppress
from datetime import timedelta
from itertools import pairwise
from random import Random
from typing import Any

from hypothesis import Phase, event, given, settings
from hypothesis import strategies as st
from memory_store import MemoryStore
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, SimulatedStripe
from tables import Table, create_table

from evergreen.domain.access import Access
from evergreen.domain.changes import OldVersionError
from evergreen.domain.customers import Customer, access_now, next_state
from evergreen.domain.plans import PRO, TEAM
from evergreen.processor.process import process

type Action = Callable[[SimulatedStripe], None]

ACTIONS: dict[str, Action] = {
    "subscribe to pro": lambda stripe: stripe.subscribe(PRO),
    "subscribe to team": lambda stripe: stripe.subscribe(TEAM),
    "start a trial": lambda stripe: stripe.subscribe(PRO, trial=True),
    "move to pro": lambda stripe: stripe.change_plan(PRO),
    "move to team": lambda stripe: stripe.change_plan(TEAM, seats=7),
    "cancel at the end": SimulatedStripe.cancel_at_the_end,
    "undo the cancellation": SimulatedStripe.undo_cancel,
    "cancel now": SimulatedStripe.cancel,
    "fail the next payment": SimulatedStripe.fail_the_next_payment,
    "use a card that fails": lambda stripe: stripe.use_card(works=False),
    "use a card that works": lambda stripe: stripe.use_card(works=True),
    "remove the card": lambda stripe: stripe.use_card(works=None),
    "pay": SimulatedStripe.pay,
    "resume": SimulatedStripe.resume,
    "refund": SimulatedStripe.refund,
    "dispute": SimulatedStripe.dispute,
    "skip an hour": lambda stripe: stripe.skip(timedelta(hours=1)),
    "skip a day": lambda stripe: stripe.skip(timedelta(days=1)),
    "skip a week": lambda stripe: stripe.skip(timedelta(days=7)),
    "skip a month": lambda stripe: stripe.skip(timedelta(days=30, hours=2)),
}
SUBSCRIBE = ("subscribe to pro", "subscribe to team", "start a trial")
OFTEN = ("fail the next payment", "skip a week") * 3

CUSTOMER_1 = Customer("customer-1", CUSTOMER)

histories = st.builds(
    lambda first, rest: [first, *rest],
    st.sampled_from(SUBSCRIBE),
    st.lists(st.sampled_from((*ACTIONS, *OFTEN)), max_size=12),
)


class CrashError(Exception):
    pass


class Interrupted:
    def __init__(self, target: object, interrupt: Callable[[], None]) -> None:
        self._target = target
        self._interrupt = interrupt

    def __getattr__(self, name: str) -> Callable[..., Any]:
        method = getattr(self._target, name)

        def call(*args: object) -> object:
            answer = method(*args)
            self._interrupt()
            return answer

        return call


class Run:
    def __init__(
        self, history: list[str], store: Table | MemoryStore, clock_id: str | None
    ) -> None:
        self.stripe = SimulatedStripe(on_a_test_clock=clock_id is not None)
        self.store = store
        self.store.register(Customer("customer-1", CUSTOMER, clock_id), self.stripe.clock())
        self.actions = [ACTIONS[name] for name in reversed(history)]
        self.received = 0

    def act(self) -> None:
        self.actions.pop()(self.stripe)
        if self.stripe.entitled != self.stripe.features_due():
            self.actions.append(SimulatedStripe.catch_up)
        self.store.receive(self.stripe.events[self.received :])
        self.received = len(self.stripe.events)

    def access(self) -> Access:
        customer = self.store.customer(CUSTOMER, self.stripe.clock())
        assert customer
        return access_now(customer.state, self.stripe.clock())

    def once_and_in_order(self) -> None:
        while self.actions:
            delivered = self.received
            self.act()
            for sent in self.stripe.events[delivered:]:
                process(sent.id, self.store, self.stripe, self.stripe.clock)

    def in_any_order(self, random: Random) -> None:
        AnyOrder(self, random).finish()


class AnyOrder:
    def __init__(self, run: Run, random: Random) -> None:
        self.actions = run.actions
        self.act = run.act
        self.stripe = run.stripe
        self.random = random
        self.handled: set[str] = set()
        self.in_progress: list[str] = []
        self.crashes = 5
        self.repeats = 20
        self.store: Any = Interrupted(run.store, self.interrupt)
        self.billing: Any = Interrupted(run.stripe, self.interrupt)
        run.stripe.interrupt = self.interrupt

    def waiting(self) -> list[str]:
        busy = {*self.handled, *self.in_progress}
        return [sent.id for sent in self.stripe.events if sent.id not in busy]

    def finish(self) -> None:
        while self.actions or self.waiting():
            if self.actions and self.random.randrange(3) == 0:
                self.act()
            else:
                self.deliver()

    def deliver(self) -> None:
        events = self.waiting()
        if self.repeats and self.random.randrange(4) == 3:
            self.repeats -= 1
            events = [sent.id for sent in self.stripe.events]
        if not events:
            return
        event_id = self.random.choice(events)
        self.in_progress.append(event_id)
        with suppress(CrashError, OldVersionError):
            process(event_id, self.store, self.billing, self.stripe.clock)
            self.handled.add(event_id)
        self.in_progress.remove(event_id)

    def interrupt(self) -> None:
        chance = self.random.randrange(20)
        if chance == 19 and self.crashes:
            self.crashes -= 1
            raise CrashError
        if chance == 18 and self.actions:
            self.act()
        if chance == 17 and len(self.in_progress) < 3:
            self.deliver()
        if chance == 16 and len(self.in_progress) < 3:
            self.finish()


def check(ordered: Run, shuffled: Run, random: Random) -> None:
    ordered.once_and_in_order()
    shuffled.in_any_order(random)

    stripe = ordered.stripe
    latest = stripe.latest(CUSTOMER_1)
    truth = next_state(latest, stripe.clock())
    access = shuffled.access()
    event(f"plan at the end: {access.plan.name}, banner: {access.banner}")
    assert access == ordered.access() == truth.access
    assert access.features <= access.plan.features

    invoices = {invoice.id: invoice.status.value for invoice in latest.invoices}
    assert shuffled.store.invoice_statuses == ordered.store.invoice_statuses == invoices

    timeline = shuffled.store.timeline
    ids = [sent.id for sent in shuffled.stripe.events]
    assert sorted(entry["id"] for entry in timeline) == sorted(ids)
    assert shuffled.store.outbox == timeline
    assert [entry["version"] for entry in timeline] == list(range(1, len(ids) + 1))
    for earlier, later in pairwise(timeline):
        assert later["before"] == earlier["after"]


clocks = st.sampled_from([None, CLOCK])
randoms = st.randoms(use_true_random=False)


@given(history=histories, clock_id=clocks, random=randoms)
def test_any_order_with_repeats_and_crashes_gives_the_same_access(
    history: list[str], clock_id: str | None, random: Random
) -> None:
    check(
        Run(history, MemoryStore(), clock_id),
        Run(history, MemoryStore(), clock_id),
        random,
    )


@settings(max_examples=20, phases=[Phase.generate])
@given(history=histories, clock_id=clocks, random=randoms)
def test_the_same_goes_for_the_real_table(
    history: list[str], clock_id: str | None, random: Random
) -> None:
    with mock_aws():
        create_table()
        check(
            Run(history, MemoryStore(), clock_id),
            Run(history, Table(), clock_id),
            random,
        )
