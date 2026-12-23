import os
from datetime import UTC, datetime
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.billing_table import BillingTable
from evergreen.domain.changes import OwnEvent
from evergreen.domain.notifications import emails_in
from evergreen.own_events import Decide, Store, save_own_event

logger = Logger()
store: Store = BillingTable(boto3.client("dynamodb", config=FAIL_FAST), os.environ["TABLE_NAME"])


def now() -> datetime:
    return datetime.now(UTC)


def always(event: OwnEvent) -> Decide:
    return lambda _customer, _now: event


@logger.inject_lambda_context(clear_state=True)
def handler(event: dict[str, Any], _context: LambdaContext) -> None:
    message = event["detail"]
    logger.append_keys(event_id=message["id"], customer=message["customer_id"])
    for email in emails_in(message):
        result = save_own_event(message["customer_id"], always(email), store, now)
        logger.info("Handled an email", extra={"email": email.id, "outcome": result.outcome})
