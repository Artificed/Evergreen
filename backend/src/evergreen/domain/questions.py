from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

MOST_QUESTIONS = 20
LONGEST_QUESTION = 500
EARLIER_QUESTIONS = 3
GIVEN_UP_AFTER = timedelta(seconds=60)
TOO_LATE_TO_START = timedelta(seconds=30)


class QuestionState(StrEnum):
    WAITING = "waiting"
    ANSWERED = "answered"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    text: str
    asked_at: datetime
    state: QuestionState = QuestionState.WAITING
    answer: str | None = None

    def state_at(self, now: datetime) -> QuestionState:
        if self.state is QuestionState.WAITING and now >= self.asked_at + GIVEN_UP_AFTER:
            return QuestionState.FAILED
        return self.state

    def can_wait(self, now: datetime) -> bool:
        return now < self.asked_at + TOO_LATE_TO_START
