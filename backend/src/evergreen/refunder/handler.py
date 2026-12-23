import os
from datetime import UTC, datetime
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.question_table import QuestionTable
from evergreen.adapters.stripe_key import saved_key
from evergreen.adapters.stripe_refunds import StripeRefunds
from evergreen.domain.refunds import RefundState

STRIPE_READ_SECONDS = 20

logger = Logger()


def now() -> datetime:
    return datetime.now(UTC)


store = QuestionTable(boto3.client("dynamodb", config=FAIL_FAST), os.environ["TABLE_NAME"])
parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))
refunds = StripeRefunds(
    saved_key(parameters, os.environ["STRIPE_KEY_PARAMETER"], STRIPE_READ_SECONDS), now
)


@logger.inject_lambda_context(clear_state=True)
def handler(event: dict[str, Any], _context: LambdaContext) -> None:
    message = event["detail"]
    customer_id, invoice_id = message["customer_id"], message["event"]["resource_id"]
    logger.append_keys(event_id=message["id"], customer=customer_id, invoice_id=invoice_id)
    customer = store.account(customer_id, now())
    refund = store.refund(customer_id, invoice_id)
    if customer is None or refund is None or refund.state is not RefundState.APPROVED:
        logger.info("There is nothing to pay back")
        return
    refunds.pay_back(refund)
    store.finish_refund(customer, refund)
    logger.info("Paid a refund back", extra={"amount": refund.amount, "currency": refund.currency})
