from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final

from evergreen.domain.dead_letters import AlreadyMovingError, Move, MoveStatus

if TYPE_CHECKING:
    from mypy_boto3_sqs import SQSClient

COUNT: Final = "ApproximateNumberOfMessages"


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
