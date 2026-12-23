import json
import os
from datetime import UTC, datetime
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.typing import LambdaContext

from evergreen.adapters.attack_check import AttackCheck
from evergreen.adapters.aws import FAIL_FAST
from evergreen.adapters.bedrock import MODELS, PATIENT, BedrockModel
from evergreen.adapters.model_budget import ModelBudget
from evergreen.adapters.question_table import QuestionTable
from evergreen.assistant.respond import Assistant, Result

MODEL = os.environ["MODEL"]
WORTH_LOGGING = (
    "model",
    "prompt_version",
    "calls",
    "input_tokens",
    "output_tokens",
    "micro_dollars",
    "milliseconds",
    "tools",
    "error",
)

logger = Logger()


def now() -> datetime:
    return datetime.now(UTC)


def connect_assistant() -> Assistant:
    dynamodb, table = boto3.client("dynamodb", config=FAIL_FAST), os.environ["TABLE_NAME"]
    return Assistant(
        store=QuestionTable(dynamodb, table),
        attacks=AttackCheck(boto3.client("bedrock-runtime", config=FAIL_FAST)),
        model=BedrockModel(boto3.client("bedrock-runtime", config=PATIENT), MODELS[MODEL]),
        model_name=MODEL,
        budget=ModelBudget(dynamodb, table),
        clock=now,
    )


assistant = connect_assistant()


def facts(result: Result) -> dict[str, Any]:
    details = {name: result.details[name] for name in WORTH_LOGGING if name in result.details}
    return {"ending": result.ending, "rewrites": len(result.details.get("rejected", [])), **details}


@logger.inject_lambda_context(clear_state=True)
def handler(event: dict[str, Any], _context: LambdaContext) -> None:
    for record in event["Records"]:
        message = json.loads(record["body"])
        logger.append_keys(customer=message["customer_id"], question_id=message["question_id"])
        result = assistant.respond(message["customer_id"], message["question_id"])
        logger.info("Handled a question", extra=facts(result))
