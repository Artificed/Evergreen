import os
from datetime import UTC, datetime

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.billing_table import BillingTable
from evergreen.adapters.scheduler import WakeUpSchedules
from evergreen.adapters.step_functions import WaitingSteps
from evergreen.adapters.wait_table import WaitTable
from evergreen.domain.late_payments import Step, Wait
from evergreen.timer.start_waiting import Timer


def now() -> datetime:
    return datetime.now(UTC)


logger = Logger()
dynamodb = boto3.client("dynamodb", config=FAIL_FAST)
timer = Timer(
    customers=BillingTable(dynamodb, os.environ["TABLE_NAME"]),
    waits=WaitTable(dynamodb, os.environ["TABLE_NAME"]),
    steps=WaitingSteps(boto3.client("stepfunctions", config=FAIL_FAST)),
    schedules=WakeUpSchedules(
        boto3.client("scheduler", config=FAIL_FAST),
        group=os.environ["SCHEDULE_GROUP_NAME"],
        watcher_arn=os.environ["WATCHER_ARN"],
        role_arn=os.environ["SCHEDULE_ROLE_ARN"],
        failures_arn=os.environ["FAILURES_ARN"],
    ),
    clock=now,
)


@logger.inject_lambda_context(clear_state=True)
def handler(event: dict[str, str], _context: LambdaContext) -> None:
    wait = Wait(event["customer_id"], event["invoice_id"], Step(event["step"]), event["token"])
    logger.append_keys(customer=wait.customer_id, invoice_id=wait.invoice_id, step=wait.step)
    logger.info("Looked at a waiting step", extra={"outcome": timer.start(wait)})
