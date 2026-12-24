import json
import os
from base64 import b64decode
from typing import Any

import boto3
from aws_lambda_powertools.utilities.data_classes import DynamoDBStreamEvent
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.eventbridge import EventBus, Message
from evergreen.adapters.table_rows import unpack
from evergreen.domain.records import Record
from evergreen.entry import entry
from evergreen.log import logger

bus = EventBus(boto3.client("events", config=FAIL_FAST), os.environ["EVENT_BUS_NAME"])


def read_message(saved: Record | str) -> Record:
    return json.loads(unpack(b64decode(saved))) if isinstance(saved, str) else saved


@entry()
def handler(event: dict[str, Any], _context: LambdaContext) -> dict[str, Any]:
    changes = [record.dynamodb for record in DynamoDBStreamEvent(event).records if record.dynamodb]
    rows = [change.new_image for change in changes]
    messages = [read_message(row["message"]) for row in rows]
    errors = bus.publish(
        [Message(message, row.get("trace")) for message, row in zip(messages, rows, strict=True)]
    )

    failures = []
    for change, message, error in zip(changes, messages, errors, strict=True):
        facts = {
            "event_id": message["id"],
            "customer_id": message["customer_id"],
            "version": int(message["version"]),
        }
        if error:
            logger.error("Could not publish a message", extra={**facts, "error": error})
            failures.append({"itemIdentifier": change.sequence_number})
        else:
            logger.info("Published a message", extra=facts)
    return {"batchItemFailures": failures}
