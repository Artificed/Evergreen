import json
import re
import time
from collections.abc import Iterator
from io import StringIO
from pathlib import Path
from types import ModuleType
from typing import Any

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
FUNCTIONS = ("webhook", "processor", "publisher", "notifier", "watcher")
SEARCHES = Path(__file__).parents[2] / "infrastructure/modules/evergreen/searches.tf"


class Pipeline:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, queue: str) -> None:
        self.monkeypatch = monkeypatch
        self.queue = queue
        self.listener = listen({"source": ["evergreen.billing"]})
        self.output = StringIO()
        self.stripe = subscribed()
        self.modules = {name: self.load(name) for name in FUNCTIONS}
        monkeypatch.setattr(self.modules["processor"], "billing", self.stripe)
        monkeypatch.setattr(self.modules["processor"], "now", self.stripe.clock)
        Table().register(Customer("customer-1", CUSTOMER, CLOCK), self.stripe.clock())

    def load(self, name: str) -> ModuleType:
        module = load(name)
        for handler in module.logger.handlers:
            self.monkeypatch.setattr(handler, "stream", self.output)
        return module

    def run(self, name: str, event: dict[str, Any]) -> Any:  # noqa: ANN401
        self.monkeypatch.setenv("_X_AMZN_TRACE_ID", f"Root=1-{name};Parent=1;Sampled=1")
        return self.modules[name].handler(event, context(name=name))

    def send_webhook(self, kind: str = "customer.subscription.created") -> list[dict[str, Any]]:
        subscription = {"id": "sub_1", "object": "subscription", "customer": CUSTOMER}
        body = as_body(stripe_event(kind, subscription))
        signature = WebhookSignature.generate_signature_header(body, SECRET, int(time.time()))
        request = {"requestId": "request-1"}
        headers = {"stripe-signature": signature}
        event = {"headers": headers, "body": body, "requestContext": request}
        assert self.run("webhook", event)["statusCode"] == 200
        assert self.run("processor", from_queue(take(self.queue))) == {"batchItemFailures": []}
        assert self.run("publisher", from_stream()) == {"batchItemFailures": []}
        messages = heard(self.listener)
        for message in messages:
            self.run("notifier", message)
            self.run("watcher", message)
        return messages

    @property
    def log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]


@pytest.fixture
def pipeline(monkeypatch: pytest.MonkeyPatch) -> Iterator[Pipeline]:
    with mock_aws():
        create_table()
        create_bus()
        queue = boto3.client("sqs").create_queue(
            QueueName="evergreen-test-events.fifo", Attributes={"FifoQueue": "true"}
        )["QueueUrl"]
        for name, value in {"webhook-secret": SECRET, "processor-key": "rk_test_fake"}.items():
            boto3.client("ssm").put_parameter(Name=f"/{name}", Value=value, Type="SecureString")
        for name, value in {
            "DEAD_LETTERS_URL": queue.replace("events", "events-dead-letters"),
            "EVENT_BUS_NAME": BUS,
            "LATE_PAYMENTS_ARN": "arn:aws:states:us-east-1:123456789012:stateMachine:late",
            "MAX_TRIES": "3",
            "QUEUE_URL": queue,
            "STRIPE_KEY_PARAMETER": "/processor-key",
            "STRIPE_WEBHOOK_SECRET_PARAMETER": "/webhook-secret",
            "TABLE_NAME": TABLE,
        }.items():
            monkeypatch.setenv(name, value)
        yield Pipeline(monkeypatch, queue)


def test_a_webhook_changes_the_access_and_tells_the_others(pipeline: Pipeline) -> None:
    [message] = pipeline.send_webhook()

    customer = Table().by_stripe_id(CUSTOMER, pipeline.stripe.clock())
    assert customer
    assert customer.state.access.plan == PRO
    assert (message["detail"]["id"], message["detail"]["version"]) == ("evt_1", 1)
    assert message["detail"]["customer_id"] == "customer-1"
    assert message["detail"]["after"]["access"]["plan"] == "pro"


def test_a_customer_gets_an_email_before_the_trial_ends(pipeline: Pipeline) -> None:
    pipeline.stripe.cancel()
    pipeline.stripe.subscribe(PRO, trial=True)

    pipeline.send_webhook("customer.subscription.trial_will_end")

    assert Table().timeline[-1]["event"]["type"] == "email.trial_ending"


def test_one_search_finds_all_that_happened_to_a_webhook(pipeline: Pipeline) -> None:
    pipeline.send_webhook()

    found = [line for line in pipeline.log if line["event_id"] == "evt_1"]
    assert found == pipeline.log
    assert [(line["function_name"], line["message"]) for line in found] == [
        ("webhook", "Stored and queued an event"),
        ("processor", "Handled an event"),
        ("publisher", "Published a message"),
        ("notifier", "Handled an email"),
        ("watcher", "Late payments checked"),
    ]
    assert [line["xray_trace_id"] for line in found] == [f"1-{name}" for name in FUNCTIONS]
    assert [line.get("stripe_customer") for line in found[:2]] == [CUSTOMER] * 2
    assert [line.get("customer_id") for line in found[1:]] == ["customer-1"] * 4


def test_every_column_of_the_saved_search_has_a_value(pipeline: Pipeline) -> None:
    pipeline.send_webhook()

    search = SEARCHES.read_text().partition('"One webhook" = ')[2]
    columns = re.findall(r"fields @timestamp, (.*)", search)[0].split(", ")
    assert set(columns) <= {name for line in pipeline.log for name in line}
