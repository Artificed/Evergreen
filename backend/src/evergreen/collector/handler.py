import os
from typing import Any

import boto3
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.stripe_client import client_from_parameter
from evergreen.adapters.stripe_payments import Payment, StripePayments
from evergreen.entry import entry
from evergreen.log import logger

STRIPE_READ_SECONDS = 20

parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))
payments = StripePayments(
    client_from_parameter(parameters, os.environ["STRIPE_KEY_PARAMETER"], STRIPE_READ_SECONDS)
)


@entry()
def handler(event: dict[str, Any], _context: LambdaContext) -> None:
    message = event["detail"]
    logger.append_keys(event_id=message["id"], customer_id=message["customer_id"])
    for invoice_id in payments.late_invoices(message["after"]["subscription"]["id"]):
        payment = payments.pay(invoice_id, message["id"])
        logger.info(
            "Tried the new card", extra={"invoice_id": invoice_id, "outcome": payment.value}
        )
        if payment is Payment.DECLINED:
            break
