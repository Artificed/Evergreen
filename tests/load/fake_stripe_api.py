import json
from collections.abc import Iterable
from datetime import timedelta
from http import HTTPStatus
from time import sleep
from typing import Any

from load_customers import LoadCustomer

ANSWERS_AFTER_SECONDS = 0.04
KEY = "sk_test_fake"
MONTH = timedelta(days=30)

type Row = dict[str, Any]


def subscriptions(customer: LoadCustomer) -> Iterable[Row]:
    signed_up = int(customer.signed_up_at.timestamp())
    product = f"evergreen_{customer.plan.id}"
    price = {"id": f"price_{customer.plan.id}", "object": "price", "product": product}
    item = {
        "id": f"si_{customer.code}",
        "object": "subscription_item",
        "current_period_start": signed_up,
        "current_period_end": signed_up + int(MONTH.total_seconds()),
        "price": price,
        "quantity": customer.seats,
    }
    yield {
        "id": f"sub_{customer.code}",
        "object": "subscription",
        "customer": customer.stripe_id,
        "status": "active",
        "created": signed_up,
        "cancel_at": None,
        "cancellation_details": {"reason": None},
        "ended_at": None,
        "trial_end": None,
        "latest_invoice": next(iter(invoices(customer))),
        "test_clock": None,
        "items": listed([item]),
    }


def invoices(customer: LoadCustomer) -> Iterable[Row]:
    signed_up = int(customer.signed_up_at.timestamp())
    subscription = {"subscription": f"sub_{customer.code}"}
    line = {"object": "line_item", "description": customer.plan.name, "amount": customer.cents}
    yield {
        "id": f"in_{customer.code}",
        "object": "invoice",
        "number": f"LOAD-{customer.number}",
        "customer": customer.stripe_id,
        "status": "paid",
        "status_details": None,
        "status_transitions": {"finalized_at": signed_up, "paid_at": signed_up},
        "automatically_finalizes_at": None,
        "billing_reason": "subscription_create",
        "currency": "usd",
        "total": customer.cents,
        "amount_due": customer.cents,
        "amount_paid": customer.cents,
        "post_payment_credit_notes_amount": 0,
        "lines": listed([line]),
        "parent": {"type": "subscription_details", "subscription_details": subscription},
        "hosted_invoice_url": None,
        "invoice_pdf": None,
    }


def entitlements(customer: LoadCustomer) -> Iterable[Row]:
    for feature in sorted(customer.plan.features):
        yield {
            "id": f"ent_{customer.code}_{feature}",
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
        "headers": {"content-type": "application/json", "request-id": "req_fake"},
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
    customer = LoadCustomer.of(request.get("queryStringParameters", {}).get("customer", ""))
    return answer(HTTPStatus.OK, listed(rows(customer) if customer else []))
