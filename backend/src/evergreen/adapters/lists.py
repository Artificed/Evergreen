from collections.abc import Callable
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from evergreen.adapters.table_rows import Row, key, page_of, to_row
from evergreen.domain.records import Page, Record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

INDEX = "lists"


class List(StrEnum):
    CUSTOMERS = "CUSTOMERS"
    FAILED_EVENTS = "FAILED_EVENTS"


TABLE_KEYS: dict[List, Callable[[str], Row]] = {
    List.CUSTOMERS: lambda customer_id: key(f"CUSTOMER#{customer_id}", "NOW#PROFILE"),
    List.FAILED_EVENTS: lambda event_id: key(f"EVENT#{event_id}", "EVENT"),
}


def listed(which: List, *order: str) -> Record:
    return {"listed_in": which.value, "listed_by": "#".join(order)}


class Lists:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def newest(self, which: List, limit: int, after: str | None = None, start: str = "") -> Page:
        condition, values = "listed_in = :list", {":list": which.value}
        if start:
            condition += " AND begins_with(listed_by, :start)"
            values[":start"] = start
        position: Any = {}
        if after:
            row_key = TABLE_KEYS[which](after.rpartition("#")[2])
            position = {"ExclusiveStartKey": row_key | to_row(listed(which, start + after))}
        found = self._client.query(
            TableName=self._table,
            IndexName=INDEX,
            KeyConditionExpression=condition,
            ExpressionAttributeValues=to_row(values),
            ScanIndexForward=False,
            Limit=limit + 1,
            **position,
        )
        return page_of(found, limit, lambda row: row["listed_by"].removeprefix(start))
