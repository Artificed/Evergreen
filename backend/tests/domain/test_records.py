from dataclasses import replace
from datetime import UTC, datetime, timedelta

from evergreen.domain.invoices import DueInvoice, Invoice, InvoiceStatus, LateInvoice, Line
from evergreen.domain.plans import PRO
from evergreen.domain.records import (
    fingerprint,
    invoice_record,
    read_invoice,
    read_subscription,
    subscription_record,
)
from evergreen.domain.subscriptions import Status, Subscription

PAID_AT = datetime(2027, 1, 12, 9, tzinfo=UTC)
PAID = Invoice(
    id="in_1",
    number="OAKTR9P2-0004",
    subscription_id=None,
    status=InvoiceStatus.PAID,
    unpaid=False,
    finalized_at=PAID_AT,
    reason="subscription_cycle",
    currency="usd",
    total=1000,
    amount_due=1000,
    amount_paid=1000,
    paid_at=PAID_AT,
    lines=(Line("Pro for a month", 1000),),
    page_url="https://invoice.stripe.com/i/in_1",
)
PRO_MONTH = Subscription(
    id="sub_1",
    status=Status.ACTIVE,
    plan=PRO,
    seats=1,
    created=PAID_AT,
    period_start=PAID_AT,
    period_end=PAID_AT + timedelta(days=31),
)
REFUNDED = replace(PAID, refunded=400)
OPEN = replace(PAID, status=InvoiceStatus.OPEN, unpaid=True, amount_paid=0, paid_at=None)


def test_a_saved_invoice_is_read_again() -> None:
    for invoice in (PAID, REFUNDED, OPEN):
        links = {"page_url": invoice.page_url, "pdf_url": None}
        assert read_invoice(invoice_record(invoice) | links) == invoice


def test_a_saved_subscription_is_read_again() -> None:
    due = replace(PRO_MONTH, due_invoice=DueInvoice(1000, 400, PAID_AT))
    late = replace(PRO_MONTH, late_invoice=LateInvoice("in_1", PAID_AT))
    for subscription in (PRO_MONTH, due, late):
        assert read_subscription(subscription_record(subscription)) == subscription


def test_a_subscription_that_was_saved_without_its_due_invoice_is_the_same() -> None:
    saved = subscription_record(PRO_MONTH)
    del saved["due_invoice"]
    assert read_subscription(saved) == PRO_MONTH


def test_only_a_refund_changes_the_record_of_an_invoice() -> None:
    assert "refunded" not in invoice_record(PAID)
    assert fingerprint(invoice_record(PAID)) != fingerprint(invoice_record(REFUNDED))
