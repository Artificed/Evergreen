from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.plans import PRO, Feature, Plan
from evergreen.domain.subscriptions import Invoice, Status, Subscription, first_unpaid

START = datetime(2027, 1, 1, tzinfo=UTC)
MONTH = timedelta(days=30)
TRIAL = timedelta(days=7)
DRAFT = timedelta(hours=1)
FIRST_PAYMENT = timedelta(hours=23)
RETRIES = timedelta(days=14)

LIVE = {Status.ACTIVE, Status.PAST_DUE, Status.TRIALING}
CUSTOMER = "cus_1"
CLOCK = "clock_1"


@dataclass
class Simulated:
    now: Subscription
    invoices: list[Invoice] = field(default_factory=list)
    charge_at: datetime | None = None
    features_stay: bool = False

    def next_step(self) -> datetime | None:
        match self.now.status:
            case Status.INCOMPLETE:
                return self.now.created + FIRST_PAYMENT
            case Status.PAST_DUE:
                unpaid = first_unpaid(self.invoices)
                return unpaid.finalized_at + RETRIES if unpaid else None
            case Status.ACTIVE | Status.TRIALING:
                return self.charge_at or self.now.period_end
        return None


class SimulatedStripe:
    def __init__(self, *, on_a_test_clock: bool) -> None:
        self.on_a_test_clock = on_a_test_clock
        self.time = START
        self.card_works: bool | None = True
        self.subscriptions: list[Simulated] = []
        self.entitled: frozenset[Feature] = frozenset()
        self.events: list[StoredEvent] = []
        self.interrupt: Callable[[], None] = lambda: None

    def clock(self) -> datetime:
        return START if self.on_a_test_clock else self.time

    def latest(self, _customer: Customer) -> Latest:
        clock = self.time if self.on_a_test_clock else None
        listed = [(each, each.now) for each in self.subscriptions]
        self.interrupt()
        found = tuple(
            replace(subscription, late_invoice=first_unpaid(each.invoices))
            if subscription.status is Status.PAST_DUE
            else subscription
            for each, subscription in listed
        )
        self.interrupt()
        return Latest(found, self.entitled, clock)

    def customer_of_charge(self, charge_id: str) -> str | None:
        return CUSTOMER if charge_id == "ch_1" else None

    def send(self, kind: str, group: str = CUSTOMER, charge_id: str | None = None) -> None:
        number = len(self.events) + 1
        self.events.append(
            StoredEvent(f"evt_{number}", kind, group, self.clock(), charge_id=charge_id)
        )

    @property
    def live(self) -> Simulated | None:
        return next((each for each in self.subscriptions if each.now.status in LIVE), None)

    @property
    def last(self) -> Simulated | None:
        return self.subscriptions[-1] if self.subscriptions else None

    def features_due(self) -> frozenset[Feature]:
        return frozenset(
            feature
            for each in self.subscriptions
            if each.now.status in LIVE or each.features_stay
            for feature in each.now.plan.features
        )

    def catch_up(self) -> None:
        if self.entitled != self.features_due():
            self.entitled = self.features_due()
            self.send("entitlements.active_entitlement_summary.updated")

    def bill(self, each: Simulated, *, paid: bool) -> None:
        number = sum(len(other.invoices) for other in self.subscriptions) + 1
        each.invoices.insert(0, Invoice(f"in_{number}", self.time, unpaid=not paid))
        self.send("invoice.paid" if paid else "invoice.payment_failed")

    def subscribe(self, plan: Plan, *, trial: bool = False) -> None:
        if self.live or (self.last and self.last.now.status is Status.INCOMPLETE):
            return
        ends = self.time + (TRIAL if trial else MONTH)
        paid = trial or self.card_works is True
        status = Status.TRIALING if trial else Status.ACTIVE if paid else Status.INCOMPLETE
        each = Simulated(
            Subscription(
                id=f"sub_{len(self.subscriptions) + 1}",
                status=status,
                plan=plan,
                seats=1,
                created=self.time,
                period_start=self.time,
                period_end=ends,
                trial_end=ends if trial else None,
            )
        )
        self.subscriptions.append(each)
        self.send("customer.subscription.created")
        self.bill(each, paid=paid)

    def set(
        self,
        each: Simulated,
        kind: str = "updated",
        **fields: Any,  # noqa: ANN401
    ) -> None:
        each.now = replace(each.now, **fields)
        self.send(f"customer.subscription.{kind}")

    def change_plan(self, plan: Plan, seats: int = 1) -> None:
        if self.live and self.live.now.plan is not plan:
            self.set(self.live, plan=plan, seats=seats)

    def cancel_at_the_end(self) -> None:
        if self.live and not self.live.now.cancel_at:
            self.set(self.live, cancel_at=self.live.now.period_end)

    def undo_cancel(self) -> None:
        if self.live and self.live.now.cancel_at:
            self.set(self.live, cancel_at=None)

    def cancel(self) -> None:
        if self.live:
            self.live.charge_at = None
            self.set(self.live, "deleted", status=Status.CANCELED)

    def use_card(self, *, works: bool | None) -> None:
        self.card_works = works
        self.send("customer.updated")

    def fail_the_next_payment(self) -> None:
        if self.live:
            self.use_card(works=False)
            self.skip(self.live.now.period_end + 2 * DRAFT - self.time)

    def pay(self) -> None:
        each = self.last
        if each is None or not self.card_works or not first_unpaid(each.invoices):
            return
        if each.now.status not in {Status.PAST_DUE, Status.INCOMPLETE}:
            return
        each.invoices[0] = replace(each.invoices[0], unpaid=False)
        self.send("invoice.paid")
        self.set(each, status=Status.ACTIVE)

    def resume(self) -> None:
        each = self.last
        if each and self.card_works and each.now.status is Status.PAUSED:
            self.bill(each, paid=True)
            self.start_period(each, self.time, "resumed")

    def refund(self) -> None:
        self.send("charge.refunded")

    def dispute(self) -> None:
        self.send("charge.dispute.created", group=f"dp_{len(self.events)}", charge_id="ch_1")

    def start_period(self, each: Simulated, starts: datetime, kind: str = "updated") -> None:
        self.set(each, kind, status=Status.ACTIVE, period_start=starts, period_end=starts + MONTH)

    def skip(self, duration: timedelta) -> None:
        until = self.time + duration
        while due := min(self.steps_until(until), key=lambda step: step[0], default=None):
            self.time = max(self.time, due[0])
            self.step(due[1])
        self.time = until
        if self.on_a_test_clock:
            self.send("test_helpers.test_clock.ready", group=CLOCK)

    def steps_until(self, until: datetime) -> Iterator[tuple[datetime, Simulated]]:
        for each in self.subscriptions:
            step = each.next_step()
            if step and step <= until:
                yield step, each

    def step(self, each: Simulated) -> None:
        if each.now.status is Status.INCOMPLETE:
            self.set(each, status=Status.INCOMPLETE_EXPIRED)
        elif each.now.status is Status.PAST_DUE:
            each.features_stay = True
            self.set(each, "deleted", status=Status.CANCELED)
        elif each.charge_at:
            each.charge_at = None
            self.bill(each, paid=bool(self.card_works))
            if not self.card_works:
                self.set(each, status=Status.PAST_DUE)
        elif each.now.cancel_at:
            self.set(each, "deleted", status=Status.CANCELED)
        elif each.now.status is Status.TRIALING and self.card_works is None:
            self.set(each, "paused", status=Status.PAUSED)
        else:
            self.send("invoice.created")
            each.charge_at = each.now.period_end + DRAFT
            self.start_period(each, each.now.period_end)


def subscribed(plan: Plan = PRO, *, on_a_test_clock: bool = True) -> SimulatedStripe:
    stripe = SimulatedStripe(on_a_test_clock=on_a_test_clock)
    stripe.subscribe(plan)
    stripe.catch_up()
    return stripe
