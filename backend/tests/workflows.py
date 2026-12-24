import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import jsonata  # type: ignore[import-untyped]
import pytest
from moto import mock_aws
from moto.stepfunctions.parser.asl.component.state.exec.state_task import lambda_eval_utils
from moto.stepfunctions.parser.asl.jsonata import jsonata as asl_jsonata

FOLDER = Path(__file__).parents[2] / "infrastructure" / "modules" / "evergreen"
REMINDER = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-reminder"
TIMER = "arn:aws:lambda:us-east-1:123456789012:function:evergreen-test-timer"
ROLE = "arn:aws:iam::123456789012:role/evergreen-test-late-payments"
MAX_TEST_DURATION = timedelta(seconds=20)

type Function = Callable[[dict[str, Any]], object]


def definition() -> str:
    text = (FOLDER / "late-payments.asl.json").read_text()
    text = text.replace("${reminder_arn}", REMINDER).replace("${timer_arn}", TIMER)
    machine = json.loads(text)
    for state in machine["States"].values():
        for again in state.get("Retry", []):
            again |= {"IntervalSeconds": 1, "MaxDelaySeconds": 1}
    return json.dumps(machine)


def patterns() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = json.loads((FOLDER / "listeners.json").read_text())
    return found


def evaluate(expression: str) -> object:
    return json.loads(json.dumps(jsonata.Jsonata.jsonata(expression).evaluate(None)))


@contextmanager
def lambda_functions(functions: dict[str, Function]) -> Iterator[None]:
    def invoke(parameters: dict[str, Any], **_: object) -> dict[str, object]:
        payload = json.loads(parameters["Payload"])
        try:
            answer = functions[parameters["FunctionName"]](payload)
        except Exception as error:  # noqa: BLE001
            failure = {"errorType": type(error).__name__, "errorMessage": str(error)}
            return {"FunctionError": "Unhandled", "Payload": failure}
        return {"StatusCode": 200, "Payload": json.loads(json.dumps(answer))}

    with (
        mock_aws(config={"stepfunctions": {"execute_state_machine": True}}),
        pytest.MonkeyPatch.context() as patch,
    ):
        patch.setattr(asl_jsonata, "_eval_jsonata", evaluate)
        patch.setattr(lambda_eval_utils, "_invoke_lambda_function", invoke)
        yield


def create_workflow() -> str:
    created = boto3.client("stepfunctions").create_state_machine(
        name="evergreen-test-late-payments", definition=definition(), roleArn=ROLE
    )
    return created["stateMachineArn"]


class Execution:
    def __init__(self, arn: str) -> None:
        self.arn = arn
        self._client = boto3.client("stepfunctions")

    @property
    def status(self) -> str:
        return self._client.describe_execution(executionArn=self.arn)["status"]

    @property
    def history(self) -> list[Any]:
        return self._client.get_execution_history(executionArn=self.arn, maxResults=1000)["events"]

    @property
    def path(self) -> list[str]:
        entered = [event.get("stateEnteredEventDetails") for event in self.history]
        return [details["name"] for details in entered if details]

    @property
    def is_waiting(self) -> bool:
        return self.status == "RUNNING" and self.history[-1]["type"] == "TaskSubmitted"

    def settle(self) -> None:
        until = datetime.now(UTC) + MAX_TEST_DURATION
        while self.status == "RUNNING" and not self.is_waiting:
            assert datetime.now(UTC) < until, self.history[-3:]
            time.sleep(0.02)


def executions(workflow: str) -> dict[str, Execution]:
    listed = boto3.client("stepfunctions").list_executions(stateMachineArn=workflow)
    return {each["name"]: Execution(each["executionArn"]) for each in listed["executions"]}
