from dataclasses import replace
from datetime import UTC, datetime

from evergreen.domain.invoices import Invoice, InvoiceStatus, Line
from evergreen.domain.records import fingerprint, invoice_record, read_invoice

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
REFUNDED = replace(PAID, refunded=400)
OPEN = replace(PAID, status=InvoiceStatus.OPEN, unpaid=True, amount_paid=0, paid_at=None)


def test_a_saved_invoice_is_read_again() -> None:
    for invoice in (PAID, REFUNDED, OPEN):
        links = {"page_url": invoice.page_url, "pdf_url": None}
        assert read_invoice(invoice_record(invoice) | links) == invoice


def test_only_a_refund_changes_the_record_of_an_invoice() -> None:
    assert "refunded" not in invoice_record(PAID)
    assert fingerprint(invoice_record(PAID)) != fingerprint(invoice_record(REFUNDED))
