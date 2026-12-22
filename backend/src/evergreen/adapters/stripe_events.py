import json

from stripe import SignatureVerificationError, Webhook, WebhookSignature

from evergreen.domain.events import StripeEvent

API_VERSION = "2026-11-18.endive"


class RejectedEventError(Exception):
    pass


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
        body=body.decode(),
    )
