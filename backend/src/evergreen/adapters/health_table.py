from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import from_row, key, to_row
from evergreen.domain.health import Health, health_record, read_health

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
        found = self._client.get_item(TableName=self._table, Key=ROW)
        return read_health(from_row(found["Item"])) if "Item" in found else None
