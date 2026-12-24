import os
from datetime import UTC, datetime
from typing import Any

import boto3
from aws_lambda_powertools.utilities.batch import (
    BatchProcessor,
    EventType,
    process_partial_response,
)
from aws_lambda_powertools.utilities.data_classes.sqs_event import SQSRecord
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext
from botocore.exceptions import BotoCoreError, ClientError

from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.billing_table import BillingTable
from evergreen.adapters.failed_events import FailedEvents
from evergreen.adapters.sqs import SqsEventQueue
from evergreen.adapters.stripe_billing import StripeBilling
from evergreen.adapters.stripe_key import stripe_or_stand_in
from evergreen.domain.events import Failure
from evergreen.domain.experiments import Part
from evergreen.entry import entry
from evergreen.errors import TemporaryError
from evergreen.log import log_failure, logger
from evergreen.processor.process import (
    Billing,
    CrashedOnPurposeError,
    Delivery,
    Result,
    Store,
    process,
)

MOST_TRIES = int(os.environ["MOST_TRIES"])
FIRST_RETRY_SECONDS = 10
TIME_FOR_ONE_EVENT_MILLISECONDS = 15_000


class OutOfTimeError(TemporaryError):
    pass


batch = BatchProcessor(event_type=EventType.SQS, raise_on_entire_batch_failure=False)
parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))
stripe_client = stripe_or_stand_in(os.environ, parameters)
stripe_client()
dynamodb = boto3.client("dynamodb", config=FAIL_FAST)
store: Store = BillingTable(dynamodb, os.environ["TABLE_NAME"])
failures = FailedEvents(dynamodb, os.environ["TABLE_NAME"])
billing: Billing = StripeBilling(stripe_client)
queue = SqsEventQueue(boto3.client("sqs", config=FAIL_FAST), os.environ["QUEUE_URL"])


def now() -> datetime:
    return datetime.now(UTC)


def check_time(context: LambdaContext) -> None:
    if context.get_remaining_time_in_millis() < TIME_FOR_ONE_EVENT_MILLISECONDS:
        raise OutOfTimeError


def facts(result: Result, delivery: Delivery) -> dict[str, Any]:
    if result.change is None:
        return {"outcome": result.outcome}
    change = result.change
    known = {
        "outcome": result.outcome,
        "customer_id": change.customer.id,
        "version": change.version,
        "changed": change.changed,
    }
    if delivery.again:
        return known
    waited = change.saved_at - change.event.received_at
    return {**known, "seconds": round(waited.total_seconds(), 3)}


def hide_for(seconds: int, record: SQSRecord) -> None:
    try:
        queue.hide_for(seconds, record.receipt_handle)
    except BotoCoreError, ClientError:
        logger.warning("Could not shorten the wait of a failed event", exc_info=True)


def note(failure: Failure) -> None:
    try:
        failures.note(failure)
    except BotoCoreError, ClientError:
        logger.warning("Could not note why an event failed", exc_info=True)


def after_failing(record: SQSRecord, tries: int, error: Exception) -> None:
    if tries == 1:
        hide_for(FIRST_RETRY_SECONDS, record)
    elif tries >= MOST_TRIES:
        event_id, group = record.json_body["event_id"], str(record.attributes.message_group_id)
        note(Failure(event_id, group, type(error).__name__, tries, now()))
        hide_for(0, record)


def names(record: SQSRecord) -> dict[str, str]:
    message, group = record.json_body, str(record.attributes.message_group_id)
    event = {"event_id": message["event_id"], "event_type": message["type"]}
    return event | {"stripe_customer": group} if group.startswith("cus_") else event


def read_delivery(record: SQSRecord) -> Delivery:
    part = record.json_body.get("part")
    return Delivery(int(record.attributes.approximate_receive_count), part and Part(**part))


def handle(record: SQSRecord, lambda_context: LambdaContext) -> None:
    message, delivery = record.json_body, read_delivery(record)
    with logger.append_context_keys(**names(record), tries=delivery.tries):
        try:
            check_time(lambda_context)
            result = process(message["event_id"], store, billing, now, delivery)
        except Exception as error:
            if isinstance(error, CrashedOnPurposeError):
                logger.warning("Crashed on purpose")
            else:
                given_up = delivery.tries >= MOST_TRIES
                log_failure("Could not apply an event", error, for_good=given_up, given_up=given_up)
            after_failing(record, delivery.tries, error)
            raise
        logger.info("Handled an event", extra=facts(result, delivery))


@entry()
def handler(event: dict[str, Any], context: LambdaContext) -> Any:  # noqa: ANN401
    return process_partial_response(
        event=event,
        record_handler=handle,
        processor=batch,
        context=context,
    )
