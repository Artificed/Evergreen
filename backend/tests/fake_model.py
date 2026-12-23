from collections.abc import Mapping, Sequence
from copy import deepcopy
from itertools import count

from evergreen.assistant.conversation import (
    Message,
    ModelError,
    Reply,
    ToolCall,
    Usage,
    assistant_says,
)
from evergreen.assistant.tools import Tool

ONE_CALL = Usage(calls=1, input_tokens=1_000, output_tokens=100, micro_dollars=210)


def says(text: str, *, complete: bool = True) -> Reply:
    return Reply(assistant_says(text), text, usage=ONE_CALL, complete=complete)


def uses(*tools: tuple[str, Mapping[str, object]]) -> Reply:
    calls = tuple(
        ToolCall(f"call-{number}", name, arguments)
        for number, (name, arguments) in enumerate(tools, start=1)
    )
    content = [
        {"toolUse": {"toolUseId": call.id, "name": call.name, "input": call.arguments}}
        for call in calls
    ]
    return Reply({"role": "assistant", "content": content}, "", calls, ONE_CALL)


class FakeModel:
    def __init__(self, *replies: Reply | ModelError) -> None:
        self._replies = list(replies)
        self.asked: list[list[Message]] = []

    def reply(self, _system: str, messages: Sequence[Message], _tools: Sequence[Tool]) -> Reply:
        self.asked.append(deepcopy(list(messages)))
        reply = self._replies.pop(0)
        if isinstance(reply, ModelError):
            raise reply
        return reply

    def told(self, number: int = -1) -> str:
        content = self.asked[number][-1]["content"]
        return "\n".join(
            part["text"]
            for block in content
            for part in (block.get("toolResult", {}).get("content") or [block])
        )


class Seconds:
    def __init__(self, step: float) -> None:
        self._passed = count(step=step)

    def __call__(self) -> float:
        return next(self._passed)
