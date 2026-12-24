from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import stripe
from stripe import StripeClient

from evergreen.adapters.stripe_billing import (
    REFUNDED_PRODUCT,
    clock_time,
    due_invoice,
    invoices_of,
    moment,
    plan_item,
    portal_id,
    price_id,
    read_invoices,
    read_lines,
    read_subscription,
    subscriptions_of,
)
from evergreen.adapters.stripe_client import without_details
from evergreen.domain.access import current
from evergreen.domain.customers import Customer
from evergreen.domain.invoices import DueInvoice, Invoice
from evergreen.domain.plan_changes import (
    ALREADY_REFUNDED,
    ENDED,
    CheckoutPage,
    Choice,
    Live,
    Preview,
    Price,
    still_running,
)
from evergreen.domain.records import fingerprint
from evergreen.domain.subscriptions import Subscription

if TYPE_CHECKING:
    from stripe.params import (
        InvoiceCreatePreviewParams,
        InvoiceCreatePreviewParamsSubscriptionDetails,
        SubscriptionUpdateParams,
    )
    from stripe.params.checkout import SessionCreateParams, SessionCreateParamsBrandingSettings

CHECKOUT_LASTS = timedelta(hours=1)
SMALLEST_PAYMENT = 50
BRANDING: SessionCreateParamsBrandingSettings = {
    "display_name": "Evergreen",
    "font_family": "pt_serif",
    "border_style": "rounded",
    "background_color": "#ffffff",
    "button_color": "#000000",
}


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
    def invoices(self, customer: Customer) -> tuple[Invoice, ...]:
        return read_invoices(invoices_of(self._client(), customer))

    @without_details()
    def due_invoice(self, live: Live) -> DueInvoice | None:
        subscription_id = live.subscription.id
        drafts = self._client().v1.invoices.list(
            {"subscription": subscription_id, "status": "draft"}
        )
        return due_invoice(drafts.data, subscription_id)

    @without_details()
    def price(
        self, customer: Customer, live: Live, choice: Choice, already_refunded: int = 0
    ) -> Price:
        client = self._client()
        new_price = price_id(client, choice.plan)
        change: InvoiceCreatePreviewParamsSubscriptionDetails = {
            "items": [{"id": live.item_id, "price": new_price, "quantity": choice.seats}],
            "proration_behavior": "always_invoice",
            "proration_date": int(live.time.timestamp()),
        }
        if live.on_trial:
            change["trial_end"] = "now"
        preview: InvoiceCreatePreviewParams = {
            "customer": customer.stripe_id,
            "subscription": live.subscription.id,
            "subscription_details": change,
        }
        if already_refunded:
            preview["invoice_items"] = [
                {"amount": already_refunded, "currency": "usd", "description": ALREADY_REFUNDED}
            ]
        invoice = client.v1.invoices.create_preview(preview)
        due_today = invoice.amount_due if invoice.amount_due >= SMALLEST_PAYMENT else 0
        return Price(
            price_id=new_price,
            currency=invoice.currency,
            due_today=due_today,
            credit=due_today - invoice.total - invoice.starting_balance,
            lines=read_lines(invoice),
            already_refunded=already_refunded,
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
        if refunded := preview.price.already_refunded:
            change["add_invoice_items"] = [
                {
                    "price_data": {
                        "currency": "usd",
                        "product": REFUNDED_PRODUCT,
                        "unit_amount": refunded,
                    }
                }
            ]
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


def move_card_to_customer(client: StripeClient, customer: Customer) -> None:
    for subscription in subscriptions_of(client, customer):
        card = subscription.default_payment_method
        if card is None or subscription.status in ENDED:
            continue
        client.v1.customers.update(
            customer.stripe_id, {"invoice_settings": {"default_payment_method": str(card)}}
        )
        client.v1.subscriptions.update(subscription.id, {"default_payment_method": ""})


class StripePages:
    def __init__(self, client: Callable[[], StripeClient], page_url: str) -> None:
        self._client = client
        self._page_url = page_url

    @without_details()
    def close_checkouts(self, customer: Customer) -> None:
        sessions = self._client().v1.checkout.sessions
        listed = sessions.list({"customer": customer.stripe_id, "status": "open", "limit": 100})
        for session in listed.auto_paging_iter():
            try:
                sessions.expire(session.id)
            except stripe.InvalidRequestError:
                if sessions.retrieve(session.id).status == "open":
                    raise

    @without_details()
    def open_checkout(
        self, customer: Customer, choice: Choice, trial_days: int | None, now: datetime
    ) -> CheckoutPage:
        client = self._client()
        settings: SessionCreateParams = {
            "mode": "subscription",
            "customer": customer.stripe_id,
            "client_reference_id": customer.id,
            "line_items": [{"price": price_id(client, choice.plan), "quantity": choice.seats}],
            "allowed_payment_method_types": ["card"],
            "wallet_options": {"link": {"display": "never"}},
            "adaptive_pricing": {"enabled": False},
            "branding_settings": BRANDING,
            "expires_at": int((now + CHECKOUT_LASTS).timestamp()),
            "success_url": f"{self._page_url}?checkout=done",
            "cancel_url": f"{self._page_url}?checkout=stopped",
        }
        if trial_days:
            settings["subscription_data"] = {"trial_period_days": trial_days}
        session = client.v1.checkout.sessions.create(settings)
        return CheckoutPage(str(session.url), moment(session.expires_at), trial_days)

    @without_details()
    def open_portal(self, customer: Customer) -> str:
        client = self._client()
        move_card_to_customer(client, customer)
        session = client.v1.billing_portal.sessions.create(
            {
                "customer": customer.stripe_id,
                "configuration": portal_id(client),
                "return_url": self._page_url,
                "flow_data": {
                    "type": "payment_method_update",
                    "after_completion": {
                        "type": "redirect",
                        "redirect": {"return_url": f"{self._page_url}?card=new"},
                    },
                },
            }
        )
        return session.url
