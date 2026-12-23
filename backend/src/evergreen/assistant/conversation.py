from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from evergreen.assistant.tools import Result, Tool

type Message = dict[str, Any]


class ModelError(Exception):
    def __init__(self, reason: str, micro_dollars: int = 0) -> None:
        super().__init__(reason)
        self.reason = reason
        self.micro_dollars = micro_dollars


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: object


@dataclass(frozen=True, slots=True)
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    micro_dollars: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.calls + other.calls,
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.micro_dollars + other.micro_dollars,
        )


@dataclass(frozen=True, slots=True)
class Reply:
    message: Message
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = field(default_factory=Usage)
    complete: bool = True


class Model(Protocol):
    def reply(self, system: str, messages: Sequence[Message], tools: Sequence[Tool]) -> Reply: ...


def customer_says(text: str) -> Message:
    return {"role": "user", "content": [{"text": text}]}


def assistant_says(text: str) -> Message:
    return {"role": "assistant", "content": [{"text": text}]}


def tools_say(results: Iterable[tuple[ToolCall, Result]]) -> Message:
    return {
        "role": "user",
        "content": [
            {
                "toolResult": {
                    "toolUseId": call.id,
                    "content": [{"text": result.text}],
                    "status": "success" if result.ok else "error",
                }
            }
            for call, result in results
        ],
    }
