from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from evergreen.assistant.answering import Outcome, answer
from evergreen.assistant.conversation import Model
from evergreen.assistant.prompt import VERSION
from evergreen.domain.changes import AlreadyDoneError, OldVersionError, OwnEvent
from evergreen.domain.customers import Customer
from evergreen.domain.facts import Account
from evergreen.domain.questions import ATTACK_CHECK_COSTS, Question, QuestionState
from evergreen.domain.records import Record, read_question
from evergreen.domain.refunds import Refund
from evergreen.own_events import Outcome as Saving
from evergreen.own_events import Store as OwnEvents
from evergreen.own_events import save_own_event


class Ending(StrEnum):
    ANSWERED = "answered"
    BLOCKED = "blocked"
    FAILED = "failed"
    GONE = "gone"
    REPEAT = "repeat"
    TOO_LATE = "too_late"


ENDINGS = {
    QuestionState.ANSWERED: Ending.ANSWERED,
    QuestionState.BLOCKED: Ending.BLOCKED,
    QuestionState.FAILED: Ending.FAILED,
}


@dataclass(frozen=True, slots=True)
class Result:
    ending: Ending
    details: Record = field(default_factory=dict)


class Store(Protocol):
    def account(self, customer_id: str, now: datetime) -> Customer | None: ...
    def question(self, customer_id: str, question_id: str) -> Record | None: ...
    def earlier_questions(self, customer_id: str) -> list[Question]: ...
    def about(self, customer: Customer, now: datetime) -> Account: ...
    def save_answer(self, customer: Customer, question: Question, details: Record) -> None: ...
    def close(self, customer: Customer, question: Question) -> bool: ...
    def with_refund(
        self, customer: Customer, question: Question, details: Record, refund: Refund
    ) -> OwnEvents: ...


class Attacks(Protocol):
    def finds_attack(self, text: str) -> bool: ...


class Budget(Protocol):
    def settle(self, asked_at: datetime, spent: int) -> float: ...


def details_of(outcome: Outcome) -> Record:
    suggestion = outcome.suggestion
    return {
        "suggestion": suggestion and {"plan": suggestion.plan.id, "seats": suggestion.seats},
        "facts": outcome.facts,
        "tools": list(outcome.tools),
        "rejected": list(outcome.rejected),
        "error": outcome.error,
        **asdict(outcome.usage),
    }


@dataclass(frozen=True, slots=True)
class Assistant:
    store: Store
    attacks: Attacks
    model: Model
    model_name: str
    budget: Budget
    clock: Callable[[], datetime]

    def respond(self, customer_id: str, question_id: str) -> Result:
        started = self.clock()
        customer = self.store.account(customer_id, started)
        saved = self.store.question(customer_id, question_id)
        if customer is None or saved is None:
            return Result(Ending.GONE)
        question = read_question(saved)
        if question.state is not QuestionState.WAITING:
            return Result(Ending.REPEAT)
        if not question.can_wait(started):
            return self._give_up(customer, question)
        if self.attacks.finds_attack(question.text):
            return self._block(customer, question)
        return self._answer(customer, question, started)

    def _give_up(self, customer: Customer, question: Question) -> Result:
        failed = replace(question, state=QuestionState.FAILED)
        details = {"error": Ending.TOO_LATE.value, "micro_dollars": 0}
        return replace(self._end(customer, failed, details), ending=Ending.TOO_LATE)

    def _block(self, customer: Customer, question: Question) -> Result:
        blocked = replace(question, state=QuestionState.BLOCKED)
        return self._end(customer, blocked, {"micro_dollars": ATTACK_CHECK_COSTS})

    def _answer(self, customer: Customer, question: Question, started: datetime) -> Result:
        account = self.store.about(customer, started)
        earlier = self.store.earlier_questions(customer.id)
        outcome = answer(question, account, self.model, earlier)
        state = QuestionState.ANSWERED if outcome.text else QuestionState.FAILED
        answered = replace(question, state=state, answer=outcome.text)
        details = {
            **details_of(outcome),
            "micro_dollars": outcome.usage.micro_dollars + ATTACK_CHECK_COSTS,
            "milliseconds": round((self.clock() - started).total_seconds() * 1000),
            "model": self.model_name,
            "prompt_version": VERSION,
        }
        return self._end(customer, answered, details, outcome.refund)

    def _end(
        self, customer: Customer, question: Question, details: Record, refund: Refund | None = None
    ) -> Result:
        ending = ENDINGS[question.state]
        try:
            self._save(customer, question, details, refund)
        except AlreadyDoneError, OldVersionError:
            ending = Ending.TOO_LATE
            if not self.store.close(customer, question):
                return Result(ending, details)
        used = self.budget.settle(question.asked_at, details["micro_dollars"])
        return Result(ending, {**details, "budget_used": round(used, 4)})

    def _save(
        self, customer: Customer, question: Question, details: Record, refund: Refund | None
    ) -> None:
        if refund is None:
            self.store.save_answer(customer, question, details)
            return
        requested = OwnEvent("refund.requested", refund.invoice_id, refund.asked_at)
        together = self.store.with_refund(customer, question, details, refund)
        saved = save_own_event(customer.id, lambda *_: requested, together, self.clock)
        if saved.outcome is Saving.REPEAT:
            raise AlreadyDoneError
