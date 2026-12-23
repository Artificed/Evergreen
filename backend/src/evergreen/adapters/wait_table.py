from contextlib import suppress
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import expiry, from_row, key, to_row
from evergreen.domain.customers import Customer
from evergreen.domain.late_payments import Step, Wait

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

KEEP_WAITS = timedelta(days=30)


class WaitTable:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def save(self, wait: Wait, customer: Customer, now: datetime) -> None:
        row = {"step": wait.step.value, "token": wait.token}
        self._client.put_item(
            TableName=self._table,
            Item=key(f"WAIT#{wait.customer_id}", wait.invoice_id)
            | to_row(row | expiry(customer.expires_at or now + KEEP_WAITS)),
        )

    def waiting(self, customer_id: str) -> list[Wait]:
        found = self._client.query(
            TableName=self._table,
            KeyConditionExpression="pk = :pk",
            ExpressionAttributeValues=to_row({":pk": f"WAIT#{customer_id}"}),
            ConsistentRead=True,
        )
        return [
            Wait(customer_id, row["sk"], Step(row["step"]), row["token"])
            for row in map(from_row, found["Items"])
            if "token" in row
        ]

    def steps(self, customer_id: str) -> dict[str, Step]:
        found = self._client.query(
            TableName=self._table,
            KeyConditionExpression="pk = :pk",
            ExpressionAttributeValues=to_row({":pk": f"WAIT#{customer_id}"}),
            FilterExpression="attribute_exists(step)",
            Select="SPECIFIC_ATTRIBUTES",
            ProjectionExpression="pk, sk, step",
            ConsistentRead=True,
        )
        return {row["sk"]: Step(row["step"]) for row in map(from_row, found["Items"])}

    def finish(self, wait: Wait) -> None:
        with suppress(self._client.exceptions.ConditionalCheckFailedException):
            self._client.update_item(
                TableName=self._table,
                Key=key(f"WAIT#{wait.customer_id}", wait.invoice_id),
                UpdateExpression="REMOVE #token, step",
                ConditionExpression="#token = :token",
                ExpressionAttributeNames={"#token": "token"},
                ExpressionAttributeValues=to_row({":token": wait.token}),
            )
