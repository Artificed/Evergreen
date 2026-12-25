import gzip
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import batched
from typing import TYPE_CHECKING, Any

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

from evergreen.domain.records import Page, Record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import (
        AttributeValueTypeDef,
        BatchGetItemOutputTypeDef,
        PutTypeDef,
        QueryInputTypeDef,
    )

IS_NEW = "attribute_not_exists(pk)"
MAX_BATCH_SIZE = 100
WAITS = (0.05, 0.1, 0.2, 0.4)

type Row = dict[str, AttributeValueTypeDef]

to_attribute = TypeSerializer().serialize
from_attribute = TypeDeserializer().deserialize


@dataclass(frozen=True, slots=True)
class NewRow:
    key: Row
    record: Record
    only_if: str = ""
    values: Record = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RowUpdate:
    key: Row
    changes: str
    only_if: str
    values: Record


class IncompleteBatchError(Exception):
    pass


def to_row(record: Record) -> Row:
    return {name: to_attribute(value) for name, value in record.items()}


def from_row(row: Any) -> Record:  # noqa: ANN401
    return {name: from_attribute(value) for name, value in row.items()}


def key(partition: str, sort: str) -> Row:
    return {"pk": {"S": partition}, "sk": {"S": sort}}


def sortable(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def expiry(moment: datetime | None) -> Record:
    return {"expires_at": int(moment.timestamp())} if moment else {}


def is_expired(record: Record, now: datetime) -> bool:
    return "expires_at" in record and record["expires_at"] <= now.timestamp()


def pack(text: str) -> bytes:
    return gzip.compress(text.encode(), mtime=0)


def unpack(packed: bytes) -> str:
    return gzip.decompress(packed).decode()


def put_request(table: str, row: NewRow) -> PutTypeDef:
    put: PutTypeDef = {"TableName": table, "Item": row.key | to_row(row.record)}
    if row.only_if:
        put["ConditionExpression"] = row.only_if
    if row.values:
        put["ExpressionAttributeValues"] = to_row(row.values)
    return put


def retry_on[T](error: type[Exception], write: Callable[[], T]) -> T:
    for wait in WAITS:
        with suppress(error):
            return write()
        time.sleep(wait)
    return write()


def read_page(
    client: DynamoDBClient, query: QueryInputTypeDef, limit: int, position: Callable[[Record], str]
) -> Page[Record]:
    query = {**query, "Limit": limit + 1}
    rows: list[Record] = []
    while len(rows) <= limit:
        found = client.query(**query)
        rows += map(from_row, found["Items"])
        if "LastEvaluatedKey" not in found:
            break
        query["ExclusiveStartKey"] = found["LastEvaluatedKey"]
        query["Limit"] *= 2
    return Page(rows[:limit], position(rows[limit - 1]) if len(rows) > limit else None)


def read_batch(client: DynamoDBClient, table: str, keys: Iterable[Row]) -> Iterator[Record]:
    for some in batched(keys, MAX_BATCH_SIZE, strict=False):
        found: BatchGetItemOutputTypeDef = client.batch_get_item(
            RequestItems={table: {"Keys": list(some), "ConsistentRead": True}}
        )
        yield from map(from_row, found["Responses"].get(table, []))
        for wait in WAITS:
            if not found["UnprocessedKeys"]:
                break
            time.sleep(wait)
            found = client.batch_get_item(RequestItems=found["UnprocessedKeys"])
            yield from map(from_row, found["Responses"].get(table, []))
        if found["UnprocessedKeys"]:
            raise IncompleteBatchError
