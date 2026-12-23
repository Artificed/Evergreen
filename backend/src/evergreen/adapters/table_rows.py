from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

from evergreen.domain.records import Record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef

    type Row = dict[str, AttributeValueTypeDef]

to_attribute = TypeSerializer().serialize
from_attribute = TypeDeserializer().deserialize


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
