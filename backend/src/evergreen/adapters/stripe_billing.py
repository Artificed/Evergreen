from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import stripe
from stripe import StripeClient

from evergreen.adapters.stripe_client import unless_missing, without_details
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.invoices import (
    DueInvoice,
    Invoice,
    InvoiceStatus,
    Line,
    charged,
    first_unpaid,
    newest_first,
)
from evergreen.domain.plans import PAID_PLANS, Feature, Plan
from evergreen.domain.subscriptions import Status, Subscription

if TYPE_CHECKING:
    from stripe.billing_portal import Configuration
    from stripe.params import InvoiceListParams

PLAN_OF_PRODUCT = {f"evergreen_{plan.id}": plan for plan in PAID_PLANS}
REFUNDED_PRODUCT = "evergreen_refunded"
PORTAL = {"used_by": "evergreen"}
STILL_OWED = frozenset({"max_payment_attempts", "payment_not_received"})
NEWEST_INVOICES = 50


class MissingCatalogError(Exception):
    pass


class UnknownProductError(Exception):
    pass


def product_id(plan: Plan) -> str:
    return f"evergreen_{plan.id}"


def price_key(plan: Plan) -> str:
    return f"evergreen_{plan.id}_monthly"


def price_id(client: StripeClient, plan: Plan) -> str:
    found = client.v1.prices.list({"lookup_keys": [price_key(plan)], "active": True}).data
    if not found:
        raise MissingCatalogError(price_key(plan))
    return found[0].id


def find_portal(client: StripeClient) -> Configuration | None:
    listed = client.v1.billing_portal.configurations.list({"active": True, "limit": 100})
    for portal in listed.auto_paging_iter():
        marks = portal.metadata.to_dict() if portal.metadata else {}
        if marks.items() >= PORTAL.items():
            return portal
    return None


def portal_id(client: StripeClient) -> str:
    portal = find_portal(client)
    if portal is None:
        raise MissingCatalogError("customer portal")
    return portal.id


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


def read_invoices(listed: Iterable[stripe.Invoice]) -> tuple[Invoice, ...]:
    return newest_first(
        read_invoice(invoice, invoice.status_transitions.finalized_at)
        for invoice in listed
        if invoice.status_transitions.finalized_at
    )


def due_invoice(listed: Iterable[stripe.Invoice], subscription_id: str) -> DueInvoice | None:
    for invoice in listed:
        charged_at = invoice.automatically_finalizes_at
        if charged_at and subscription_of(invoice) == subscription_id:
            return DueInvoice(invoice.total, charged(invoice.amount_due), moment(charged_at))
    return None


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


def subscriptions_of(client: StripeClient, customer: Customer) -> list[stripe.Subscription]:
    listed = client.v1.subscriptions.list(
        {
            "customer": customer.stripe_id,
            "status": "all",
            "limit": 100,
            "expand": ["data.test_clock"],
        }
    )
    return list(listed.auto_paging_iter())


def invoices_of(client: StripeClient, customer: Customer) -> list[stripe.Invoice]:
    wanted: InvoiceListParams = {"customer": customer.stripe_id, "limit": NEWEST_INVOICES}
    return client.v1.invoices.list(wanted).data


class StripeBilling:
    def __init__(self, client: Callable[[], StripeClient]) -> None:
        self._client = client

    @without_details()
    def latest(self, customer: Customer) -> Latest:
        listed = subscriptions_of(self._client(), customer)
        found = invoices_of(self._client(), customer)
        invoices = read_invoices(found)
        return Latest(
            tuple(
                replace(
                    read_subscription(subscription, invoices),
                    due_invoice=due_invoice(found, subscription.id),
                )
                for subscription in listed
            ),
            self._entitled(customer),
            self._clock(customer, listed),
            invoices,
        )

    @without_details()
    def customer_of_charge(self, charge_id: str) -> str | None:
        customer = self._client().v1.charges.retrieve(charge_id).customer
        return customer.id if isinstance(customer, stripe.Customer) else customer

    def _entitled(self, customer: Customer) -> frozenset[Feature]:
        listed = unless_missing(
            lambda: self._client().v1.entitlements.active_entitlements.list(
                {"customer": customer.stripe_id, "limit": 100}
            )
        )
        keys = {each.lookup_key for each in listed.auto_paging_iter()} if listed else set()
        return frozenset(feature for feature in Feature if feature in keys)

    def _clock(self, customer: Customer, listed: list[stripe.Subscription]) -> datetime | None:
        if customer.clock_id is None:
            return None
        clock_id = customer.clock_id
        if time := clock_time(listed):
            return time
        clock = unless_missing(
            lambda: self._client().v1.test_helpers.test_clocks.retrieve(clock_id)
        )
        return moment(clock.frozen_time) if clock else customer.state.clock
