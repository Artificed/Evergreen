import json
from typing import TYPE_CHECKING

from evergreen.domain.events import StripeEvent

if TYPE_CHECKING:
    from mypy_boto3_sqs import SQSClient

FIRST_RETRY_SECONDS = 10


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

    def try_again_soon(self, receipt_handle: str) -> None:
        self._client.change_message_visibility(
            QueueUrl=self._url,
            ReceiptHandle=receipt_handle,
            VisibilityTimeout=FIRST_RETRY_SECONDS,
        )
