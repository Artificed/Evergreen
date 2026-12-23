from collections.abc import Callable

from stripe import StripeClient

from evergreen.adapters.stripe_billing import subscriptions_of
from evergreen.adapters.stripe_errors import without_details
from evergreen.domain.customers import Customer
from evergreen.domain.plan_changes import ENDED

FAILING_CARD = "pm_card_chargeCustomerFail"
LAST_DIGITS = "0341"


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
    def use_failing_card(self, customer: Customer) -> str:
        client = self._client()
        card = failing_card(client, customer)
        client.v1.customers.update(
            customer.stripe_id, {"invoice_settings": {"default_payment_method": card}}
        )
        for subscription in subscriptions_of(client, customer):
            if subscription.default_payment_method and subscription.status not in ENDED:
                client.v1.subscriptions.update(subscription.id, {"default_payment_method": ""})
        return card
