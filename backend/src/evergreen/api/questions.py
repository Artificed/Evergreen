from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid7

from evergreen.adapters.model_budget import ModelBudget
from evergreen.adapters.question_table import QuestionTable
from evergreen.adapters.sqs import QuestionQueue
from evergreen.clock import Clock
from evergreen.domain.customers import Customer
from evergreen.domain.questions import Question, QuestionState
from evergreen.domain.records import Record, read_question
from evergreen.domain.refunds import Refund
from evergreen.domain.refusals import Refusal, RefusedError


@dataclass(frozen=True, slots=True)
class QuestionDetails:
    row: Record
    state: QuestionState
    refund: Refund | None = None


def read_details(
    rows: Iterable[Record], refunds: Iterable[Refund], now: datetime
) -> list[QuestionDetails]:
    asked_for = {refund.question_id: refund for refund in refunds}
    return [
        QuestionDetails(row, read_question(row).state_at(now), asked_for.get(row["id"]))
        for row in rows
    ]


@dataclass(frozen=True, slots=True)
class Questions:
    store: QuestionTable
    budget: ModelBudget
    queue: QuestionQueue
    clock: Clock

    def ask(self, customer: Customer, text: str) -> QuestionDetails:
        question = Question(str(uuid7()), text, self.clock())
        self.store.ask(customer, question)
        if self.budget.hold(question.asked_at):
            self.queue.send(customer.id, question.id)
        else:
            refused = replace(question, state=QuestionState.NO_BUDGET)
            self.store.save_answer(customer, refused, {})
        return self.one(customer, question.id)

    def one(self, customer: Customer, question_id: str) -> QuestionDetails:
        row = self.store.question(customer.id, question_id)
        if row is None:
            raise RefusedError(Refusal.QUESTION_NOT_FOUND)
        [found] = read_details([row], self.store.refunds(customer.id), self.clock())
        return found

    def every(self, customer: Customer) -> tuple[list[QuestionDetails], int]:
        rows = self.store.questions(customer.id)
        refunds = self.store.refunds(customer.id)
        return read_details(rows, refunds, self.clock()), self.store.questions_left(customer.id)

    def send_to_a_person(self, customer: Customer, question_id: str) -> QuestionDetails:
        found = self.one(customer, question_id)
        if found.state is QuestionState.WAITING:
            raise RefusedError(Refusal.QUESTION_WAITING)
        if found.refund:
            return found
        self.store.send_to_a_person(customer, read_question(found.row), self.clock())
        return self.one(customer, question_id)

    def answer(self, customer: Customer, question_id: str, text: str) -> QuestionDetails:
        self.one(customer, question_id)
        self.store.answer_as_a_person(customer, question_id, text, self.clock())
        return self.one(customer, question_id)
