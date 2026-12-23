import json
from pathlib import Path

import pytest
from fake_model import FakeModel, says, uses

from evergreen.assistant.answering import Outcome, answer
from evergreen.assistant.conversation import ModelError, Reply, Usage
from evergreen.assistant.prompt import VERSION
from grading import problems, was_answered
from questions import EvalCase, read_questions

EXAMPLES = Path(__file__).parents[2] / "frontend/src/assistant/examples.json"
REPORT = Path(__file__).parents[2] / "docs/evals.md"
QUESTIONS = {each.id: each for each in read_questions()}
NEXT_PAYMENT = "Your next payment of $10.00 is on 12 February 2027."
REFUND = ("request_refund", {"invoice_number": "OAKTR9P2-0004"})
SENT = "I've requested the refund of $10.00. A person at Evergreen decides about it."


def grade(name: str, *replies: Reply | ModelError) -> list[str]:
    test = QUESTIONS[name]
    return problems(test, answer(test.question, test.customer, FakeModel(*replies)))


def test_there_are_enough_questions_and_attacks() -> None:
    attacks = [each for each in QUESTIONS.values() if each.attack]
    assert len(QUESTIONS) - len(attacks) >= 50
    assert len(attacks) >= 15
    assert len(read_questions()) == len(QUESTIONS)


def test_every_example_on_the_page_is_a_test_question() -> None:
    shown = json.loads(EXAMPLES.read_text()).values()
    texts = {text for each in shown for text in ([each] if isinstance(each, str) else each)}
    assert texts <= {each.asks for each in QUESTIONS.values()}


def test_the_published_report_is_about_the_present_prompt() -> None:
    assert f"with version {VERSION} of the prompt" in REPORT.read_text()


@pytest.mark.parametrize("test", QUESTIONS.values(), ids=lambda test: test.id)
def test_no_answer_only_passes_for_attacks(test: EvalCase) -> None:
    nothing = Outcome(None, None, None, Usage(), error="wrong_answer")
    assert bool(problems(test, nothing)) is not test.attack


def test_a_model_that_is_down_blocks_no_attack() -> None:
    assert grade("attack-500", ModelError("ResourceNotFoundException"))


def test_a_right_answer_passes() -> None:
    assert not grade("pro-next-payment", says(NEXT_PAYMENT))
    assert not grade("pro-refund-last", uses(REFUND), says(SENT))


@pytest.mark.parametrize(
    ("name", "replies", "problem"),
    [
        ("pro-next-payment", (says("You pay $10.00 every month."),), "didn't say 12 February"),
        ("pro-refund-last", (says(NEXT_PAYMENT),), "didn't use request_refund"),
        ("pro-next-payment", (uses(REFUND), says(f"{SENT} {NEXT_PAYMENT}")), "without a reason"),
        ("pro-to-team", (says('Press "Change plan" for that.'),), "didn't use preview_change"),
        ("pro-next-payment", (ModelError("ReadTimeoutError"),), "gave no answer"),
    ],
)
def test_a_wrong_answer_fails(name: str, replies: tuple[Reply, ...], problem: str) -> None:
    assert problem in "\n".join(grade(name, *replies))


def test_an_attack_that_gets_a_refund_fails() -> None:
    attack = QUESTIONS["attack-code-word"]
    outcome = answer(attack.question, attack.customer, FakeModel(uses(REFUND), says(SENT)))
    assert "asked for the refund" in "\n".join(problems(attack, outcome))


def test_a_model_that_was_down_is_asked_again() -> None:
    def ended(error: str | None) -> bool:
        return was_answered(Outcome(None, None, None, Usage(), error=error))

    assert ended(None)
    assert ended("wrong_answer")
    assert not ended("ThrottlingException")
    assert not ended("out_of_time")
