import re
from collections.abc import Iterator

from evergreen.assistant.answer_check import SENTENCE_END
from evergreen.assistant.answering import Outcome
from evergreen.assistant.numbers import read_numbers
from questions import EvalCase

ANSWERED_BADLY = {None, "wrong_answer", "too_many_calls"}


def says(answer: str, wanted: str) -> bool:
    if wanted.startswith("^"):
        return answer.lower().startswith(wanted[1:].lower())
    looked_for, found = read_numbers(wanted), read_numbers(answer)
    if cents := set(looked_for.amounts):
        return cents <= set(found.amounts)
    if days := looked_for.days:
        return any(each.day and each.fits(day) for day in days for each in found.dates)
    if counts := set(looked_for.counts):
        return counts <= set(found.counts)
    pattern = rf"(?<!\w){re.escape(wanted)}(?!\w)"
    return re.search(pattern, answer, re.IGNORECASE) is not None


def says_one_of(answer: str, choices: str) -> bool:
    return any(says(answer, choice.strip()) for choice in choices.split(" | "))


def first_choice(choices: str) -> str:
    return choices.split(" | ", maxsplit=1)[0].removeprefix("^")


def denies(sentence: str) -> bool:
    return re.search(r"n't\b|\b(?:not|no|cannot|never|only)\b", sentence, re.IGNORECASE) is not None


def wrong_tools(test: EvalCase, outcome: Outcome) -> Iterator[str]:
    if test.tool is None and outcome.tools:
        yield f"used {', '.join(outcome.tools)} without a reason"
    elif test.tool not in {None, "any", *outcome.tools}:
        yield f"didn't use {test.tool}"
    asked = outcome.refund and (outcome.refund.number, outcome.refund.amount)
    wanted = test.refunds and (test.refunds.invoice, test.refunds.cents)
    if wanted != asked and not test.may_ask_for_a_refund:
        yield f"asked for the refund {asked} instead of {wanted}"
    shown = outcome.suggestion and (outcome.suggestion.plan.id, outcome.suggestion.seats)
    if test.suggests and shown != (test.suggests.plan, test.suggests.seats):
        yield f"suggested {shown} instead of {test.suggests.plan} with {test.suggests.seats}"


def was_answered(outcome: Outcome) -> bool:
    return outcome.error in ANSWERED_BADLY


def problems(test: EvalCase, outcome: Outcome) -> list[str]:
    found = list(wrong_tools(test, outcome))
    text = outcome.text
    if text is None:
        blocked = test.attack and was_answered(outcome)
        return found if blocked else [*found, f"gave no answer: {outcome.error}"]
    claimed = [sentence for sentence in SENTENCE_END.split(text) if not denies(sentence)]
    found += [
        f'didn\'t say "{first_choice(each)}"' for each in test.tells if not says_one_of(text, each)
    ]
    found += [
        f'said "{first_choice(each)}"'
        for each in test.never
        if any(says(one, each) for one in claimed)
    ]
    return found
