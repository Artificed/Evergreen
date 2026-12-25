from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from typing import Any

import pytest
from memory_store import MemoryStore
from simulated_stripe import CLOCK, CUSTOMER, START, SimulatedStripe, subscribed

from evergreen.domain.access import Access, Banner
from evergreen.domain.changes import OldVersionError
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.plans import FREE, PRO, TEAM
from evergreen.processor.process import TRIES, Outcome, process


class Shop:
    def __init__(self, stripe: SimulatedStripe) -> None:
        self.stripe = stripe
        self.store = MemoryStore()
        clock_id = CLOCK if stripe.on_a_test_clock else None
        self.store.register(Customer("customer-1", CUSTOMER, clock_id), START)
        self.store.receive(stripe.events)

    def deliver(self, event_id: str) -> Outcome:
        self.store.receive(self.stripe.events)
        return process(event_id, self.store, self.stripe, self.stripe.clock).outcome

    def deliver_all(self) -> None:
        for event in self.stripe.events:
            self.deliver(event.id)

    @property
    def access(self) -> Access:
        return self.store.customers["customer-1"].state.access

    @property
    def last(self) -> dict[str, Any]:
        return self.store.timeline[-1]


@pytest.fixture
def shop() -> Shop:
    return Shop(subscribed())


def test_an_event_changes_the_access_and_tells_what_changed(shop: Shop) -> None:
    assert shop.deliver("evt_1") is Outcome.APPLIED

    assert shop.access == Access(PRO, PRO.features)
    assert shop.last == {
        "id": "evt_1",
        "customer_id": "customer-1",
        "version": 1,
        "at": START.isoformat(),
        "tries": 1,
        "again": False,
        "event": {
            "source": "stripe",
            "type": "customer.subscription.created",
            "resource_id": None,
            "new_card": False,
        },
        "changed": [
            "access.features",
            "access.plan",
            "access.projects",
            "subscription.created",
            "subscription.id",
            "subscription.period_end",
            "subscription.period_start",
            "subscription.plan",
            "subscription.seats",
            "subscription.status",
        ],
        "before": {
            "subscription": None,
            "access": {
                "plan": "free",
                "projects": 3,
                "features": [],
                "read_only": False,
                "banner": None,
                "valid_until": None,
            },
        },
        "after": {
            "subscription": {
                "id": "sub_1",
                "status": "active",
                "plan": "pro",
                "seats": 1,
                "created": START.isoformat(),
                "period_start": START.isoformat(),
                "period_end": (START + timedelta(days=30)).isoformat(),
                "trial_end": None,
                "cancel_at": None,
                "cancel_reason": None,
                "ended_at": None,
                "late_invoice": None,
                "due_invoice": None,
            },
            "access": {
                "plan": "pro",
                "projects": 50,
                "features": ["analytics", "export"],
                "read_only": False,
                "banner": None,
                "valid_until": None,
            },
        },
        "invoices": [
            {
                "id": "in_1",
                "number": "EVER-0001",
                "status": "paid",
                "finalized_at": START.isoformat(),
                "reason": "subscription_cycle",
                "currency": "usd",
                "total": 1000,
                "amount_due": 1000,
                "amount_paid": 1000,
                "paid_at": START.isoformat(),
                "lines": [{"description": "Pro (at $10.00 / month)", "amount": 1000}],
            }
        ],
    }


def test_an_upgrade_that_is_never_paid_ends_as_a_void_invoice() -> None:
    shop = Shop(subscribed(on_a_test_clock=False))
    shop.stripe.use_card(works=False)
    shop.stripe.change_plan(TEAM)
    shop.deliver_all()
    assert shop.store.invoice_statuses == {"in_1": "paid", "in_2": "open"}

    shop.stripe.skip(timedelta(days=1))
    shop.deliver_all()

    assert shop.store.invoice_statuses == {"in_1": "paid", "in_2": "void"}
    assert shop.access.plan is PRO


def test_the_same_event_a_hundred_times_at_once_is_one_change(shop: Shop) -> None:
    together = Barrier(100)

    def deliver(_: int) -> Outcome:
        together.wait()
        return process("evt_1", shop.store, shop.stripe, shop.stripe.clock).outcome

    with ThreadPoolExecutor(100) as pool:
        outcomes = Counter(pool.map(deliver, range(100)))

    assert outcomes == {Outcome.APPLIED: 1, Outcome.REPEAT: 99}
    assert shop.store.repeats == {"evt_1": 99}
    assert len(shop.store.timeline) == len(shop.store.outbox) == 1


def test_canceled_before_created_still_gives_the_right_access(shop: Shop) -> None:
    shop.stripe.cancel()
    shop.stripe.catch_up()
    created = shop.stripe.events[0]
    canceled = next(event for event in shop.stripe.events if event.type.endswith("deleted"))

    for event in (canceled, created):
        assert shop.deliver(event.id) is Outcome.APPLIED
        assert shop.access.plan is FREE


@pytest.mark.parametrize("step", range(4))
def test_the_next_try_finishes_an_event_that_was_interrupted(shop: Shop, step: int) -> None:
    class StoppedError(Exception):
        pass

    calls = iter(range(4))

    def stop_after[**P, R](call: Callable[P, R]) -> Callable[P, R]:
        def stopped(*args: P.args, **kwargs: P.kwargs) -> R:
            answer = call(*args, **kwargs)
            if next(calls) == step:
                raise StoppedError
            return answer

        return stopped

    with pytest.MonkeyPatch.context() as patch:
        for name in ("event", "by_stripe_id", "save"):
            patch.setattr(shop.store, name, stop_after(getattr(shop.store, name)))
        patch.setattr(shop.stripe, "latest", stop_after(shop.stripe.latest))
        with pytest.raises(StoppedError):
            shop.deliver("evt_1")
    saved = step == 3
    assert len(shop.store.timeline) == len(shop.store.outbox) == int(saved)

    assert shop.deliver("evt_1") is (Outcome.REPEAT if saved else Outcome.APPLIED)

    assert shop.access.plan is PRO
    assert len(shop.store.timeline) == len(shop.store.outbox) == 1


def test_a_change_in_the_meantime_is_not_overwritten_with_an_old_answer(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers: list[Latest] = []
    latest = shop.stripe.latest

    def slow(customer: Customer) -> Latest:
        answers.append(latest(customer))
        if len(answers) == 1:
            shop.stripe.change_plan(TEAM)
            shop.deliver(shop.stripe.events[-1].id)
        return answers[0] if len(answers) == 2 else answers[-1]

    monkeypatch.setattr(shop.stripe, "latest", slow)

    assert shop.deliver("evt_1") is Outcome.APPLIED

    assert [answer.subscriptions[0].plan for answer in answers] == [PRO, TEAM, TEAM]
    assert shop.access.plan is TEAM
    assert [entry["version"] for entry in shop.store.timeline] == [1, 2]


def test_a_customer_who_keeps_changing_is_left_to_the_queue(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    tries = []

    def refuse(_: object) -> None:
        tries.append(1)
        raise OldVersionError

    monkeypatch.setattr(shop.store, "save", refuse)

    with pytest.raises(OldVersionError):
        shop.deliver("evt_1")
    assert len(tries) == TRIES
    assert not shop.store.event("evt_1").done


def test_an_event_of_somebody_else_is_marked_as_done_without_a_change(shop: Shop) -> None:
    shop.stripe.send("customer.subscription.created", group="cus_unknown")
    event = shop.stripe.events[-1]

    assert shop.deliver(event.id) is Outcome.UNKNOWN_CUSTOMER
    assert shop.deliver(event.id) is Outcome.REPEAT
    assert shop.store.timeline == shop.store.outbox == []


def test_an_event_of_a_demo_customer_who_expired_is_skipped(shop: Shop) -> None:
    expired = Customer("customer-1", CUSTOMER, CLOCK, expires_at=START)
    shop.store.register(expired, START)

    assert shop.deliver("evt_1") is Outcome.EXPIRED_CUSTOMER
    assert shop.deliver("evt_1") is Outcome.REPEAT
    assert shop.store.timeline == shop.store.outbox == []


def test_a_dispute_is_found_through_its_charge(shop: Shop) -> None:
    shop.stripe.dispute()

    assert shop.deliver(shop.stripe.events[-1].id) is Outcome.APPLIED

    assert shop.last["customer_id"] == "customer-1"
    assert shop.last["event"]["type"] == "charge.dispute.created"


def test_a_refund_does_not_change_the_access(shop: Shop) -> None:
    shop.deliver_all()
    before = shop.access
    shop.stripe.refund()

    shop.deliver(shop.stripe.events[-1].id)

    assert shop.access == before
    assert shop.last["changed"] == []


def test_a_late_payment_goes_from_a_banner_to_read_only_to_the_free_plan(shop: Shop) -> None:
    def banner_after(days: int) -> Banner | None:
        shop.stripe.skip(timedelta(days=days))
        shop.deliver_all()
        return shop.access.banner

    shop.stripe.fail_the_next_payment()

    assert banner_after(0) is Banner.PAYMENT_FAILED
    assert banner_after(6) is Banner.PAYMENT_FAILED
    assert shop.access.features == PRO.features
    assert banner_after(1) is Banner.READ_ONLY
    assert shop.access.read_only
    assert shop.last["changed"] == ["access.banner", "access.read_only", "access.valid_until"]
    assert banner_after(7) is None
    assert shop.access.plan is FREE
    assert shop.stripe.entitled == PRO.features


def test_a_payment_on_day_five_takes_the_banner_away(shop: Shop) -> None:
    shop.stripe.fail_the_next_payment()
    shop.deliver_all()
    late = shop.access
    shop.stripe.skip(timedelta(days=5))
    shop.stripe.use_card(works=True)
    shop.stripe.pay()

    shop.deliver_all()

    assert late.banner is Banner.PAYMENT_FAILED
    assert shop.access == Access(PRO, PRO.features)
    assert late.features == shop.access.features


def test_a_real_customer_uses_the_real_time() -> None:
    shop = Shop(subscribed(on_a_test_clock=False))
    shop.stripe.skip(timedelta(days=3))

    shop.deliver("evt_1")

    assert shop.last["at"] == (START + timedelta(days=3)).isoformat()
    assert shop.store.customers["customer-1"].state.clock is None


def test_the_time_of_a_test_clock_is_the_time_of_its_customer(shop: Shop) -> None:
    shop.stripe.skip(timedelta(days=3))
    ready = shop.stripe.events[-1]

    assert (ready.type, ready.group) == ("test_helpers.test_clock.ready", CLOCK)
    assert shop.deliver(ready.id) is Outcome.APPLIED

    assert shop.last["at"] == (START + timedelta(days=3)).isoformat()
