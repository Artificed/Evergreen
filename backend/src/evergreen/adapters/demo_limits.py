from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import Row, expiry, key, to_row
from evergreen.domain.demo import (
    DEMOS_A_DAY,
    DEMOS_A_DAY_FOR_ONE_VISITOR,
    DemoLimitError,
    day_of,
)

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

KEEP_COUNTS = timedelta(days=2)


def counter_key(day: date, counter: str) -> Row:
    return key(f"LIMIT#DEMO#{day}", counter)


class DemoLimits:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def take(self, visitor: str, now: datetime) -> None:
        self._count(f"VISITOR#{visitor}", now, DEMOS_A_DAY_FOR_ONE_VISITOR)
        self._count("EVERYONE", now, DEMOS_A_DAY)

    def give_back(self, visitor: str, now: datetime) -> None:
        for counter in (f"VISITOR#{visitor}", "EVERYONE"):
            self._client.update_item(
                TableName=self._table,
                Key=counter_key(day_of(now), counter),
                UpdateExpression="ADD used :one",
                ExpressionAttributeValues=to_row({":one": -1}),
            )

    def _count(self, counter: str, now: datetime, limit: int) -> None:
        try:
            self._client.update_item(
                TableName=self._table,
                Key=counter_key(day_of(now), counter),
                UpdateExpression="ADD used :one SET expires_at = :expires_at",
                ConditionExpression="attribute_not_exists(used) OR used < :limit",
                ExpressionAttributeValues=to_row(
                    {
                        ":one": 1,
                        ":limit": limit,
                        ":expires_at": expiry(now + KEEP_COUNTS)["expires_at"],
                    }
                ),
            )
        except self._client.exceptions.ConditionalCheckFailedException as error:
            raise DemoLimitError from error
