import os
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import boto3
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.canary_table import CanaryTable
from evergreen.adapters.signed_events import SignedEvents
from evergreen.adapters.site import Site
from evergreen.adapters.stripe_api import API_VERSION
from evergreen.canary.check import Canary
from evergreen.entry import entry
from evergreen.log import logger

SECRET_MAX_AGE_SECONDS = 300

parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))


def signing_secret() -> str:
    name = os.environ["STRIPE_WEBHOOK_SECRET_PARAMETER"]
    return str(parameters.get(name, max_age=SECRET_MAX_AGE_SECONDS, decrypt=True))


def now() -> datetime:
    return datetime.now(UTC)


canary = Canary(
    site=Site(os.environ["SITE_URL"]),
    events=SignedEvents(os.environ["WEBHOOK_URL"], signing_secret),
    accounts=CanaryTable(boto3.client("dynamodb", config=FAIL_FAST), os.environ["TABLE_NAME"]),
    clock=now,
    api_version=API_VERSION,
    stripe_is_connected=os.environ["STRIPE_IS_CONNECTED"] == "true",
)


@entry()
def handler(_event: object, _context: LambdaContext) -> dict[str, Any]:
    checked = canary.check()
    logger.info(
        "Everything works for a visitor",
        extra={"customer_id": checked.customer_id, "seconds": round(checked.seconds, 3)},
    )
    return asdict(checked)
