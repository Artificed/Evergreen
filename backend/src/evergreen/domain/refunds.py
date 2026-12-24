from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from evergreen.domain.invoices import Invoice, InvoiceStatus

REFUND_WINDOW = timedelta(days=14)


class RefundState(StrEnum):
    WAITING = "waiting"
    APPROVED = "approved"
    REJECTED = "rejected"
    REFUNDED = "refunded"


class NoRefund(StrEnum):
    ALREADY_ASKED = "already_asked"
    NOTHING_PAID = "nothing_paid"
    TOO_LATE = "too_late"
    TOO_MUCH = "too_much"


class NoRefundError(Exception):
    def __init__(self, reason: NoRefund) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Refund:
    invoice_id: str
    number: str
    amount: int
    currency: str
    asked_at: datetime
    question_id: str
    state: RefundState = RefundState.WAITING
    decided_at: datetime | None = None
    note: str | None = None


def credit_left(invoices: Iterable[Invoice]) -> int:
    counted = (each for each in invoices if each.status is not InvoiceStatus.VOID)
    return sum(each.amount_due - each.total for each in counted)


def money_left(invoices: tuple[Invoice, ...], refunds: Iterable[Refund]) -> int:
    promised = {
        each.invoice_id: each.amount for each in refunds if each.state is not RefundState.REJECTED
    }
    paid = sum(each.amount_paid - max(each.refunded, promised.get(each.id, 0)) for each in invoices)
    return paid - max(credit_left(invoices), 0)


def still_paid(invoice: Invoice) -> int:
    return invoice.amount_paid - invoice.refunded if invoice.paid_at else 0


def refundable(invoice: Invoice, left: int) -> int:
    return max(min(still_paid(invoice), left), 0)


def refund_ends(invoice: Invoice) -> datetime | None:
    return invoice.paid_at + REFUND_WINDOW if invoice.paid_at and still_paid(invoice) else None


def check_refund(
    invoice: Invoice, amount: int | None, asked_before: Iterable[Refund], limit: int, time: datetime
) -> int:
    if any(each.invoice_id == invoice.id for each in asked_before):
        raise NoRefundError(NoRefund.ALREADY_ASKED)
    ends = refund_ends(invoice)
    if ends is None:
        raise NoRefundError(NoRefund.NOTHING_PAID)
    if time >= ends:
        raise NoRefundError(NoRefund.TOO_LATE)
    wanted = limit if amount is None else amount
    if not 0 < wanted <= limit:
        raise NoRefundError(NoRefund.TOO_MUCH)
    return wanted
