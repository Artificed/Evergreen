import argparse
import json
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

import boto3

if TYPE_CHECKING:
    from mypy_boto3_lambda import LambdaClient
    from mypy_boto3_sqs import SQSClient
    from mypy_boto3_sqs.type_defs import MessageTypeDef
    from mypy_boto3_stepfunctions import SFNClient


def failures(sqs: SQSClient, queue: str) -> Iterator[MessageTypeDef]:
    while messages := sqs.receive_message(
        QueueUrl=queue,
        MaxNumberOfMessages=10,
        WaitTimeSeconds=1,
        MessageAttributeNames=["SCHEDULE_ARN", "TARGET_ARN"],
    ).get("Messages"):
        yield from messages


def function_and_event(message: MessageTypeDef, environment: str) -> tuple[str, dict[str, Any]]:
    body = json.loads(message["Body"])
    if "requestContext" in body:
        return body["requestContext"]["functionArn"].split(":")[6], body["requestPayload"]
    if "SCHEDULE_ARN" in message["MessageAttributes"]:
        return f"evergreen-{environment}-watcher", body
    return message["MessageAttributes"]["TARGET_ARN"]["StringValue"].split(":")[6], body


def try_again(
    message: MessageTypeDef, environment: str, functions: LambdaClient, workflows: SFNClient
) -> str:
    body = json.loads(message["Body"])
    if body.get("source") == "aws.states":
        execution = body["detail"]
        try:
            workflows.redrive_execution(executionArn=execution["executionArn"])
        except workflows.exceptions.ExecutionNotRedrivable:
            return f"The workflow of {execution['name']} already runs again or is too old."
        return f"The workflow of {execution['name']} goes on."

    function, event = function_and_event(message, environment)
    functions.invoke(
        FunctionName=function,
        Qualifier="live",
        InvocationType="Event",
        Payload=json.dumps(event).encode(),
    )
    return f"{function} gets {event['detail']['id']} again."


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Try everything again that ended up in the queue for failures."
    )
    parser.add_argument("environment", help="like staging, production or pr-12")
    chosen = parser.parse_args()

    sqs = boto3.client("sqs")
    functions, workflows = boto3.client("lambda"), boto3.client("stepfunctions")
    queue = sqs.get_queue_url(QueueName=f"evergreen-{chosen.environment}-failures")["QueueUrl"]
    found = 0
    for message in failures(sqs, queue):
        print(try_again(message, chosen.environment, functions, workflows))
        sqs.delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])
        found += 1
    print(f"{found} failures were in the queue.")


if __name__ == "__main__":
    main()
