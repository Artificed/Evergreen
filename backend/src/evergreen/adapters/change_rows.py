import json
import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING
from zlib import crc32

from evergreen.adapters.packed import pack
from evergreen.adapters.table_rows import Row, expiry, key, sortable, to_row
from evergreen.domain.changes import (
    AnyChange,
    Change,
    Correction,
    OwnEvent,
    StoredEvent,
    change_record,
)
from evergreen.domain.customers import Customer
from evergreen.domain.records import Record, access_record, facts_record, invoice_record

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.type_defs import PutTypeDef

KEEP_MESSAGES = timedelta(days=30)
OUTBOX_PARTS = 10
IS_NEW = "attribute_not_exists(pk)"
NOT_DONE = "attribute_exists(pk) AND attribute_not_exists(done_at)"


@dataclass(frozen=True, slots=True)
class NewRow:
    key: Row
    record: Record
    only_if: str = ""
    values: Record = field(default_factory=dict)


def put_request(table: str, row: NewRow) -> PutTypeDef:
    put: PutTypeDef = {"TableName": table, "Item": row.key | to_row(row.record)}
    if row.only_if:
        put["ConditionExpression"] = row.only_if
    if row.values:
        put["ExpressionAttributeValues"] = to_row(row.values)
    return put


@dataclass(frozen=True, slots=True)
class RowUpdate:
    key: Row
    changes: str
    only_if: str
    values: Record


def finished(event: StoredEvent, outcome: str, now: datetime) -> RowUpdate:
    return RowUpdate(
        key(f"EVENT#{event.id}", "EVENT"),
        "SET done_at = :now, outcome = :outcome REMOVE listed_in, listed_by",
        NOT_DONE,
        {":now": now.isoformat(), ":outcome": outcome},
    )


def outbox(day: date, part: int) -> str:
    return f"OUTBOX#{day}#{part}"


def outbox_part(customer_id: str) -> int:
    return crc32(customer_id.encode()) % OUTBOX_PARTS


def outbox_key(moment: datetime, part: int, event_id: str) -> Row:
    return key(outbox(moment.astimezone(UTC).date(), part), f"{sortable(moment)}#{event_id}")


def trace_now() -> Record:
    header = os.environ.get("_X_AMZN_TRACE_ID")
    return {"trace": header} if header else {}


def customer_row(
    customer: Customer, sort: str, record: Record, only_if: str = "", values: Record | None = None
) -> NewRow:
    row_key = key(f"CUSTOMER#{customer.id}", sort)
    return NewRow(row_key, record | expiry(customer.expires_at), only_if, values or {})


def change_rows(change: AnyChange) -> Iterator[NewRow]:
    customer, after, event_id = change.customer, change.after, change.event.id
    moment, record = sortable(change.saved_at), change_record(change)
    saved = {"version": change.version, "saved_at": moment, "event_id": event_id}
    subscription = {**saved, **facts_record(after), "invoices": change.fingerprints}
    if customer.version:
        as_read = ("version = :read", {":read": customer.version})
        yield customer_row(customer, "NOW#SUBSCRIPTION", subscription, *as_read)
    else:
        yield customer_row(customer, "NOW#SUBSCRIPTION", subscription, IS_NEW)
    yield customer_row(customer, "NOW#ACCESS", saved | access_record(after.access))
    yield customer_row(customer, f"TIMELINE#{moment}#{event_id}", record)
    kept_until = customer.expires_at or change.saved_at + KEEP_MESSAGES
    message = {"message": pack(json.dumps(record)), **trace_now(), **expiry(kept_until)}
    yield NewRow(outbox_key(change.saved_at, outbox_part(customer.id), event_id), message)


def invoice_rows(change: Change[StoredEvent] | Change[Correction]) -> Iterator[NewRow]:
    for invoice in change.invoices:
        links = {"page_url": invoice.page_url, "pdf_url": invoice.pdf_url}
        sort = f"INVOICE#{sortable(invoice.finalized_at)}#{invoice.id}"
        yield customer_row(change.customer, sort, invoice_record(invoice) | links)


def fixed_card_rows(change: Change[StoredEvent]) -> Iterator[NewRow]:
    failing = change.customer.failing_card
    if failing and change.replaces_failing_card:
        as_read = ("since = :since", {":since": failing.since.isoformat()})
        yield customer_row(change.customer, "NOW#CARD", {"id": None}, *as_read)


def done_row(change: Change[OwnEvent]) -> NewRow:
    done = {"done_at": change.saved_at.isoformat()}
    return customer_row(change.customer, f"DONE#{change.event.id}", done, IS_NEW)


def email_rows(change: Change[OwnEvent]) -> Iterator[NewRow]:
    event = change.event
    if event.email:
        email = {
            "id": event.id,
            "at": event.at.isoformat(),
            "kind": event.email.kind.value,
            "subject": event.email.subject,
            "text": event.email.text,
        }
        yield customer_row(change.customer, f"INBOX#{sortable(event.at)}#{event.id}", email)
