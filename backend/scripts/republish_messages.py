import argparse
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import product
from typing import TYPE_CHECKING, Any

import boto3

from evergreen.adapters.change_rows import OUTBOX_PARTS, outbox, outbox_key
from evergreen.adapters.table_rows import key, sortable, to_row

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_sqs import SQSClient

MARGIN = timedelta(minutes=5)


def saved_between(
    dynamodb: DynamoDBClient, table: str, start: datetime, end: datetime
) -> Iterator[dict[str, Any]]:
    days = [start.date() + timedelta(days=n) for n in range((end.date() - start.date()).days + 1)]
    for day, part in product(days, range(OUTBOX_PARTS)):
        pages = dynamodb.get_paginator("query").paginate(
            TableName=table,
            ConsistentRead=True,
            KeyConditionExpression="pk = :pk AND sk BETWEEN :start AND :end",
            ExpressionAttributeValues=to_row(
                {":pk": outbox(day, part), ":start": sortable(start), ":end": sortable(end)}
            ),
        )
        for page in pages:
            yield from page["Items"]


def republish(dynamodb: DynamoDBClient, table: str, start: datetime, end: datetime) -> int:
    rows = list(saved_between(dynamodb, table, start, end))
    for row in rows:
        part, event_id = row["pk"]["S"].rsplit("#", 1)[1], row["sk"]["S"].split("#", 1)[1]
        new_key = outbox_key(datetime.now(UTC), int(part), event_id)
        dynamodb.transact_write_items(
            TransactItems=[
                {
                    "Delete": {
                        "TableName": table,
                        "Key": key(row["pk"]["S"], row["sk"]["S"]),
                        "ConditionExpression": "attribute_exists(pk)",
                    }
                },
                {"Put": {"TableName": table, "Item": row | new_key}},
            ]
        )
    return len(rows)


def empty_queue(dynamodb: DynamoDBClient, sqs: SQSClient, table: str, queue: str) -> int:
    found = 0
    while messages := sqs.receive_message(
        QueueUrl=queue, MaxNumberOfMessages=10, WaitTimeSeconds=1
    ).get("Messages"):
        for message in messages:
            batch = json.loads(message["Body"])["DDBStreamBatchInfo"]
            first = datetime.fromisoformat(batch["approximateArrivalOfFirstRecord"])
            last = datetime.fromisoformat(batch["approximateArrivalOfLastRecord"])
            found += republish(
                dynamodb, table, first.astimezone(UTC) - MARGIN, last.astimezone(UTC) + MARGIN
            )
            sqs.delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])
    return found


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Publish the messages again that ended up in the dead-letter queue."
    )
    parser.add_argument("environment", help="like staging, production or pr-12")
    chosen = parser.parse_args()

    name = f"evergreen-{chosen.environment}"
    sqs = boto3.client("sqs")
    queue = sqs.get_queue_url(QueueName=f"{name}-unpublished")["QueueUrl"]
    found = empty_queue(boto3.client("dynamodb"), sqs, f"{name}-app", queue)
    print(f"{found} messages are on their way again.")


if __name__ == "__main__":
    main()
