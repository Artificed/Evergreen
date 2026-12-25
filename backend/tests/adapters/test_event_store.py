import json
from datetime import UTC, datetime
from typing import Any

import pytest
from boto3.dynamodb.types import Binary

from evergreen.adapters.event_store import read_stored_event
from evergreen.adapters.stripe_events import subject
from evergreen.adapters.table_rows import pack
from evergreen.domain.changes import StoredEvent

CUSTOMER = {
    "id": "cus_1",
    "object": "customer",
    "invoice_settings": {"default_payment_method": "pm_new", "footer": None},
}
SUBSCRIPTION = {"id": "sub_1", "object": "subscription", "default_payment_method": "pm_new"}
INVOICE = {"id": "in_1", "object": "invoice", "default_payment_method": None}


def read(resource: dict[str, Any], before: dict[str, Any] | None, **more: str) -> StoredEvent:
    data = {"object": resource} | ({} if before is None else {"previous_attributes": before})
    body = json.dumps({"id": "evt_1", "data": data})
    row = {
        "type": "customer.updated",
        "group": "cus_1",
        "created": "1766380000",
        "received_at": "2026-12-22T05:06:41.123456+00:00",
        **more,
    }
    event = read_stored_event("evt_1", row | subject(data))
    for saved_before in (body, Binary(pack(body))):
        assert read_stored_event("evt_1", row | {"body": saved_before}) == event
    return event


def test_a_stored_event_says_what_it_is_about() -> None:
    assert read(CUSTOMER, None) == StoredEvent(
        id="evt_1",
        type="customer.updated",
        group="cus_1",
        received_at=datetime(2026, 12, 22, 5, 6, 41, 123456, tzinfo=UTC),
        created=datetime(2025, 12, 22, 5, 6, 40, tzinfo=UTC),
        resource_id="cus_1",
    )
    assert read(CUSTOMER, None, done_at="2026-12-22T05:06:42+00:00").done


@pytest.mark.parametrize(
    ("resource", "before"),
    [
        (CUSTOMER, {"invoice_settings": {"default_payment_method": "pm_old"}}),
        (CUSTOMER, {"invoice_settings": {"default_payment_method": None}}),
        (SUBSCRIPTION, {"default_payment_method": None}),
        (SUBSCRIPTION, {"default_payment_method": "pm_old", "status": "past_due"}),
    ],
    ids=["customer", "first card of a customer", "subscription", "subscription with a card"],
)
def test_an_event_with_another_default_card_brings_a_new_card(
    resource: dict[str, Any], before: dict[str, Any]
) -> None:
    assert read(resource, before).new_card == "pm_new"


@pytest.mark.parametrize(
    ("resource", "before"),
    [
        (CUSTOMER, None),
        (CUSTOMER, {}),
        (CUSTOMER, {"delinquent": False}),
        (CUSTOMER, {"invoice_settings": {"footer": "Thanks"}}),
        (SUBSCRIPTION, {"status": "past_due"}),
        (SUBSCRIPTION | {"default_payment_method": None}, {"default_payment_method": "pm_old"}),
        (INVOICE, None),
    ],
    ids=[
        "new customer",
        "nothing",
        "late customer",
        "other setting",
        "other status",
        "card removed",
        "invoice",
    ],
)
def test_every_other_event_brings_no_card(
    resource: dict[str, Any], before: dict[str, Any] | None
) -> None:
    assert read(resource, before).new_card is None
