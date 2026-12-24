from typing import Any

import pytest
from api_tools import CLOUDFRONT, SITE_SECRETS, VISITOR, Api, Call, claims_of
from fake_stripe import FakeStripe
from lambda_tools import context, load

from evergreen.api.errors import DOCS
from evergreen.api.origin_check import SAFE_HEADERS
from evergreen.domain.demo import DEMOS_A_DAY_FOR_ONE_VISITOR

VERSION = Call("GET", "/v1/version")


def around_the_site(call: Call, **headers: str) -> dict[str, Any]:
    event = call.event
    for name in ("x-origin-secret", "x-visitor-address"):
        del event["headers"][name]
    event["headers"] |= headers
    return event


@pytest.mark.parametrize("secret", SITE_SECRETS)
def test_the_api_accepts_both_secrets_while_one_is_being_replaced(api: Api, secret: str) -> None:
    assert api.call("GET", "/v1/version", secret=secret).status == 200


@pytest.mark.parametrize("secret", ["", "wrong", ",".join(SITE_SECRETS)])
def test_a_wrong_secret_is_refused(api: Api, secret: str) -> None:
    answer = api.call("GET", "/v1/version", secret=secret)

    assert (answer.status, answer.body["type"]) == (403, f"{DOCS}#wrong-address")
    assert answer.body["request_id"] == "request-1"


def test_nobody_gets_around_the_site(api: Api, stripe: FakeStripe) -> None:
    calls = [
        VERSION,
        Call("GET", "/v1/me", claims=claims_of("demo-1")),
        Call("POST", "/v1/demo/session"),
    ]

    answers = [api.module.handler(around_the_site(call), context()) for call in calls]

    assert [answer["statusCode"] for answer in answers] == [403, 403, 403]
    assert not stripe.customers
    assert [(line["level"], line["problem"]) for line in api.log] == [
        ("WARNING", "wrong-address")
    ] * 3


def test_a_visitor_cant_choose_the_address_that_is_counted(api: Api) -> None:
    event = around_the_site(Call("POST", "/v1/demo/session"), **{"x-visitor-address": "192.0.2.9"})

    assert api.module.handler(event, context())["statusCode"] == 403


def test_the_visitor_is_counted_and_not_cloudfront(api: Api) -> None:
    same = [api.start_demo(VISITOR).status for _ in range(DEMOS_A_DAY_FOR_ONE_VISITOR + 1)]

    assert same == [201] * DEMOS_A_DAY_FOR_ONE_VISITOR + [429]
    assert api.start_demo("192.0.2.2").status == 201
    assert api.start_demo(CLOUDFRONT).status == 201


@pytest.mark.parametrize(
    ("path", "secret", "status"),
    [
        ("/v1/version", SITE_SECRETS[0], 200),
        ("/v1/nothing", SITE_SECRETS[0], 404),
        ("/v1/version", "wrong", 403),
    ],
)
def test_every_answer_has_the_safe_headers(api: Api, path: str, secret: str, status: int) -> None:
    answer = api.call("GET", path, secret=secret)

    assert answer.status == status
    assert {name.lower(): value for name, value in SAFE_HEADERS.items()}.items() <= (
        answer.headers.items()
    )


def test_the_secret_never_reaches_the_logs(api: Api) -> None:
    api.call("GET", "/v1/version")
    api.call("GET", "/v1/version", secret="a wrong secret")  # noqa: S106

    assert "secret" not in api.output.getvalue()


@pytest.mark.usefixtures("api")
def test_the_api_doesnt_start_without_the_hashes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ORIGIN_SECRET_HASHES")

    with pytest.raises(KeyError, match="ORIGIN_SECRET_HASHES"):
        load("api")
