from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import stripe
from stripe import StripeClient

from evergreen.adapters.stripe_billing import subscriptions_of
from evergreen.adapters.stripe_catalog import portal_id, price_id
from evergreen.adapters.stripe_errors import without_details
from evergreen.adapters.stripe_objects import moment
from evergreen.domain.customers import Customer
from evergreen.domain.plan_changes import ENDED, CheckoutPage, Choice

if TYPE_CHECKING:
    from stripe.params.checkout import (
        SessionCreateParams,
        SessionCreateParamsBrandingSettings,
    )

CHECKOUT_LASTS = timedelta(hours=1)
LOOK: SessionCreateParamsBrandingSettings = {
    "display_name": "Evergreen",
    "font_family": "pt_serif",
    "border_style": "rounded",
    "background_color": "#ffffff",
    "button_color": "#000000",
}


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
            "branding_settings": LOOK,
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
