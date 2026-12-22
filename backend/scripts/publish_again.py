import argparse
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import boto3

from evergreen.adapters.billing_table import key, sortable, to_row

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_sqs import SQSClient

MARGIN = timedelta(minutes=5)


def saved_between(
    dynamodb: DynamoDBClient, table: str, start: datetime, end: datetime
) -> Iterator[dict[str, Any]]:
    day = start.date()
    while day <= end.date():
        pages = dynamodb.get_paginator("query").paginate(
            TableName=table,
            KeyConditionExpression="pk = :pk AND sk BETWEEN :start AND :end",
            ExpressionAttributeValues=to_row(
                {":pk": f"OUTBOX#{day}", ":start": sortable(start), ":end": sortable(end)}
            ),
            ProjectionExpression="pk, sk",
        )
        for page in pages:
            yield from page["Items"]
        day += timedelta(days=1)


def publish_again(dynamodb: DynamoDBClient, table: str, start: datetime, end: datetime) -> int:
    found = 0
    for row in saved_between(dynamodb, table, start, end):
        dynamodb.update_item(
            TableName=table,
            Key=key(row["pk"]["S"], row["sk"]["S"]),
            UpdateExpression="ADD published_again :one",
            ConditionExpression="attribute_exists(pk)",
            ExpressionAttributeValues={":one": {"N": "1"}},
        )
        found += 1
    return found


def empty_queue(dynamodb: DynamoDBClient, sqs: SQSClient, table: str, queue: str) -> int:
    found = 0
    while messages := sqs.receive_message(
        QueueUrl=queue, MaxNumberOfMessages=10, WaitTimeSeconds=1
    ).get("Messages"):
        for message in messages:
            batch = json.loads(message["Body"])["DDBStreamBatchInfo"]
            first = datetime.fromisoformat(batch["approximateArrivalOfFirstRecord"])
            last = datetime.fromisoformat(batch["approximateArrivalOfLastRecord"])
            found += publish_again(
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
