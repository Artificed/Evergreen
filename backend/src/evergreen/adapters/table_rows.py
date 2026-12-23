from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

from evergreen.domain.records import Page, Record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef, QueryOutputTypeDef

type Row = dict[str, AttributeValueTypeDef]

to_attribute = TypeSerializer().serialize
from_attribute = TypeDeserializer().deserialize


def to_row(record: Record) -> Row:
    return {name: to_attribute(value) for name, value in record.items()}


def from_row(row: Any) -> Record:  # noqa: ANN401
    return {name: from_attribute(value) for name, value in row.items()}


def key(partition: str, sort: str) -> Row:
    return {"pk": {"S": partition}, "sk": {"S": sort}}


def page_of(found: QueryOutputTypeDef, limit: int, position: Callable[[Record], str]) -> Page:
    rows = [from_row(row) for row in found["Items"][:limit]]
    more = len(found["Items"]) > limit or "LastEvaluatedKey" in found
    return Page(rows, position(rows[-1]) if more else None)


def sortable(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def expiry(moment: datetime | None) -> Record:
    return {"expires_at": int(moment.timestamp())} if moment else {}


def is_expired(record: Record, now: datetime) -> bool:
    return "expires_at" in record and record["expires_at"] <= now.timestamp()
