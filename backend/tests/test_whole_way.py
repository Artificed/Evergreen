import time

import boto3
import pytest
from lambda_tools import (
    BUS,
    context,
    create_bus,
    from_queue,
    from_stream,
    heard,
    listen,
    load,
    take,
)
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, subscribed
from stripe import WebhookSignature
from stripe_payloads import as_body, stripe_event
from tables import TABLE, Table, create_table

from evergreen.domain.customers import Customer
from evergreen.domain.plans import PRO

SECRET = "whsec_only_for_tests"  # noqa: S105


def test_a_webhook_changes_the_access_and_tells_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    stripe = subscribed()
    with mock_aws():
        create_table()
        create_bus()
        queue = boto3.client("sqs").create_queue(
            QueueName="evergreen-test-events.fifo", Attributes={"FifoQueue": "true"}
        )["QueueUrl"]
        for name, value in {"webhook-secret": SECRET, "processor-key": "rk_test_fake"}.items():
            boto3.client("ssm").put_parameter(Name=f"/{name}", Value=value, Type="SecureString")
        for name, value in {
            "EVENT_BUS_NAME": BUS,
            "MOST_TRIES": "3",
            "QUEUE_URL": queue,
            "STRIPE_KEY_PARAMETER": "/processor-key",
            "STRIPE_WEBHOOK_SECRET_PARAMETER": "/webhook-secret",
            "TABLE_NAME": TABLE,
        }.items():
            monkeypatch.setenv(name, value)
        webhook, processor, publisher = map(load, ("webhook", "processor", "publisher"))
        monkeypatch.setattr(processor, "billing", stripe)
        monkeypatch.setattr(processor, "now", stripe.clock)
        Table().register(Customer("customer-1", CUSTOMER, CLOCK), stripe.clock())
        listener = listen({"source": ["evergreen.billing"]})

        subscription = {"id": "sub_1", "object": "subscription", "customer": CUSTOMER}
        body = as_body(stripe_event("customer.subscription.created", subscription))
        signature = WebhookSignature.generate_signature_header(body, SECRET, int(time.time()))
        request = {"headers": {"stripe-signature": signature}, "body": body}
        assert webhook.handler(request | {"requestContext": {}}, context())["statusCode"] == 200
        assert processor.handler(from_queue(take(queue)), context()) == {"batchItemFailures": []}
        assert publisher.handler(from_stream(), context()) == {"batchItemFailures": []}

        customer = Table().customer(CUSTOMER, stripe.clock())
        assert customer
        assert (customer.version, customer.state.access.plan) == (1, PRO)
        [event] = heard(listener)
        assert event["detail"]["id"] == "evt_1"
        assert event["detail"]["customer_id"] == "customer-1"
        assert event["detail"]["after"]["access"]["plan"] == "pro"
