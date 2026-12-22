from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import stripe
from stripe import StripeClient

from evergreen.adapters.stripe_catalog import PLAN_OF_PRODUCT
from evergreen.domain.customers import Customer, Latest
from evergreen.domain.plans import Feature
from evergreen.domain.subscriptions import Invoice, Status, Subscription, first_unpaid

STILL_OWED = frozenset({"max_payment_attempts", "payment_not_received"})


class UnknownProductError(Exception):
    pass


class StripeFailedError(Exception):
    pass


@contextmanager
def without_details() -> Iterator[None]:
    try:
        yield
    except stripe.StripeError as error:
        facts = (type(error).__name__, error.http_status, error.code, error.request_id)
        raise StripeFailedError(" ".join(str(fact) for fact in facts if fact)) from None


def unless_deleted[T](ask: Callable[[], T]) -> T | None:
    try:
        return ask()
    except stripe.InvalidRequestError as error:
        if error.code != "resource_missing":
            raise
        return None


def moment(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def is_unpaid(invoice: stripe.Invoice) -> bool:
    if invoice.status != "uncollectible":
        return invoice.status == "open"
    details = invoice.status_details
    return bool(details and details.uncollectible and details.uncollectible.reason in STILL_OWED)


def finalized(invoices: Iterable[stripe.Invoice]) -> Iterable[Invoice]:
    for invoice in invoices:
        finalized_at = invoice.status_transitions.finalized_at
        if finalized_at and invoice.status != "void":
            yield Invoice(invoice.id, moment(finalized_at), unpaid=is_unpaid(invoice))


def plan_item(subscription: stripe.Subscription) -> stripe.SubscriptionItem:
    for item in subscription.items.data:
        if item.price.product in PLAN_OF_PRODUCT:
            return item
    raise UnknownProductError(subscription.id)


class StripeBilling:
    def __init__(self, client: Callable[[], StripeClient]) -> None:
        self._client = client

    @without_details()
    def latest(self, customer: Customer) -> Latest:
        api = self._client().v1
        listed = list(
            api.subscriptions.list(
                {
                    "customer": customer.stripe_id,
                    "status": "all",
                    "limit": 100,
                    "expand": ["data.test_clock"],
                }
            ).auto_paging_iter()
        )
        return Latest(
            tuple(map(self._read, listed)),
            self._entitled(customer),
            self._clock(customer, listed),
        )

    @without_details()
    def customer_of_charge(self, charge_id: str) -> str | None:
        customer = self._client().v1.charges.retrieve(charge_id).customer
        return customer.id if isinstance(customer, stripe.Customer) else customer

    def _entitled(self, customer: Customer) -> frozenset[Feature]:
        listed = unless_deleted(
            lambda: self._client().v1.entitlements.active_entitlements.list(
                {"customer": customer.stripe_id, "limit": 100}
            )
        )
        keys = {each.lookup_key for each in listed.auto_paging_iter()} if listed else set()
        return frozenset(feature for feature in Feature if feature in keys)

    def _read(self, subscription: stripe.Subscription) -> Subscription:
        item = plan_item(subscription)
        status = Status(subscription.status)
        return Subscription(
            id=subscription.id,
            status=status,
            plan=PLAN_OF_PRODUCT[str(item.price.product)],
            seats=item.quantity or 1,
            created=moment(subscription.created),
            period_start=moment(item.current_period_start),
            period_end=moment(item.current_period_end),
            trial_end=moment(subscription.trial_end) if subscription.trial_end else None,
            cancel_at=moment(subscription.cancel_at) if subscription.cancel_at else None,
            late_invoice=self._late_invoice(subscription.id) if status is Status.PAST_DUE else None,
        )

    def _late_invoice(self, subscription_id: str) -> Invoice | None:
        newest_first = self._client().v1.invoices.list({"subscription": subscription_id})
        return first_unpaid(finalized(newest_first.auto_paging_iter()))

    def _clock(
        self, customer: Customer, subscriptions: list[stripe.Subscription]
    ) -> datetime | None:
        if customer.clock_id is None:
            return None
        clock_id = customer.clock_id
        clock = subscriptions[0].test_clock if subscriptions else None
        if not isinstance(clock, stripe.test_helpers.TestClock):
            clock = unless_deleted(
                lambda: self._client().v1.test_helpers.test_clocks.retrieve(clock_id)
            )
        return moment(clock.frozen_time) if clock else customer.state.clock
