import json
from typing import Any

from evergreen.adapters.stripe_client import API_VERSION

CUSTOMER = "cus_SampleCustomer"
PERSONAL = ("jenny.rosen@example.com", "Jenny Rosen", "+15555550100")


def stripe_event(
    kind: str = "customer.subscription.updated",
    resource: dict[str, Any] | None = None,
    **changes: Any,  # noqa: ANN401
) -> dict[str, Any]:
    email, name, phone = PERSONAL
    subscription = {
        "id": "sub_1",
        "object": "subscription",
        "customer": CUSTOMER,
        "status": "active",
        "metadata": {"email": email, "name": name, "phone": phone},
    }
    return {
        "id": "evt_1",
        "object": "event",
        "api_version": API_VERSION,
        "created": 1766380000,
        "data": {"object": resource or subscription},
        "livemode": False,
        "pending_webhooks": 1,
        "request": {"id": None, "idempotency_key": None},
        "type": kind,
        **changes,
    }


def as_body(event: dict[str, Any]) -> str:
    return json.dumps(event, indent=2, ensure_ascii=False)
