import json
from collections.abc import Iterator
from typing import TYPE_CHECKING

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from moto import mock_aws

from evergreen.adapters.step_functions import LatePayments, WaitingSteps
from evergreen.domain.workflows import RunStatus

if TYPE_CHECKING:
    from mypy_boto3_stepfunctions import SFNClient

ROLE = "arn:aws:iam::123456789012:role/evergreen-test-late-payments"
WAITS = {"StartAt": "Wait", "States": {"Wait": {"Type": "Wait", "Seconds": 60, "End": True}}}


@pytest.fixture
def client() -> Iterator[SFNClient]:
    with mock_aws():
        yield boto3.client("stepfunctions")


@pytest.fixture
def workflow(client: SFNClient) -> str:
    created = client.create_state_machine(
        name="evergreen-test-late-payments", definition=json.dumps(WAITS), roleArn=ROLE
    )
    return created["stateMachineArn"]


def test_an_invoice_only_ever_gets_one_workflow(client: SFNClient, workflow: str) -> None:
    late_payments = LatePayments(client, workflow)

    assert late_payments.start("customer-1", "in_2")
    [execution] = client.list_executions(stateMachineArn=workflow)["executions"]
    found = client.describe_execution(executionArn=execution["executionArn"])
    assert (found["name"], json.loads(found["input"])) == (
        "in_2",
        {"customer_id": "customer-1", "invoice_id": "in_2"},
    )

    client.stop_execution(executionArn=execution["executionArn"])
    assert not late_payments.start("customer-1", "in_2")
    assert late_payments.start("customer-1", "in_3")
    assert len(client.list_executions(stateMachineArn=workflow)["executions"]) == 2


def test_a_workflow_is_found_by_its_invoice(client: SFNClient, workflow: str) -> None:
    asked: list[dict[str, str]] = []
    client.meta.events.register(
        "provide-client-params.stepfunctions.DescribeExecution",
        lambda params, **_: asked.append(params),
    )
    late_payments = LatePayments(client, workflow)
    late_payments.start("customer-1", "in_2")

    running = late_payments.find("in_2")
    client.stop_execution(executionArn=asked[0]["executionArn"])
    stopped = late_payments.find("in_2")

    assert running
    assert (running.invoice_id, running.status, running.ended_at) == (
        "in_2",
        RunStatus.RUNNING,
        None,
    )
    assert stopped
    assert (stopped.status, stopped.started_at) == (RunStatus.ABORTED, running.started_at)
    assert stopped.ended_at
    assert late_payments.find("in_3") is None
    assert {each["includedData"] for each in asked} == {"METADATA_ONLY"}


@pytest.mark.parametrize("closed", ["TaskDoesNotExist", "TaskTimedOut"])
def test_a_token_that_is_not_needed_anymore_is_fine(client: SFNClient, closed: str) -> None:
    with Stubber(client) as stub:
        stub.add_response("send_task_success", {}, {"taskToken": "token-1", "output": "{}"})
        stub.add_client_error("send_task_success", closed)

        assert WaitingSteps(client).resume("token-1")
        assert not WaitingSteps(client).resume("token-1")


def test_a_token_that_is_broken_is_an_error(client: SFNClient) -> None:
    with Stubber(client) as stub:
        stub.add_client_error("send_task_success", "InvalidToken")

        with pytest.raises(ClientError, match="InvalidToken"):
            WaitingSteps(client).resume("not a token")
