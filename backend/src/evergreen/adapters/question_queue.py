import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mypy_boto3_sqs import SQSClient


class QuestionQueue:
    def __init__(self, client: SQSClient, url: str) -> None:
        self._client = client
        self._url = url

    def send(self, customer_id: str, question_id: str) -> None:
        self._client.send_message(
            QueueUrl=self._url,
            MessageBody=json.dumps({"customer_id": customer_id, "question_id": question_id}),
            MessageGroupId=customer_id,
            MessageDeduplicationId=question_id,
        )
