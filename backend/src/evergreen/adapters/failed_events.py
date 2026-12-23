from contextlib import suppress
from typing import TYPE_CHECKING

from evergreen.adapters.change_rows import NOT_DONE
from evergreen.adapters.lists import List, listed
from evergreen.adapters.table_rows import from_row, key, sortable, to_row
from evergreen.domain.events import Failure

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient


class FailedEvents:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def note(self, failure: Failure) -> None:
        customer_id, moment = self._customer_of(failure.group), sortable(failure.at)
        facts = {
            "customer_id": customer_id,
            "failed_at": failure.at.isoformat(),
            "failed_with": failure.error,
            "tries": failure.tries,
            **listed(List.FAILED_EVENTS, customer_id or failure.group, moment, failure.event_id),
        }
        with suppress(self._client.exceptions.ConditionalCheckFailedException):
            self._client.update_item(
                TableName=self._table,
                Key=key(f"EVENT#{failure.event_id}", "EVENT"),
                UpdateExpression="SET " + ", ".join(f"{name} = :{name}" for name in facts),
                ConditionExpression=NOT_DONE,
                ExpressionAttributeValues=to_row(
                    {f":{name}": value for name, value in facts.items()}
                ),
            )

    def _customer_of(self, group: str) -> str | None:
        found = self._client.get_item(TableName=self._table, Key=key(f"STRIPE#{group}", "STRIPE"))
        return from_row(found["Item"])["customer_id"] if "Item" in found else None
