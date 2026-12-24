import json
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ConnectionClosedError, ReadTimeoutError

from evergreen.assistant.conversation import Message, ModelError, Reply, ToolCall, Usage
from evergreen.assistant.tools import Tool

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient
    from mypy_boto3_bedrock_runtime.type_defs import ConverseResponseTypeDef

MAX_REPLY_TOKENS = 1_000
MIN_TOKEN_LENGTH = 3
MAX_TRIES = 2
PATIENT = Config(
    connect_timeout=2,
    read_timeout=12,
    retries={"mode": "standard", "total_max_attempts": MAX_TRIES},
)
ATTACK_SCORE = 0.6
KINDS = ("JAILBREAK", "PROMPT_INJECTION", "PROMPT_LEAKAGE")
CHECKS: Any = {"promptAttack": {"categories": [{"category": kind} for kind in KINDS]}}

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ModelSettings:
    id: str
    input_price: float
    output_price: float
    settings: dict[str, Any] = field(default_factory=dict)
    own_settings: dict[str, Any] = field(default_factory=dict)

    def micro_dollars(self, input_tokens: int, output_tokens: int) -> int:
        return math.ceil(input_tokens * self.input_price + output_tokens * self.output_price)


EXACT = {"temperature": 0.0}
MODELS = {
    "nova-micro": ModelSettings("us.amazon.nova-micro-v1:0", 0.035, 0.14, EXACT),
    "nova-lite": ModelSettings("us.amazon.nova-lite-v1:0", 0.06, 0.24, EXACT),
    "nova-2-lite": ModelSettings("us.amazon.nova-2-lite-v1:0", 0.33, 2.75, EXACT),
    "gpt-oss-20b": ModelSettings(
        "openai.gpt-oss-20b-1:0", 0.07, 0.30, EXACT, {"reasoning_effort": "low"}
    ),
    "gpt-oss-120b": ModelSettings(
        "openai.gpt-oss-120b-1:0", 0.15, 0.60, EXACT, {"reasoning_effort": "low"}
    ),
}


def tool_spec(tool: Tool) -> dict[str, Any]:
    schema = {
        "type": "object",
        "properties": tool.properties,
        "required": list(tool.required),
    }
    return {
        "toolSpec": {
            "name": tool.name,
            "description": tool.description,
            "inputSchema": {"json": schema},
        }
    }


class BedrockModel:
    def __init__(self, client: BedrockRuntimeClient, settings: ModelSettings) -> None:
        self._client = client
        self._settings = settings

    def reply(self, system: str, messages: Sequence[Message], tools: Sequence[Tool]) -> Reply:
        request: Any = {
            "modelId": self._settings.id,
            "system": [{"text": system}],
            "messages": list(messages),
            "toolConfig": {"tools": list(map(tool_spec, tools))},
            "inferenceConfig": {"maxTokens": MAX_REPLY_TOKENS, **self._settings.settings},
            "additionalModelRequestFields": self._settings.own_settings,
        }
        max_tokens = len(json.dumps(request)) // MIN_TOKEN_LENGTH
        no_answer = self._settings.micro_dollars(max_tokens, MAX_REPLY_TOKENS)
        try:
            return self._read(self._client.converse(**request), no_answer)
        except ClientError as error:
            raise ModelError(error.response["Error"]["Code"]) from error
        except (ConnectionClosedError, ReadTimeoutError) as error:
            raise ModelError(type(error).__name__, MAX_TRIES * no_answer) from error
        except BotoCoreError as error:
            raise ModelError(type(error).__name__) from error

    def _read(self, response: ConverseResponseTypeDef, no_answer: int) -> Reply:
        message, tokens = response["output"].get("message"), response["usage"]
        read, written = tokens["inputTokens"], tokens["outputTokens"]
        tried_before = response["ResponseMetadata"]["RetryAttempts"]
        cost = self._settings.micro_dollars(read, written) + tried_before * no_answer
        if message is None:
            raise ModelError(response["stopReason"], cost)
        content = message["content"]
        return Reply(
            message=cast("Message", message),
            text="\n".join(block["text"] for block in content if "text" in block),
            tool_calls=tuple(
                ToolCall(call["toolUseId"], call["name"], call["input"])
                for block in content
                if (call := block.get("toolUse"))
            ),
            usage=Usage(1, read, written, cost),
            complete=response["stopReason"] != "max_tokens",
        )


class AttackCheck:
    def __init__(self, client: BedrockRuntimeClient) -> None:
        self._client = client

    def finds_attack(self, text: str) -> bool:
        try:
            found = self._client.invoke_guardrail_checks(
                messages=[{"role": "user", "content": [{"text": text}]}], checks=CHECKS
            )
        except BotoCoreError, ClientError:
            logger.warning("Went on without the attack check", exc_info=True)
            return False
        scores = [each["severityScore"] for each in found["results"]["promptAttack"]["results"]]
        return max(scores, default=0.0) >= ATTACK_SCORE
