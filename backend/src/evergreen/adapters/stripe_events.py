import json

from stripe import SignatureVerificationError, Webhook, WebhookSignature

from evergreen.domain.events import StripeEvent
from evergreen.domain.records import Record

CARD = "default_payment_method"


class RejectedEventError(Exception):
    pass


def new_card(data: Record) -> str | None:
    resource, before = data["object"], data.get("previous_attributes") or {}
    if resource["object"] == "customer":
        resource = resource.get("invoice_settings", {})
        before = before.get("invoice_settings", {})
    return resource[CARD] if CARD in before else None


def subject(data: Record) -> Record:
    resource = data["object"]
    return {
        "resource_id": resource.get("id"),
        "charge_id": resource["charge"] if resource["object"] == "dispute" else None,
        "new_card": new_card(data),
    }


def read_event(body: bytes, signature: str | None, secret: str) -> StripeEvent:
    try:
        WebhookSignature.verify_header(body, signature, secret, Webhook.DEFAULT_TOLERANCE)
    except SignatureVerificationError, UnicodeDecodeError:
        raise RejectedEventError("The signature is missing or wrong.") from None

    event = json.loads(body)
    if event["livemode"]:
        raise RejectedEventError("Only sandbox events are accepted.")

    resource = event["data"]["object"]
    is_customer = resource["object"] == "customer"
    customer_id = resource["id"] if is_customer else resource.get("customer")
    return StripeEvent(
        id=event["id"],
        type=event["type"],
        customer_id=customer_id,
        group=customer_id or resource.get("id") or event["id"],
        created=event["created"],
        api_version=event["api_version"],
        **subject(event["data"]),
    )
