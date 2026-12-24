import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from moto import mock_aws

import retry_failures

ACCOUNT = "us-east-1:123456789012"
MESSAGE = {"source": "evergreen.billing", "detail": {"id": "evt_1", "customer_id": "customer-1"}}
WAKE_UP = {"detail": {"id": "in_1-reminder", "customer_id": "customer-1"}}
SCHEDULE = f"arn:aws:scheduler:{ACCOUNT}:schedule/evergreen-test-wake-ups/in_1-reminder"
EXECUTION = f"arn:aws:states:{ACCOUNT}:execution:evergreen-test-late-payments:in_1"
ENDED = {
    "source": "aws.states",
    "detail-type": "Step Functions Execution Status Change",
    "detail": {"executionArn": EXECUTION, "name": "in_1", "status": "FAILED"},
}


@dataclass
class Aws:
    functions: Stubber
    workflows: Stubber
    sqs: Any
    queue: str

    def fail(self, body: dict[str, Any], **known: str) -> None:
        attributes = {
            name: {"DataType": "String", "StringValue": value} for name, value in known.items()
        }
        self.sqs.send_message(
            QueueUrl=self.queue, MessageBody=json.dumps(body), MessageAttributes=attributes
        )

    def left(self) -> int:
        names = ["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"]
        answer = self.sqs.get_queue_attributes(QueueUrl=self.queue, AttributeNames=names)
        return sum(map(int, answer["Attributes"].values()))

    def expect(self, name: str, payload: dict[str, Any]) -> None:
        call = {
            "FunctionName": f"evergreen-test-{name}",
            "Qualifier": "live",
            "InvocationType": "Event",
            "Payload": json.dumps(payload).encode(),
        }
        self.functions.add_response("invoke", {"StatusCode": 202}, call)


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[Aws]:
    with mock_aws():
        clients: dict[str, Any] = {
            "lambda": boto3.client("lambda"),
            "sqs": boto3.client("sqs"),
            "stepfunctions": boto3.client("stepfunctions"),
        }
        queue = clients["sqs"].create_queue(QueueName="evergreen-test-failures")["QueueUrl"]
        monkeypatch.setattr(boto3, "client", clients.__getitem__)
        monkeypatch.setattr(sys, "argv", ["retry_failures.py", "test"])
        with Stubber(clients["lambda"]) as functions, Stubber(clients["stepfunctions"]) as flows:
            yield Aws(functions, flows, clients["sqs"], queue)
            functions.assert_no_pending_responses()
            flows.assert_no_pending_responses()


def function(name: str) -> str:
    return f"arn:aws:lambda:{ACCOUNT}:function:evergreen-test-{name}"


def test_everything_that_failed_is_tried_again(
    aws: Aws, capsys: pytest.CaptureFixture[str]
) -> None:
    aws.fail(
        {
            "requestContext": {
                "functionArn": f"{function('notifier')}:live",
                "condition": "RetriesExhausted",
            },
            "requestPayload": MESSAGE,
            "responsePayload": {"errorType": "ClientError"},
        }
    )
    aws.fail(MESSAGE, TARGET_ARN=function("collector"))
    aws.fail(WAKE_UP, SCHEDULE_ARN=SCHEDULE, TARGET_ARN="arn:aws:scheduler:::aws-sdk:lambda:invoke")
    aws.fail(ENDED)
    aws.expect("notifier", MESSAGE)
    aws.expect("collector", MESSAGE)
    aws.expect("watcher", WAKE_UP)
    aws.workflows.add_response(
        "redrive_execution", {"redriveDate": 1_798_000_000}, {"executionArn": EXECUTION}
    )

    retry_failures.main()

    assert capsys.readouterr().out.splitlines() == [
        "evergreen-test-notifier gets evt_1 again.",
        "evergreen-test-collector gets evt_1 again.",
        "evergreen-test-watcher gets in_1-reminder again.",
        "The workflow of in_1 goes on.",
        "4 failures were in the queue.",
    ]
    assert aws.left() == 0


def test_a_workflow_that_already_runs_again_is_left_alone(
    aws: Aws, capsys: pytest.CaptureFixture[str]
) -> None:
    aws.fail(ENDED)
    aws.workflows.add_client_error("redrive_execution", "ExecutionNotRedrivable")

    retry_failures.main()

    assert "The workflow of in_1 already runs again or is too old." in capsys.readouterr().out
    assert aws.left() == 0


def test_a_failure_stays_in_the_queue_when_it_can_not_be_tried_again(aws: Aws) -> None:
    aws.fail(MESSAGE, TARGET_ARN=function("collector"))
    aws.functions.add_client_error("invoke", "AccessDeniedException")

    with pytest.raises(ClientError):
        retry_failures.main()

    assert aws.left() == 1


@pytest.mark.usefixtures("aws")
def test_an_empty_queue_needs_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    retry_failures.main()

    assert "0 failures were in the queue." in capsys.readouterr().out
