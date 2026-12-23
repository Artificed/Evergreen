from datetime import UTC, datetime, timedelta

import pytest

from evergreen.domain.questions import Question, QuestionState, visible

ASKED_AT = datetime(2027, 1, 12, 9, tzinfo=UTC)
WAITING = Question("question-1", "When do I pay?", ASKED_AT)


def after(seconds: int) -> datetime:
    return ASKED_AT + timedelta(seconds=seconds)


def test_a_question_waits_for_a_minute() -> None:
    assert WAITING.state_at(after(59)) is QuestionState.WAITING
    assert WAITING.state_at(after(60)) is QuestionState.FAILED


def test_an_answered_question_stays_answered() -> None:
    answered = Question("question-1", "?", ASKED_AT, QuestionState.ANSWERED, "On 12 January.")
    assert answered.state_at(after(3600)) is QuestionState.ANSWERED


def test_nobody_starts_to_answer_an_old_question() -> None:
    assert WAITING.can_wait(after(29))
    assert not WAITING.can_wait(after(30))


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("  When do I pay?\n", "When do I pay?"),
        ("one line\nand another", "one line\nand another"),
        ("Hel\u200blo\u202e there\x00", "Hello there"),
        ("\U000e0049\U000e0067\ufeff", ""),
        ("¿Cuándo pago? 你好 👋", "¿Cuándo pago? 你好 👋"),
    ],
)
def test_a_question_only_keeps_what_a_person_can_see(text: str, shown: str) -> None:
    assert visible(text) == shown
