from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from evergreen.adapters.pages import read_page
from evergreen.adapters.table_rows import Row, key, to_row
from evergreen.domain.records import Page, Record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import QueryInputTypeDef

INDEX = "lists"
NOT_EXPIRED = "attribute_not_exists(expires_at) OR expires_at > :now"


class List(StrEnum):
    CUSTOMERS = "CUSTOMERS"
    FAILED_EVENTS = "FAILED_EVENTS"
    REQUESTS = "REQUESTS"


def question_key(customer_id: str, question_id: str) -> Row:
    return key(f"CUSTOMER#{customer_id}", f"QUESTION#{question_id}")


TABLE_KEYS: dict[List, Callable[[list[str]], Row]] = {
    List.CUSTOMERS: lambda order: key(f"CUSTOMER#{order[-1]}", "NOW#PROFILE"),
    List.FAILED_EVENTS: lambda order: key(f"EVENT#{order[-1]}", "EVENT"),
    List.REQUESTS: lambda order: question_key(*order[-2:]),
}


def listed(which: List, *order: str) -> Record:
    return {"listed_in": which.value, "listed_by": "#".join(order)}


def id_in(row: Record) -> str:
    return str(row["pk"].partition("#")[2])


class Lists:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def customer_ids(self, now: datetime, limit: int, after: str | None = None) -> Page[str]:
        page = self._newest(List.CUSTOMERS, now, limit, after)
        return Page([id_in(row) for row in page.items], page.next_position)

    def failed_events(self, now: datetime, limit: int, after: str | None = None) -> Page[Record]:
        return self._failed(now, limit, after)

    def failed_events_of(
        self, customer_id: str, now: datetime, limit: int, after: str | None = None
    ) -> Page[Record]:
        return self._failed(now, limit, after, f"{customer_id}#")

    def requests(self, now: datetime, limit: int, after: str | None = None) -> Page[Row]:
        page = self._newest(List.REQUESTS, now, limit, after)
        return Page([key(row["pk"], row["sk"]) for row in page.items], page.next_position)

    def _failed(
        self, now: datetime, limit: int, after: str | None, start: str | None = None
    ) -> Page[Record]:
        page = self._newest(List.FAILED_EVENTS, now, limit, after, start)
        return Page([row | {"id": id_in(row)} for row in page.items], page.next_position)

    def _newest(
        self, which: List, now: datetime, limit: int, after: str | None, start: str | None = None
    ) -> Page[Record]:
        condition = "listed_in = :list"
        values: Record = {":list": which.value, ":now": int(now.timestamp())}
        if start:
            condition += " AND begins_with(listed_by, :start)"
            values[":start"] = start
        query: QueryInputTypeDef = {
            "TableName": self._table,
            "IndexName": INDEX,
            "KeyConditionExpression": condition,
            "FilterExpression": NOT_EXPIRED,
            "ExpressionAttributeValues": to_row(values),
            "ScanIndexForward": False,
        }
        if after:
            row_key = TABLE_KEYS[which](after.split("#"))
            query["ExclusiveStartKey"] = row_key | to_row(listed(which, (start or "") + after))
        return read_page(
            self._client, query, limit, lambda row: row["listed_by"].removeprefix(start or "")
        )
