from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid7

from evergreen.adapters.model_budget import ModelBudget
from evergreen.adapters.question_table import QuestionTable
from evergreen.adapters.sqs import QuestionQueue
from evergreen.clock import Clock
from evergreen.domain.changes import OldVersionError, OwnEvent
from evergreen.domain.customers import Customer
from evergreen.domain.plan_changes import Refusal, RefusedError
from evergreen.domain.questions import Question, QuestionState
from evergreen.domain.records import Record, read_question
from evergreen.domain.refunds import Refund, RefundState
from evergreen.own_events import SaveOutcome, save_own_event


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

    def decide(
        self, customer: Customer, invoice_id: str, *, approved: bool, note: str | None = None
    ) -> Refund:
        refund = self.store.refund(customer.id, invoice_id)
        if refund is None:
            raise RefusedError(Refusal.REFUND_NOT_FOUND)
        if refund.state is not RefundState.WAITING:
            raise RefusedError(Refusal.REFUND_DECIDED)
        now = self.clock()
        if approved and self.store.about(customer, now).money_left < 0:
            raise RefusedError(Refusal.REFUND_TOO_MUCH)
        time = customer.state.time(now)
        state = RefundState.APPROVED if approved else RefundState.REJECTED
        decided = replace(refund, state=state, decided_at=time, note=note)
        event = OwnEvent(f"refund.{state}", invoice_id, time)
        try:
            together = self.store.with_decision(customer, decided)
            saved = save_own_event(customer.id, lambda *_: event, together, self.clock)
        except OldVersionError as error:
            raise RefusedError(Refusal.REFUND_DECIDED) from error
        if saved.outcome is not SaveOutcome.SAVED:
            raise RefusedError(Refusal.REFUND_DECIDED)
        return decided
