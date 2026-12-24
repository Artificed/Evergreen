import json
import time
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.adapters.lists import List, index_keys
from evergreen.adapters.stripe_events import subject
from evergreen.adapters.table_rows import (
    WAITS,
    RowUpdate,
    from_row,
    key,
    sortable,
    to_row,
    unpack,
)
from evergreen.domain.changes import StoredEvent
from evergreen.domain.events import Failure, StripeEvent
from evergreen.domain.records import Record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

KEEP_EVENTS = timedelta(days=30)
NOT_DONE = "attribute_exists(pk) AND attribute_not_exists(done_at)"


class DynamoEventStore:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def save(self, event: StripeEvent, received_at: datetime) -> int:
        for wait in WAITS:
            with suppress(self._client.exceptions.TransactionConflictException):
                return self._save_once(event, received_at)
            time.sleep(wait)
        return self._save_once(event, received_at)

    def _save_once(self, event: StripeEvent, received_at: datetime) -> int:
        fields = {
            "type": event.type,
            "group": event.group,
            "created": event.created,
            "api_version": event.api_version or "unknown",
            "resource_id": event.resource_id,
            "charge_id": event.charge_id,
            "new_card": event.new_card,
            "received_at": received_at.isoformat(),
            "expires_at": int((received_at + KEEP_EVENTS).timestamp()),
        }
        keep_first = ", ".join(f"#{name} = if_not_exists(#{name}, :{name})" for name in fields)
        saved = self._client.update_item(
            TableName=self._table,
            Key={"pk": {"S": f"EVENT#{event.id}"}, "sk": {"S": "EVENT"}},
            UpdateExpression=f"SET {keep_first} ADD deliveries :one",
            ExpressionAttributeNames={f"#{name}": name for name in fields},
            ExpressionAttributeValues=to_row(
                {":one": 1, **{f":{name}": value for name, value in fields.items()}}
            ),
            ReturnValues="UPDATED_NEW",
        )
        return int(saved["Attributes"]["deliveries"]["N"])


def saved_subject(row: Record) -> Record:
    if "resource_id" in row:
        return row
    body = row["body"]
    return subject(json.loads(body if isinstance(body, str) else unpack(bytes(body)))["data"])


def read_stored_event(event_id: str, row: Record) -> StoredEvent:
    about = saved_subject(row)
    return StoredEvent(
        id=event_id,
        type=row["type"],
        group=row["group"],
        received_at=datetime.fromisoformat(row["received_at"]),
        created=datetime.fromtimestamp(int(row["created"]), UTC),
        resource_id=about["resource_id"],
        charge_id=about["charge_id"],
        new_card=about["new_card"],
        done="done_at" in row,
    )


def mark_event_done(event: StoredEvent, outcome: str, now: datetime) -> RowUpdate:
    return RowUpdate(
        key(f"EVENT#{event.id}", "EVENT"),
        "SET done_at = :now, outcome = :outcome REMOVE listed_in, listed_by",
        NOT_DONE,
        {":now": now.isoformat(), ":outcome": outcome},
    )


class FailedEvents:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def note(self, failure: Failure) -> None:
        facts = {
            "customer_id": self._customer_of(failure.group),
            "failed_at": failure.at.isoformat(),
            "failed_with": failure.error,
            "tries": failure.tries,
            **index_keys(List.FAILED_EVENTS, sortable(failure.at), failure.event_id),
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
        found = self._client.get_item(
            TableName=self._table, Key=key(f"STRIPE#{group}", "STRIPE"), ConsistentRead=True
        )
        return from_row(found["Item"])["customer_id"] if "Item" in found else None
