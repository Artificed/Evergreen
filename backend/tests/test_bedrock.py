import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import boto3
import pytest
from botocore.exceptions import ClientError, ConnectTimeoutError, ReadTimeoutError
from botocore.stub import ANY, Stubber

from evergreen.adapters.bedrock import (
    LONGEST_REPLY,
    MODELS,
    MOST_TRIES,
    PATIENT,
    BedrockModel,
    ModelSettings,
)
from evergreen.assistant.answering import MOST_MODEL_CALLS
from evergreen.assistant.conversation import ModelError, ToolCall, Usage, customer_says
from evergreen.assistant.tools import TOOLS
from evergreen.domain.questions import ATTACK_CHECK_COSTS, MOST_FOR_ONE_ANSWER

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient

INFRASTRUCTURE = Path(__file__).parents[2] / "infrastructure"
SETTINGS = ModelSettings("example.model-v1:0", 0.15, 0.60, {"temperature": 0.0}, {"effort": "low"})
ASKED = [customer_says("When do I pay?")]


def response(
    *content: dict[str, Any], stopped: str = "end_turn", retries: int = 0
) -> dict[str, Any]:
    return {
        "ResponseMetadata": {"HTTPStatusCode": 200, "RetryAttempts": retries},
        "output": {"message": {"role": "assistant", "content": list(content)}},
        "stopReason": stopped,
        "usage": {"inputTokens": 1_001, "outputTokens": 100, "totalTokens": 1_101},
        "metrics": {"latencyMs": 900},
    }


@pytest.fixture
def client() -> BedrockRuntimeClient:
    return boto3.client("bedrock-runtime", region_name="us-east-1", config=PATIENT)


def test_a_question_goes_to_the_model_with_the_tools(client: BedrockRuntimeClient) -> None:
    said = {"text": "On 12 February 2027."}
    with Stubber(client) as bedrock:
        bedrock.add_response(
            "converse",
            response(said),
            {
                "modelId": "example.model-v1:0",
                "system": [{"text": "Be kind."}],
                "messages": ASKED,
                "toolConfig": ANY,
                "inferenceConfig": {"maxTokens": 1_000, "temperature": 0.0},
                "additionalModelRequestFields": {"effort": "low"},
            },
        )
        reply = BedrockModel(client, SETTINGS).reply("Be kind.", ASKED, TOOLS)
    assert reply.text == "On 12 February 2027."
    assert reply.message == {"role": "assistant", "content": [said]}
    assert reply.usage == Usage(1, 1_001, 100, 211)
    assert reply.complete


def test_the_model_can_ask_for_tools(client: BedrockRuntimeClient) -> None:
    use = {"toolUseId": "call-1", "name": "preview_change", "input": {"plan": "team"}}
    with Stubber(client) as bedrock:
        bedrock.add_response("converse", response({"toolUse": use}, stopped="tool_use"))
        reply = BedrockModel(client, SETTINGS).reply("Be kind.", ASKED, TOOLS)
    assert reply.tool_calls == (ToolCall("call-1", "preview_change", {"plan": "team"}),)
    assert not reply.text


def test_a_reply_that_is_too_long_is_not_complete(client: BedrockRuntimeClient) -> None:
    with Stubber(client) as bedrock:
        bedrock.add_response("converse", response({"text": "On 12"}, stopped="max_tokens"))
        assert not BedrockModel(client, SETTINGS).reply("Be kind.", ASKED, TOOLS).complete


class BrokenClient:
    def __init__(self, answer: dict[str, Any] | Exception) -> None:
        self._answer = answer

    def converse(self, **_: object) -> dict[str, Any]:
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


def broken(answer: dict[str, Any] | Exception) -> BedrockModel:
    return BedrockModel(cast("BedrockRuntimeClient", BrokenClient(answer)), SETTINGS)


@pytest.mark.parametrize(
    ("answer", "reason", "cost"),
    [
        (
            ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse"),
            "ThrottlingException",
            0,
        ),
        (ConnectTimeoutError(endpoint_url="https://bedrock.example"), "ConnectTimeoutError", 0),
        (
            response(stopped="malformed_model_output") | {"output": {}},
            "malformed_model_output",
            211,
        ),
    ],
)
def test_a_model_that_breaks_down_names_the_reason_and_the_cost(
    answer: dict[str, Any] | Exception, reason: str, cost: int
) -> None:
    with pytest.raises(ModelError) as failed:
        broken(answer).reply("Be kind.", ASKED, TOOLS)
    assert (failed.value.reason, failed.value.micro_dollars) == (reason, cost)


def test_a_try_without_an_answer_counts_as_the_most_it_can_cost() -> None:
    second_try = broken(response({"text": "Hello."}, retries=1))
    no_answer = second_try.reply("Be kind.", ASKED, TOOLS).usage.micro_dollars - 211
    longest_reply = SETTINGS.micro_dollars(0, LONGEST_REPLY)
    assert longest_reply < no_answer < 1.5 * longest_reply

    with pytest.raises(ModelError, match="ReadTimeoutError") as failed:
        broken(ReadTimeoutError(endpoint_url="https://bedrock.example")).reply(
            "Be kind.", ASKED, TOOLS
        )
    assert failed.value.micro_dollars == MOST_TRIES * no_answer


def test_the_functions_and_the_test_questions_may_use_the_model_that_they_ask() -> None:
    settings = (INFRASTRUCTURE / "modules" / "evergreen" / "assistant.tf").read_text()
    [chosen] = re.findall(r'assistant_model\s+= "(.+)"', settings)
    arn = f'"arn:aws:bedrock:us-east-1::foundation-model/{MODELS[chosen].id}"'

    assert arn in settings
    assert arn in (INFRASTRUCTURE / "bootstrap" / "evals.tf").read_text()


def test_the_money_that_is_set_aside_covers_the_dearest_answer() -> None:
    dearest_call = MODELS["gpt-oss-120b"].micro_dollars(6_000, LONGEST_REPLY)

    assert MOST_MODEL_CALLS * dearest_call + ATTACK_CHECK_COSTS <= MOST_FOR_ONE_ANSWER


def test_a_model_is_not_waited_for_longer_than_the_queue_waits() -> None:
    settings = cast("Any", PATIENT)
    assert settings.read_timeout * settings.retries["total_max_attempts"] <= 25


@pytest.mark.parametrize("name", MODELS)
def test_every_model_has_a_price(name: str) -> None:
    assert 0 < MODELS[name].micro_dollars(1, 1) <= 6
