import json
import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from botocore.exceptions import ClientError

from evergreen.adapters.table_rows import expiry, from_row, is_expired, key, sortable, to_row
from evergreen.domain.changes import (
    AlreadyDoneError,
    Change,
    OldVersionError,
    StoredEvent,
    change_record,
)
from evergreen.domain.customers import Customer, ExpiredCustomerError, State
from evergreen.domain.plans import Feature
from evergreen.domain.records import (
    Page,
    Record,
    access_record,
    invoice_record,
    read_access,
    read_subscription,
    subscription_record,
    to_moment,
    to_text,
)

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import TransactWriteItemTypeDef

    from evergreen.adapters.table_rows import Row

KEEP_MESSAGES = timedelta(days=30)
KEEP_EXPIRED_IDS = timedelta(days=3)
NOT_DONE = "attribute_exists(pk) AND attribute_not_exists(done_at)"


class MissingEventError(Exception):
    pass


def outbox_key(moment: datetime, event_id: str) -> Row:
    return key(f"OUTBOX#{moment.astimezone(UTC).date()}", f"{sortable(moment)}#{event_id}")


def cancellation_codes(error: ClientError) -> list[str]:
    response = cast("dict[str, Any]", error.response)
    return [reason["Code"] for reason in response.get("CancellationReasons", [])]


class BillingTable:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def _get(self, partition: str, sort: str) -> Record | None:
        found = self._client.get_item(
            TableName=self._table, Key=key(partition, sort), ConsistentRead=True
        )
        return from_row(found["Item"]) if "Item" in found else None

    def _put(self, row_key: Row, record: Record) -> TransactWriteItemTypeDef:
        return {"Put": {"TableName": self._table, "Item": row_key | to_row(record)}}

    def _finish(self, event: StoredEvent, outcome: str, now: datetime) -> Any:  # noqa: ANN401
        return {
            "TableName": self._table,
            "Key": key(f"EVENT#{event.id}", "EVENT"),
            "UpdateExpression": "SET done_at = :now, outcome = :outcome",
            "ConditionExpression": NOT_DONE,
            "ExpressionAttributeValues": to_row({":now": now.isoformat(), ":outcome": outcome}),
        }

    def event(self, event_id: str) -> StoredEvent:
        row = self._get(f"EVENT#{event_id}", "EVENT")
        if row is None:
            raise MissingEventError(event_id)
        resource = json.loads(row["body"])["data"]["object"]
        return StoredEvent(
            id=event_id,
            type=row["type"],
            group=row["group"],
            received_at=datetime.fromisoformat(row["received_at"]),
            resource_id=resource.get("id"),
            charge_id=resource["charge"] if resource["object"] == "dispute" else None,
            done="done_at" in row,
        )

    def register(self, customer: Customer, now: datetime) -> None:
        expires = expiry(customer.expires_at)
        profile = {
            "stripe_id": customer.stripe_id,
            "clock_id": customer.clock_id,
            "created_at": now.isoformat(),
        }
        lookup: Record = {"customer_id": customer.id}
        if customer.expires_at:
            lookup |= expiry(customer.expires_at + KEEP_EXPIRED_IDS)
            lookup["customer_expires_at"] = expires["expires_at"]
        rows = [
            self._put(key(f"CUSTOMER#{customer.id}", "NOW#PROFILE"), profile | expires),
            *(
                self._put(key(f"STRIPE#{stripe_id}", "STRIPE"), lookup)
                for stripe_id in (customer.stripe_id, customer.clock_id)
                if stripe_id
            ),
        ]
        for row in rows:
            row["Put"]["ConditionExpression"] = "attribute_not_exists(pk)"
        self._client.transact_write_items(TransactItems=rows)

    def customer(self, stripe_id: str, now: datetime) -> Customer | None:
        lookup = self._get(f"STRIPE#{stripe_id}", "STRIPE")
        if lookup is None:
            return None
        if lookup.get("customer_expires_at", math.inf) <= now.timestamp():
            raise ExpiredCustomerError
        return self.account(lookup["customer_id"], now)

    def account(self, customer_id: str, now: datetime) -> Customer | None:
        found = self._client.query(
            TableName=self._table,
            KeyConditionExpression="pk = :pk AND begins_with(sk, :now)",
            ExpressionAttributeValues=to_row({":pk": f"CUSTOMER#{customer_id}", ":now": "NOW#"}),
            ConsistentRead=True,
        )
        rows = {row["sk"]: row for row in map(from_row, found["Items"])}
        profile = rows.get("NOW#PROFILE")
        if profile is None or is_expired(profile, now):
            return None
        customer = Customer(
            id=customer_id,
            stripe_id=profile["stripe_id"],
            clock_id=profile["clock_id"],
            expires_at=datetime.fromtimestamp(int(profile["expires_at"]), UTC)
            if "expires_at" in profile
            else None,
        )
        if "NOW#SUBSCRIPTION" not in rows:
            return customer
        saved = rows["NOW#SUBSCRIPTION"]
        return replace(
            customer,
            version=int(saved["version"]),
            invoices=saved.get("invoices", {}),
            state=State(
                subscription=saved["subscription"] and read_subscription(saved["subscription"]),
                entitled=frozenset(map(Feature, saved["entitled"])),
                clock=to_moment(saved["clock"]),
                access=read_access(rows["NOW#ACCESS"]),
            ),
        )

    def newest(self, customer_id: str, kind: str, limit: int, after: str | None = None) -> Page:
        partition, prefix = f"CUSTOMER#{customer_id}", f"{kind}#"
        start: Any = {"ExclusiveStartKey": key(partition, prefix + after)} if after else {}
        found = self._client.query(
            TableName=self._table,
            KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
            ExpressionAttributeValues=to_row({":pk": partition, ":prefix": prefix}),
            ScanIndexForward=False,
            Limit=limit + 1,
            ConsistentRead=True,
            **start,
        )
        rows = [from_row(row) for row in found["Items"][:limit]]
        more = len(found["Items"]) > limit or "LastEvaluatedKey" in found
        return Page(rows, rows[-1]["sk"].removeprefix(prefix) if more else None)

    def save(self, change: Change) -> None:
        customer, after = change.customer, change.after
        partition = f"CUSTOMER#{customer.id}"
        expires = expiry(customer.expires_at)
        moment = sortable(change.saved_at)
        saved = {"version": change.version, "saved_at": moment, "event_id": change.event.id}
        record = change_record(change)

        subscription = self._put(
            key(partition, "NOW#SUBSCRIPTION"),
            {
                **saved,
                **expires,
                "subscription": after.subscription and subscription_record(after.subscription),
                "entitled": sorted(after.entitled),
                "clock": to_text(after.clock),
                "invoices": change.fingerprints,
            },
        )
        if customer.version:
            subscription["Put"]["ConditionExpression"] = "version = :read"
            subscription["Put"]["ExpressionAttributeValues"] = to_row({":read": customer.version})
        else:
            subscription["Put"]["ConditionExpression"] = "attribute_not_exists(pk)"

        message = {
            "message": record,
            **expiry(customer.expires_at or change.saved_at + KEEP_MESSAGES),
        }
        invoices = [
            self._put(
                key(partition, f"INVOICE#{sortable(invoice.finalized_at)}#{invoice.id}"),
                {
                    **invoice_record(invoice),
                    **expires,
                    "page_url": invoice.page_url,
                    "pdf_url": invoice.pdf_url,
                },
            )
            for invoice in change.invoices
        ]
        try:
            self._client.transact_write_items(
                TransactItems=[
                    {"Update": self._finish(change.event, "applied", change.saved_at)},
                    subscription,
                    self._put(
                        key(partition, "NOW#ACCESS"),
                        {**saved, **expires, **access_record(after.access)},
                    ),
                    self._put(
                        key(partition, f"TIMELINE#{moment}#{change.event.id}"),
                        {**record, **expires},
                    ),
                    self._put(outbox_key(change.saved_at, change.event.id), message),
                    *invoices,
                ]
            )
        except self._client.exceptions.TransactionCanceledException as error:
            codes = cancellation_codes(error)
            if codes[0] == "ConditionalCheckFailed":
                raise AlreadyDoneError from error
            if codes[1] == "ConditionalCheckFailed" or "TransactionConflict" in codes:
                raise OldVersionError from error
            raise

    def skip(self, event: StoredEvent, reason: str, now: datetime) -> None:
        try:
            self._client.update_item(**self._finish(event, reason, now))
        except self._client.exceptions.ConditionalCheckFailedException as error:
            raise AlreadyDoneError from error

    def count_repeat(self, event: StoredEvent) -> None:
        self._client.update_item(
            TableName=self._table,
            Key=key(f"EVENT#{event.id}", "EVENT"),
            UpdateExpression="ADD repeats :one",
            ConditionExpression="attribute_exists(pk)",
            ExpressionAttributeValues={":one": {"N": "1"}},
        )
