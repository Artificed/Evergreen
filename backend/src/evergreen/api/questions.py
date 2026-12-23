from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol
from uuid import uuid7

from evergreen.domain.customers import Customer
from evergreen.domain.plan_changes import Refusal, RefusedError
from evergreen.domain.questions import Question, QuestionState
from evergreen.domain.records import Record, read_question
from evergreen.domain.refunds import Refund


class Store(Protocol):
    def ask(self, customer: Customer, question: Question) -> None: ...
    def save_answer(self, customer: Customer, question: Question, details: Record) -> None: ...
    def question(self, customer_id: str, question_id: str) -> Record | None: ...
    def questions(self, customer_id: str) -> list[Record]: ...
    def questions_left(self, customer_id: str) -> int: ...
    def refunds(self, customer_id: str) -> list[Refund]: ...
    def send_to_a_person(self, customer: Customer, question: Question, now: datetime) -> None: ...


class Budget(Protocol):
    def hold(self, asked_at: datetime) -> bool: ...


class Queue(Protocol):
    def send(self, customer_id: str, question_id: str) -> None: ...


@dataclass(frozen=True, slots=True)
class Shown:
    row: Record
    state: QuestionState
    refund: Refund | None = None


def shown(rows: Iterable[Record], refunds: Iterable[Refund], now: datetime) -> list[Shown]:
    asked_for = {refund.question_id: refund for refund in refunds}
    return [Shown(row, read_question(row).state_at(now), asked_for.get(row["id"])) for row in rows]


@dataclass(frozen=True, slots=True)
class Questions:
    store: Store
    budget: Budget
    queue: Queue
    clock: Callable[[], datetime]

    def ask(self, customer: Customer, text: str) -> Shown:
        question = Question(str(uuid7()), text, self.clock())
        self.store.ask(customer, question)
        if self.budget.hold(question.asked_at):
            self.queue.send(customer.id, question.id)
        else:
            failed = replace(question, state=QuestionState.FAILED)
            self.store.save_answer(customer, failed, {"error": "no_money_left"})
        return self.one(customer, question.id)

    def one(self, customer: Customer, question_id: str) -> Shown:
        row = self.store.question(customer.id, question_id)
        if row is None:
            raise RefusedError(Refusal.QUESTION_NOT_FOUND)
        [found] = shown([row], self.store.refunds(customer.id), self.clock())
        return found

    def every(self, customer: Customer) -> tuple[list[Shown], int]:
        rows = self.store.questions(customer.id)
        refunds = self.store.refunds(customer.id)
        return shown(rows, refunds, self.clock()), self.store.questions_left(customer.id)

    def send_to_a_person(self, customer: Customer, question_id: str) -> Shown:
        found = self.one(customer, question_id)
        if found.state is QuestionState.WAITING:
            raise RefusedError(Refusal.QUESTION_WAITING)
        if found.refund:
            return found
        self.store.send_to_a_person(customer, read_question(found.row), self.clock())
        return self.one(customer, question_id)
