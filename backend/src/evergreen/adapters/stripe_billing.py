from collections.abc import Callable
from datetime import datetime

import stripe
from stripe import StripeClient

from evergreen.adapters.stripe_client import unless_missing, without_details
from evergreen.adapters.stripe_objects import clock_time, moment, read_invoice, read_subscription
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.invoices import Invoice
from evergreen.domain.plans import Feature

NEWEST_INVOICES = 50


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


class StripeBilling:
    def __init__(self, client: Callable[[], StripeClient]) -> None:
        self._client = client

    @without_details()
    def latest(self, customer: Customer) -> Latest:
        listed = subscriptions_of(self._client(), customer)
        invoices = self._invoices(customer)
        return Latest(
            tuple(read_subscription(subscription, invoices) for subscription in listed),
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

    def _invoices(self, customer: Customer) -> tuple[Invoice, ...]:
        listed = self._client().v1.invoices.list(
            {"customer": customer.stripe_id, "limit": NEWEST_INVOICES}
        )
        return tuple(
            read_invoice(invoice, invoice.status_transitions.finalized_at)
            for invoice in listed.data
            if invoice.status_transitions.finalized_at
        )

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
