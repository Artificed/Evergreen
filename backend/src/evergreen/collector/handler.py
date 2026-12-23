import os
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.stripe_key import saved_key
from evergreen.adapters.stripe_payments import Payment, StripePayments

STRIPE_READ_SECONDS = 20

logger = Logger()
parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))
payments = StripePayments(
    saved_key(parameters, os.environ["STRIPE_KEY_PARAMETER"], STRIPE_READ_SECONDS)
)


@logger.inject_lambda_context(clear_state=True)
def handler(event: dict[str, Any], _context: LambdaContext) -> None:
    message = event["detail"]
    logger.append_keys(event_id=message["id"], customer=message["customer_id"])
    for invoice_id in payments.late_invoices(message["after"]["subscription"]["id"]):
        payment = payments.pay(invoice_id, message["id"])
        logger.info(
            "Tried the new card", extra={"invoice_id": invoice_id, "outcome": payment.value}
        )
        if payment is Payment.DECLINED:
            break
