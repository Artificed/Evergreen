from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from evergreen.domain.invoices import (
    PLAN_CHANGE,
    WITHOUT_A_PLAN,
    Invoice,
    InvoiceStatus,
    Line,
    charged,
)
from evergreen.domain.refunds import (
    Refund,
    RefundState,
    already_refunded,
    credit_left,
    refundable,
)

START = datetime(2027, 1, 1, tzinfo=UTC)
MONTH = timedelta(days=30)
DRAFT_LASTS = timedelta(hours=1)
PRICES = (1000, 3000, 6000, 30_000)


@dataclass
class History:
    price: int
    invoices: list[Invoice] = field(default_factory=list)
    refunds: list[Refund] = field(default_factory=list)
    month_starts: datetime = START
    charged_at: datetime | None = None
    now: datetime = START
    used: float = 0
    used_up: int = 0
    rounding: int = 1

    def __post_init__(self) -> None:
        self.bill(self.price)

    def rest_of_the_month(self, price: int) -> int:
        return round(price * (1 - (self.now - self.month_starts) / MONTH))

    def bill(self, *amounts: int, card_works: bool = True, reason: str = PLAN_CHANGE) -> bool:
        self.invoices = [each for each in self.invoices if not each.is_declined_change]
        total = sum(amounts)
        due = charged(total - credit_left(self.invoices))
        is_paid = card_works or not due
        number = len(self.invoices) + 1
        invoice = Invoice(
            id=f"in_{number}",
            number=f"EVER-{number:04}",
            subscription_id=None if reason == WITHOUT_A_PLAN else "sub_1",
            status=InvoiceStatus.PAID if is_paid else InvoiceStatus.OPEN,
            unpaid=not is_paid,
            finalized_at=self.now,
            reason=reason,
            currency="usd",
            total=total,
            amount_due=due,
            amount_paid=due if is_paid else 0,
            paid_at=self.now if is_paid else None,
            lines=tuple(Line("", amount) for amount in amounts),
        )
        self.invoices.insert(0, invoice)
        return is_paid

    def wait(self, duration: timedelta) -> None:
        until = self.now + duration
        while (step := self.charged_at or self.month_starts + MONTH) <= until:
            self.use(step)
            if self.charged_at:
                self.charged_at = None
                self.bill(self.price)
            else:
                self.month_starts, self.charged_at = step, step + DRAFT_LASTS
        self.use(until)

    def wait_for_the_next_month(self, more: timedelta) -> None:
        self.wait(max(self.month_starts + MONTH + more - self.now, timedelta()))

    def use(self, until: datetime) -> None:
        self.used += self.price * ((until - self.now) / MONTH)
        self.now = until

    def change(self, price: int, card_works: bool) -> None:  # noqa: FBT001
        if self.charged_at:
            return
        unused, rest = self.rest_of_the_month(self.price), self.rest_of_the_month(price)
        month = [
            each
            for each in self.invoices
            if each.subscription_id and each.finalized_at >= self.month_starts
        ]
        owed = already_refunded(unused, month, self.refunds)
        if not self.bill(-unused, rest, owed, card_works=card_works):
            return
        self.price = price
        self.rounding += 1
        assert self.kept >= rest - self.rounding

    def refund(self, place: int, share: float) -> None:
        invoice = self.invoices[place % len(self.invoices)]
        limit = refundable(invoice.id, self.invoices, self.refunds)
        if limit and all(each.invoice_id != invoice.id for each in self.refunds):
            amount = max(round(limit * share), 1)
            refund = Refund(invoice.id, "", amount, "usd", self.now, "", RefundState.REFUNDED)
            self.refunds.append(refund)

    def use_up_the_credit(self) -> None:
        if (credit := credit_left(self.invoices)) > 0:
            self.bill(credit, reason=WITHOUT_A_PLAN)
            self.used_up += credit

    @property
    def kept(self) -> int:
        paid = sum(each.amount_paid for each in self.invoices)
        returned = sum(each.amount for each in self.refunds)
        return paid - returned - credit_left(self.invoices) - self.used_up


steps = st.one_of(
    st.builds(lambda hours: ("wait", timedelta(hours=hours)), st.integers(1, 24 * 40)),
    st.builds(
        lambda minutes: ("wait_for_the_next_month", timedelta(minutes=minutes)),
        st.integers(-24 * 60, 90),
    ),
    st.builds(
        lambda price, card_works: ("change", price, card_works),
        st.sampled_from(PRICES),
        st.booleans(),
    ),
    st.builds(
        lambda place, share: ("refund", place, share),
        st.integers(0, 5),
        st.one_of(st.just(1.0), st.floats(0, 1)),
    ),
    st.just(("use_up_the_credit",)),
)


@given(price=st.sampled_from(PRICES), history=st.lists(steps, max_size=12))
def test_no_order_of_refunds_and_changes_gives_money_away(
    price: int, history: list[tuple[str, *tuple[object, ...]]]
) -> None:
    customer = History(price)
    for name, *values in history:
        getattr(customer, name)(*values)

        assert customer.kept >= 0
        most = customer.used + customer.rest_of_the_month(customer.price)
        assert customer.kept <= most + customer.rounding
