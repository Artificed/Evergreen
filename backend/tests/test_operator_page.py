from datetime import timedelta
from typing import Any

import boto3
import pytest
from api_tools import Answer, Api, claims_of, new_key
from lambda_tools import take
from saved_customers import DAY, NOW, make_customer, make_subscription, save
from shop import refused
from tables import TABLE

from evergreen.adapters.event_store import FailedEvents
from evergreen.adapters.wait_table import WaitTable
from evergreen.api.auth import Role
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer
from evergreen.domain.events import Failure
from evergreen.domain.invoices import LateInvoice
from evergreen.domain.late_payments import Step, Wait
from evergreen.domain.plans import TEAM
from evergreen.domain.subscriptions import Status

OPERATOR = claims_of("paul", Role.OPERATOR)
CUSTOMERS = "/v1/admin/customers"
DEAD_LETTERS = "/v1/admin/dead-letters"
REDRIVE = f"{DEAD_LETTERS}/redrive"
LATE = make_subscription(
    status=Status.PAST_DUE, plan=TEAM, seats=5, late_invoice=LateInvoice("in_2", NOW)
)


def look(api: Api, path: str, claims: dict[str, str] = OPERATOR, query: str = "") -> Answer:
    return api.call("GET", path, claims=claims, query=query)


def sign_up(api: Api, *numbers: int, **more: Any) -> list[Customer]:  # noqa: ANN401
    customers = [make_customer(number, **more) for number in numbers]
    for number, customer in zip(numbers, customers, strict=True):
        api.table.register(customer, NOW + timedelta(minutes=number))
    return customers


def ids(answer: Answer) -> list[str]:
    assert answer.status == 200, answer.body
    return [item["id"] for item in answer.body["items"]]


def fail(api: Api, event_id: str, group: str, minute: int = 0) -> None:
    api.table.receive([StoredEvent(event_id, "invoice.paid", group, NOW, NOW, "in_1")])
    at = NOW + timedelta(minutes=minute)
    note = Failure(event_id, group, "StripeFailedError", 3, at)
    FailedEvents(boto3.client("dynamodb"), TABLE).note(note)
    boto3.client("sqs").send_message(
        QueueUrl=api.dead,
        MessageBody=event_id,
        MessageGroupId=group,
        MessageDeduplicationId=event_id,
    )


def start_workflow(api: Api, invoice_id: str) -> str:
    arn = api.module.app.state.services.late_payments._arn  # noqa: SLF001
    started = boto3.client("stepfunctions").start_execution(
        stateMachineArn=arn, name=invoice_id, input="{}"
    )
    return started["executionArn"]


def test_an_operator_sees_the_newest_customers_first(api: Api) -> None:
    sign_up(api, 3, 1, 5, 2, 4)

    first = look(api, CUSTOMERS, query="limit=2")
    second = look(api, CUSTOMERS, query=f"limit=2&cursor={first.body['next_cursor']}")
    third = look(api, CUSTOMERS, query=f"limit=2&cursor={second.body['next_cursor']}")

    assert [ids(page) for page in (first, second, third)] == [
        ["demo-5", "demo-4"],
        ["demo-3", "demo-2"],
        ["demo-1"],
    ]
    assert third.body["next_cursor"] is None


def test_the_list_shows_what_every_customer_has(api: Api) -> None:
    free, late = sign_up(api, 1, 2)
    save(api.table, LATE, customer=late)

    with_late, without = look(api, CUSTOMERS).body["items"]

    assert with_late == {
        "id": "demo-2",
        "stripe_id": "cus_2",
        "clock_id": "clock_2",
        "created_at": (NOW + timedelta(minutes=2)).isoformat().replace("+00:00", "Z"),
        "expires_at": (NOW + DAY).isoformat().replace("+00:00", "Z"),
        "plan": "team",
        "status": "past_due",
        "read_only": False,
        "banner": "payment_failed",
    }
    assert (without["id"], without["plan"], without["status"]) == (free.id, "free", None)


def test_the_list_of_customers_can_be_empty(api: Api) -> None:
    sign_up(api, 1, expires_at=NOW - DAY)

    assert look(api, CUSTOMERS).body == {"items": [], "next_cursor": None}


@pytest.mark.parametrize("search", ["demo-2", "cus_2", "clock_2"])
def test_a_customer_is_found_by_each_of_its_ids(api: Api, search: str) -> None:
    sign_up(api, 1, 2, 3)

    assert ids(look(api, CUSTOMERS, query=f"search={search}")) == ["demo-2"]


@pytest.mark.parametrize(
    "search", ["demo-", "demo-9", "cus_1", "clock_1", "demo-1", "%F0%9F%8C%B2"]
)
def test_a_search_can_find_nothing(api: Api, search: str) -> None:
    sign_up(api, 1, expires_at=NOW - DAY)

    assert look(api, CUSTOMERS, query=f"search={search}").body == {
        "items": [],
        "next_cursor": None,
    }


def test_the_details_show_the_account_as_the_customer_sees_it(api: Api) -> None:
    [customer] = sign_up(api, 1)
    save(api.table, make_subscription(), customer=customer)

    details = look(api, f"{CUSTOMERS}/demo-1").body
    seen = look(api, "/v1/me", claims_of("demo-1")).body

    assert details["account"] | {"now": None} == seen | {"now": None}
    assert (details["stripe_id"], details["clock_id"]) == ("cus_1", "clock_1")
    assert details["workflows"] == []


def test_a_running_workflow_shows_what_it_does_next(api: Api) -> None:
    [customer] = sign_up(api, 1)
    save(api.table, LATE, customer=customer)
    waits = WaitTable(boto3.client("dynamodb"), TABLE)
    old, now = (Wait("demo-1", invoice, Step.REMINDER, invoice) for invoice in ("in_1", "in_2"))
    for wait in (old, now):
        waits.save(wait, customer, NOW)
        start_workflow(api, wait.invoice_id)

    waits.finish(old)
    [workflow] = look(api, f"{CUSTOMERS}/demo-1").body["workflows"]

    assert (workflow["invoice_id"], workflow["status"]) == ("in_2", "running")
    assert (workflow["next_step"], workflow["ended_at"]) == ("reminder", None)
    assert workflow["due_at"] == (NOW + 3 * DAY).isoformat().replace("+00:00", "Z")


def test_a_workflow_that_still_waits_for_a_paid_invoice_is_visible(api: Api) -> None:
    [customer] = sign_up(api, 1)
    save(api.table, make_subscription(), customer=customer)
    wait = Wait("demo-1", "in_2", Step.READ_ONLY, "token")
    WaitTable(boto3.client("dynamodb"), TABLE).save(wait, customer, NOW)
    start_workflow(api, "in_2")

    [workflow] = look(api, f"{CUSTOMERS}/demo-1").body["workflows"]

    assert (workflow["next_step"], workflow["due_at"]) == ("read_only", None)


def test_a_workflow_that_broke_is_visible(api: Api) -> None:
    [customer] = sign_up(api, 1)
    save(api.table, LATE, customer=customer)
    boto3.client("stepfunctions").stop_execution(executionArn=start_workflow(api, "in_2"))

    [workflow] = look(api, f"{CUSTOMERS}/demo-1").body["workflows"]

    assert (workflow["status"], workflow["next_step"]) == ("aborted", None)
    assert workflow["ended_at"]


def test_a_late_payment_can_be_too_new_for_a_workflow(api: Api) -> None:
    [customer] = sign_up(api, 1)
    save(api.table, LATE, customer=customer)

    assert look(api, f"{CUSTOMERS}/demo-1").body["workflows"] == []


def test_the_timeline_is_the_one_that_the_customer_sees(api: Api) -> None:
    [customer] = sign_up(api, 1)
    save(api.table, make_subscription(), customer=customer)
    save(api.table, LATE, customer=customer)

    timeline = look(api, f"{CUSTOMERS}/demo-1/timeline", query="limit=1")
    seen = look(api, "/v1/timeline", claims_of("demo-1"), query="limit=1")

    assert timeline.body == seen.body
    assert timeline.body["next_cursor"]


@pytest.mark.parametrize("path", ["demo-1", "demo-2", "cus_3", "demo-1/timeline"])
def test_a_customer_that_is_not_there_is_an_error(api: Api, path: str) -> None:
    sign_up(api, 1, expires_at=NOW - DAY)
    sign_up(api, 3)

    assert refused(look(api, f"{CUSTOMERS}/{path}")) == (404, "customer-not-found")


def test_a_visitor_only_sees_its_own_account(api: Api) -> None:
    sign_up(api, 1, 2, 3)
    visitor = claims_of("demo-2")

    assert ids(look(api, CUSTOMERS, visitor)) == ["demo-2"]
    for search in ("demo-2", "cus_2", "clock_2"):
        assert ids(look(api, CUSTOMERS, visitor, f"search={search}")) == ["demo-2"]
    for search in ("demo-1", "cus_1", "clock_3"):
        assert ids(look(api, CUSTOMERS, visitor, f"search={search}")) == []
    assert look(api, f"{CUSTOMERS}/demo-2", visitor).status == 200
    assert look(api, f"{CUSTOMERS}/demo-2/timeline", visitor).status == 200
    for path in ("demo-1", "demo-1/timeline", "demo-9", "cus_2"):
        assert refused(look(api, f"{CUSTOMERS}/{path}", visitor)) == (404, "customer-not-found")


def test_an_operator_sees_why_events_failed(api: Api) -> None:
    sign_up(api, 1, 2)
    fail(api, "evt_1", "cus_1")
    fail(api, "evt_2", "cus_2", minute=1)
    fail(api, "evt_3", "clock_1", minute=2)
    fail(api, "evt_4", "cus_9", minute=3)

    first = look(api, DEAD_LETTERS, query="limit=3")
    second = look(api, DEAD_LETTERS, query=f"limit=3&cursor={first.body['next_cursor']}")

    assert [ids(first), ids(second)] == [["evt_2", "evt_3", "evt_1"], ["evt_4"]]
    assert [each["customer_id"] for each in first.body["items"]] == ["demo-2", "demo-1", "demo-1"]
    assert second.body["items"] == [
        {
            "id": "evt_4",
            "type": "invoice.paid",
            "customer_id": None,
            "received_at": NOW.isoformat().replace("+00:00", "Z"),
            "failed_at": (NOW + timedelta(minutes=3)).isoformat().replace("+00:00", "Z"),
            "failed_with": "StripeFailedError",
            "tries": 3,
        }
    ]
    assert second.body["queue"] == {"waiting": 4, "last_move": None}


def test_a_visitor_only_sees_its_own_failed_events(api: Api) -> None:
    sign_up(api, 1, 2)
    for minute, group in enumerate(("cus_1", "clock_1", "cus_2", "cus_9", "cus_1")):
        fail(api, f"evt_{minute}", group, minute)
    visitor = claims_of("demo-1")

    first = look(api, DEAD_LETTERS, visitor, "limit=2")
    second = look(api, DEAD_LETTERS, visitor, f"limit=2&cursor={first.body['next_cursor']}")

    assert [ids(first), ids(second)] == [["evt_4", "evt_1"], ["evt_0"]]
    assert first.body["queue"] is None


def test_an_operator_sends_the_failed_events_back(api: Api) -> None:
    fail(api, "evt_1", "cus_1")
    fail(api, "evt_2", "cus_2")

    answer = api.call("POST", REDRIVE, claims=OPERATOR)

    assert (answer.status, answer.body) == (202, {"events": 2})
    [line] = [line for line in api.log if line["message"] == "Sent the failed events back"]
    assert (line["operator"], line["events"]) == ("paul", 2)
    assert look(api, DEAD_LETTERS).body["queue"]["last_move"]["status"] == "running"

    api.moves.arrive()

    queue = look(api, DEAD_LETTERS).body["queue"]
    assert (queue["waiting"], queue["last_move"]["status"]) == (0, "completed")
    assert queue["last_move"]["moved"] == 2
    assert {each["Body"] for each in take(api.queue)} == {"evt_1", "evt_2"}


def test_the_failed_events_are_only_sent_back_once_at_a_time(api: Api) -> None:
    key = {"idempotency-key": new_key()}
    first, again = (
        api.call("POST", REDRIVE, claims=OPERATOR, headers=headers) for headers in (key, key)
    )
    other = api.call("POST", REDRIVE, claims=OPERATOR)

    assert (first.status, first.body) == (again.status, again.body) == (202, {"events": 0})
    assert refused(other) == (409, "redrive-running")
    assert len(api.moves.tasks) == 1


def test_a_visitor_cannot_send_events_back(api: Api) -> None:
    sign_up(api, 1)
    fail(api, "evt_1", "cus_1")

    answer = api.call("POST", REDRIVE, claims=claims_of("demo-1"))

    assert refused(answer) == (403, "not-allowed")
    assert api.moves.tasks == []


def test_the_log_says_which_operator_looked_at_whom(api: Api) -> None:
    sign_up(api, 1)

    look(api, f"{CUSTOMERS}/demo-1")

    assert (api.log[-1]["operator"], api.log[-1]["customer_id"]) == ("paul", "demo-1")
