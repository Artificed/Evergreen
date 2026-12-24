from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import from_row, key, to_row
from evergreen.domain.health import Health, health_record, read_health
from evergreen.domain.reconciliation import Report, read_report

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient

ROW = key("HEALTH", "LATEST")


class HealthTable:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def save(self, health: Health) -> None:
        self._client.put_item(TableName=self._table, Item=ROW | to_row(health_record(health)))

    def health(self) -> Health | None:
        found = self._client.get_item(TableName=self._table, Key=ROW, ConsistentRead=True)
        return read_health(from_row(found["Item"])) if "Item" in found else None

    def comparison(self) -> Report | None:
        found = self._client.query(
            TableName=self._table,
            KeyConditionExpression="pk = :reports",
            ExpressionAttributeValues=to_row({":reports": "RECONCILIATION"}),
            ConsistentRead=True,
            ScanIndexForward=False,
            Limit=1,
        )
        for row in found["Items"]:
            return read_report(from_row(row))
        return None
