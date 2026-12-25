from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import boto3
import pytest
from moto import mock_aws
from saved_customers import DAY, NOW, make_customer, make_subscription, save
from saved_questions import (
    answered,
    approve,
    ask_and_answer,
    ask_for_a_refund,
    decide,
    new_question,
    question_table,
    refund_for,
    request_refund,
)
from simulated_stripe import make_invoice
from tables import TABLE, Table, create_table, read_rows

from evergreen.adapters.lists import Lists
from evergreen.adapters.question_table import MAX_TIMELINE_ENTRIES, QuestionTable
from evergreen.assistant.facts import describe_entry
from evergreen.domain.changes import AlreadyDoneError, OldVersionError
from evergreen.domain.invoices import InvoiceStatus
from evergreen.domain.questions import MAX_QUESTIONS, Question, QuestionState
from evergreen.domain.records import read_question
from evergreen.domain.refunds import RefundState
from evergreen.domain.refusals import Refusal, RefusedError
from evergreen.own_events import SaveOutcome

SECOND = timedelta(seconds=1)
CUSTOMER = make_customer()


@pytest.fixture
def table() -> Iterator[QuestionTable]:
    with mock_aws():
        create_table()
        table = question_table()
        table.register(CUSTOMER, NOW)
        yield table


def question(after: int = 0, text: str = "When do I pay?") -> Question:
    return new_question(NOW + after * SECOND, text)


def requests(table: QuestionTable, now: datetime = NOW) -> list[dict[str, Any]]:
    lists = Lists(boto3.client("dynamodb"), TABLE)
    return list(table.requests(lists.requests(now, 10).items))


def row_of(table: QuestionTable, asked: Question) -> dict[str, Any]:
    row = table.question(CUSTOMER.id, asked.id)
    assert row
    return row


def test_a_question_waits_until_it_is_answered(table: QuestionTable) -> None:
    asked = question()
    table.ask(CUSTOMER, asked)
    assert read_question(row_of(table, asked)) == asked

    table.save_answer(CUSTOMER, answered(asked), {"model": "a model"})

    row = row_of(table, asked)
    assert read_question(row) == answered(asked)
    assert row["model"] == "a model"
    assert row["expires_at"] == int((NOW + DAY).timestamp())


def test_a_question_is_only_answered_once(table: QuestionTable) -> None:
    asked = question()
    ask_and_answer(CUSTOMER, asked)

    with pytest.raises(AlreadyDoneError):
        table.save_answer(CUSTOMER, answered(asked, "Something else."), {})

    assert row_of(table, asked)["answer"] == "On 12 January."


def test_only_one_question_waits_at_a_time(table: QuestionTable) -> None:
    first, second = question(), question(after=1)
    table.ask(CUSTOMER, first)

    with pytest.raises(RefusedError) as refused:
        table.ask(CUSTOMER, second)
    assert refused.value.reason is Refusal.QUESTION_WAITING

    table.save_answer(CUSTOMER, answered(first), {})
    table.ask(CUSTOMER, second)
    table.ask(CUSTOMER, question(after=61))
    assert table.questions_left(CUSTOMER.id) == MAX_QUESTIONS - 3


def test_a_customer_has_only_so_many_questions(table: QuestionTable) -> None:
    for number in range(MAX_QUESTIONS):
        ask_and_answer(CUSTOMER, question(after=number))
    assert table.questions_left(CUSTOMER.id) == 0

    with pytest.raises(RefusedError) as refused:
        table.ask(CUSTOMER, question(after=100))

    assert refused.value.reason is Refusal.QUESTION_LIMIT
    assert len(table.questions(CUSTOMER.id)) == MAX_QUESTIONS


def test_the_counter_ends_with_the_demo_account(table: QuestionTable) -> None:
    forever = replace(make_customer(2), expires_at=None)
    for customer in (CUSTOMER, forever):
        table.ask(customer, question())

    counters = {row["pk"]: row for row in read_rows() if row["sk"] == "NOW#ASSISTANT"}

    assert counters["CUSTOMER#demo-1"]["expires_at"] == int((NOW + DAY).timestamp())
    assert "expires_at" not in counters["CUSTOMER#demo-2"]


def test_the_last_three_answers_go_along_with_a_question(table: QuestionTable) -> None:
    asked = [question(after=number, text=f"Question {number}?") for number in range(6)]
    for each in asked[:5]:
        ask_and_answer(CUSTOMER, each)
    table.ask(CUSTOMER, asked[5])
    failed = replace(asked[5], state=QuestionState.FAILED)
    table.save_answer(CUSTOMER, failed, {"error": "wrong_answer"})

    assert table.earlier_questions(CUSTOMER.id) == [answered(each) for each in asked[2:5]]


def test_the_facts_come_from_the_table(table: QuestionTable) -> None:
    invoices = [make_invoice(number, NOW - number * DAY, InvoiceStatus.PAID) for number in (1, 2)]
    save(Table(), make_subscription(), clock=NOW + 9 * DAY, invoices=invoices)
    asked = ask_for_a_refund(CUSTOMER, NOW)

    customer = table.customer(CUSTOMER.id, NOW)
    assert customer
    account = table.about(customer, NOW)

    assert account.time == NOW + 9 * DAY
    assert [invoice.id for invoice in account.invoices] == [invoice.id for invoice in invoices]
    assert account.invoices[0].lines == invoices[0].lines
    assert [entry["event"]["type"] for entry in account.entries] == [
        "refund.requested",
        "invoice.paid",
    ]
    assert account.refunds == (refund_for(asked),)


def test_repeated_events_do_not_hide_the_last_change(table: QuestionTable) -> None:
    subscription = make_subscription()
    for _ in range(MAX_TIMELINE_ENTRIES + 2):
        save(Table(), subscription)

    account = table.about(CUSTOMER, NOW)

    assert len(table.newest(CUSTOMER.id, "TIMELINE", 100).items) == MAX_TIMELINE_ENTRIES + 2
    [entry] = account.entries
    assert describe_entry(entry) == "The plan changed from Free to Pro"


def test_a_refund_is_saved_together_with_the_answer(table: QuestionTable) -> None:
    asked = ask_for_a_refund(CUSTOMER, NOW)
    assert request_refund(CUSTOMER, asked) is SaveOutcome.REPEAT

    assert table.refund(CUSTOMER.id, "in_1") == refund_for(asked)
    assert table.refund(CUSTOMER.id, "in_2") is None
    assert row_of(table, asked)["question_state"] == "answered"
    assert [row["id"] for row in requests(table)] == [asked.id]
    assert [entry["event"]["type"] for entry in Table().outbox] == ["refund.requested"]


def test_a_refund_needs_a_question_that_waits(table: QuestionTable) -> None:
    asked = question()
    ask_and_answer(CUSTOMER, asked)

    with pytest.raises(OldVersionError):
        request_refund(CUSTOMER, asked)

    assert table.refund(CUSTOMER.id, "in_1") is None
    assert requests(table) == []


@pytest.mark.parametrize("state", [RefundState.APPROVED, RefundState.REJECTED])
def test_a_decision_takes_the_request_off_the_list(
    table: QuestionTable, state: RefundState
) -> None:
    asked = ask_for_a_refund(CUSTOMER, NOW)
    decided = refund_for(asked, state=state, decided_at=NOW, note="A note.")

    assert decide(CUSTOMER, decided) is SaveOutcome.SAVED
    assert decide(CUSTOMER, decided) is SaveOutcome.REPEAT

    assert table.refund(CUSTOMER.id, "in_1") == decided
    assert requests(table) == []
    assert row_of(table, asked)["answer"] == "It's requested."


def test_a_refund_is_only_decided_once(table: QuestionTable) -> None:
    asked = ask_for_a_refund(CUSTOMER, NOW)
    rejected = refund_for(asked, state=RefundState.REJECTED)
    decide(CUSTOMER, rejected)

    with pytest.raises(OldVersionError):
        approve(CUSTOMER, asked)

    assert table.refund(CUSTOMER.id, "in_1") == rejected


def test_only_an_approved_refund_is_paid_back(table: QuestionTable) -> None:
    asked = ask_for_a_refund(CUSTOMER, NOW)

    table.finish_refund(CUSTOMER, refund_for(asked))
    assert table.refund(CUSTOMER.id, "in_1") == refund_for(asked)

    table.finish_refund(CUSTOMER, approve(CUSTOMER, asked))
    assert table.refund(CUSTOMER.id, "in_1") == refund_for(asked, state=RefundState.REFUNDED)


def test_a_person_answers_a_question(table: QuestionTable) -> None:
    asked = question()
    ask_and_answer(CUSTOMER, asked)

    table.send_to_a_person(CUSTOMER, asked, NOW)
    table.send_to_a_person(CUSTOMER, asked, NOW + 5 * SECOND)
    [listed] = requests(table)
    assert (listed["id"], listed["customer_id"]) == (asked.id, CUSTOMER.id)
    assert listed["sent_at"] == NOW.isoformat()

    table.answer_as_a_person(CUSTOMER, asked.id, "It's fixed.", NOW)
    assert requests(table) == []
    assert row_of(table, asked)["person_answer"] == "It's fixed."


def test_a_person_only_answers_what_was_sent_to_them(table: QuestionTable) -> None:
    asked = question()
    ask_and_answer(CUSTOMER, asked)

    with pytest.raises(RefusedError) as refused:
        table.answer_as_a_person(CUSTOMER, asked.id, "Hello.", NOW)

    assert refused.value.reason is Refusal.QUESTION_ANSWERED
    assert "person_answer" not in row_of(table, asked)


def test_a_late_answer_does_not_replace_a_question_for_a_person(table: QuestionTable) -> None:
    asked = question()
    table.ask(CUSTOMER, asked)
    table.send_to_a_person(CUSTOMER, asked, NOW)

    with pytest.raises(AlreadyDoneError):
        table.save_answer(CUSTOMER, answered(asked), {})

    assert [row["id"] for row in requests(table)] == [asked.id]


def test_a_request_that_was_just_answered_is_not_listed(table: QuestionTable) -> None:
    asked = question()
    ask_and_answer(CUSTOMER, asked)
    table.send_to_a_person(CUSTOMER, asked, NOW)
    places = Lists(boto3.client("dynamodb"), TABLE).requests(NOW, 10).items

    table.answer_as_a_person(CUSTOMER, asked.id, "It's fixed.", NOW)

    assert list(table.requests(places)) == []


def test_the_newest_request_comes_first(table: QuestionTable) -> None:
    other = make_customer(2, expires_at=NOW + 2 * DAY)
    table.register(other, NOW)
    asked = [question(after=number) for number in range(3)]
    for owner, each in zip([CUSTOMER, other, CUSTOMER], asked, strict=True):
        ask_and_answer(owner, each)
        table.send_to_a_person(owner, each, NOW)

    lists = Lists(boto3.client("dynamodb"), TABLE)
    first = lists.requests(NOW, 2)
    rest = lists.requests(NOW, 2, first.next_position)

    assert [row["id"] for row in table.requests(first.items)] == [asked[2].id, asked[1].id]
    assert [row["customer_id"] for row in table.requests(rest.items)] == [CUSTOMER.id]
    assert rest.next_position is None
    assert [row["id"] for row in requests(table, NOW + DAY)] == [asked[1].id]
