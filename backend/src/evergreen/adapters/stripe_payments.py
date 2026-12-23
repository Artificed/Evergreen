from collections.abc import Callable
from enum import StrEnum

import stripe
from stripe import StripeClient

from evergreen.adapters.stripe_errors import without_details

PLAN_CHANGE = "subscription_update"


class Payment(StrEnum):
    DECLINED = "declined"
    NOT_OPEN = "not_open"
    PAID = "paid"


class StripePayments:
    def __init__(self, client: Callable[[], StripeClient]) -> None:
        self._client = client

    @without_details()
    def late_invoices(self, subscription_id: str) -> list[str]:
        listed = self._client().v1.invoices.list(
            {"subscription": subscription_id, "status": "open", "limit": 100}
        )
        newest_first = [
            each.id
            for each in listed.auto_paging_iter()
            if each.auto_advance and each.billing_reason != PLAN_CHANGE
        ]
        return newest_first[::-1]

    @without_details()
    def pay(self, invoice_id: str, event_id: str) -> Payment:
        invoices = self._client().v1.invoices
        try:
            invoices.pay(invoice_id, {}, {"idempotency_key": f"{event_id}-{invoice_id}"})
        except stripe.CardError:
            return Payment.DECLINED
        except stripe.InvalidRequestError:
            if invoices.retrieve(invoice_id).status == "open":
                raise
            return Payment.NOT_OPEN
        return Payment.PAID
