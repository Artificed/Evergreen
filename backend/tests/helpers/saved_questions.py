from dataclasses import replace
from datetime import datetime
from typing import Any
from uuid import uuid7

import boto3
from tables import TABLE

from evergreen.adapters.question_table import QuestionTable
from evergreen.domain.changes import OwnEvent
from evergreen.domain.customers import Customer
from evergreen.domain.questions import Question, QuestionState
from evergreen.domain.refunds import Refund, RefundState
from evergreen.own_events import SaveOutcome, save_own_event


def question_table() -> QuestionTable:
    return QuestionTable(boto3.client("dynamodb"), TABLE)


def new_question(at: datetime, text: str = "When do I pay?") -> Question:
    return Question(str(uuid7()), text, at)


def answered(question: Question, answer: str = "On 12 January.") -> Question:
    return replace(question, state=QuestionState.ANSWERED, answer=answer)


def ask_and_answer(customer: Customer, question: Question, **details: Any) -> None:  # noqa: ANN401
    table = question_table()
    table.ask(customer, question)
    table.save_answer(customer, answered(question), details)


def refund_for(question: Question, invoice_id: str = "in_1", **more: Any) -> Refund:  # noqa: ANN401
    number = f"{invoice_id.upper()}-0001"
    return replace(Refund(invoice_id, number, 1000, "usd", question.asked_at, question.id), **more)


def request_refund(
    customer: Customer, question: Question, invoice_id: str = "in_1", amount: int = 1000
) -> SaveOutcome:
    refund = refund_for(question, invoice_id, amount=amount)
    event = OwnEvent("refund.requested", refund.invoice_id, refund.asked_at)
    together = question_table().with_refund(
        customer, answered(question, "It's requested."), {"facts": "Today is a good day."}, refund
    )
    saved = save_own_event(customer.id, lambda *_: event, together, lambda: question.asked_at)
    return saved.outcome


def ask_for_a_refund(
    customer: Customer, at: datetime, invoice_id: str = "in_1", amount: int = 1000
) -> Question:
    question = new_question(at, "Please give me my money back.")
    question_table().ask(customer, question)
    assert request_refund(customer, question, invoice_id, amount) is SaveOutcome.SAVED
    return question


def decide(customer: Customer, refund: Refund) -> SaveOutcome:
    event = OwnEvent(f"refund.{refund.state}", refund.invoice_id, refund.asked_at)
    together = question_table().with_decision(customer, refund)
    saved = save_own_event(customer.id, lambda *_: event, together, lambda: refund.asked_at)
    return saved.outcome


def approve(customer: Customer, question: Question, invoice_id: str = "in_1") -> Refund:
    refund = refund_for(question, invoice_id, state=RefundState.APPROVED)
    assert decide(customer, refund) is SaveOutcome.SAVED
    return refund
