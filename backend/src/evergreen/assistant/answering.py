import re
import time
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field

from evergreen.assistant.conversation import (
    Message,
    Model,
    ModelError,
    Reply,
    Usage,
    assistant_says,
    customer_says,
    tools_say,
)
from evergreen.assistant.prompt import POLICY, SYSTEM, as_question, ask, correct
from evergreen.assistant.tools import TOOLS, Result, Toolbox
from evergreen.domain.answer_check import Known, mistakes
from evergreen.domain.emails import dollars
from evergreen.domain.facts import Account, facts
from evergreen.domain.plan_changes import Choice
from evergreen.domain.questions import Question
from evergreen.domain.refunds import Refund

MOST_MODEL_CALLS = 4
MOST_TOOL_CALLS = 5
MOST_REWRITES = 1
MOST_SECONDS = 25.0

THINKING = re.compile(r"<(thinking|reasoning)>.*?(?:</\1>|\Z)", re.DOTALL | re.IGNORECASE)
WRAPPING = re.compile(r"</?(?:answer|response|result|output)>", re.IGNORECASE)
FORMATTING = re.compile(r"\*\*|__|`|^#+\s*", re.MULTILINE)
LONG_DASH = re.compile(r"\s*\u2014\s*")
SAME_CHARACTER = str.maketrans(
    dict.fromkeys("\u2010\u2011\u2012\u2013\u2212", "-")
    | dict.fromkeys("\u2018\u2019", "'")
    | dict.fromkeys("\u201c\u201d", '"')
)
TOO_MANY = Result("That was the last call. Write the answer now.", ok=False)
CUT_OFF = "It was cut off, because it's too long. Use at most four sentences."


@dataclass(frozen=True, slots=True)
class Outcome:
    text: str | None
    suggestion: Choice | None
    refund: Refund | None
    usage: Usage
    tools: tuple[str, ...] = ()
    rejected: tuple[str, ...] = ()
    error: str | None = None
    facts: str = ""
    messages: tuple[Message, ...] = ()


def is_visible(character: str) -> bool:
    return character == "\n" or unicodedata.category(character) not in {"Cc", "Cf"}


def plain(text: str) -> str:
    normal = unicodedata.normalize("NFKC", LONG_DASH.sub(", ", text)).translate(SAME_CHARACTER)
    visible = "".join(filter(is_visible, normal))
    for pattern in (THINKING, WRAPPING, FORMATTING):
        visible = pattern.sub("", visible)
    return visible.strip()


def about_the_refund(refund: Refund) -> str:
    return (
        f"The refund of {dollars(refund.amount)} for invoice {refund.number} is requested. "
        "A person at Evergreen decides about it, and you'll see the decision here."
    )


@dataclass(slots=True)
class Conversation:
    question: str
    account: Account
    facts: str
    toolbox: Toolbox
    messages: list[Message]
    usage: Usage = field(default_factory=Usage)
    rejected: list[str] = field(default_factory=list)

    def use_tools(self, reply: Reply) -> None:
        results = [
            (
                call,
                self.toolbox.use(call.name, call.arguments)
                if len(self.toolbox.used) < MOST_TOOL_CALLS
                else TOO_MANY,
            )
            for call in reply.tool_calls
        ]
        self.messages.append(tools_say(results))

    def mistakes(self, reply: Reply, text: str) -> list[str]:
        if not reply.complete:
            return [CUT_OFF]
        told = [result.text for _, result in self.toolbox.used]
        known = "\n".join([self.facts, POLICY, *told])
        asked_now = self.toolbox.refund is not None
        return mistakes(text, Known(self.account, self.question, known, asked_now=asked_now))

    def end(self, text: str | None, error: str | None = None) -> Outcome:
        refund = self.toolbox.refund
        if text is None and refund:
            text = about_the_refund(refund)
        return Outcome(
            text,
            self.toolbox.suggestion if text else None,
            refund,
            self.usage,
            tuple(name for name, result in self.toolbox.used if result.ok),
            tuple(self.rejected),
            error,
            self.facts,
            tuple(self.messages),
        )


def earlier_turns(earlier: Iterable[Question]) -> Iterator[Message]:
    for each in earlier:
        if each.answer:
            yield customer_says(as_question(each.text))
            yield assistant_says(each.answer)


def start(question: Question, account: Account, earlier: Iterable[Question]) -> Conversation:
    about_the_account = facts(account)
    asked = customer_says(ask(about_the_account, question.text))
    return Conversation(
        question.text,
        account,
        about_the_account,
        Toolbox(account, question.id),
        [*earlier_turns(earlier), asked],
    )


def answer(
    question: Question,
    account: Account,
    model: Model,
    earlier: Iterable[Question] = (),
    seconds: Callable[[], float] = time.monotonic,
) -> Outcome:
    talk = start(question, account, earlier)
    ends, rewrites = seconds() + MOST_SECONDS, 0
    for _ in range(MOST_MODEL_CALLS):
        if seconds() >= ends:
            return talk.end(None, "out_of_time")
        try:
            reply = model.reply(SYSTEM, talk.messages, TOOLS)
        except ModelError as error:
            return talk.end(None, error.reason)
        talk.usage += reply.usage
        talk.messages.append(reply.message)
        if reply.tool_calls:
            talk.use_tools(reply)
            continue
        text = plain(reply.text)
        wrong = talk.mistakes(reply, text)
        if not wrong:
            return talk.end(text)
        talk.rejected += wrong
        if rewrites == MOST_REWRITES:
            return talk.end(None, "wrong_answer")
        rewrites += 1
        talk.messages.append(customer_says(correct(wrong)))
    return talk.end(None, "too_many_calls")
