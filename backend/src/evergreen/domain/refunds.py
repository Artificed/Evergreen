from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from itertools import dropwhile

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
    return sum(
        each.amount_due - each.total
        for each in invoices
        if each.status is not InvoiceStatus.VOID and not each.is_declined_change
    )


def decided(refunds: Iterable[Refund]) -> list[Refund]:
    return [each for each in refunds if each.state is not RefundState.WAITING]


def given_back(invoice: Invoice, refunds: Iterable[Refund]) -> int:
    promised = (
        each.amount
        for each in refunds
        if each.invoice_id == invoice.id and each.state is not RefundState.REJECTED
    )
    return max([invoice.refunded, *promised])


def still_paid(invoice: Invoice) -> int:
    return invoice.amount_paid - invoice.refunded if invoice.paid_at else 0


def refundable(invoice_id: str, newest_first: Iterable[Invoice], refunds: Sequence[Refund]) -> int:
    became_credit = 0
    for invoice in newest_first:
        if invoice.status is InvoiceStatus.VOID:
            continue
        returned = given_back(invoice, refunds)
        worth = invoice.total - invoice.amount_due + invoice.amount_paid
        if invoice.id == invoice_id:
            return max(min(invoice.amount_paid, worth - became_credit) - returned, 0)
        if invoice.is_for_a_plan:
            became_credit = max(became_credit - worth + returned, 0)
    return 0


def already_refunded(
    unused: int, newest_first: Iterable[Invoice], refunds: Sequence[Refund]
) -> int:
    paid = [each for each in newest_first if each.status is InvoiceStatus.PAID]
    since = list(dropwhile(lambda each: not given_back(each, refunds), reversed(paid)))
    if not since:
        return 0
    first, *later = since
    worth = sum(max(line.amount, 0) for line in first.lines) + sum(each.total for each in later)
    kept = worth - sum(given_back(each, refunds) for each in since)
    return unused - min(unused, max(kept, 0))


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
