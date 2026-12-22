import os
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.batch import (
    BatchProcessor,
    EventType,
    process_partial_response,
)
from aws_lambda_powertools.utilities.data_classes.sqs_event import SQSRecord
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext
from stripe import RequestsClient, StripeClient

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.billing_table import BillingTable
from evergreen.adapters.stripe_api import connect
from evergreen.adapters.stripe_billing import StripeBilling
from evergreen.processor.process import Billing, Result, Store, process

KEY_MAX_AGE_SECONDS = 300
STRIPE_TIMEOUT_SECONDS = (2, 5)
TIME_FOR_ONE_EVENT_MILLISECONDS = 15_000


class OutOfTimeError(Exception):
    pass


logger = Logger()
batch = BatchProcessor(event_type=EventType.SQS)
parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))


@lru_cache(maxsize=1)
def client_for(key: str) -> StripeClient:
    return connect(key, RequestsClient(timeout=STRIPE_TIMEOUT_SECONDS))


def stripe_client() -> StripeClient:
    name = os.environ["STRIPE_KEY_PARAMETER"]
    return client_for(str(parameters.get(name, max_age=KEY_MAX_AGE_SECONDS, decrypt=True)))


stripe_client()
store: Store = BillingTable(boto3.client("dynamodb", config=FAIL_FAST), os.environ["TABLE_NAME"])
billing: Billing = StripeBilling(stripe_client)


def now() -> datetime:
    return datetime.now(UTC)


def check_time(context: LambdaContext) -> None:
    if context.get_remaining_time_in_millis() < TIME_FOR_ONE_EVENT_MILLISECONDS:
        raise OutOfTimeError


def facts(result: Result) -> dict[str, Any]:
    if result.change is None:
        return {"outcome": result.outcome}
    change = result.change
    return {
        "outcome": result.outcome,
        "customer": change.customer.id,
        "version": change.version,
        "changed": change.changed,
        "seconds": round((change.saved_at - change.event.received_at).total_seconds(), 3),
    }


def handle(record: SQSRecord, lambda_context: LambdaContext) -> None:
    message = record.json_body
    with logger.append_context_keys(event_id=message["event_id"], event_type=message["type"]):
        try:
            check_time(lambda_context)
            result = process(message["event_id"], store, billing, now)
        except Exception:
            logger.exception("Could not apply an event")
            raise
        logger.info("Handled an event", extra=facts(result))


@logger.inject_lambda_context(clear_state=True)
def handler(event: dict[str, Any], context: LambdaContext) -> Any:  # noqa: ANN401
    return process_partial_response(
        event=event,
        record_handler=handle,
        processor=batch,
        context=context,
    )
