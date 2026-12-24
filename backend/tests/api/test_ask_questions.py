import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from api_tools import Answer, new_key
from lambda_tools import take
from saved_questions import ask_and_answer, ask_for_a_refund, new_question, question_table
from shop import GUEST, QUESTIONS, Shop, refused
from tables import TABLE

from evergreen.domain.demo import day_of
from evergreen.domain.questions import (
    DAILY_BUDGET_MICRO_DOLLARS,
    MAX_QUESTION_LENGTH,
    MAX_QUESTIONS,
)

MINUTE = timedelta(minutes=1)


def ask(shop: Shop, text: str = "When do I pay?", key: str | None = None) -> Answer:
    return shop.post(QUESTIONS, {"text": text}, key)


def queued() -> list[dict[str, str]]:
    return [json.loads(message["Body"]) for message in take(os.environ["QUESTIONS_URL"])]


def use_up(partition: str, sort: str, **counts: int) -> None:
    numbers = {name: {"N": str(count)} for name, count in counts.items()}
    row: Any = {"pk": {"S": partition}, "sk": {"S": sort}, **numbers}
    boto3.client("dynamodb").put_item(TableName=TABLE, Item=row)


def test_a_question_goes_to_the_queue_and_waits(shop: Shop) -> None:
    answer = ask(shop, "  When do I pay?\u200b ")

    assert answer.status == 202
    assert (answer.body["text"], answer.body["state"]) == ("When do I pay?", "waiting")
    assert queued() == [{"customer_id": "demo-1", "question_id": answer.body["id"]}]
    page = shop.api.call("GET", QUESTIONS, claims=GUEST).body
    assert page == {"items": [answer.body], "left": MAX_QUESTIONS - 1}


def test_the_same_key_asks_only_once(shop: Shop) -> None:
    key = new_key()

    first, second = ask(shop, key=key), ask(shop, key=key)

    assert first.body == second.body
    assert len(queued()) == len(shop.questions) == 1


@pytest.mark.parametrize("text", ["", "   ", "\u200b", "a" * (MAX_QUESTION_LENGTH + 1)])
def test_a_question_needs_some_text_but_not_too_much(shop: Shop, text: str) -> None:
    assert refused(ask(shop, text)) == (422, "invalid-request")
    assert shop.questions == queued() == []


def test_the_next_question_waits_for_the_answer(shop: Shop) -> None:
    ask(shop)

    assert refused(ask(shop, "And how much?")) == (409, "question-waiting")
    assert len(queued()) == len(shop.questions) == 1


@pytest.mark.parametrize("asked", [MAX_QUESTIONS, MAX_QUESTIONS + 5])
def test_a_demo_account_has_a_few_questions(shop: Shop, asked: int) -> None:
    use_up("CUSTOMER#demo-1", "NOW#ASSISTANT", asked=asked)

    assert refused(ask(shop)) == (429, "question-limit")
    assert shop.api.call("GET", QUESTIONS, claims=GUEST).body == {"items": [], "left": 0}


def test_a_question_without_budget_left_can_still_go_to_a_person(shop: Shop) -> None:
    today = day_of(datetime.now(UTC))
    use_up(f"LIMIT#ASSISTANT#{today}", "EVERYONE", used=DAILY_BUDGET_MICRO_DOLLARS)

    answer = ask(shop)

    assert (answer.status, answer.body["state"]) == (202, "no_budget")
    assert queued() == []
    sent = shop.post(f"{QUESTIONS}/{answer.body['id']}/person")
    assert sent.body["person"]["answer"] is None
    assert ask(shop, "And how much?").status == 202


def test_a_question_that_waits_too_long_has_failed(shop: Shop) -> None:
    now = datetime.now(UTC)
    question_table().ask(shop.customer, new_question(now - MINUTE))
    assert [each["state"] for each in shop.questions] == ["failed"]

    ask(shop)
    assert [each["state"] for each in shop.questions] == ["waiting", "failed"]


def test_an_answer_shows_the_change_that_it_suggests(shop: Shop) -> None:
    suggestion = {"plan": "team", "seats": 10}
    question = new_question(datetime.now(UTC))
    ask_and_answer(shop.customer, question, suggestion=suggestion, facts="Today is a good day.")

    [shown] = shop.questions

    assert (shown["state"], shown["answer"]) == ("answered", "On 12 January.")
    assert shown["suggestion"] == suggestion
    assert "Today is a good day." not in str(shown)


def test_a_question_that_still_waits_does_not_go_to_a_person(shop: Shop) -> None:
    question_id = ask(shop).body["id"]

    assert refused(shop.post(f"{QUESTIONS}/{question_id}/person")) == (409, "question-waiting")
    assert refused(shop.post(f"{QUESTIONS}/unknown/person")) == (404, "question-not-found")
    assert [each["person"] for each in shop.questions] == [None]


def test_a_question_about_a_refund_is_already_with_a_person(shop: Shop) -> None:
    question = ask_for_a_refund(shop.customer, datetime.now(UTC))

    sent = shop.post(f"{QUESTIONS}/{question.id}/person")

    assert (sent.status, sent.body["person"]) == (200, None)
    assert [each["refund"]["state"] for each in shop.questions] == ["waiting"]
