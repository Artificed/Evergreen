from collections.abc import Iterable
from datetime import UTC, datetime

import stripe

from evergreen.adapters.stripe_catalog import PLAN_OF_PRODUCT
from evergreen.domain.invoices import Invoice, InvoiceStatus, Line, first_unpaid
from evergreen.domain.subscriptions import Status, Subscription

STILL_OWED = frozenset({"max_payment_attempts", "payment_not_received"})


class UnknownProductError(Exception):
    pass


def moment(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def maybe_moment(seconds: int | None) -> datetime | None:
    return None if seconds is None else moment(seconds)


def is_unpaid(invoice: stripe.Invoice) -> bool:
    if invoice.status != "uncollectible":
        return invoice.status == "open"
    details = invoice.status_details
    return bool(details and details.uncollectible and details.uncollectible.reason in STILL_OWED)


def subscription_of(invoice: stripe.Invoice) -> str | None:
    details = invoice.parent.subscription_details if invoice.parent else None
    return str(details.subscription) if details else None


def read_lines(invoice: stripe.Invoice) -> tuple[Line, ...]:
    return tuple(Line(line.description or "", line.amount) for line in invoice.lines.data)


def read_invoice(invoice: stripe.Invoice, finalized_at: int) -> Invoice:
    return Invoice(
        id=invoice.id,
        number=invoice.number,
        subscription_id=subscription_of(invoice),
        status=InvoiceStatus(str(invoice.status)),
        unpaid=is_unpaid(invoice),
        finalized_at=moment(finalized_at),
        reason=str(invoice.billing_reason),
        currency=invoice.currency,
        total=invoice.total,
        amount_due=invoice.amount_due,
        amount_paid=invoice.amount_paid,
        refunded=invoice.post_payment_credit_notes_amount,
        paid_at=maybe_moment(invoice.status_transitions.paid_at),
        lines=read_lines(invoice),
        page_url=invoice.hosted_invoice_url,
        pdf_url=invoice.invoice_pdf,
    )


def plan_item(subscription: stripe.Subscription) -> stripe.SubscriptionItem:
    for item in subscription.items.data:
        if item.price.product in PLAN_OF_PRODUCT:
            return item
    raise UnknownProductError(subscription.id)


def read_subscription(
    subscription: stripe.Subscription, invoices: Iterable[Invoice] = ()
) -> Subscription:
    item = plan_item(subscription)
    status = Status(subscription.status)
    own = [each for each in invoices if each.subscription_id == subscription.id]
    details = subscription.cancellation_details
    return Subscription(
        id=subscription.id,
        status=status,
        plan=PLAN_OF_PRODUCT[str(item.price.product)],
        seats=item.quantity or 1,
        created=moment(subscription.created),
        period_start=moment(item.current_period_start),
        period_end=moment(item.current_period_end),
        trial_end=maybe_moment(subscription.trial_end),
        cancel_at=maybe_moment(subscription.cancel_at),
        cancel_reason=details.reason if details else None,
        ended_at=maybe_moment(subscription.ended_at),
        late_invoice=first_unpaid(own) if status is Status.PAST_DUE else None,
    )


def clock_time(subscriptions: list[stripe.Subscription]) -> datetime | None:
    clock = subscriptions[0].test_clock if subscriptions else None
    if isinstance(clock, stripe.test_helpers.TestClock):
        return moment(clock.frozen_time)
    return None
