from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

import stripe
from stripe import StripeClient

from evergreen.adapters.stripe_billing import subscriptions_of
from evergreen.adapters.stripe_catalog import price_id
from evergreen.adapters.stripe_errors import without_details
from evergreen.adapters.stripe_objects import (
    clock_time,
    plan_item,
    read_lines,
    read_subscription,
)
from evergreen.domain.access import current
from evergreen.domain.customers import Customer
from evergreen.domain.plan_changes import Choice, Live, Preview, Price, still_running
from evergreen.domain.records import fingerprint
from evergreen.domain.subscriptions import Subscription

if TYPE_CHECKING:
    from stripe.params import (
        InvoiceCreatePreviewParamsSubscriptionDetails,
        SubscriptionUpdateParams,
    )


def read_live(subscription: stripe.Subscription, time: datetime) -> Live:
    item = plan_item(subscription)
    facts = {
        "id": subscription.id,
        "status": subscription.status,
        "price": item.price.id,
        "quantity": item.quantity,
        "period_start": item.current_period_start,
        "cancel_at": subscription.cancel_at,
        "latest_invoice": str(subscription.latest_invoice),
    }
    return Live(read_subscription(subscription), item.id, fingerprint(facts), time)


class StripeSubscriptions:
    def __init__(self, client: Callable[[], StripeClient]) -> None:
        self._client = client

    @without_details()
    def every(self, customer: Customer) -> list[Subscription]:
        return list(map(read_subscription, subscriptions_of(self._client(), customer)))

    @without_details()
    def live(self, customer: Customer, now: datetime) -> Live | None:
        listed = subscriptions_of(self._client(), customer)
        time = clock_time(listed) or now
        running = still_running(map(read_subscription, listed))
        chosen = current(running, time)
        return next(
            (read_live(each, time) for each in listed if chosen and each.id == chosen.id), None
        )

    @without_details()
    def price(self, customer: Customer, live: Live, choice: Choice) -> Price:
        client = self._client()
        new_price = price_id(client, choice.plan)
        change: InvoiceCreatePreviewParamsSubscriptionDetails = {
            "items": [{"id": live.item_id, "price": new_price, "quantity": choice.seats}],
            "proration_behavior": "always_invoice",
            "proration_date": int(live.time.timestamp()),
        }
        if live.on_trial:
            change["trial_end"] = "now"
        invoice = client.v1.invoices.create_preview(
            {
                "customer": customer.stripe_id,
                "subscription": live.subscription.id,
                "subscription_details": change,
            }
        )
        return Price(
            price_id=new_price,
            currency=invoice.currency,
            due_today=invoice.amount_due,
            credit=max(-invoice.total, 0),
            lines=read_lines(invoice),
        )

    @without_details()
    def change(self, preview: Preview) -> str | None:
        change: SubscriptionUpdateParams = {
            "items": [
                {
                    "id": preview.item_id,
                    "price": preview.price.price_id,
                    "quantity": preview.choice.seats,
                }
            ],
            "proration_behavior": "always_invoice",
            "proration_date": int(preview.time.timestamp()),
            "payment_behavior": "pending_if_incomplete",
            "expand": ["latest_invoice"],
        }
        if preview.ends_trial:
            change["trial_end"] = "now"
        updated = self._client().v1.subscriptions.update(
            preview.subscription_id, change, {"idempotency_key": f"change-{preview.id}"}
        )
        invoice = updated.latest_invoice
        if updated.pending_update and isinstance(invoice, stripe.Invoice):
            return invoice.hosted_invoice_url
        return None

    @without_details()
    def cancel_at_the_end(self, live: Live, *, cancel: bool) -> Subscription:
        updated = self._client().v1.subscriptions.update(
            live.subscription.id, {"cancel_at_period_end": cancel}
        )
        return read_subscription(updated)
