from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

PLAN_CHANGE = "subscription_update"
WITHOUT_A_PLAN = "manual"
SMALLEST_PAYMENT = 50


class InvoiceStatus(StrEnum):
    OPEN = "open"
    PAID = "paid"
    UNCOLLECTIBLE = "uncollectible"
    VOID = "void"


@dataclass(frozen=True, slots=True)
class Line:
    description: str
    amount: int


@dataclass(frozen=True, slots=True)
class Invoice:
    id: str
    number: str | None
    subscription_id: str | None
    status: InvoiceStatus
    unpaid: bool
    finalized_at: datetime
    reason: str
    currency: str
    total: int
    amount_due: int
    amount_paid: int
    refunded: int = 0
    paid_at: datetime | None = None
    lines: tuple[Line, ...] = ()
    page_url: str | None = None
    pdf_url: str | None = None

    @property
    def is_declined_change(self) -> bool:
        return self.reason == PLAN_CHANGE and self.status is InvoiceStatus.OPEN

    @property
    def is_for_a_plan(self) -> bool:
        return self.reason != WITHOUT_A_PLAN


@dataclass(frozen=True, slots=True)
class LateInvoice:
    id: str
    finalized_at: datetime


@dataclass(frozen=True, slots=True)
class DueInvoice:
    total: int
    amount_due: int
    charged_at: datetime


def charged(cents: int) -> int:
    return cents if cents >= SMALLEST_PAYMENT else 0


def newest_first(invoices: Iterable[Invoice]) -> tuple[Invoice, ...]:
    def place(invoice: Invoice) -> tuple[datetime, str]:
        return invoice.finalized_at, invoice.number or ""

    return tuple(sorted(invoices, key=place, reverse=True))


def first_unpaid(newest_first: Iterable[Invoice]) -> LateInvoice | None:
    first = None
    for invoice in newest_first:
        if invoice.status is InvoiceStatus.VOID or invoice.reason == PLAN_CHANGE:
            continue
        if not invoice.unpaid:
            break
        first = LateInvoice(invoice.id, invoice.finalized_at)
    return first
