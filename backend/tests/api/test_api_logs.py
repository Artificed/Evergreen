import json
from collections.abc import Callable, Iterator
from typing import Any

import boto3
import pytest
from api_tools import KEY, VISITOR, Answer, Api, claims_in, claims_of
from fake_stripe import FakeStripe, RefusedError, fail_with
from operations import OPERATIONS
from saved_customers import DAY, NOW, make_subscription, save
from saved_questions import ask_for_a_refund
from simulated_stripe import make_invoice
from stripe_payloads import PERSONAL
from tables import TABLE

from evergreen.api.auth import Role
from evergreen.api.cookies import GUEST_SESSION, LOGIN, OPERATOR_SESSION
from evergreen.api.errors import DOCS
from evergreen.log import logger

EMAIL, NAME, PHONE = PERSONAL
AGENT = "Jenny's phone"
LINKS = ("checkout.stripe.com", "billing.stripe.com", "invoice.stripe.com", "pay.stripe.com")
REFUSED = RefusedError(400, type="invalid_request_error", message=f"{NAME} {EMAIL} {KEY[-4:]}")
UNREACHABLE = ConnectionError(f"https://api.stripe.com/v1/customers?email={EMAIL}")


def strings_in(value: Any) -> Iterator[str]:  # noqa: ANN401
    if isinstance(value, dict):
        yield from strings_in(list(value.values()))
    elif isinstance(value, list):
        for each in value:
            yield from strings_in(each)
    elif isinstance(value, str):
        yield value


def secrets_in(answer: Answer) -> set[str]:
    links = {text for text in strings_in(answer.body) if text.startswith("https://")}
    body = answer.body or {}
    token = {body["access_token"]} if "access_token" in body else set()
    cookies = {cookie.split(";")[0].split("=", 1)[1] for cookie in answer.cookies}
    return {secret for secret in links | token | cookies if not secret.startswith(DOCS)}


class Guest:
    def __init__(self, api: Api, stripe: FakeStripe) -> None:
        self.api = api
        started = api.start_demo()
        self.token: str = started.body["access_token"]
        self.cookie = started.cookies[0].split(";")[0]
        self.claims = claims_in(self.token)
        self.id: str = self.claims["username"]
        [stripe_id] = stripe.customers
        self.stripe_ids = {stripe_id, *stripe.clocks}
        subscription = stripe.subscribe(
            stripe_id, customer_name=NAME, customer_email=EMAIL, customer_phone=PHONE
        )
        saved = api.table.account(self.id, NOW)
        assert saved
        invoices = [make_invoice(n, NOW + n * DAY) for n in (2, 1)]
        save(api.table, make_subscription(id=subscription["id"]), invoices=invoices, customer=saved)
        self.secrets = secrets_in(started)

    def call(self, name: str) -> Answer:
        operation = OPERATIONS[name]
        answer = self.api.call(
            operation.method,
            operation.path(customer_id=self.id),
            body=operation.body,
            claims=self.claims if operation.roles else None,
            headers={"authorization": f"Bearer {self.token}", "user-agent": AGENT},
            cookies=[self.cookie],
        )
        self.secrets |= secrets_in(answer)
        return answer


@pytest.fixture
def guest(api: Api, stripe: FakeStripe, monkeypatch: pytest.MonkeyPatch) -> Guest:
    client = api.module.app.state.services.users._client  # noqa: SLF001
    result = {"AccessToken": "the.next.token", "RefreshToken": "the-next-one", "ExpiresIn": 3600}
    monkeypatch.setattr(
        client, "get_tokens_from_refresh_token", lambda **_: {"AuthenticationResult": result}
    )
    return Guest(api, stripe)


class Written:
    def __init__(
        self, api: Api, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
    ) -> None:
        self.api = api
        self.caplog = caplog
        self.capfd = capfd

    def read(self) -> str:
        printed = self.capfd.readouterr()
        others = [f"{record.getMessage()} {record.exc_text}" for record in self.caplog.records]
        return "\n".join([self.api.output.getvalue(), printed.out, printed.err, *others])


@pytest.fixture
def written(
    guest: Guest, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> Written:
    return Written(guest.api, caplog, capfd)


def nothing(_api: Api, _stripe: FakeStripe) -> None:
    pass


def refused_by_stripe(_api: Api, stripe: FakeStripe) -> None:
    stripe.before = fail_with(REFUSED)


def no_connection_to_stripe(_api: Api, stripe: FakeStripe) -> None:
    stripe.before = fail_with(UNREACHABLE)


def no_table(_api: Api, _stripe: FakeStripe) -> None:
    boto3.client("dynamodb").delete_table(TableName=TABLE)


def links_that_can_not_be_read(_api: Api, _stripe: FakeStripe) -> None:
    dynamodb = boto3.client("dynamodb")
    for row in dynamodb.scan(TableName=TABLE)["Items"]:
        if row["sk"]["S"].startswith("INVOICE#"):
            broken: Any = {**row, "page_url": {"L": [row["page_url"]]}}
            dynamodb.put_item(TableName=TABLE, Item=broken)


@pytest.mark.parametrize(
    "trouble",
    [
        nothing,
        refused_by_stripe,
        no_connection_to_stripe,
        no_table,
        links_that_can_not_be_read,
    ],
)
def test_no_personal_data_token_or_link_reaches_the_logs(
    guest: Guest, written: Written, trouble: Callable[[Api, FakeStripe], None]
) -> None:
    trouble(guest.api, guest.api.stripe)

    leaks, routes = {}, set()
    for name in OPERATIONS:
        guest.call(name)
        text = written.read()
        private = {*PERSONAL, *LINKS, *guest.secrets, *guest.stripe_ids, VISITOR, AGENT, KEY}
        leaks[name] = {each for each in private | {KEY[-4:]} if each in text}
        routes.add(guest.api.log[-1]["route"])

    assert not any(leaks.values()), leaks
    assert routes == {operation.route for operation in OPERATIONS.values()}


def test_what_people_write_to_each_other_never_reaches_the_logs(
    guest: Guest, written: Written
) -> None:
    customer, private = guest.api.table.account(guest.id, NOW), " ".join(PERSONAL)
    assert customer
    ask_for_a_refund(customer, NOW)
    refund = f"/v1/admin/customers/{guest.id}/refunds/in_1/decision"

    note = {"approved": False, "note": private}
    decided = guest.api.call("POST", refund, body=note, claims=claims_of("ada", Role.OPERATOR))
    question = {"text": private}
    asked = guest.api.call("POST", "/v1/assistant/questions", body=question, claims=guest.claims)

    assert (decided.body["note"], asked.body["text"]) == (private, private)
    text = written.read()
    assert not {each for each in PERSONAL if each in text}


def test_what_a_visitor_types_never_reaches_the_logs(guest: Guest, written: Written) -> None:
    for operation in OPERATIONS.values():
        guest.api.call(
            operation.method,
            operation.route.replace("{feature}", EMAIL),
            body={"email": EMAIL, "plan": NAME, "preview_id": PHONE, "code": NAME, "state": EMAIL},
            claims=guest.claims,
            headers={"idempotency-key": EMAIL, "x-name": NAME},
            query=f"cursor={EMAIL}&limit={NAME}",
            cookies=[f"{each.name}={EMAIL}" for each in (GUEST_SESSION, OPERATOR_SESSION, LOGIN)],
        )
    guest.api.call("GET", f"/v1/{EMAIL}", claims=guest.claims)

    text = written.read()
    assert not {each for each in PERSONAL if each in text}


def test_only_our_own_lines_are_written(
    guest: Guest, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    for name in OPERATIONS:
        guest.call(name)

    assert {record.name for record in caplog.records} == {logger.name}
    assert capfd.readouterr() == ("", "")


def test_every_request_has_one_line_with_what_is_needed_to_find_it(guest: Guest) -> None:
    guest.api.output.truncate(0)
    guest.api.output.seek(0)

    guest.call("me")
    guest.call("change_plan")
    guest.api.call("GET", "/v1/nothing")

    fields = ("route", "status", "problem", "customer_id", "correlation_id")
    lines = [tuple(line.get(field) for field in fields) for line in guest.api.log]
    assert lines == [
        ("/v1/me", 200, None, guest.id, "request-1"),
        ("/v1/subscription/change", 409, "preview-gone", guest.id, "request-1"),
        ("unknown", 404, "not-found", None, "request-1"),
    ]
    assert all(0 <= line["duration_ms"] < 5000 for line in guest.api.log)


def test_an_error_at_stripe_is_logged_without_its_message(guest: Guest) -> None:
    refused_by_stripe(guest.api, guest.api.stripe)

    answer = guest.call("open_portal")

    assert (answer.status, answer.body["type"]) == (503, f"{DOCS}#billing-unavailable")
    error, _ = guest.api.log[-2:]
    assert (error["level"], error["message"]) == ("ERROR", "Could not answer a request")
    assert "StripeFailedError: InvalidRequestError 400 req_fake" in json.dumps(error)
