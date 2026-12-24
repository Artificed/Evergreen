import json
from collections.abc import Iterable
from dataclasses import asdict
from itertools import batched
from typing import TYPE_CHECKING

from evergreen.domain.events import StripeEvent
from evergreen.domain.experiments import Part, PastEvent

if TYPE_CHECKING:
    from mypy_boto3_sqs import SQSClient

MOST_AT_ONCE = 10


class NotSentError(Exception):
    pass


class SqsEventQueue:
    def __init__(self, client: SQSClient, url: str) -> None:
        self._client = client
        self._url = url

    def send(self, event: StripeEvent) -> None:
        self._client.send_message(
            QueueUrl=self._url,
            MessageBody=json.dumps({"event_id": event.id, "type": event.type}),
            MessageGroupId=event.group,
            MessageDeduplicationId=event.id,
        )

    def send_parts(self, group: str, parts: Iterable[tuple[PastEvent, Part]]) -> None:
        for some in batched(parts, MOST_AT_ONCE, strict=False):
            sent = self._client.send_message_batch(
                QueueUrl=self._url,
                Entries=[
                    {
                        "Id": str(part.number),
                        "MessageBody": json.dumps(
                            {"event_id": event.id, "type": event.type, "part": asdict(part)}
                        ),
                        "MessageGroupId": group,
                        "MessageDeduplicationId": f"{part.experiment_id}-{part.number}",
                    }
                    for event, part in some
                ],
            )
            if failed := sent.get("Failed"):
                raise NotSentError([each["Code"] for each in failed])

    def keep(self, body: str, group: str, message_id: str) -> None:
        self._client.send_message(
            QueueUrl=self._url,
            MessageBody=body,
            MessageGroupId=group,
            MessageDeduplicationId=message_id,
        )

    def hide_for(self, seconds: int, receipt_handle: str) -> None:
        self._client.change_message_visibility(
            QueueUrl=self._url, ReceiptHandle=receipt_handle, VisibilityTimeout=seconds
        )
