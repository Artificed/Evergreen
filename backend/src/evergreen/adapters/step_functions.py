import json
from typing import TYPE_CHECKING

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


class WaitingSteps:
    def __init__(self, client: SFNClient) -> None:
        self._client = client

    def go_on(self, token: str) -> bool:
        closed = (
            self._client.exceptions.TaskDoesNotExist,
            self._client.exceptions.TaskTimedOut,
        )
        try:
            self._client.send_task_success(taskToken=token, output="{}")
        except closed:
            return False
        return True
