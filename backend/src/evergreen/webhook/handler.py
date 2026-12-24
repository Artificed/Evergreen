import os
from base64 import b64decode
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

import boto3
from aws_lambda_powertools.logging import correlation_paths
from aws_lambda_powertools.utilities.data_classes import APIGatewayProxyEventV2
from aws_lambda_powertools.utilities.parameters import SSMProvider
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.aws import FAIL_FAST, PATIENT
from evergreen.adapters.dynamodb import DynamoEventStore
from evergreen.adapters.sqs import SqsEventQueue
from evergreen.adapters.stripe_api import API_VERSION
from evergreen.adapters.stripe_events import RejectedEventError, read_event
from evergreen.domain.events import HANDLED_EVENTS
from evergreen.entry import entry
from evergreen.log import logger
from evergreen.webhook.receive import EventQueue, EventStore, receive

SECRET_MAX_AGE_SECONDS = 300

parameters = SSMProvider(boto3_client=boto3.client("ssm", config=FAIL_FAST))
store: EventStore = DynamoEventStore(
    boto3.client("dynamodb", config=PATIENT), os.environ["TABLE_NAME"]
)
queue: EventQueue = SqsEventQueue(boto3.client("sqs", config=PATIENT), os.environ["QUEUE_URL"])


def signing_secret() -> str:
    name = os.environ["STRIPE_WEBHOOK_SECRET_PARAMETER"]
    return str(parameters.get(name, max_age=SECRET_MAX_AGE_SECONDS, decrypt=True))


def raw_body(request: APIGatewayProxyEventV2) -> bytes:
    body = request.body or ""
    return b64decode(body) if request.is_base64_encoded else body.encode()


def answer(status: HTTPStatus, message: str) -> dict[str, Any]:
    return {"statusCode": status.value, "body": message}


def handle(request: APIGatewayProxyEventV2) -> dict[str, Any]:
    try:
        event = read_event(
            raw_body(request), request.headers.get("stripe-signature"), signing_secret()
        )
    except RejectedEventError as error:
        logger.warning("Rejected a webhook", extra={"reason": str(error)})
        return answer(HTTPStatus.BAD_REQUEST, str(error))

    logger.append_keys(event_id=event.id, event_type=event.type, stripe_customer=event.customer_id)
    if event.type not in HANDLED_EVENTS:
        logger.warning("Ignored an event that the endpoint should not listen to")
        return answer(HTTPStatus.OK, "Ignored")
    if event.api_version != API_VERSION:
        logger.warning("The event has another API version", extra={"version": event.api_version})

    deliveries = receive(event, store, queue, datetime.now(UTC))
    logger.info("Stored and queued an event", extra={"deliveries": deliveries})
    return answer(HTTPStatus.OK, "Received")


@entry(correlation_paths.API_GATEWAY_HTTP)
def handler(event: dict[str, Any], _context: LambdaContext) -> dict[str, Any]:
    try:
        return handle(APIGatewayProxyEventV2(event))
    except Exception:
        logger.exception("Could not store or queue an event")
        return answer(HTTPStatus.INTERNAL_SERVER_ERROR, "Try again later")
