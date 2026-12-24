import json
from collections.abc import Iterator
from io import StringIO
from types import ModuleType
from typing import Any

import boto3
import pytest
from botocore.exceptions import EndpointConnectionError
from lambda_tools import BUS, context, create_bus, from_stream, heard, listen, load
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, subscribed
from tables import TABLE, Table, create_table, read_rows

from evergreen.adapters.eventbridge import Message
from evergreen.adapters.packed import pack
from evergreen.domain.customers import Customer
from evergreen.processor.process import process


class Publisher:
    def __init__(self, module: ModuleType, output: StringIO) -> None:
        self.module = module
        self.output = output
        self.table = Table()
        self.stripe = subscribed()
        self.table.register(Customer("customer-1", CUSTOMER, CLOCK), self.stripe.clock())

    def save_changes(self) -> None:
        self.stripe.fail_the_next_payment()
        self.table.receive(self.stripe.events)
        for event in self.stripe.events:
            process(event.id, self.table, self.stripe, self.stripe.clock)

    def publish(self) -> dict[str, Any]:
        answer: dict[str, Any] = self.module.handler(from_stream(), context())
        return answer


@pytest.fixture
def publisher(monkeypatch: pytest.MonkeyPatch) -> Iterator[Publisher]:
    with mock_aws():
        create_table()
        create_bus()
        monkeypatch.setenv("EVENT_BUS_NAME", BUS)
        module = load("publisher")
        output = StringIO()
        for handler in module.logger.handlers:
            monkeypatch.setattr(handler, "stream", output)
        publisher = Publisher(module, output)
        publisher.save_changes()
        yield publisher


def test_every_message_reaches_the_bus_as_it_was_saved(publisher: Publisher) -> None:
    queue = listen({"source": ["evergreen.billing"]})

    assert publisher.publish() == {"batchItemFailures": []}

    events = heard(queue)
    assert {event["detail-type"] for event in events} == {"Billing event applied"}
    published = sorted((event["detail"] for event in events), key=lambda sent: sent["version"])
    assert json.dumps(published) == json.dumps(publisher.table.outbox, default=int)


def test_a_packed_message_reaches_the_bus_in_the_same_way(publisher: Publisher) -> None:
    messages = publisher.table.outbox
    for row in read_rows():
        if row["pk"].startswith("OUTBOX#"):
            packed = pack(json.dumps(row["message"], default=int))
            boto3.resource("dynamodb").Table(TABLE).put_item(Item=row | {"message": packed})
    queue = listen({"source": ["evergreen.billing"]})

    assert publisher.publish() == {"batchItemFailures": []}

    published = sorted((each["detail"] for each in heard(queue)), key=lambda sent: sent["version"])
    assert json.dumps(published) == json.dumps(messages, default=int)


def test_a_rule_can_listen_for_the_moment_a_payment_is_late(publisher: Publisher) -> None:
    queue = listen(
        {
            "source": ["evergreen.billing"],
            "detail": {
                "changed": ["subscription.status"],
                "after": {"subscription": {"status": ["past_due"]}},
            },
        }
    )

    publisher.publish()

    [event] = heard(queue)
    assert event["detail"]["after"]["subscription"]["late_invoice"]["id"] == "in_2"
    assert event["detail"]["after"]["access"]["banner"] == "payment_failed"


def test_only_a_message_that_was_refused_is_tried_again(
    publisher: Publisher, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = boto3.client("events")

    def refuse_the_second(Entries: list[Any]) -> dict[str, Any]:  # noqa: N803
        answers = [{"EventId": str(number)} for number in range(len(Entries))]
        answers[1] = {"ErrorCode": "ThrottlingException", "ErrorMessage": "Rate exceeded"}
        return {"FailedEntryCount": 1, "Entries": answers}

    monkeypatch.setattr(client, "put_events", refuse_the_second)
    monkeypatch.setattr(publisher.module, "bus", publisher.module.EventBus(client, BUS))

    assert publisher.publish() == {"batchItemFailures": [{"itemIdentifier": "200"}]}

    lines = [json.loads(line) for line in publisher.output.getvalue().splitlines()]
    assert [line["level"] for line in lines].count("ERROR") == 1
    assert lines[1]["error"] == "ThrottlingException"
    assert lines[0]["event_id"].startswith("evt_")
    assert sorted(line["version"] for line in lines) == list(range(1, len(lines) + 1))


def test_a_message_goes_on_in_the_trace_it_was_saved_in(
    publisher: Publisher, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[Any] = []

    def accept(Entries: list[Any]) -> dict[str, Any]:  # noqa: N803
        sent.extend(Entries)
        return {"FailedEntryCount": 0, "Entries": [{} for _ in Entries]}

    client = boto3.client("events")
    monkeypatch.setattr(client, "put_events", accept)
    monkeypatch.setattr(publisher.module, "bus", publisher.module.EventBus(client, BUS))

    publisher.publish()
    assert not any("TraceHeader" in entry for entry in sent)

    sent.clear()
    monkeypatch.setenv("_X_AMZN_TRACE_ID", "Root=1-of-the-processor;Parent=1;Sampled=1")
    publisher.save_changes()
    monkeypatch.setenv("_X_AMZN_TRACE_ID", "Root=1-of-the-publisher;Parent=2;Sampled=1")
    publisher.publish()
    traces = {entry.get("TraceHeader") for entry in sent}
    assert traces == {None, "Root=1-of-the-processor;Parent=1;Sampled=1"}


def test_more_messages_than_fit_in_one_request_are_split(publisher: Publisher) -> None:
    queue = listen({"source": ["evergreen.billing"]})
    messages = [{"id": f"evt_{number}", "version": number} for number in range(23)]

    assert publisher.module.bus.publish([Message(each) for each in messages]) == [None] * 23

    assert [event["detail"] for event in heard(queue)] == messages


def test_the_whole_batch_is_tried_again_when_the_bus_can_not_be_reached(
    publisher: Publisher, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Unreachable:
        def publish(self, _messages: object) -> None:
            raise EndpointConnectionError(endpoint_url="https://events.example.com")

    monkeypatch.setattr(publisher.module, "bus", Unreachable())

    with pytest.raises(EndpointConnectionError):
        publisher.publish()
