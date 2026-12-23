import os
from datetime import UTC, datetime

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.billing_table import BillingTable
from evergreen.domain.late_payments import Step
from evergreen.reminder.remind import Reminder, Store, is_late, remind, seconds_to_wait

logger = Logger()
store: Store = BillingTable(boto3.client("dynamodb", config=FAIL_FAST), os.environ["TABLE_NAME"])


def now() -> datetime:
    return datetime.now(UTC)


@logger.inject_lambda_context(clear_state=True)
def handler(event: dict[str, str], _context: LambdaContext) -> dict[str, int]:
    reminder = Reminder(event["customer_id"], event["invoice_id"], Step(event["step"]))
    logger.append_keys(
        customer=reminder.customer_id, invoice_id=reminder.invoice_id, step=reminder.step
    )
    result = remind(reminder, store, now)
    change = result.change
    facts = {"event_id": change.event.id, "version": change.version} if change else {}
    logger.info("Took a step", extra={"outcome": result.outcome, **facts})
    return {"late": is_late(reminder, result), "seconds_to_wait": seconds_to_wait(reminder, result)}
