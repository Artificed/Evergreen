from typing import TYPE_CHECKING, Any, cast

import boto3
import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from botocore.stub import ANY, Stubber

from evergreen.adapters.bedrock import MODELS, PATIENT, BedrockModel, ModelSettings
from evergreen.assistant.conversation import ModelError, ToolCall, Usage, customer_says
from evergreen.assistant.tools import TOOLS

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient

SETTINGS = ModelSettings("example.model-v1:0", 0.15, 0.60, {"temperature": 0.0}, {"effort": "low"})
ASKED = [customer_says("When do I pay?")]


def response(*content: dict[str, Any], stopped: str = "end_turn") -> dict[str, Any]:
    return {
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


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (
            ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse"),
            "ThrottlingException",
        ),
        (ReadTimeoutError(endpoint_url="https://bedrock.example"), "ReadTimeoutError"),
        (response(stopped="malformed_model_output") | {"output": {}}, "malformed_model_output"),
    ],
)
def test_a_model_that_breaks_down_names_the_reason(
    answer: dict[str, Any] | Exception, reason: str
) -> None:
    model = BedrockModel(cast("BedrockRuntimeClient", BrokenClient(answer)), SETTINGS)
    with pytest.raises(ModelError) as failed:
        model.reply("Be kind.", ASKED, TOOLS)
    assert failed.value.reason == reason


def test_a_model_is_not_waited_for_longer_than_the_queue_waits() -> None:
    settings = cast("Any", PATIENT)
    assert settings.read_timeout * settings.retries["total_max_attempts"] <= 25


@pytest.mark.parametrize("name", MODELS)
def test_every_model_has_a_price(name: str) -> None:
    assert 0 < MODELS[name].micro_dollars(1, 1) <= 6
