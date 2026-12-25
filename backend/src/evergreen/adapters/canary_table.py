from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import expiry, from_row, key, to_row

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

ROW = key("CANARY", "ACCOUNT")


@dataclass(frozen=True, slots=True)
class CanaryAccount:
    customer_id: str
    started_at: datetime
    expires_at: datetime
    cookies: Mapping[str, str] = field(repr=False)
    heard_from_stripe: bool = False


class CanaryTable:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def last(self) -> CanaryAccount | None:
        found = self._client.get_item(TableName=self._table, Key=ROW, ConsistentRead=True)
        if "Item" not in found:
            return None
        row = from_row(found["Item"])
        return CanaryAccount(
            customer_id=row["customer_id"],
            started_at=datetime.fromisoformat(row["started_at"]),
            expires_at=datetime.fromtimestamp(int(row["expires_at"]), UTC),
            cookies=row["cookies"],
            heard_from_stripe=row["heard_from_stripe"],
        )

    def save(self, account: CanaryAccount) -> None:
        fields = {
            "customer_id": account.customer_id,
            "started_at": account.started_at.isoformat(),
            "cookies": dict(account.cookies),
            "heard_from_stripe": account.heard_from_stripe,
        }
        self._client.put_item(
            TableName=self._table, Item=ROW | to_row(fields | expiry(account.expires_at))
        )

    def note_stripe(self, account: CanaryAccount) -> None:
        with suppress(self._client.exceptions.ConditionalCheckFailedException):
            self._client.update_item(
                TableName=self._table,
                Key=ROW,
                UpdateExpression="SET heard_from_stripe = :yes",
                ConditionExpression="customer_id = :customer",
                ExpressionAttributeValues=to_row({":yes": True, ":customer": account.customer_id}),
            )
