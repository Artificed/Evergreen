from collections.abc import Iterator
from datetime import UTC, datetime

import boto3
import pytest
from api_tools import create_events_queue
from lambda_tools import take
from moto import mock_aws
from move_tasks import MoveTasks

from evergreen.adapters.sqs import DeadLetterQueue
from evergreen.domain.dead_letters import AlreadyMovingError, MoveStatus


class Queues:
    def __init__(self, patch: pytest.MonkeyPatch) -> None:
        self.names = create_events_queue()
        self.sqs = boto3.client("sqs")
        self.dead = DeadLetterQueue(
            self.sqs,
            self.names["DEAD_LETTERS_URL"],
            self.names["DEAD_LETTERS_ARN"],
            self.names["QUEUE_ARN"],
        )
        self.moves = MoveTasks(patch, self.names["DEAD_LETTERS_URL"], self.names["QUEUE_URL"])

    def fail(self, *event_ids: str) -> None:
        for event_id in event_ids:
            self.sqs.send_message(
                QueueUrl=self.names["DEAD_LETTERS_URL"],
                MessageBody=event_id,
                MessageGroupId="cus_1",
                MessageDeduplicationId=event_id,
            )


@pytest.fixture
def queues(monkeypatch: pytest.MonkeyPatch) -> Iterator[Queues]:
    with mock_aws():
        yield Queues(monkeypatch)


def test_every_failed_event_goes_back_to_the_queue_it_came_from(queues: Queues) -> None:
    queues.fail("evt_1", "evt_2")
    assert queues.dead.waiting() == 2
    assert queues.dead.last_move() is None

    queues.dead.send_back()

    running = queues.dead.last_move()
    assert running
    assert (running.status, running.moved) == (MoveStatus.RUNNING, 0)
    assert abs((datetime.now(UTC) - running.started_at).total_seconds()) < 60

    queues.moves.arrive()

    done = queues.dead.last_move()
    assert done
    assert (done.status, done.moved, queues.dead.waiting()) == (MoveStatus.COMPLETED, 2, 0)
    assert [each["Body"] for each in take(queues.names["QUEUE_URL"])] == ["evt_1", "evt_2"]


def test_the_events_are_only_sent_back_once_at_a_time(queues: Queues) -> None:
    queues.dead.send_back()
    with pytest.raises(AlreadyMovingError):
        queues.dead.send_back()

    queues.moves.arrive()
    queues.dead.send_back()

    assert len(queues.moves.tasks) == 2


def test_a_redrive_that_started_in_the_meantime_is_an_error(
    queues: Queues, monkeypatch: pytest.MonkeyPatch
) -> None:
    queues.dead.send_back()
    monkeypatch.setattr(queues.dead, "last_move", lambda: None)

    with pytest.raises(AlreadyMovingError):
        queues.dead.send_back()
