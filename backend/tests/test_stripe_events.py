from typing import Any

import pytest
import stripe
from stripe import WebhookSignature
from stripe_payloads import CUSTOMER, PERSONAL, as_body, stripe_event

from evergreen.adapters.stripe_client import API_VERSION
from evergreen.adapters.stripe_events import read_event

SECRET = "whsec_only_for_tests_9zQx"  # noqa: S105


@pytest.mark.parametrize(
    ("kind", "resource", "customer_id", "group"),
    [
        ("customer.updated", {"id": CUSTOMER, "object": "customer"}, CUSTOMER, CUSTOMER),
        (
            "invoice.paid",
            {"id": "in_1", "object": "invoice", "customer": CUSTOMER},
            CUSTOMER,
            CUSTOMER,
        ),
        (
            "entitlements.active_entitlement_summary.updated",
            {"object": "entitlements.active_entitlement_summary", "customer": CUSTOMER},
            CUSTOMER,
            CUSTOMER,
        ),
        (
            "charge.dispute.created",
            {"id": "du_1", "object": "dispute", "charge": "ch_1"},
            None,
            "du_1",
        ),
        (
            "test_helpers.test_clock.ready",
            {"id": "clock_1", "object": "test_helpers.test_clock"},
            None,
            "clock_1",
        ),
    ],
)
def test_events_are_grouped_by_customer_and_otherwise_by_their_own_object(
    kind: str, resource: dict[str, Any], customer_id: str | None, group: str
) -> None:
    body = as_body(stripe_event(kind, resource))
    signature = WebhookSignature.generate_signature_header(body, SECRET)

    event = read_event(body.encode(), signature, SECRET)

    assert (event.customer_id, event.group) == (customer_id, group)


def test_printing_an_event_does_not_show_its_body() -> None:
    body = as_body(stripe_event())
    event = read_event(
        body.encode(), WebhookSignature.generate_signature_header(body, SECRET), SECRET
    )

    assert event.body == body
    assert not any(private in repr(event) for private in PERSONAL)


def test_the_pinned_version_belongs_to_the_release_that_the_library_knows() -> None:
    assert stripe.api_version is not None
    assert API_VERSION.split(".")[1] == stripe.api_version.split(".")[1]
