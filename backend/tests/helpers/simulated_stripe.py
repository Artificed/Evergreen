from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from evergreen.adapters.stripe_payments import Payment
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.events import HANDLED_EVENTS
from evergreen.domain.invoices import (
    PLAN_CHANGE,
    DueInvoice,
    Invoice,
    InvoiceStatus,
    Line,
    first_unpaid,
)
from evergreen.domain.plans import PRO, Feature, Plan
from evergreen.domain.subscriptions import Status, Subscription

START = datetime(2027, 1, 1, tzinfo=UTC)
MONTH = timedelta(days=30)
TRIAL = timedelta(days=7)
DRAFT = timedelta(hours=1)
FIRST_PAYMENT = timedelta(hours=23)
RETRIES = timedelta(days=14)
UNPAID_CHANGE = timedelta(hours=23)

LIVE = {Status.ACTIVE, Status.PAST_DUE, Status.TRIALING}
CUSTOMER = "cus_1"
CLOCK = "clock_1"


def make_invoice(
    number: int,
    finalized_at: datetime,
    status: InvoiceStatus = InvoiceStatus.OPEN,
    subscription_id: str = "sub_1",
) -> Invoice:
    paid = status is InvoiceStatus.PAID
    return Invoice(
        id=f"in_{number}",
        number=f"EVER-{number:04}",
        subscription_id=subscription_id,
        status=status,
        unpaid=status is InvoiceStatus.OPEN,
        finalized_at=finalized_at,
        reason="subscription_cycle",
        currency="usd",
        total=1000,
        amount_due=1000,
        amount_paid=1000 if paid else 0,
        paid_at=finalized_at if paid else None,
        lines=(Line("Pro (at $10.00 / month)", 1000),),
        page_url=f"https://invoice.stripe.com/i/in_{number}",
        pdf_url=f"https://pay.stripe.com/invoice/in_{number}/pdf",
    )


@dataclass
class Simulated:
    now: Subscription
    invoices: list[Invoice] = field(default_factory=list)
    charge_at: datetime | None = None
    features_stay: bool = False
    unpaid_change: str | None = None

    def next_step(self) -> datetime | None:
        steps = (self.end_of_unpaid_change(), self.next_status())
        return min((step for step in steps if step), default=None)

    def end_of_unpaid_change(self) -> datetime | None:
        for invoice in self.invoices:
            if invoice.id == self.unpaid_change:
                return min(invoice.finalized_at + UNPAID_CHANGE, self.now.period_end)
        return None

    def next_status(self) -> datetime | None:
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
        self.cards = 1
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
            replace(
                subscription,
                late_invoice=first_unpaid(each.invoices)
                if subscription.status is Status.PAST_DUE
                else None,
                due_invoice=DueInvoice(1000, 1000, each.charge_at) if each.charge_at else None,
            )
            for each, subscription in listed
        )
        invoices = [invoice for each in self.subscriptions for invoice in each.invoices]
        self.interrupt()
        return Latest(
            found,
            self.entitled,
            clock,
            tuple(sorted(invoices, key=lambda invoice: int(invoice.id[3:]), reverse=True)),
        )

    def customer_of_charge(self, charge_id: str) -> str | None:
        return CUSTOMER if charge_id == "ch_1" else None

    def send(self, kind: str, group: str = CUSTOMER, **more: Any) -> None:  # noqa: ANN401
        number, now = len(self.events) + 1, self.clock()
        if kind in HANDLED_EVENTS:
            created = START + timedelta(seconds=number)
            self.events.append(StoredEvent(f"evt_{number}", kind, group, now, created, **more))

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
        status = InvoiceStatus.PAID if paid else InvoiceStatus.OPEN
        each.invoices.insert(0, make_invoice(number, self.time, status, each.now.id))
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
        each = self.live
        if each is None or each.now.plan is plan or each.now.status is Status.PAST_DUE:
            return
        if each.charge_at:
            return
        self.void_unpaid_change(each)
        paid = plan.monthly_cents < each.now.plan.monthly_cents or self.card_works is True
        self.bill(each, paid=paid)
        each.invoices[0] = replace(each.invoices[0], reason=PLAN_CHANGE)
        if paid:
            self.set(each, plan=plan, seats=seats)
        else:
            each.unpaid_change = each.invoices[0].id
            self.set(each)

    def void_unpaid_change(self, each: Simulated) -> None:
        for number, invoice in enumerate(each.invoices):
            if invoice.id == each.unpaid_change:
                each.unpaid_change = None
                each.invoices[number] = replace(invoice, status=InvoiceStatus.VOID, unpaid=False)
                self.send("invoice.voided")

    def cancel_at_the_end(self) -> None:
        if self.live and not self.live.now.cancel_at:
            self.set(self.live, cancel_at=self.live.now.period_end)

    def undo_cancel(self) -> None:
        if self.live and self.live.now.cancel_at:
            self.set(self.live, cancel_at=None)

    def cancel(self) -> None:
        if self.live:
            self.live.charge_at = None
            self.end(self.live, "cancellation_requested")

    def end(self, each: Simulated, reason: str) -> None:
        self.set(
            each,
            "deleted",
            status=Status.CANCELED,
            cancel_reason=reason,
            ended_at=self.time,
        )

    @property
    def card(self) -> str | None:
        return None if self.card_works is None else f"pm_{self.cards}"

    def use_card(self, *, works: bool | None) -> None:
        self.card_works = works
        self.cards += 1
        self.send("customer.updated", new_card=self.card)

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
        each.invoices[0] = replace(
            each.invoices[0],
            status=InvoiceStatus.PAID,
            unpaid=False,
            amount_paid=1000,
            paid_at=self.time,
        )
        self.send("invoice.paid")
        self.set(each, status=Status.ACTIVE)

    def late_invoices(self, subscription_id: str) -> list[str]:
        return [
            invoice.id
            for each in self.subscriptions
            if each.now.id == subscription_id and each.now.status is Status.PAST_DUE
            for invoice in reversed(each.invoices)
            if invoice.unpaid
        ]

    def pay_invoice(self, invoice_id: str) -> Payment:
        each = self.last
        if each is None or invoice_id not in self.late_invoices(each.now.id):
            return Payment.NOT_OPEN
        if not self.card_works:
            return Payment.DECLINED
        self.pay()
        return Payment.PAID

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
        ends = each.end_of_unpaid_change()
        if ends and ends <= self.time:
            self.void_unpaid_change(each)
        elif each.now.status is Status.INCOMPLETE:
            self.set(each, status=Status.INCOMPLETE_EXPIRED)
        elif each.now.status is Status.PAST_DUE:
            each.features_stay = True
            self.end(each, "payment_failed")
        elif each.charge_at:
            each.charge_at = None
            self.bill(each, paid=bool(self.card_works))
            if not self.card_works:
                self.set(each, status=Status.PAST_DUE)
        elif each.now.cancel_at:
            self.end(each, "cancellation_requested")
        elif each.now.status is Status.TRIALING and self.card_works is None:
            self.set(each, "paused", status=Status.PAUSED)
        else:
            each.charge_at = each.now.period_end + DRAFT
            self.start_period(each, each.now.period_end)


def subscribed(plan: Plan = PRO, *, on_a_test_clock: bool = True) -> SimulatedStripe:
    stripe = SimulatedStripe(on_a_test_clock=on_a_test_clock)
    stripe.subscribe(plan)
    stripe.catch_up()
    return stripe
