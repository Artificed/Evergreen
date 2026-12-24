import json
from typing import TYPE_CHECKING

from evergreen.domain.workflows import Run, RunStatus

if TYPE_CHECKING:
    from mypy_boto3_stepfunctions import SFNClient


class LatePayments:
    def __init__(self, client: SFNClient, arn: str) -> None:
        self._client = client
        self._arn = arn

    def start(self, customer_id: str, invoice_id: str) -> bool:
        try:
            self._client.start_execution(
                stateMachineArn=self._arn,
                name=invoice_id,
                input=json.dumps({"customer_id": customer_id, "invoice_id": invoice_id}),
            )
        except self._client.exceptions.ExecutionAlreadyExists:
            return False
        return True

    def find(self, invoice_id: str) -> Run | None:
        runs = self._arn.replace(":stateMachine:", ":execution:")
        try:
            found = self._client.describe_execution(
                executionArn=f"{runs}:{invoice_id}", includedData="METADATA_ONLY"
            )
        except self._client.exceptions.ExecutionDoesNotExist:
            return None
        return Run(
            invoice_id=invoice_id,
            status=RunStatus(found["status"].lower()),
            started_at=found["startDate"],
            ended_at=found.get("stopDate"),
        )


class WaitingSteps:
    def __init__(self, client: SFNClient) -> None:
        self._client = client

    def resume(self, token: str) -> bool:
        closed = (
            self._client.exceptions.TaskDoesNotExist,
            self._client.exceptions.TaskTimedOut,
        )
        try:
            self._client.send_task_success(taskToken=token, output="{}")
        except closed:
            return False
        return True
