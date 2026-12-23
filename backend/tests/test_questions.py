from datetime import UTC, datetime, timedelta

from evergreen.domain.questions import Question, QuestionState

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
