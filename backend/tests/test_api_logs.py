import json
import logging
from collections.abc import Callable, Iterator
from typing import Any

import boto3
import pytest
from api_tools import KEY, VISITOR, Answer, Api, claims_in
from fake_stripe import FakeStripe, RefusedError, fail_with
from operations import OPERATIONS
from saved_customers import DAY, NOW, make_subscription, save
from simulated_stripe import make_invoice
from stripe_payloads import PERSONAL
from tables import TABLE

from evergreen.api.errors import DOCS
from evergreen.api.routes import REFRESH_COOKIE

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
    token = {answer.body["access_token"]} if "access_token" in answer.body else set()
    cookies = {cookie.split(";")[0].split("=", 1)[1] for cookie in answer.cookies}
    return {secret for secret in links | token | cookies if not secret.startswith(DOCS)}


class Guest:
    def __init__(self, api: Api, stripe: FakeStripe) -> None:
        self.api = api
        started = api.start_demo()
        self.token: str = started.body["access_token"]
        self.cookie = started.cookies[0].split(";")[0]
        self.claims = claims_in(self.token)
        self.id = self.claims["username"]
        [stripe_id] = stripe.customers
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
            operation.path,
            body=operation.body,
            claims=None if operation.public else self.claims,
            headers={"authorization": f"Bearer {self.token}", "user-agent": AGENT},
            cookies=[self.cookie],
        )
        self.secrets |= secrets_in(answer)
        return answer


@pytest.fixture
def guest(
    api: Api, stripe: FakeStripe, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> Guest:
    caplog.set_level(logging.INFO)
    client = api.module.app.state.services.users._client  # noqa: SLF001
    result = {"AccessToken": "the.next.token", "RefreshToken": "the-next-one", "ExpiresIn": 3600}
    monkeypatch.setattr(
        client, "get_tokens_from_refresh_token", lambda **_: {"AuthenticationResult": result}
    )
    return Guest(api, stripe)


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
    guest: Guest,
    trouble: Callable[[Api, FakeStripe], None],
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    trouble(guest.api, guest.api.stripe)

    leaks, routes = {}, set()
    for name in OPERATIONS:
        caplog.clear()
        guest.call(name)
        printed = capfd.readouterr()
        others = [f"{record.getMessage()} {record.exc_text}" for record in caplog.records]
        written = "\n".join([guest.api.output.getvalue(), printed.out, printed.err, *others])
        private = {*PERSONAL, *LINKS, *guest.secrets, VISITOR, AGENT, KEY, KEY[-4:]}
        leaks[name] = {each for each in private if each in written}
        routes.add(guest.api.log[-1]["route"])

    assert not any(leaks.values()), leaks
    assert routes == {operation.route for operation in OPERATIONS.values()}


def test_what_a_visitor_types_never_reaches_the_logs(guest: Guest) -> None:
    for operation in OPERATIONS.values():
        guest.api.call(
            operation.method,
            operation.path,
            body={"email": EMAIL, "plan": NAME, "preview_id": PHONE},
            claims=guest.claims,
            headers={"idempotency-key": EMAIL, "x-name": NAME},
            query=f"cursor={EMAIL}&limit={NAME}",
            cookies=[f"{REFRESH_COOKIE}={EMAIL}"],
        )
    guest.api.call("GET", f"/v1/{EMAIL}", claims=guest.claims)

    assert not {each for each in PERSONAL if each in guest.api.output.getvalue()}


def test_every_request_has_one_line_with_what_is_needed_to_find_it(guest: Guest) -> None:
    guest.api.output.truncate(0)
    guest.api.output.seek(0)

    guest.call("me")
    guest.call("change_plan")
    guest.api.call("GET", "/v1/nothing")

    fields = ("route", "status", "customer", "problem", "correlation_id")
    lines = [tuple(line.get(field) for field in fields) for line in guest.api.log]
    assert lines == [
        ("/v1/me", 200, guest.id, None, "request-1"),
        ("/v1/subscription/change", 409, guest.id, "preview-gone", "request-1"),
        ("unknown", 404, None, "not-found", "request-1"),
    ]
    assert all(0 <= line["duration_ms"] < 5000 for line in guest.api.log)


def test_an_error_at_stripe_is_logged_without_its_message(guest: Guest) -> None:
    refused_by_stripe(guest.api, guest.api.stripe)

    answer = guest.call("open_portal")

    assert (answer.status, answer.body["type"]) == (503, f"{DOCS}#billing-unavailable")
    error, _ = guest.api.log[-2:]
    assert error["message"] == "Could not answer a request"
    assert "StripeFailedError: InvalidRequestError 400 req_fake" in json.dumps(error)
