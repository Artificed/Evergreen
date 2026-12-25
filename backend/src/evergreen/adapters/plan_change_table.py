from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

from botocore.exceptions import BotoCoreError, ClientError

from evergreen.adapters.table_rows import expiry, from_row, is_expired, key, to_row
from evergreen.domain.customers import Customer
from evergreen.domain.plan_changes import Preview
from evergreen.domain.records import preview_record, read_preview
from evergreen.domain.refusals import Refusal, RefusedError

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

LOCK_LASTS = timedelta(minutes=1)


class PlanChangeTable:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    @contextmanager
    def one_at_a_time(self, customer: Customer, now: datetime) -> Iterator[None]:
        if customer.moving_to(now):
            raise RefusedError(Refusal.CLOCK_MOVING)
        lock = key(f"CHANGE#{customer.id}", "LOCK")
        owner = uuid4().hex
        try:
            self._client.put_item(
                TableName=self._table,
                Item=lock | to_row({"owner": owner, **expiry(now + LOCK_LASTS)}),
                ConditionExpression="attribute_not_exists(pk) OR expires_at <= :now",
                ExpressionAttributeValues=to_row({":now": int(now.timestamp())}),
            )
        except self._client.exceptions.ConditionalCheckFailedException as error:
            raise RefusedError(Refusal.CHANGE_IN_PROGRESS) from error
        try:
            yield
        finally:
            with suppress(BotoCoreError, ClientError):
                self._client.update_item(
                    TableName=self._table,
                    Key=lock,
                    UpdateExpression="SET expires_at = :past",
                    ConditionExpression="#owner = :owner",
                    ExpressionAttributeNames={"#owner": "owner"},
                    ExpressionAttributeValues=to_row(
                        {":past": expiry(now - LOCK_LASTS)["expires_at"], ":owner": owner}
                    ),
                )

    def save_preview(self, customer_id: str, preview: Preview) -> None:
        self._client.put_item(
            TableName=self._table,
            Item=key(f"CHANGE#{customer_id}", f"PREVIEW#{preview.id}")
            | to_row(preview_record(preview)),
        )

    def preview(self, customer_id: str, preview_id: str, now: datetime) -> Preview | None:
        found = self._client.get_item(
            TableName=self._table,
            Key=key(f"CHANGE#{customer_id}", f"PREVIEW#{preview_id}"),
            ConsistentRead=True,
        )
        if "Item" not in found:
            return None
        record = from_row(found["Item"])
        return None if is_expired(record, now) else read_preview(record)
