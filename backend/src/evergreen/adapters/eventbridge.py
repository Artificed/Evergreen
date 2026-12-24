import json
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import batched
from typing import TYPE_CHECKING

from evergreen.domain.records import Record

if TYPE_CHECKING:
    from mypy_boto3_events import EventBridgeClient
    from mypy_boto3_events.type_defs import PutEventsRequestEntryTypeDef

SOURCE = "evergreen.billing"
DETAIL_TYPE = "Billing event applied"
MOST_IN_ONE_REQUEST = 10


@dataclass(frozen=True, slots=True)
class Message:
    content: Record
    trace: str | None = None


class EventBus:
    def __init__(self, client: EventBridgeClient, name: str) -> None:
        self._client = client
        self._name = name

    def _entry(self, message: Message) -> PutEventsRequestEntryTypeDef:
        entry: PutEventsRequestEntryTypeDef = {
            "EventBusName": self._name,
            "Source": SOURCE,
            "DetailType": DETAIL_TYPE,
            "Detail": json.dumps(message.content, default=int),
        }
        return entry | {"TraceHeader": message.trace} if message.trace else entry

    def publish(self, messages: Sequence[Message]) -> list[str | None]:
        errors: list[str | None] = []
        for batch in batched(messages, MOST_IN_ONE_REQUEST, strict=False):
            answer = self._client.put_events(Entries=[self._entry(message) for message in batch])
            errors += [entry.get("ErrorCode") for entry in answer["Entries"]]
        return errors
