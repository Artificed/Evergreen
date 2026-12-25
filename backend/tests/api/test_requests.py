from datetime import UTC, datetime, timedelta
from functools import partial
from http import HTTPStatus
from typing import Any

import pytest
from api_tools import Answer, Call, claims_of, new_key
from fake_stripe import Asked
from saved_customers import make_customer
from saved_questions import ask_and_answer, ask_for_a_refund, new_question, question_table
from shop import GUEST, QUESTIONS, Shop, refused
from tables import Table

from evergreen.adapters.question_table import QuestionTable
from evergreen.api.auth import Role
from evergreen.domain.plans import PRO, TEAM
from evergreen.domain.refunds import RefundState

REQUESTS = "/v1/admin/requests"
REFUND = "refunds/in_1/decision"
OPERATOR = claims_of("ada", Role.OPERATOR)


def requests(shop: Shop, claims: dict[str, str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = shop.api.call("GET", REQUESTS, claims=claims).body["items"]
    return items


def operate(shop: Shop, path: str, body: dict[str, Any], customer: str = "demo-1") -> Answer:
    address = f"/v1/admin/customers/{customer}/{path}"
    return shop.api.call("POST", address, body=body, claims=OPERATOR)


def test_a_person_answers_what_the_assistant_could_not(shop: Shop) -> None:
    question = new_question(datetime.now(UTC))
    ask_and_answer(shop.customer, question, facts="Today is a good day.")
    path = f"questions/{question.id}/answer"
    assert requests(shop, OPERATOR) == []

    sent = shop.post(f"{QUESTIONS}/{question.id}/person").body
    [request] = requests(shop, OPERATOR)
    assert (request["customer_id"], request["facts"]) == ("demo-1", "Today is a good day.")
    assert request["question"] == sent
    assert requests(shop, GUEST) == [request]

    answer = operate(shop, path, {"text": " It's fixed. "})
    assert answer.body["person"]["answer"] == "It's fixed."
    assert shop.questions == [answer.body]
    assert requests(shop, OPERATOR) == requests(shop, GUEST) == []
    assert refused(operate(shop, path, {"text": "Hello."})) == (409, "question-answered")


def test_visitors_can_answer_their_own_question(shop: Shop) -> None:
    question = new_question(datetime.now(UTC))
    ask_and_answer(shop.customer, question)
    path = f"/v1/demo/questions/{question.id}/answer"
    shop.post(f"{QUESTIONS}/{question.id}/person")

    answer = shop.post(path, {"text": " It's fixed. "})

    assert answer.body["person"]["answer"] == "It's fixed."
    assert shop.questions == [answer.body]
    assert requests(shop, OPERATOR) == []
    assert refused(shop.post(path, {"text": "Hello."})) == (409, "question-answered")


def test_an_operator_decides_about_a_refund(shop: Shop) -> None:
    question = ask_for_a_refund(shop.customer, datetime.now(UTC))
    [request] = requests(shop, OPERATOR)
    assert request["question"]["refund"]["state"] == "waiting"
    assert request["question"]["refund"]["amount"] == 1000

    decided = operate(shop, REFUND, {"approved": False, "note": "The 14 days are over."})

    assert (decided.status, decided.body["state"]) == (200, "rejected")
    assert decided.body["note"] == "The 14 days are over."
    assert requests(shop, OPERATOR) == []
    [shown] = shop.questions
    assert (shown["id"], shown["refund"]) == (question.id, decided.body)
    assert refused(operate(shop, REFUND, {"approved": True})) == (409, "refund-decided")
    assert [entry["event"]["type"] for entry in Table().outbox] == [
        "refund.requested",
        "refund.rejected",
    ]


def test_visitors_can_decide_about_their_own_refund(shop: Shop) -> None:
    shop.pay_for(PRO)
    ask_for_a_refund(shop.customer, datetime.now(UTC))
    path, key = "/v1/demo/refunds/in_1/decision", new_key()

    with_a_note = shop.post(path, {"approved": True, "note": "Pay out $500."})
    assert refused(with_a_note) == (422, "invalid-request")
    decided = shop.post(path, {"approved": True}, key)
    assert shop.post(path, {"approved": True}, key).body == decided.body

    assert decided.body["state"] == "approved"
    assert refused(shop.post(path, {"approved": False})) == (409, "refund-decided")
    assert refused(shop.post("/v1/demo/refunds/in_2/decision", {"approved": True})) == (
        404,
        "refund-not-found",
    )


def test_money_that_became_credit_is_not_given_back_too(shop: Shop) -> None:
    shop.pay_for(TEAM, 5)
    ask_for_a_refund(shop.customer, datetime.now(UTC), amount=3000)
    assert shop.change(shop.preview("pro")).status == HTTPStatus.OK

    for decide in (
        partial(shop.post, "/v1/demo/refunds/in_1/decision"),
        partial(operate, shop, REFUND),
    ):
        assert refused(decide({"approved": True})) == (409, "refund-too-much")
    assert requests(shop, OPERATOR)

    assert operate(shop, REFUND, {"approved": False}).body["state"] == "rejected"


def test_no_refund_is_decided_while_the_plan_changes(shop: Shop) -> None:
    shop.pay_for(TEAM, 5)
    ask_for_a_refund(shop.customer, datetime.now(UTC), amount=3000)
    preview, meanwhile = shop.preview("pro"), list[Answer]()

    def approve(asked: Asked) -> None:
        if asked.path == "subscriptions/sub_1":
            body, path = {"approved": True}, "/v1/demo/refunds/in_1/decision"
            meanwhile.extend(shop.api.together(Call("POST", path, body, GUEST)))

    shop.stripe.before = approve

    assert shop.change(preview).status == HTTPStatus.OK
    assert [refused(each) for each in meanwhile] == [(409, "change-in-progress")]


def test_an_invoice_that_stripe_does_not_know_is_not_refunded(shop: Shop) -> None:
    ask_for_a_refund(shop.customer, datetime.now(UTC))
    assert refused(operate(shop, REFUND, {"approved": True})) == (409, "refund-too-much")


@pytest.mark.parametrize("approved", [True, False])
def test_only_the_first_of_two_decisions_counts(shop: Shop, *, approved: bool) -> None:
    shop.pay_for(PRO)
    ask_for_a_refund(shop.customer, datetime.now(UTC))
    waiting = question_table().refunds("demo-1")
    shop.post("/v1/demo/refunds/in_1/decision", {"approved": True})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(QuestionTable, "refunds", lambda *_: waiting)
        late = operate(shop, REFUND, {"approved": approved})

    assert refused(late) == (409, "refund-decided")
    refund = question_table().refund("demo-1", "in_1")
    assert refund
    assert refund.state is RefundState.APPROVED


def test_an_operator_sees_every_page_of_the_requests(shop: Shop) -> None:
    now = datetime.now(UTC)
    asked = [ask_for_a_refund(shop.customer, now - timedelta(hours=1))]
    for number in (2, 3):
        customer = make_customer(number, now + timedelta(days=1))
        shop.api.table.register(customer, now)
        asked.append(ask_for_a_refund(customer, now + timedelta(minutes=number)))

    pages, query = [], "limit=2"
    while query:
        page = shop.api.call("GET", REQUESTS, claims=OPERATOR, query=query)
        assert page.status == HTTPStatus.OK
        pages.append([item["question"]["id"] for item in page.body["items"]])
        cursor = page.body["next_cursor"]
        query = f"limit=2&cursor={cursor}" if cursor else ""

    newest_first = [question.id for question in reversed(asked)]
    assert pages == [newest_first[:2], newest_first[2:]]


def test_an_operator_needs_an_existing_customer(shop: Shop) -> None:
    answer = "questions/unknown/answer"

    assert refused(operate(shop, answer, {"text": "Hello."})) == (404, "question-not-found")
    for path, body in ((REFUND, {"approved": True}), (answer, {"text": "Hello."})):
        nobody = operate(shop, path, body, customer="demo-2")
        assert refused(nobody) == (404, "customer-not-found")
