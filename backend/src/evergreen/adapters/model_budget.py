from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import Row, expiry, from_row, key, to_row
from evergreen.domain.demo import day_of
from evergreen.domain.questions import DAILY_BUDGET_MICRO_DOLLARS, MAX_ANSWER_MICRO_DOLLARS

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

KEEP_COUNTS = timedelta(days=32)


def budget_key(moment: datetime) -> Row:
    return key(f"LIMIT#ASSISTANT#{day_of(moment)}", "EVERYONE")


class ModelBudget:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def hold(self, asked_at: datetime) -> bool:
        try:
            self._client.update_item(
                TableName=self._table,
                Key=budget_key(asked_at),
                UpdateExpression="ADD used :cost SET expires_at = :expires_at",
                ConditionExpression="attribute_not_exists(used) OR used <= :left",
                ExpressionAttributeValues=to_row(
                    {
                        ":cost": MAX_ANSWER_MICRO_DOLLARS,
                        ":left": DAILY_BUDGET_MICRO_DOLLARS - MAX_ANSWER_MICRO_DOLLARS,
                        ":expires_at": expiry(asked_at + KEEP_COUNTS)["expires_at"],
                    }
                ),
            )
        except self._client.exceptions.ConditionalCheckFailedException:
            return False
        return True

    def settle(self, asked_at: datetime, spent: int) -> float:
        answer = self._client.update_item(
            TableName=self._table,
            Key=budget_key(asked_at),
            UpdateExpression="ADD used :difference",
            ExpressionAttributeValues=to_row({":difference": spent - MAX_ANSWER_MICRO_DOLLARS}),
            ReturnValues="UPDATED_NEW",
        )
        return float(from_row(answer["Attributes"])["used"] / DAILY_BUDGET_MICRO_DOLLARS)
