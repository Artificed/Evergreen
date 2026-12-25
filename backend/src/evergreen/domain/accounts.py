from dataclasses import dataclass
from datetime import datetime

from evergreen.domain.access import Access
from evergreen.domain.customers import Customer, access_now
from evergreen.domain.invoices import Invoice
from evergreen.domain.records import Record
from evergreen.domain.refunds import Refund, credit_left, refundable
from evergreen.domain.subscriptions import Subscription


@dataclass(frozen=True, slots=True)
class Account:
    customer: Customer
    time: datetime
    invoices: tuple[Invoice, ...] = ()
    entries: tuple[Record, ...] = ()
    refunds: tuple[Refund, ...] = ()

    @property
    def access(self) -> Access:
        return access_now(self.customer.state, self.time)

    @property
    def subscription(self) -> Subscription | None:
        return self.customer.state.subscription

    @property
    def credit(self) -> int:
        due = self.subscription and self.subscription.due_invoice
        return credit_left(self.invoices) - (due.total - due.amount_due if due else 0)

    def refundable(self, invoice: Invoice) -> int:
        return refundable(invoice.id, self.invoices, self.refunds)

    def invoice(self, number: str) -> Invoice | None:
        return next((each for each in self.invoices if each.number == number), None)

    def late_invoice(self) -> Invoice | None:
        late = self.subscription and self.subscription.late_invoice
        return next((each for each in self.invoices if late and each.id == late.id), None)

    def refund(self, invoice: Invoice) -> Refund | None:
        return next((each for each in self.refunds if each.invoice_id == invoice.id), None)
