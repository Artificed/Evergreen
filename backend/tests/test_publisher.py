import importlib
import json
import sys
from collections.abc import Iterator
from io import StringIO
from types import ModuleType, SimpleNamespace
from typing import Any

import boto3
import pytest
from botocore.exceptions import EndpointConnectionError
from moto import mock_aws
from simulated_stripe import CLOCK, CUSTOMER, subscribed
from tables import TABLE, Table, create_table

from evergreen.domain.customers import Customer
from evergreen.processor.process import process

BUS = "evergreen-test"
CONTEXT: Any = SimpleNamespace(
    function_name="evergreen-test-publisher",
    memory_limit_in_mb=1024,
    invoked_function_arn="arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-publisher",
    aws_request_id="11111111-2222-3333-4444-555555555555",
)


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

    def records(self) -> list[dict[str, Any]]:
        rows = boto3.client("dynamodb").scan(TableName=TABLE)["Items"]
        waiting = [row for row in rows if row["pk"]["S"].startswith("OUTBOX#")]
        return [
            {
                "eventID": str(number),
                "eventName": "INSERT",
                "eventSource": "aws:dynamodb",
                "dynamodb": {
                    "Keys": {"pk": row["pk"], "sk": row["sk"]},
                    "NewImage": row,
                    "SequenceNumber": f"{number}00",
                    "StreamViewType": "NEW_IMAGE",
                },
            }
            for number, row in enumerate(waiting, start=1)
        ]

    def publish(self) -> dict[str, Any]:
        answer: dict[str, Any] = self.module.handler({"Records": self.records()}, CONTEXT)
        return answer


@pytest.fixture
def publisher(monkeypatch: pytest.MonkeyPatch) -> Iterator[Publisher]:
    with mock_aws():
        create_table()
        boto3.client("events").create_event_bus(Name=BUS)
        monkeypatch.setenv("EVENT_BUS_NAME", BUS)
        sys.modules.pop("evergreen.publisher.handler", None)
        module = importlib.import_module("evergreen.publisher.handler")
        output = StringIO()
        for handler in module.logger.handlers:
            monkeypatch.setattr(handler, "stream", output)
        publisher = Publisher(module, output)
        publisher.save_changes()
        yield publisher


def listen(pattern: dict[str, Any]) -> str:
    queue = boto3.client("sqs").create_queue(
        QueueName="listener.fifo",
        Attributes={"FifoQueue": "true", "ContentBasedDeduplication": "true"},
    )["QueueUrl"]
    events = boto3.client("events")
    events.put_rule(Name="listener", EventBusName=BUS, EventPattern=json.dumps(pattern))
    events.put_targets(
        Rule="listener",
        EventBusName=BUS,
        Targets=[
            {
                "Id": "queue",
                "Arn": "arn:aws:sqs:us-east-1:123456789012:listener.fifo",
                "SqsParameters": {"MessageGroupId": "all"},
            }
        ],
    )
    return queue


def heard(queue: str) -> list[dict[str, Any]]:
    sqs = boto3.client("sqs")
    events = []
    while messages := sqs.receive_message(QueueUrl=queue, MaxNumberOfMessages=10).get("Messages"):
        for message in messages:
            events.append(json.loads(message["Body"]))
            sqs.delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])
    return events


def test_every_message_reaches_the_bus_as_it_was_saved(publisher: Publisher) -> None:
    queue = listen({"source": ["evergreen.billing"]})

    assert publisher.publish() == {"batchItemFailures": []}

    events = heard(queue)
    assert {event["detail-type"] for event in events} == {"Billing event applied"}
    published = sorted((event["detail"] for event in events), key=lambda sent: sent["version"])
    assert json.dumps(published) == json.dumps(publisher.table.outbox, default=int)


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


def test_more_messages_than_fit_in_one_request_are_split(publisher: Publisher) -> None:
    queue = listen({"source": ["evergreen.billing"]})
    messages = [{"id": f"evt_{number}", "version": number} for number in range(23)]

    assert publisher.module.bus.publish(messages) == [None] * 23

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
