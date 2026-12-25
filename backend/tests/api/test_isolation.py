import json
from base64 import urlsafe_b64encode
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from api_tools import Api, claims_of, new_key
from fake_stripe import FakeStripe
from operations import OPERATIONS
from saved_customers import DAY, NOW, make_customer, make_subscription, save, send_receipt
from saved_questions import ask_and_answer, ask_for_a_refund, new_question, question_table
from shop import refused
from simulated_stripe import make_invoice
from tables import TABLE, read_rows

from evergreen.adapters.comparison_table import ComparisonTable
from evergreen.adapters.event_store import FailedEvents
from evergreen.api.auth import Role, read_names
from evergreen.api.errors import DOCS
from evergreen.domain.changes import StoredEvent
from evergreen.domain.customers import Customer
from evergreen.domain.events import Failure
from evergreen.domain.invoices import InvoiceStatus
from evergreen.domain.reconciliation import Difference, Report

OTHER_ADDRESS = "198.51.100.7"
PUBLIC = {
    "version",
    "health",
    "start_demo",
    "refresh_session",
    "start_login",
    "finish_login",
    "refresh_login",
    "end_login",
}
VISITORS_TOO = {
    "admin_customers",
    "admin_customer",
    "admin_timeline",
    "admin_requests",
    "dead_letters",
}
OPERATORS_ONLY = {"admin_health", "redrive", "decide_refund", "answer_question"}


def as_cursor(position: str) -> str:
    return urlsafe_b64encode(position.encode()).decode().rstrip("=")


@dataclass(frozen=True)
class CustomerWithData:
    customer: Customer
    subscription_id: str
    invoice_ids: tuple[str, str]
    preview_id: str
    checkout: str
    key: str
    failed_event_id: str
    question_ids: tuple[str, str]

    @property
    def id(self) -> str:
        return self.customer.id

    @property
    def addresses(self) -> set[str]:
        customer = self.customer
        return {
            customer.id,
            customer.stripe_id,
            str(customer.clock_id),
            self.subscription_id,
            self.checkout,
        }

    @property
    def everything(self) -> set[str]:
        mine = {*self.invoice_ids, *self.question_ids, self.preview_id, self.failed_event_id}
        return self.addresses | mine

    @property
    def ids(self) -> list[str]:
        return [self.id, self.customer.stripe_id, str(self.customer.clock_id)]

    def cursor(self, invoice_id: str) -> str:
        [row] = [row for row in read_rows() if row.get("id") == invoice_id and "page_url" in row]
        return as_cursor(row["sk"].removeprefix("INVOICE#"))

    @property
    def failed_position(self) -> str:
        [row] = [row for row in read_rows() if row["pk"] == f"EVENT#{self.failed_event_id}"]
        return str(row["listed_by"])

    @property
    def request_positions(self) -> list[str]:
        requests = [row for row in read_rows() if row.get("listed_in") == "REQUESTS"]
        return [str(row["listed_by"]) for row in requests if row["id"] in self.question_ids]


type Tries = list[dict[str, Any]]

TRIES: dict[str, Callable[[CustomerWithData], Tries]] = {
    "version": lambda _: [{}],
    "health": lambda _: [{}],
    "start_demo": lambda other: [{}, {"headers": {"idempotency-key": other.key}}],
    **dict.fromkeys(
        ("refresh_session", "start_login", "refresh_login", "end_login"), lambda _: [{}]
    ),
    "finish_login": lambda other: [{"body": {"code": other.id, "state": other.id}}],
    "me": lambda _: [{}],
    "access": lambda _: [{}],
    "invoices": lambda other: [
        {},
        {"query": f"cursor={other.cursor(other.invoice_ids[0])}"},
        {"query": f"cursor={other.cursor(other.invoice_ids[1])}&limit=100"},
    ],
    "timeline": lambda other: [{}, {"query": f"cursor={other.cursor(other.invoice_ids[0])}"}],
    "inbox": lambda other: [{}, {"query": f"cursor={other.cursor(other.invoice_ids[0])}"}],
    "skip_time": lambda other: [
        {"body": {"skip": "day"}},
        {"body": {"skip": "renewal"}, "headers": {"idempotency-key": other.key}},
        {"body": {"skip": "week", "customer_id": other.id}},
    ],
    "fail_payment": lambda other: [
        {},
        {"headers": {"idempotency-key": other.key}},
        {"body": {"customer_id": other.id}},
    ],
    **dict.fromkeys(
        ("resend", "shuffle", "crash"),
        lambda other: [
            {},
            {"headers": {"idempotency-key": other.key}},
            {"body": {"customer_id": other.id}},
        ],
    ),
    "start_checkout": lambda other: [
        {"body": {"plan": "team"}},
        {"body": {"plan": "team"}, "headers": {"idempotency-key": other.key}},
        {"body": {"plan": "team", "customer_id": other.id}},
    ],
    "open_portal": lambda other: [{}, {"body": {"customer_id": other.id}}],
    "preview_change": lambda other: [
        {"body": {"plan": "team"}},
        {"body": {"plan": "team", "subscription_id": other.subscription_id}},
    ],
    "change_plan": lambda other: [
        {"body": {"preview_id": other.preview_id}},
        {"body": {"preview_id": other.preview_id}, "headers": {"idempotency-key": other.key}},
        {"body": {"preview_id": other.preview_id, "customer_id": other.id}},
    ],
    "cancel_subscription": lambda other: [
        {},
        {"headers": {"idempotency-key": other.key}},
        {"body": {"subscription_id": other.subscription_id}},
    ],
    "resume_subscription": lambda other: [
        {},
        {"headers": {"idempotency-key": other.key}},
        {"body": {"subscription_id": other.subscription_id}},
    ],
    "admin_customers": lambda other: [
        {},
        {"query": f"cursor={as_cursor(f'{NOW.isoformat()}#{other.id}')}&limit=100"},
        *({"query": f"search={each}"} for each in other.ids),
    ],
    "admin_customer": lambda other: [{}, *({"ids": {"customer_id": each}} for each in other.ids)],
    "admin_timeline": lambda other: [
        {"query": f"cursor={other.cursor(other.invoice_ids[0])}"},
        *({"ids": {"customer_id": each}} for each in other.ids),
    ],
    "dead_letters": lambda other: [
        {},
        {"query": f"cursor={as_cursor(other.failed_position)}"},
    ],
    "redrive": lambda other: [
        {},
        {"headers": {"idempotency-key": other.key}},
        {"body": {"customer_id": other.id}},
    ],
    "assistant_questions": lambda _: [{}],
    "ask_the_assistant": lambda other: [
        {"body": {"text": "When do I pay?"}},
        {"body": {"text": "When do I pay?"}, "headers": {"idempotency-key": other.key}},
        {"body": {"text": "When do I pay?", "customer_id": other.id}},
    ],
    "ask_a_person": lambda other: [{"ids": {"question_id": each}} for each in other.question_ids],
    "decide_own_refund": lambda other: [
        {"ids": {"invoice_id": other.invoice_ids[0]}, "body": {"approved": True}},
        {
            "ids": {"invoice_id": other.invoice_ids[0]},
            "body": {"approved": True},
            "headers": {"idempotency-key": other.key},
        },
        {
            "ids": {"invoice_id": other.invoice_ids[0]},
            "body": {"approved": True, "customer_id": other.id},
        },
    ],
    "answer_own_question": lambda other: [
        {"ids": {"question_id": each}, "body": {"text": "It's paid."}}
        for each in other.question_ids
    ],
    "admin_health": lambda _: [{}],
    "admin_requests": lambda other: [
        {},
        *({"query": f"cursor={as_cursor(each)}"} for each in other.request_positions),
    ],
    "decide_refund": lambda other: [
        {
            "ids": {"customer_id": other.id, "invoice_id": other.invoice_ids[0]},
            "body": {"approved": approved},
        }
        for approved in (True, False)
    ],
    "answer_question": lambda other: [
        {
            "ids": {"customer_id": other.id, "question_id": other.question_ids[1]},
            "body": {"text": "It's fixed."},
        }
    ],
}


def forged_token(customer_id: str) -> str:
    parts = ({"alg": "none"}, claims_of(customer_id))
    encoded = [urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=") for part in parts]
    return ".".join([*encoded, ""])


def pretend_to_be(other: CustomerWithData, attempt: dict[str, Any]) -> dict[str, Any]:
    names = f"customer_id={other.id}&customer={other.customer.stripe_id}&id={other.id}"
    return {
        **attempt,
        "headers": {
            "authorization": f"Bearer {forged_token(other.id)}",
            "x-customer-id": other.id,
            "x-forwarded-user": other.id,
            **attempt.get("headers", {}),
        },
        "query": f"{names}&{attempt.get('query', '')}",
    }


def sign_up(api: Api, stripe: FakeStripe, number: int) -> CustomerWithData:
    customer = replace(make_customer(number), id=f"demo-saved-{number}")
    clock = {"id": customer.clock_id, "frozen_time": int(NOW.timestamp()), "status": "ready"}
    stripe.clocks[str(customer.clock_id)] = {**clock, "object": "test_helpers.test_clock"}
    stripe.customers[customer.stripe_id] = {
        "id": customer.stripe_id,
        "test_clock": customer.clock_id,
    }
    subscription = stripe.subscribe(customer.stripe_id)
    invoices = [make_invoice(number * 100 + n, NOW + n * DAY, InvoiceStatus.PAID) for n in (2, 1)]
    save(
        api.table,
        make_subscription(id=subscription["id"]),
        invoices=invoices,
        customer=customer,
    )
    send_receipt(api.table, customer.id, invoices[0])
    claims, headers = claims_of(customer.id), {"idempotency-key": new_key()}
    preview = api.call("POST", "/v1/subscription/preview", body={"plan": "team"}, claims=claims)
    for path in ("cancel", "resume"):
        api.call("POST", f"/v1/subscription/{path}", claims=claims, headers=headers)
    subscription["status"] = "canceled"
    checkout = api.call(
        "POST", "/v1/checkout", body={"plan": "team"}, claims=claims, headers=headers
    )
    subscription["status"] = "active"
    event_id = f"evt_failed_{number}"
    api.table.receive([StoredEvent(event_id, "invoice.paid", customer.stripe_id, NOW, NOW, "in_1")])
    failure = Failure(event_id, customer.stripe_id, "StripeFailedError", 3, NOW)
    FailedEvents(boto3.client("dynamodb"), TABLE).note(failure)
    started_at = NOW + timedelta(minutes=number)
    report = Report(
        started_at, started_at, 2, (Difference(customer.id, ("plan",)),), (customer.id,)
    )
    ComparisonTable(boto3.client("dynamodb"), TABLE).note(report)
    about_money = ask_for_a_refund(customer, NOW, invoices[0].id)
    for_a_person = new_question(NOW + timedelta(seconds=1))
    ask_and_answer(customer, for_a_person)
    question_table().send_to_a_person(customer, for_a_person, NOW)
    return CustomerWithData(
        customer=customer,
        subscription_id=subscription["id"],
        invoice_ids=(invoices[0].id, invoices[1].id),
        preview_id=preview.body["id"],
        checkout=checkout.body["url"],
        key=headers["idempotency-key"],
        failed_event_id=event_id,
        question_ids=(about_money.id, for_a_person.id),
    )


def belongings(stripe: FakeStripe, customer: CustomerWithData) -> str:
    rows = [row for row in read_rows() if any(each in str(row) for each in customer.everything)]
    tables = (stripe.customers, stripe.cards, stripe.subscriptions, stripe.sessions, stripe.clocks)
    at_stripe = [
        row
        for table in tables
        for row in table.values()
        if any(each in str(row) for each in customer.everything)
    ]
    return json.dumps([rows, at_stripe], default=str, sort_keys=True)


def test_every_route_says_who_may_use_it() -> None:
    roles = {name: operation.roles for name, operation in OPERATIONS.items()}

    assert {name for name in roles if not roles[name]} == PUBLIC
    assert {name for name in roles if roles[name] == set(Role)} == VISITORS_TOO
    assert {name for name in roles if roles[name] == {Role.OPERATOR}} == OPERATORS_ONLY
    assert all(roles[name] <= set(Role) for name in roles)


def test_every_route_is_in_the_list_of_tries() -> None:
    assert TRIES.keys() == OPERATIONS.keys()


@pytest.mark.parametrize("name", sorted(OPERATIONS))
def test_a_customer_never_sees_or_changes_another_customer(
    api: Api, stripe: FakeStripe, name: str
) -> None:
    me, other = sign_up(api, stripe, 1), sign_up(api, stripe, 2)
    before = belongings(stripe, other)
    stripe.asked.clear()
    asked_aws: list[str] = []
    services = api.module.app.state.services
    for each in (services.store, services.late_payments, services.dead_letters):
        each._client.meta.events.register(  # noqa: SLF001
            "provide-client-params",
            lambda params, **_: asked_aws.append(json.dumps(params, default=str)),
        )

    operation = OPERATIONS[name]
    answers = [
        api.call(
            operation.method,
            operation.path(**{"customer_id": me.id} | attempt.pop("ids", {})),
            claims=claims_of(me.id),
            address=OTHER_ADDRESS,
            **pretend_to_be(other, attempt),
        )
        for attempt in TRIES[name](other)
    ]

    shown = str(answers)
    assert not {each for each in other.everything if each in shown}
    reached = str([*asked_aws, *stripe.asked])
    assert not {each for each in other.addresses if each in reached}
    assert belongings(stripe, other) == before
    if Role.GUEST in operation.roles:
        assert any(f"CUSTOMER#{me.id}" in asked for asked in asked_aws)
    if operation.roles == {Role.OPERATOR}:
        assert asked_aws == []


def test_the_preview_of_another_customer_does_not_exist(api: Api, stripe: FakeStripe) -> None:
    me, other = sign_up(api, stripe, 1), sign_up(api, stripe, 2)
    body = {"preview_id": other.preview_id}

    answer = api.call("POST", "/v1/subscription/change", body=body, claims=claims_of(me.id))

    assert (answer.status, answer.body["type"]) == (409, f"{DOCS}#preview-gone")


def test_a_customer_sees_its_own_data(api: Api, stripe: FakeStripe) -> None:
    me = sign_up(api, stripe, 1)
    sign_up(api, stripe, 2)

    invoices = api.call("GET", "/v1/invoices", claims=claims_of(me.id)).body["items"]
    emails = api.call("GET", "/v1/inbox", claims=claims_of(me.id)).body["items"]

    assert [invoice["id"] for invoice in invoices] == list(me.invoice_ids)
    assert [email["id"] for email in emails] == [f"email_payment_received_{me.invoice_ids[0]}"]


def test_the_cursor_of_an_operator_shows_a_visitor_nothing_new(
    api: Api, stripe: FakeStripe
) -> None:
    me, other = sign_up(api, stripe, 1), sign_up(api, stripe, 2)

    for position in (other.failed_position, me.failed_position):
        cursor = f"cursor={as_cursor(position)}"
        page = api.call("GET", "/v1/admin/dead-letters", claims=claims_of(me.id), query=cursor)
        assert other.failed_event_id not in str(page)

    page = api.call("GET", "/v1/admin/dead-letters", claims=claims_of(me.id))
    assert [event["id"] for event in page.body["items"]] == [me.failed_event_id]


LOGIN_NEEDED, NOT_ALLOWED, GONE = (
    (401, "login-needed"),
    (403, "not-allowed"),
    (410, "account-gone"),
)


@pytest.mark.parametrize(
    ("claims", "refused_with"),
    [
        (None, LOGIN_NEEDED),
        (claims_of("demo-1") | {"token_use": "id"}, LOGIN_NEEDED),
        (claims_of("demo-1", ""), NOT_ALLOWED),
        (claims_of("demo-1", "Operator"), NOT_ALLOWED),
        (claims_of("demo-1"), GONE),
        (claims_of("demo-1", Role.OPERATOR), None),
    ],
    ids=["no token", "id token", "no role", "unknown role", "expired account", "operator"],
)
def test_every_other_route_checks_who_is_asking(
    api: Api,
    stripe: FakeStripe,
    claims: dict[str, str] | None,
    refused_with: tuple[int, str] | None,
) -> None:
    expired = make_customer(1, expires_at=datetime.now(UTC).replace(microsecond=0))
    api.table.register(expired, NOW)
    roles = read_names(claims and claims["cognito:groups"])

    for name in OPERATIONS.keys() - PUBLIC:
        operation = OPERATIONS[name]
        answer = api.call(operation.method, operation.path(), claims=claims, body=operation.body)
        logged_in = refused_with != LOGIN_NEEDED
        refusal = NOT_ALLOWED if logged_in and not roles & operation.roles else refused_with
        if refusal:
            assert (name, *refused(answer)) == (name, *refusal)
        else:
            assert answer.status in {200, 202, 404}, name

    assert stripe.asked == []
