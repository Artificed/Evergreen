from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import boto3
import pytest
from lambda_tools import remove, take
from moto.core.responses import ActionResult
from moto.sqs.exceptions import SQSException
from moto.sqs.responses import SQSResponse


class MoveTasks:
    def __init__(self, patch: pytest.MonkeyPatch, dead: str, queue: str) -> None:
        self.tasks: list[dict[str, Any]] = []
        self._dead = dead
        self._queue = queue

        def start(request: SQSResponse) -> ActionResult:
            return self._start(request._get_param("DestinationArn"))  # noqa: SLF001

        def show(_: SQSResponse) -> ActionResult:
            return ActionResult({"Results": self.tasks[:1]})

        patch.setattr(SQSResponse, "start_message_move_task", start, raising=False)
        patch.setattr(SQSResponse, "list_message_move_tasks", show, raising=False)

    def _start(self, destination: str) -> ActionResult:
        assert destination.rpartition(":")[2] == self._queue.rpartition("/")[2]
        if any(task["Status"] == "RUNNING" for task in self.tasks):
            raise SQSException(
                "AWS.SimpleQueueService.UnsupportedOperation", "There is already a task running."
            )
        handle = str(uuid4())
        self.tasks.insert(
            0,
            {
                "TaskHandle": handle,
                "Status": "RUNNING",
                "ApproximateNumberOfMessagesMoved": 0,
                "StartedTimestamp": int(datetime.now(UTC).timestamp() * 1000),
            },
        )
        return ActionResult({"TaskHandle": handle})

    def arrive(self) -> None:
        [task] = [task for task in self.tasks if task["Status"] == "RUNNING"]
        sqs = boto3.client("sqs")
        while messages := take(self._dead):
            for message in messages:
                sqs.send_message(
                    QueueUrl=self._queue,
                    MessageBody=message["Body"],
                    MessageGroupId=message["Attributes"]["MessageGroupId"],
                    MessageDeduplicationId=str(uuid4()),
                )
                remove(self._dead, message)
                task["ApproximateNumberOfMessagesMoved"] += 1
        task |= {"Status": "COMPLETED"}
        del task["TaskHandle"]
