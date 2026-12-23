from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from evergreen.domain import emails
from evergreen.domain.access import GRACE
from evergreen.domain.changes import OwnEvent
from evergreen.domain.customers import Customer, access_now
from evergreen.domain.emails import Email
from evergreen.domain.invoices import InvoiceStatus, LateInvoice
from evergreen.domain.records import Record
from evergreen.domain.subscriptions import Subscription

SPARE_TIME = timedelta(hours=1)


class Step(StrEnum):
    FIRST_EMAIL = "first_email"
    REMINDER = "reminder"
    READ_ONLY = "read_only"


COMES_AFTER = {
    Step.FIRST_EMAIL: timedelta(0),
    Step.REMINDER: timedelta(days=3),
    Step.READ_ONLY: GRACE,
}
NEXT = {Step.FIRST_EMAIL: Step.REMINDER, Step.REMINDER: Step.READ_ONLY}


class TooEarlyError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Wait:
    customer_id: str
    invoice_id: str
    step: Step
    token: str


@dataclass(frozen=True, slots=True)
class Late:
    invoice: LateInvoice
    subscription: Subscription

    def due_at(self, step: Step) -> datetime:
        return self.invoice.finalized_at + COMES_AFTER[step]

    @property
    def works_until(self) -> datetime:
        grace_ends = self.due_at(Step.READ_ONLY)
        return min(grace_ends, self.subscription.cancel_at or grace_ends)


def late_payment(customer: Customer | None, now: datetime) -> Late | None:
    if customer is None or access_now(customer.state, now).banner is None:
        return None
    subscription = customer.state.subscription
    if subscription is None or subscription.late_invoice is None:
        return None
    return Late(subscription.late_invoice, subscription)


def still_late(invoice_id: str, customer: Customer | None, now: datetime) -> Late | None:
    late = late_payment(customer, now)
    return late if late and late.invoice.id == invoice_id else None


def is_over(wait: Wait, customer: Customer | None, now: datetime) -> bool:
    late = still_late(wait.invoice_id, customer, now)
    return customer is None or late is None or customer.state.time(now) >= late.due_at(wait.step)


def longest_wait(late: Late, step: Step, customer: Customer, now: datetime) -> timedelta:
    ends = customer.expires_at or max(late.due_at(step), now)
    return ends + SPARE_TIME - now


def email_of(step: Step, late: Late, cents: int) -> Email:
    plan = late.subscription.plan
    if step is Step.READ_ONLY:
        return emails.read_only(plan, cents)
    write = emails.payment_failed if step is Step.FIRST_EMAIL else emails.payment_reminder
    return write(plan, cents, late.works_until)


def step_event(
    step: Step, invoice: Record, late: Late | None, customer: Customer, now: datetime
) -> OwnEvent:
    time = customer.state.time(now)
    if late is None:
        outcome = "paid" if invoice["status"] == InvoiceStatus.PAID else "ended"
        return OwnEvent(f"late_payment.{outcome}", invoice["id"], time)
    due = late.due_at(step)
    if time < due:
        raise TooEarlyError
    at = due if customer.clock_id else now
    email = email_of(step, late, int(invoice["amount_due"]))
    return OwnEvent(f"late_payment.{step}", invoice["id"], at, email)
