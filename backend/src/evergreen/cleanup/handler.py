import os
from collections.abc import Iterable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Protocol

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.cognito_users import OldGuests
from evergreen.adapters.stripe_api import KeyNotSavedYetError
from evergreen.adapters.stripe_customers import OldClocks
from evergreen.adapters.stripe_key import saved_key
from evergreen.domain.demo import DEMO_LASTS

SPARE_TIME = timedelta(hours=1)
STRIPE_READ_SECONDS = 10


class Leftovers(Protocol):
    def before(self, moment: datetime) -> Iterable[str]: ...
    def delete(self, leftover: str) -> None: ...


class CleanupError(Exception):
    pass


logger = Logger()
parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))
stripe_client = saved_key(parameters, os.environ["STRIPE_KEY_PARAMETER"], STRIPE_READ_SECONDS)
with suppress(KeyNotSavedYetError):
    stripe_client()

LEFTOVERS: dict[str, Leftovers] = {
    "clocks": OldClocks(stripe_client, os.environ["ENVIRONMENT"]),
    "guests": OldGuests(boto3.client("cognito-idp", config=FAIL_FAST), os.environ["USER_POOL_ID"]),
}


def now() -> datetime:
    return datetime.now(UTC)


def clean(kind: str, leftovers: Leftovers, moment: datetime) -> int:
    deleted = failed = 0
    for leftover in leftovers.before(moment):
        try:
            leftovers.delete(leftover)
            deleted += 1
        except Exception:
            failed += 1
            logger.exception("Could not delete a leftover", extra={"kind": kind, "id": leftover})
    logger.info("Cleaned up", extra={"kind": kind, "deleted": deleted, "failed": failed})
    return failed


@logger.inject_lambda_context(clear_state=True)
def handler(_event: object, _context: LambdaContext) -> None:
    moment = now() - DEMO_LASTS - SPARE_TIME
    failed = 0
    for kind, leftovers in LEFTOVERS.items():
        try:
            failed += clean(kind, leftovers, moment)
        except KeyNotSavedYetError:
            logger.warning("There is no Stripe key yet, so there are no clocks")
        except Exception:
            failed += 1
            logger.exception("Could not list the leftovers", extra={"kind": kind})
    if failed:
        raise CleanupError("Something is still there, the next run tries again")
