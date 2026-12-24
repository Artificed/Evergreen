from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol
from uuid import uuid7

from evergreen.clock import Clock
from evergreen.domain.changes import OldVersionError, OwnEvent
from evergreen.domain.customers import Customer
from evergreen.domain.facts import Account
from evergreen.domain.plan_changes import Refusal, RefusedError
from evergreen.domain.questions import Question, QuestionState
from evergreen.domain.records import Record, read_question
from evergreen.domain.refunds import Refund, RefundState
from evergreen.own_events import Outcome, save_own_event
from evergreen.own_events import Store as OwnEvents


class Store(Protocol):
    def ask(self, customer: Customer, question: Question) -> None: ...
    def save_answer(self, customer: Customer, question: Question, details: Record) -> None: ...
    def question(self, customer_id: str, question_id: str) -> Record | None: ...
    def questions(self, customer_id: str) -> list[Record]: ...
    def questions_left(self, customer_id: str) -> int: ...
    def about(self, customer: Customer, now: datetime) -> Account: ...
    def refund(self, customer_id: str, invoice_id: str) -> Refund | None: ...
    def refunds(self, customer_id: str) -> list[Refund]: ...
    def with_decision(self, customer: Customer, refund: Refund) -> OwnEvents: ...
    def send_to_a_person(self, customer: Customer, question: Question, now: datetime) -> None: ...
    def answer_as_a_person(
        self, customer: Customer, question_id: str, text: str, now: datetime
    ) -> None: ...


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
    clock: Clock

    def ask(self, customer: Customer, text: str) -> Shown:
        question = Question(str(uuid7()), text, self.clock())
        self.store.ask(customer, question)
        if self.budget.hold(question.asked_at):
            self.queue.send(customer.id, question.id)
        else:
            refused = replace(question, state=QuestionState.NO_BUDGET)
            self.store.save_answer(customer, refused, {})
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

    def answer(self, customer: Customer, question_id: str, text: str) -> Shown:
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
        if saved.outcome is not Outcome.SAVED:
            raise RefusedError(Refusal.REFUND_DECIDED)
        return decided
