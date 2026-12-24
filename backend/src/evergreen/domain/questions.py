import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

MAX_QUESTIONS = 10
MAX_QUESTION_LENGTH = 500
MAX_NOTE_LENGTH = 300
MAX_PERSON_ANSWER_LENGTH = 2_000
EARLIER_QUESTIONS = 3
GIVEN_UP_AFTER = timedelta(seconds=60)
TOO_LATE_TO_START = timedelta(seconds=30)
DAILY_BUDGET_MICRO_DOLLARS = 200_000
MAX_ANSWER_MICRO_DOLLARS = 7_000
ATTACK_CHECK_MICRO_DOLLARS = 80


class QuestionState(StrEnum):
    WAITING = "waiting"
    ANSWERED = "answered"
    BLOCKED = "blocked"
    FAILED = "failed"
    NO_BUDGET = "no_budget"


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    text: str
    asked_at: datetime
    state: QuestionState = QuestionState.WAITING
    answer: str | None = None

    @property
    def given_up_at(self) -> datetime:
        return self.asked_at + GIVEN_UP_AFTER

    def state_at(self, now: datetime) -> QuestionState:
        if self.state is QuestionState.WAITING and now >= self.given_up_at:
            return QuestionState.FAILED
        return self.state

    def can_wait(self, now: datetime) -> bool:
        return now < self.asked_at + TOO_LATE_TO_START


def is_visible(character: str) -> bool:
    return character == "\n" or unicodedata.category(character) not in {"Cc", "Cf", "Cn", "Co"}


def visible(text: str) -> str:
    return "".join(filter(is_visible, text)).strip()
