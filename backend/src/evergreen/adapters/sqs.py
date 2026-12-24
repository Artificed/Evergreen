import json
from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from itertools import batched
from typing import TYPE_CHECKING, Final

from evergreen.domain.dead_letters import AlreadyMovingError, Move, MoveStatus
from evergreen.domain.events import StripeEvent
from evergreen.domain.experiments import Part, PastEvent

if TYPE_CHECKING:
    from mypy_boto3_sqs import SQSClient

MAX_BATCH_SIZE = 10
COUNT: Final = "ApproximateNumberOfMessages"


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
        for some in batched(parts, MAX_BATCH_SIZE, strict=False):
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


class DeadLetterQueue:
    def __init__(self, client: SQSClient, url: str, arn: str, queue_arn: str) -> None:
        self._client = client
        self._url = url
        self._arn = arn
        self._queue_arn = queue_arn

    def waiting(self) -> int:
        found = self._client.get_queue_attributes(QueueUrl=self._url, AttributeNames=[COUNT])
        return int(found["Attributes"][COUNT])

    def last_move(self) -> Move | None:
        moves = self._client.list_message_move_tasks(SourceArn=self._arn, MaxResults=1)
        for move in moves.get("Results", []):
            return Move(
                status=MoveStatus(move["Status"].lower()),
                started_at=datetime.fromtimestamp(move["StartedTimestamp"] / 1000, UTC),
                moved=move["ApproximateNumberOfMessagesMoved"],
            )
        return None

    def send_back(self) -> None:
        last = self.last_move()
        if last and last.is_running:
            raise AlreadyMovingError
        try:
            self._client.start_message_move_task(
                SourceArn=self._arn, DestinationArn=self._queue_arn
            )
        except self._client.exceptions.UnsupportedOperation as error:
            raise AlreadyMovingError from error
