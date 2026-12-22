import json
from collections.abc import Sequence
from typing import TYPE_CHECKING

from evergreen.domain.records import Record

if TYPE_CHECKING:
    from mypy_boto3_events import EventBridgeClient

SOURCE = "evergreen.billing"
DETAIL_TYPE = "Billing event applied"


class EventBus:
    def __init__(self, client: EventBridgeClient, name: str) -> None:
        self._client = client
        self._name = name

    def publish(self, messages: Sequence[Record]) -> list[str | None]:
        answer = self._client.put_events(
            Entries=[
                {
                    "EventBusName": self._name,
                    "Source": SOURCE,
                    "DetailType": DETAIL_TYPE,
                    "Detail": json.dumps(message, default=int),
                }
                for message in messages
            ]
        )
        return [entry.get("ErrorCode") for entry in answer["Entries"]]
