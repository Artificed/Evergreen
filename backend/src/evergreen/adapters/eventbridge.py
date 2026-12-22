import json
from collections.abc import Sequence
from itertools import batched
from typing import TYPE_CHECKING

from evergreen.domain.records import Record

if TYPE_CHECKING:
    from mypy_boto3_events import EventBridgeClient

SOURCE = "evergreen.billing"
DETAIL_TYPE = "Billing event applied"
MOST_IN_ONE_REQUEST = 10


class EventBus:
    def __init__(self, client: EventBridgeClient, name: str) -> None:
        self._client = client
        self._name = name

    def publish(self, messages: Sequence[Record]) -> list[str | None]:
        errors: list[str | None] = []
        for batch in batched(messages, MOST_IN_ONE_REQUEST, strict=False):
            answer = self._client.put_events(
                Entries=[
                    {
                        "EventBusName": self._name,
                        "Source": SOURCE,
                        "DetailType": DETAIL_TYPE,
                        "Detail": json.dumps(message, default=int),
                    }
                    for message in batch
                ]
            )
            errors += [entry.get("ErrorCode") for entry in answer["Entries"]]
        return errors
