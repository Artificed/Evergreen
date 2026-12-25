from collections.abc import Callable, Container, Iterator
from datetime import datetime

from stripe import StripeClient
from stripe.test_helpers import TestClock

from evergreen.adapters.stripe_billing import moment, subscriptions_of
from evergreen.adapters.stripe_client import unless_missing, without_details
from evergreen.domain.customers import Customer
from evergreen.domain.demo import DEMO_LASTS
from evergreen.domain.plan_changes import ENDED
from evergreen.domain.time_travel import DemoClock

FAILING_CARD = "pm_card_chargeCustomerFail"
LAST_DIGITS = "0341"
CREDIT_USED_UP = "Credit used up for the failing payment"


def clock_name(environment: str, customer_id: str = "") -> str:
    return f"evergreen/{environment}/{customer_id}"


class StripeDemoCustomers:
    def __init__(self, client: Callable[[], StripeClient], environment: str) -> None:
        self._client = client
        self._environment = environment

    @without_details()
    def create(self, customer_id: str, now: datetime) -> tuple[str, str]:
        api = self._client().v1
        clock = api.test_helpers.test_clocks.create(
            {
                "frozen_time": int(now.timestamp()),
                "name": clock_name(self._environment, customer_id),
            }
        )
        customer = api.customers.create(
            {
                "test_clock": clock.id,
                "name": "Demo visitor",
                "email": f"{customer_id}@example.com",
                "metadata": {"customer_id": customer_id},
            }
        )
        return customer.id, clock.id

    @without_details()
    def mark(self, customer: Customer, experiment_id: str) -> None:
        self._client().v1.customers.update(
            customer.stripe_id, {"metadata": {"experiment_id": experiment_id}}
        )


def clocks_of(client: StripeClient, environment: str) -> Iterator[TestClock]:
    listed = client.v1.test_helpers.test_clocks.list({"limit": 100})
    for clock in listed.auto_paging_iter():
        if (clock.name or "").startswith(clock_name(environment)):
            yield clock


class OldClocks:
    def __init__(self, client: Callable[[], StripeClient], environment: str) -> None:
        self._client = client
        self._environment = environment

    @without_details()
    def before(self, moment: datetime) -> list[str]:
        clocks = clocks_of(self._client(), self._environment)
        return [clock.id for clock in clocks if clock.created < moment.timestamp()]

    @without_details()
    def delete(self, clock_id: str) -> None:
        unless_missing(lambda: self._client().v1.test_helpers.test_clocks.delete(clock_id))


class StripeClocks:
    def __init__(self, client: Callable[[], StripeClient]) -> None:
        self._client = client

    @without_details()
    def read(self, clock_id: str) -> DemoClock:
        clock = self._client().v1.test_helpers.test_clocks.retrieve(clock_id)
        return DemoClock(moment(clock.frozen_time), clock.status == "advancing")

    @without_details()
    def move(self, clock_id: str, to: datetime) -> None:
        clocks = self._client().v1.test_helpers.test_clocks
        clocks.advance(clock_id, {"frozen_time": int(to.timestamp())})


def failing_card(client: StripeClient, customer: Customer) -> str:
    cards = client.v1.customers.payment_methods.list(
        customer.stripe_id, {"type": "card", "limit": 100}
    )
    for each in cards.auto_paging_iter():
        if each.card and each.card.last4 == LAST_DIGITS:
            return each.id
    return client.v1.payment_methods.attach(FAILING_CARD, {"customer": customer.stripe_id}).id


class StripeCards:
    def __init__(self, client: Callable[[], StripeClient]) -> None:
        self._client = client

    @without_details()
    def use_failing_card(self, customer: Customer) -> tuple[str, int]:
        client = self._client()
        card = failing_card(client, customer)
        updated = client.v1.customers.update(
            customer.stripe_id, {"invoice_settings": {"default_payment_method": card}}
        )
        for subscription in subscriptions_of(client, customer):
            if subscription.default_payment_method and subscription.status not in ENDED:
                client.v1.subscriptions.update(subscription.id, {"default_payment_method": ""})
        return card, -(updated.balance or 0)

    @without_details()
    def use_up(self, customer: Customer, credit: int) -> None:
        invoices = self._client().v1.invoices
        draft = invoices.create({"customer": customer.stripe_id, "auto_advance": False})
        invoices.add_lines(draft.id, {"lines": [{"amount": credit, "description": CREDIT_USED_UP}]})
        invoices.finalize_invoice(draft.id)


class Subscribers:
    def __init__(self, client: Callable[[], StripeClient], environment: str) -> None:
        self._client = client
        self._environment = environment

    @without_details()
    def unknown(self, known: Container[str], now: datetime) -> list[Customer]:
        client, found = self._client(), []
        for clock in clocks_of(client, self._environment):
            customer_id = str(clock.name).removeprefix(clock_name(self._environment))
            created_at = moment(clock.created)
            expires_at = created_at + DEMO_LASTS
            if customer_id in known or expires_at <= now:
                continue
            subscriptions = client.v1.subscriptions.list(
                {"test_clock": clock.id, "status": "all", "limit": 1}
            )
            for each in subscriptions.data:
                stripe_id = str(each.customer)
                found.append(Customer(customer_id, stripe_id, clock.id, created_at, expires_at))
        return found
