import json
from collections.abc import Iterable
from datetime import timedelta
from http import HTTPStatus
from time import sleep
from typing import Any

from shoppers import Shopper

ANSWERS_AFTER_SECONDS = 0.04
KEY = "sk_test_stand_in"
MONTH = timedelta(days=30)

type Row = dict[str, Any]


def subscriptions(shopper: Shopper) -> Iterable[Row]:
    signed_up = int(shopper.signed_up_at.timestamp())
    product = f"evergreen_{shopper.plan.id}"
    price = {"id": f"price_{shopper.plan.id}", "object": "price", "product": product}
    item = {
        "id": f"si_{shopper.code}",
        "object": "subscription_item",
        "current_period_start": signed_up,
        "current_period_end": signed_up + int(MONTH.total_seconds()),
        "price": price,
        "quantity": shopper.seats,
    }
    yield {
        "id": f"sub_{shopper.code}",
        "object": "subscription",
        "customer": shopper.stripe_id,
        "status": "active",
        "created": signed_up,
        "cancel_at": None,
        "cancellation_details": {"reason": None},
        "ended_at": None,
        "trial_end": None,
        "test_clock": None,
        "items": listed([item]),
    }


def invoices(shopper: Shopper) -> Iterable[Row]:
    signed_up = int(shopper.signed_up_at.timestamp())
    subscription = {"subscription": f"sub_{shopper.code}"}
    line = {"object": "line_item", "description": shopper.plan.name, "amount": shopper.cents}
    yield {
        "id": f"in_{shopper.code}",
        "object": "invoice",
        "number": f"DRILL-{shopper.number}",
        "customer": shopper.stripe_id,
        "status": "paid",
        "status_details": None,
        "status_transitions": {"finalized_at": signed_up, "paid_at": signed_up},
        "billing_reason": "subscription_create",
        "currency": "usd",
        "total": shopper.cents,
        "amount_due": shopper.cents,
        "amount_paid": shopper.cents,
        "post_payment_credit_notes_amount": 0,
        "lines": listed([line]),
        "parent": {"type": "subscription_details", "subscription_details": subscription},
        "hosted_invoice_url": None,
        "invoice_pdf": None,
    }


def entitlements(shopper: Shopper) -> Iterable[Row]:
    for feature in sorted(shopper.plan.features):
        yield {
            "id": f"ent_{shopper.code}_{feature}",
            "object": "entitlements.active_entitlement",
            "feature": f"feat_{feature}",
            "lookup_key": feature,
        }


LISTS = {
    "/v1/entitlements/active_entitlements": entitlements,
    "/v1/invoices": invoices,
    "/v1/subscriptions": subscriptions,
}


def listed(rows: Iterable[Row]) -> Row:
    return {"object": "list", "url": "/v1/list", "has_more": False, "data": list(rows)}


def answer(status: HTTPStatus, body: Row) -> Row:
    return {
        "statusCode": status.value,
        "headers": {"content-type": "application/json", "request-id": "req_stand_in"},
        "body": json.dumps(body),
    }


def refuse(status: HTTPStatus, code: str) -> Row:
    return answer(status, {"error": {"type": "invalid_request_error", "code": code}})


def handler(request: Row, _context: object) -> Row:
    if request["headers"].get("authorization") != f"Bearer {KEY}":
        return refuse(HTTPStatus.UNAUTHORIZED, "api_key_invalid")
    rows = LISTS.get(request["rawPath"])
    if rows is None or request["requestContext"]["http"]["method"] != "GET":
        return refuse(HTTPStatus.NOT_FOUND, "resource_missing")
    sleep(ANSWERS_AFTER_SECONDS)
    shopper = Shopper.of(request.get("queryStringParameters", {}).get("customer", ""))
    return answer(HTTPStatus.OK, listed(rows(shopper) if shopper else []))
