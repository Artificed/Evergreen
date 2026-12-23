import math
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from botocore.exceptions import ClientError

from evergreen.adapters.change_rows import (
    IS_NEW,
    NewRow,
    RowUpdate,
    change_rows,
    done_row,
    email_rows,
    finished,
    fixed_card_rows,
    invoice_rows,
)
from evergreen.adapters.experiment_rows import EXPERIMENT, crashed, handled_part
from evergreen.adapters.lists import List, listed
from evergreen.adapters.pages import read_page
from evergreen.adapters.stored_events import read_stored_event
from evergreen.adapters.table_rows import (
    expiry,
    from_row,
    is_expired,
    key,
    sortable,
    to_row,
)
from evergreen.domain.changes import (
    AlreadyDoneError,
    Change,
    OldVersionError,
    OwnEvent,
    StoredEvent,
)
from evergreen.domain.customers import Customer, ExpiredCustomerError, State
from evergreen.domain.experiments import Part
from evergreen.domain.plans import Feature
from evergreen.domain.records import (
    Page,
    Record,
    read_access,
    read_experiment,
    read_failing_card,
    read_move,
    read_subscription,
    to_moment,
)

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import (
        PutTypeDef,
        QueryInputTypeDef,
        TransactWriteItemTypeDef,
        UpdateTypeDef,
    )

KEEP_EXPIRED_IDS = timedelta(days=3)


class MissingEventError(Exception):
    pass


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

    def _put(self, row: NewRow) -> PutTypeDef:
        put: PutTypeDef = {"TableName": self._table, "Item": row.key | to_row(row.record)}
        if row.only_if:
            put["ConditionExpression"] = row.only_if
        if row.values:
            put["ExpressionAttributeValues"] = to_row(row.values)
        return put

    def _update(self, row: RowUpdate) -> UpdateTypeDef:
        return {
            "TableName": self._table,
            "Key": row.key,
            "UpdateExpression": row.changes,
            "ConditionExpression": row.only_if,
            "ExpressionAttributeValues": to_row(row.values),
        }

    def _item(self, row: NewRow | RowUpdate) -> TransactWriteItemTypeDef:
        if isinstance(row, RowUpdate):
            return {"Update": self._update(row)}
        return {"Put": self._put(row)}

    def event(self, event_id: str) -> StoredEvent:
        row = self._get(f"EVENT#{event_id}", "EVENT")
        if row is None:
            raise MissingEventError(event_id)
        return read_stored_event(event_id, row)

    def register(self, customer: Customer, now: datetime) -> None:
        expires = expiry(customer.expires_at)
        profile = {
            "stripe_id": customer.stripe_id,
            "clock_id": customer.clock_id,
            "created_at": now.isoformat(),
            **listed(List.CUSTOMERS, sortable(now), customer.id),
        }
        lookup: Record = {"customer_id": customer.id}
        if customer.expires_at:
            lookup |= expiry(customer.expires_at + KEEP_EXPIRED_IDS)
            lookup["customer_expires_at"] = expires["expires_at"]
        rows = [
            NewRow(key(f"CUSTOMER#{customer.id}", "NOW#PROFILE"), profile | expires, IS_NEW),
            *(
                NewRow(key(f"STRIPE#{stripe_id}", "STRIPE"), lookup, IS_NEW)
                for stripe_id in (customer.stripe_id, customer.clock_id)
                if stripe_id
            ),
        ]
        self._client.transact_write_items(TransactItems=list(map(self._item, rows)))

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
            failing_card=read_failing_card(rows.get("NOW#CARD")),
            move=read_move(rows.get("NOW#MOVE")),
            experiment=read_experiment(rows.get(EXPERIMENT)),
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

    def newest(
        self, customer_id: str, kind: str, limit: int, after: str | None = None
    ) -> Page[Record]:
        partition, prefix = f"CUSTOMER#{customer_id}", f"{kind}#"
        query: QueryInputTypeDef = {
            "TableName": self._table,
            "KeyConditionExpression": "pk = :pk AND begins_with(sk, :prefix)",
            "ExpressionAttributeValues": to_row({":pk": partition, ":prefix": prefix}),
            "ScanIndexForward": False,
            "ConsistentRead": True,
        }
        if after:
            query["ExclusiveStartKey"] = key(partition, prefix + after)
        return read_page(self._client, query, limit, lambda row: row["sk"].removeprefix(prefix))

    def save(self, change: Change[StoredEvent]) -> None:
        first: list[RowUpdate] = []
        if change.part is None or not change.part.again:
            first.append(finished(change.event, "applied", change.saved_at))
        if change.part:
            news = bool(change.changed or change.invoices)
            first.append(handled_part(change.part, change.saved_at, news=news))
        self._write(*first, *change_rows(change), *invoice_rows(change), *fixed_card_rows(change))

    def save_own(self, change: Change[OwnEvent]) -> None:
        self._write(done_row(change), *change_rows(change), *email_rows(change))

    def count_part(self, part: Part, now: datetime) -> None:
        with suppress(AlreadyDoneError):
            self._write(handled_part(part, now, news=False))

    def note_crash(self, part: Part, event: StoredEvent, now: datetime) -> bool:
        try:
            self._write(crashed(part, event, now))
        except AlreadyDoneError:
            return False
        return True

    def _write(self, *rows: NewRow | RowUpdate) -> None:
        try:
            self._client.transact_write_items(TransactItems=list(map(self._item, rows)))
        except self._client.exceptions.TransactionCanceledException as error:
            first, *others = cancellation_codes(error)
            if first == "ConditionalCheckFailed":
                raise AlreadyDoneError from error
            if "ConditionalCheckFailed" in others or "TransactionConflict" in {first, *others}:
                raise OldVersionError from error
            raise

    def skip(self, event: StoredEvent, reason: str, now: datetime) -> None:
        update: Any = self._update(finished(event, reason, now))
        try:
            self._client.update_item(**update)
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
