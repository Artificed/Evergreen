import os
from datetime import UTC, datetime
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.billing_table import BillingTable
from evergreen.adapters.step_functions import LatePayments, WaitingSteps
from evergreen.adapters.wait_table import WaitTable
from evergreen.watcher.watch import Watcher


def now() -> datetime:
    return datetime.now(UTC)


logger = Logger()
dynamodb = boto3.client("dynamodb", config=FAIL_FAST)
step_functions = boto3.client("stepfunctions", config=FAIL_FAST)
watcher = Watcher(
    customers=BillingTable(dynamodb, os.environ["TABLE_NAME"]),
    waits=WaitTable(dynamodb, os.environ["TABLE_NAME"]),
    steps=WaitingSteps(step_functions),
    workflow=LatePayments(step_functions, os.environ["LATE_PAYMENTS_ARN"]),
    clock=now,
)


@logger.inject_lambda_context(clear_state=True)
def handler(event: dict[str, Any], _context: LambdaContext) -> None:
    message = event["detail"]
    logger.append_keys(event_id=message["id"], customer=message["customer_id"])
    report = watcher.look(message["customer_id"])
    logger.info(
        "Looked for late payments",
        extra={
            "went_on": report.went_on,
            "invoice_id": report.late_invoice,
            "started": report.started,
        },
    )
