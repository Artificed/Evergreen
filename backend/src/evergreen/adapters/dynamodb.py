from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from evergreen.adapters.table_rows import pack
from evergreen.domain.events import StripeEvent

if TYPE_CHECKING:
    from mypy_boto3_dynamodb import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef

KEEP_EVENTS = timedelta(days=30)


class DynamoEventStore:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def save(self, event: StripeEvent, received_at: datetime) -> int:
        fields: dict[str, AttributeValueTypeDef] = {
            "type": {"S": event.type},
            "group": {"S": event.group},
            "created": {"N": str(event.created)},
            "api_version": {"S": event.api_version or "unknown"},
            "received_at": {"S": received_at.isoformat()},
            "expires_at": {"N": str(int((received_at + KEEP_EVENTS).timestamp()))},
            "body": {"B": pack(event.body)},
        }
        keep_first = ", ".join(f"#{name} = if_not_exists(#{name}, :{name})" for name in fields)
        saved = self._client.update_item(
            TableName=self._table,
            Key={"pk": {"S": f"EVENT#{event.id}"}, "sk": {"S": "EVENT"}},
            UpdateExpression=f"SET {keep_first} ADD deliveries :one",
            ExpressionAttributeNames={f"#{name}": name for name in fields},
            ExpressionAttributeValues={
                ":one": {"N": "1"},
                **{f":{name}": value for name, value in fields.items()},
            },
            ReturnValues="UPDATED_NEW",
        )
        return int(saved["Attributes"]["deliveries"]["N"])
