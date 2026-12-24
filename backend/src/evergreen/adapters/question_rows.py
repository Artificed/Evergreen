from datetime import datetime

from evergreen.adapters.customer_rows import customer_row
from evergreen.adapters.lists import List, index_keys, question_key
from evergreen.adapters.table_rows import NewRow, RowUpdate, expiry, key, sortable
from evergreen.domain.customers import Customer
from evergreen.domain.questions import MAX_QUESTIONS, Question, QuestionState
from evergreen.domain.records import Record, question_record, refund_record
from evergreen.domain.refunds import Refund, RefundState

QUESTION = "QUESTION"
REFUND = "REFUND"
ASSISTANT = "NOW#ASSISTANT"
CAN_ASK = (
    "(attribute_not_exists(asked) OR asked < :max) AND "
    "(attribute_not_exists(waits_until) OR waits_until <= :now)"
)
STILL_WAITS = "question_state = :waiting AND attribute_not_exists(sent_at)"
CAN_BE_SENT = "attribute_exists(pk) AND attribute_not_exists(sent_at)"
CAN_BE_ANSWERED = "attribute_exists(sent_at) AND attribute_not_exists(person_answered_at)"
UNLIST = "REMOVE listed_in, listed_by"


def count_question(customer: Customer, question: Question) -> RowUpdate:
    expires = expiry(customer.expires_at)
    keep = ", expires_at = :expires_at" if expires else ""
    return RowUpdate(
        key(f"CUSTOMER#{customer.id}", ASSISTANT),
        f"SET waits_until = :until{keep} ADD asked :one",
        CAN_ASK,
        {
            ":one": 1,
            ":max": MAX_QUESTIONS,
            ":now": sortable(question.asked_at),
            ":until": sortable(question.given_up_at),
            **{f":{name}": value for name, value in expires.items()},
        },
    )


def allow_next_question(customer: Customer) -> RowUpdate:
    counter = key(f"CUSTOMER#{customer.id}", ASSISTANT)
    return RowUpdate(counter, "REMOVE waits_until", "attribute_exists(asked)", {})


def question_row(
    customer: Customer, question: Question, only_if: str, details: Record | None = None
) -> NewRow:
    record = question_record(question) | (details or {})
    values = {":waiting": QuestionState.WAITING.value} if only_if == STILL_WAITS else {}
    return customer_row(customer, f"{QUESTION}#{question.id}", record, only_if, values)


def mark_question_failed(customer: Customer, question: Question) -> RowUpdate:
    return RowUpdate(
        question_key(customer.id, question.id),
        "SET question_state = :failed",
        "question_state = :waiting",
        {":failed": QuestionState.FAILED.value, ":waiting": QuestionState.WAITING.value},
    )


def request_index_keys(customer: Customer, question: Question) -> Record:
    return index_keys(List.REQUESTS, sortable(question.asked_at), customer.id, question.id)


def send_to_person(customer: Customer, question: Question, now: datetime) -> RowUpdate:
    places = {f":{name}": value for name, value in request_index_keys(customer, question).items()}
    return RowUpdate(
        question_key(customer.id, question.id),
        "SET sent_at = :now, listed_in = :listed_in, listed_by = :listed_by",
        CAN_BE_SENT,
        {":now": now.isoformat(), **places},
    )


def save_person_answer(customer: Customer, question_id: str, text: str, now: datetime) -> RowUpdate:
    return RowUpdate(
        question_key(customer.id, question_id),
        f"SET person_answer = :text, person_answered_at = :now {UNLIST}",
        CAN_BE_ANSWERED,
        {":text": text, ":now": now.isoformat()},
    )


def remove_from_list(customer: Customer, question_id: str) -> RowUpdate:
    row_key = question_key(customer.id, question_id)
    return RowUpdate(row_key, UNLIST, "attribute_exists(pk)", {})


def refund_row(customer: Customer, refund: Refund, before: RefundState | None) -> NewRow:
    sort, record = f"{REFUND}#{refund.invoice_id}", refund_record(refund)
    if before is None:
        return customer_row(customer, sort, record, "attribute_not_exists(pk)")
    return customer_row(customer, sort, record, "refund_state = :before", {":before": before.value})
