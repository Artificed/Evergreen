from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from evergreen.domain.invoices import Invoice

REFUND_WINDOW = timedelta(days=14)


class RefundState(StrEnum):
    WAITING = "waiting"
    APPROVED = "approved"
    REJECTED = "rejected"
    REFUNDED = "refunded"
    FAILED = "failed"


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


def refundable(invoice: Invoice) -> int:
    return invoice.amount_paid - invoice.refunded if invoice.paid_at else 0


def refund_ends(invoice: Invoice) -> datetime | None:
    return invoice.paid_at + REFUND_WINDOW if invoice.paid_at and refundable(invoice) else None


def check_refund(
    invoice: Invoice, amount: int | None, asked_before: Iterable[Refund], time: datetime
) -> int:
    if any(each.invoice_id == invoice.id for each in asked_before):
        raise NoRefundError(NoRefund.ALREADY_ASKED)
    ends = refund_ends(invoice)
    if ends is None:
        raise NoRefundError(NoRefund.NOTHING_PAID)
    if time >= ends:
        raise NoRefundError(NoRefund.TOO_LATE)
    wanted = refundable(invoice) if amount is None else amount
    if not 0 < wanted <= refundable(invoice):
        raise NoRefundError(NoRefund.TOO_MUCH)
    return wanted
