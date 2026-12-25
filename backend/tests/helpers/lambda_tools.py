import importlib
import json
import sys
from base64 import b64encode
from collections.abc import Iterable
from io import StringIO
from types import ModuleType, SimpleNamespace
from typing import Any

import boto3
import pytest
from moto.events.models import EventPattern
from tables import MODULE, TABLE

from evergreen import entry, log

BUS = "evergreen-test-billing"
EMPTY_ANSWERS = 5
LOG = (log.__name__, entry.__name__)
STREAM_FILTER = EventPattern.load((MODULE / "stream-filter.json").read_text())


def load(function: str) -> ModuleType:
    name = f"evergreen.{function}.handler"
    sys.modules.pop(name, None)
    with pytest.MonkeyPatch.context() as patch:
        for shared in LOG if function != "api" else ():
            patch.delitem(sys.modules, shared, raising=False)
        return importlib.import_module(name)


def capture_log(patch: pytest.MonkeyPatch, *modules: ModuleType) -> StringIO:
    output = StringIO()
    for module in modules:
        for handler in module.logger.handlers:
            patch.setattr(handler, "stream", output)
    return output


def log_lines(output: StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.getvalue().splitlines()]


def context(seconds_left: float = 30, name: str = "evergreen-test") -> Any:  # noqa: ANN401
    return SimpleNamespace(
        function_name=name,
        memory_limit_in_mb=1024,
        invoked_function_arn=f"arn:aws:lambda:us-east-1:123456789012:function:{name}",
        aws_request_id="11111111-2222-3333-4444-555555555555",
        get_remaining_time_in_millis=lambda: round(seconds_left * 1000),
    )


def take(queue: str) -> list[Any]:
    for _ in range(EMPTY_ANSWERS):
        answer = boto3.client("sqs").receive_message(
            QueueUrl=queue, MaxNumberOfMessages=5, MessageSystemAttributeNames=["All"]
        )
        if "Messages" in answer:
            return answer["Messages"]
    return []


def remove(queue: str, message: Any) -> None:  # noqa: ANN401
    boto3.client("sqs").delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])


def from_queue(messages: Iterable[Any]) -> dict[str, Any]:
    return {
        "Records": [
            {
                "messageId": message["MessageId"],
                "receiptHandle": message["ReceiptHandle"],
                "body": message["Body"],
                "attributes": message["Attributes"],
                "messageAttributes": {},
                "eventSource": "aws:sqs",
                "eventSourceARN": "arn:aws:sqs:us-east-1:123456789012:evergreen-test-events.fifo",
                "awsRegion": "us-east-1",
            }
            for message in messages
        ]
    }


def as_json(value: Any) -> Any:  # noqa: ANN401
    if isinstance(value, dict):
        return {name: as_json(each) for name, each in value.items()}
    return b64encode(value).decode() if isinstance(value, bytes) else value


def from_stream() -> dict[str, Any]:
    rows = boto3.client("dynamodb").scan(TableName=TABLE)["Items"]
    changes = [as_json({"dynamodb": {"NewImage": row}}) for row in rows]
    waiting = [
        each["dynamodb"]["NewImage"] for each in changes if STREAM_FILTER.matches_event(each)
    ]
    return {
        "Records": [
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
    }


def create_bus() -> None:
    boto3.client("events").create_event_bus(Name=BUS)


def listen(pattern: dict[str, Any], name: str = "listener") -> str:
    queue = boto3.client("sqs").create_queue(
        QueueName=f"{name}.fifo",
        Attributes={"FifoQueue": "true", "ContentBasedDeduplication": "true"},
    )["QueueUrl"]
    events = boto3.client("events")
    events.put_rule(Name=name, EventBusName=BUS, EventPattern=json.dumps(pattern))
    events.put_targets(
        Rule=name,
        EventBusName=BUS,
        Targets=[
            {
                "Id": "queue",
                "Arn": f"arn:aws:sqs:us-east-1:123456789012:{name}.fifo",
                "SqsParameters": {"MessageGroupId": "all"},
            }
        ],
    )
    return queue


def heard(queue: str) -> list[dict[str, Any]]:
    events = []
    while messages := take(queue):
        for message in messages:
            events.append(json.loads(message["Body"]))
            remove(queue, message)
    return events
