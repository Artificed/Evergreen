import time
from collections.abc import Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime
from itertools import islice
from typing import TYPE_CHECKING

from evergreen.adapters.batches import read_batch
from evergreen.adapters.billing_table import BillingTable
from evergreen.adapters.change_rows import IS_NEW, NewRow, RowUpdate
from evergreen.adapters.lists import id_in
from evergreen.adapters.question_rows import (
    ASSISTANT,
    QUESTION,
    REFUND,
    STILL_WAITS,
    answered_by_a_person,
    closed,
    counted,
    for_a_person,
    next_one_allowed,
    off_the_list,
    question_row,
    refund_row,
    sent_to_a_person,
)
from evergreen.domain.changes import AlreadyDoneError, Change, OldVersionError, OwnEvent
from evergreen.domain.customers import Customer
from evergreen.domain.facts import Account, about_entry
from evergreen.domain.plan_changes import Refusal, RefusedError
from evergreen.domain.questions import EARLIER_QUESTIONS, MOST_QUESTIONS, Question
from evergreen.domain.records import (
    Record,
    read_invoice,
    read_question,
    read_refund,
    refund_record,
)
from evergreen.domain.refunds import Refund, RefundState

if TYPE_CHECKING:
    from evergreen.adapters.table_rows import Row

MOST_INVOICES = 100
MOST_ENTRIES = 50
MOST_REFUNDS = 100
WHILE_BUSY = (0.05, 0.1, 0.2)


def is_listed(row: Record) -> bool:
    return "listed_in" in row


@dataclass(frozen=True, slots=True)
class SavedTogether:
    table: QuestionTable
    rows: tuple[NewRow | RowUpdate, ...]

    def account(self, customer_id: str, now: datetime) -> Customer | None:
        return self.table.account(customer_id, now)

    def save_own(self, change: Change[OwnEvent]) -> None:
        self.table.save_own(change, *self.rows)


class QuestionTable(BillingTable):
    def ask(self, customer: Customer, question: Question) -> None:
        try:
            self._write(counted(customer, question), question_row(customer, question, IS_NEW))
        except (AlreadyDoneError, OldVersionError) as error:
            left = self.questions_left(customer.id)
            reason = Refusal.QUESTION_WAITING if left else Refusal.QUESTION_LIMIT
            raise RefusedError(reason) from error

    def questions_left(self, customer_id: str) -> int:
        counter = self._get(f"CUSTOMER#{customer_id}", ASSISTANT)
        asked = int(counter["asked"]) if counter else 0
        return max(MOST_QUESTIONS - asked, 0)

    def question(self, customer_id: str, question_id: str) -> Record | None:
        return self._get(f"CUSTOMER#{customer_id}", f"{QUESTION}#{question_id}")

    def questions(self, customer_id: str) -> list[Record]:
        return self.newest(customer_id, QUESTION, MOST_QUESTIONS).items

    def own_requests(self, customer_id: str) -> list[Record]:
        rows = filter(is_listed, self.questions(customer_id))
        return [row | {"customer_id": customer_id} for row in rows]

    def earlier_questions(self, customer_id: str) -> list[Question]:
        saved = map(read_question, self.questions(customer_id))
        return [question for question in saved if question.answer][:EARLIER_QUESTIONS][::-1]

    def refunds(self, customer_id: str) -> list[Refund]:
        return [read_refund(row) for row in self.newest(customer_id, REFUND, MOST_REFUNDS).items]

    def refund(self, customer_id: str, invoice_id: str) -> Refund | None:
        row = self._get(f"CUSTOMER#{customer_id}", f"{REFUND}#{invoice_id}")
        return read_refund(row) if row else None

    def _news(self, customer_id: str) -> Iterator[Record]:
        position = None
        while True:
            page = self.newest(customer_id, "TIMELINE", MOST_ENTRIES, position)
            yield from filter(about_entry, page.items)
            position = page.next_position
            if position is None:
                return

    def about(self, customer: Customer, now: datetime) -> Account:
        invoices = self.newest(customer.id, "INVOICE", MOST_INVOICES).items
        return Account(
            customer=customer,
            time=customer.state.time(now),
            invoices=tuple(map(read_invoice, invoices)),
            entries=tuple(islice(self._news(customer.id), MOST_ENTRIES)),
            refunds=tuple(self.refunds(customer.id)),
        )

    def save_answer(self, customer: Customer, question: Question, details: Record) -> None:
        answered = question_row(customer, question, STILL_WAITS, details)
        for wait in WHILE_BUSY:
            with suppress(OldVersionError):
                self._write(answered, next_one_allowed(customer))
                return
            time.sleep(wait)
        self._write(answered, next_one_allowed(customer))

    def close(self, customer: Customer, question: Question) -> bool:
        try:
            self._write(closed(customer, question))
        except AlreadyDoneError:
            return False
        return True

    def with_refund(
        self, customer: Customer, question: Question, details: Record, refund: Refund
    ) -> SavedTogether:
        asked_for = {"refund": refund_record(refund)}
        record = details | asked_for | for_a_person(customer, question)
        return SavedTogether(
            self,
            (
                question_row(customer, question, STILL_WAITS, record),
                next_one_allowed(customer),
                refund_row(customer, refund, before=None),
            ),
        )

    def with_decision(self, customer: Customer, refund: Refund) -> SavedTogether:
        decided = refund_row(customer, refund, before=RefundState.WAITING)
        return SavedTogether(self, (decided, off_the_list(customer, refund.question_id)))

    def finish_refund(self, customer: Customer, refund: Refund) -> None:
        refunded = replace(refund, state=RefundState.REFUNDED)
        with suppress(AlreadyDoneError):
            self._write(refund_row(customer, refunded, before=RefundState.APPROVED))

    def send_to_a_person(self, customer: Customer, question: Question, now: datetime) -> None:
        with suppress(AlreadyDoneError):
            self._write(sent_to_a_person(customer, question, now))

    def answer_as_a_person(
        self, customer: Customer, question_id: str, text: str, now: datetime
    ) -> None:
        try:
            self._write(answered_by_a_person(customer, question_id, text, now))
        except AlreadyDoneError as error:
            raise RefusedError(Refusal.QUESTION_ANSWERED) from error

    def requests(self, places: Iterable[Row]) -> Iterator[Record]:
        keys = list(places)
        rows = {row["pk"] + row["sk"]: row for row in read_batch(self._client, self._table, keys)}
        for each in keys:
            row = rows.get(each["pk"]["S"] + each["sk"]["S"], {})
            if is_listed(row):
                yield row | {"customer_id": id_in(row)}
