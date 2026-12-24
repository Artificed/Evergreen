import os
from dataclasses import replace
from time import sleep
from typing import Any

import boto3
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.comparison_table import ComparisonTable
from evergreen.adapters.stripe_billing import StripeBilling
from evergreen.adapters.stripe_client import client_from_parameter
from evergreen.adapters.stripe_demo import Subscribers
from evergreen.clock import now
from evergreen.domain.reconciliation import Difference, Report, report_record
from evergreen.entry import entry
from evergreen.log import logger
from evergreen.reconciler.compare import Comparison, Suspect

MAX_ROUNDS = 3
PAUSE_SECONDS = 90
STRIPE_READ_SECONDS = 10

parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))
stripe_client = client_from_parameter(
    parameters, os.environ["STRIPE_KEY_PARAMETER"], STRIPE_READ_SECONDS
)
table = ComparisonTable(boto3.client("dynamodb", config=FAIL_FAST), os.environ["TABLE_NAME"])
comparison = Comparison(
    billing=StripeBilling(stripe_client),
    subscribers=Subscribers(stripe_client, os.environ["ENVIRONMENT"]),
    table=table,
    clock=now,
)


def check_customer(suspect: Suspect) -> Suspect | Difference | None:
    customer = {"customer_id": suspect.customer_id}
    try:
        found = comparison.check(suspect)
    except Exception:
        logger.warning("Could not compare a customer", exc_info=True, extra=customer)
        return replace(suspect, failed=True)
    if isinstance(found, Difference):
        logger.warning("Corrected a customer", extra=customer | {"fields": found.fields})
    return found


def compare() -> Report:
    started_at, suspects = comparison.clock(), comparison.all_customers()
    compared, differences = len(suspects), []
    for number in range(MAX_ROUNDS):
        if number and suspects:
            sleep(PAUSE_SECONDS)
        found = list(map(check_customer, suspects))
        differences += [each for each in found if isinstance(each, Difference)]
        suspects = [each for each in found if isinstance(each, Suspect)]
    failed = tuple(each.customer_id for each in suspects if each.failed)
    return Report(started_at, comparison.clock(), compared, tuple(differences), failed)


@entry()
def handler(_event: object, _context: LambdaContext) -> dict[str, Any]:
    report = compare()
    table.note(report)
    logger.info(
        "Compared with Stripe",
        extra={
            "compared": report.compared,
            "differences": len(report.differences),
            "failed": len(report.failed),
        },
    )
    return report_record(report)
