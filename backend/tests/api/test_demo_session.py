import os
import time
from datetime import UTC, datetime, timedelta

import boto3
import pytest
from api_tools import (
    ANSWERS,
    KEY,
    STRIPE_KEY,
    Api,
    claims_in,
    new_key,
    save_parameter,
    saved_answers,
)
from botocore.exceptions import ClientError
from fake_stripe import FakeStripe, fail_with
from lambda_tools import load
from tables import read_rows

from evergreen.adapters.stripe_client import NotASandboxKeyError
from evergreen.api.cookies import GUEST_SESSION
from evergreen.api.errors import DOCS
from evergreen.domain.demo import network, visitor


def problem(name: str) -> str:
    return f"{DOCS}#{name}"


def users() -> list[str]:
    cognito = boto3.client("cognito-idp")
    [pool] = cognito.list_user_pools(MaxResults=10)["UserPools"]
    return [user["Username"] for user in cognito.list_users(UserPoolId=pool["Id"])["Users"]]


def test_a_demo_account_has_its_own_customer_clock_and_user(api: Api, stripe: FakeStripe) -> None:
    answer = api.start_demo()

    assert answer.status == 201
    demo = answer.body["customer_id"]
    assert demo.startswith("demo-")
    [clock] = stripe.clocks.values()
    [customer] = stripe.customers.values()
    assert clock["name"] == f"evergreen/test/{demo}"
    assert abs(clock["frozen_time"] - time.time()) < 5
    assert (customer["test_clock"], customer["metadata[customer_id]"]) == (clock["id"], demo)
    assert customer["email"] == f"{demo}@example.com"
    assert users() == [demo]

    expires = datetime.fromisoformat(answer.body["expires_at"])
    assert abs(expires - datetime.now(UTC) - timedelta(hours=24)) < timedelta(seconds=5)
    saved = api.table.by_stripe_id(customer["id"], datetime.now(UTC))
    assert saved
    assert (saved.id, saved.clock_id) == (demo, clock["id"])
    assert saved == api.table.by_stripe_id(clock["id"], datetime.now(UTC))


def test_the_token_says_who_the_guest_is(api: Api) -> None:
    body = api.start_demo().body

    claims = claims_in(body["access_token"])
    assert claims["username"] == body["customer_id"]
    assert claims["cognito:groups"] == "[guest]"
    assert (body["token_type"], body["expires_in"]) == ("Bearer", 3600)
    assert api.call("GET", "/v1/me", claims=claims).body["id"] == body["customer_id"]


def test_the_refresh_token_only_leaves_in_a_cookie(api: Api) -> None:
    answer = api.start_demo()

    [cookie] = answer.cookies
    value, *flags = cookie.split("; ")
    name, token = value.split("=", 1)
    assert name == GUEST_SESSION.name
    assert token
    assert sorted(flags) == [
        "HttpOnly",
        "Max-Age=86400",
        "Path=/v1/session",
        "SameSite=strict",
        "Secure",
    ]
    assert token not in str(answer.body)


def test_the_customer_is_known_before_stripe_can_send_an_event(
    api: Api, stripe: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[str] = []
    accounts = api.module.app.state.services.accounts

    def note(owner: object, name: str) -> None:
        method = getattr(type(owner), name)

        def noted(*args: object) -> object:
            order.append(name)
            return method(*args)

        monkeypatch.setattr(type(owner), name, noted)

    stripe.before = lambda asked: order.append(asked.path)
    note(accounts.store, "register")
    note(accounts.users, "create_guest")

    api.start_demo()

    assert order == ["test_helpers/test_clocks", "customers", "register", "create_guest"]


def test_the_same_key_gives_the_same_account_with_a_new_token(api: Api, stripe: FakeStripe) -> None:
    key = new_key()

    first, second = api.start_demo(key=key), api.start_demo(key=key)

    assert second.status == 201
    assert second.body["customer_id"] == first.body["customer_id"]
    assert second.body["expires_at"] == first.body["expires_at"]
    assert len(stripe.customers) == len(users()) == 1
    [saved] = saved_answers()
    assert first.body["access_token"] not in str(saved)
    assert first.cookies[0].split(";")[0].split("=", 1)[1] not in str(saved)


def test_the_same_key_from_another_address_is_another_account(api: Api) -> None:
    key = new_key()

    first = api.start_demo(key=key)
    second = api.start_demo(key=key, address="198.51.100.7")

    assert first.body["customer_id"] != second.body["customer_id"]


def test_an_address_gets_ten_accounts_a_day(api: Api, stripe: FakeStripe) -> None:
    assert [api.start_demo().status for _ in range(12)] == [201] * 10 + [429] * 2
    assert api.start_demo(address="198.51.100.7").status == 201
    assert len(stripe.customers) == 11

    refused = api.start_demo()
    assert (refused.status, refused.body["type"]) == (429, problem("visitor-limit"))


def test_everyone_together_gets_fifty_accounts_a_day(api: Api, stripe: FakeStripe) -> None:
    answers = [api.start_demo(address=f"198.51.100.{number}") for number in range(52)]

    assert [answer.status for answer in answers] == [201] * 50 + [429] * 2
    assert answers[-1].body["type"] == problem("demo-limit")
    assert len(stripe.customers) == 50


def test_an_account_that_could_not_be_made_does_not_count(api: Api, stripe: FakeStripe) -> None:
    stripe.before = fail_with(ConnectionError())
    assert [api.start_demo().status for _ in range(4)] == [503] * 4

    stripe.before = lambda _: None
    assert [api.start_demo().status for _ in range(11)] == [201] * 10 + [429]


def test_the_address_of_a_visitor_is_never_saved(api: Api) -> None:
    api.start_demo(key=new_key())

    limits = [row for row in read_rows() if row["pk"].startswith("LIMIT#DEMO#")]
    assert len(limits) == 2
    for row in limits:
        assert "192.0.2.1" not in str(row)
        assert (
            timedelta(days=1)
            < datetime.fromtimestamp(int(row["expires_at"]), UTC) - datetime.now(UTC)
            < timedelta(days=3)
        )
    assert "192.0.2.1" not in str(saved_answers())


def test_a_visitor_has_another_id_every_day_and_with_every_secret() -> None:
    monday, tuesday = (
        datetime(2026, 12, 21, tzinfo=UTC).date(),
        datetime(2026, 12, 22, tzinfo=UTC).date(),
    )

    ids = {
        visitor("192.0.2.1", "secret", monday),
        visitor("192.0.2.1", "secret", tuesday),
        visitor("192.0.2.1", "another", monday),
        visitor("192.0.2.2", "secret", monday),
    }
    assert len(ids) == 4


def test_a_home_network_with_ipv6_is_one_visitor() -> None:
    assert network("2001:db8:1:2:aaaa::1") == network("2001:db8:1:ff00::9") == "2001:db8:1::/48"
    assert network("2001:db8:2::1") != network("2001:db8:1::1")
    assert network("192.0.2.1") == "192.0.2.1"


@pytest.mark.parametrize("key", ["short", "has a space in the middle", "é" * 20, "x" * 256])
def test_a_key_that_is_too_easy_to_guess_or_too_long_is_refused(api: Api, key: str) -> None:
    answer = api.start_demo(key=key)

    assert (answer.status, answer.body["type"]) == (422, problem("invalid-request"))
    [error] = answer.body["errors"]
    assert error["field"] == "header.Idempotency-Key"
    assert key not in str(answer.body)


def test_the_session_can_be_refreshed_with_the_cookie(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = api.module.app.state.services.users._client  # noqa: SLF001
    asked = []

    def refresh(**fields: str) -> object:
        asked.append(fields["RefreshToken"])
        if fields["RefreshToken"] == "used-before":
            raise client.exceptions.RefreshTokenReuseException(
                {"Error": {"Code": "RefreshTokenReuseException"}}, "GetTokensFromRefreshToken"
            )
        if fields["RefreshToken"] == "too-old":
            raise client.exceptions.NotAuthorizedException(
                {"Error": {"Code": "NotAuthorizedException"}}, "GetTokensFromRefreshToken"
            )
        result = {"AccessToken": "next", "RefreshToken": "second", "ExpiresIn": 3600}
        return {"AuthenticationResult": result}

    monkeypatch.setattr(client, "get_tokens_from_refresh_token", refresh)

    answer = api.call("POST", "/v1/session/refresh", cookies=[f"{GUEST_SESSION.name}=first"])

    assert answer.status == 200
    assert answer.body == {"access_token": "next", "token_type": "Bearer", "expires_in": 3600}
    assert answer.cookies[0].startswith(f"{GUEST_SESSION.name}=second; HttpOnly; Max-Age=86400;")
    for old in (["used-before"], ["too-old"], []):
        cookies = [f"{GUEST_SESSION.name}={token}" for token in old]
        refused = api.call("POST", "/v1/session/refresh", cookies=cookies)
        assert (refused.status, refused.body["type"]) == (401, problem("session-over"))
    assert asked == ["first", "used-before", "too-old"]


@pytest.mark.parametrize("value", ["not a token", "caf\xe9"])
def test_a_cookie_that_can_not_be_a_token_is_never_sent_to_cognito(api: Api, value: str) -> None:
    cookies = [f"{GUEST_SESSION.name}={value}"]

    answer = api.call("POST", "/v1/session/refresh", cookies=cookies)

    assert (answer.status, answer.body["type"]) == (422, problem("invalid-request"))
    assert value not in str(answer.body)


def test_the_same_key_does_not_bring_a_deleted_login_back(api: Api) -> None:
    key = new_key()
    demo = api.start_demo(key=key).body["customer_id"]
    api.module.app.state.services.users._client.admin_delete_user(  # noqa: SLF001
        UserPoolId=os.environ["USER_POOL_ID"], Username=demo
    )

    answer = api.start_demo(key=key)

    assert (answer.status, answer.body["type"]) == (401, problem("session-over"))
    assert users() == []


def test_a_demo_login_with_a_second_factor_is_over(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = new_key()
    api.start_demo(key=key)
    client = api.module.app.state.services.users._client  # noqa: SLF001
    asks_for_a_code = {"ChallengeName": "SOFTWARE_TOKEN_MFA", "ChallengeParameters": {}}
    monkeypatch.setattr(client, "admin_initiate_auth", lambda **_: asks_for_a_code)

    answer = api.start_demo(key=key)

    assert (answer.status, answer.body["type"]) == (401, problem("session-over"))


@pytest.mark.parametrize("key", ["rk_live_1", "sk_live_1", "a placeholder"])
def test_the_api_refuses_to_start_without_a_sandbox_key(api: Api, key: str) -> None:
    assert api.call("GET", "/v1/version").status == 200
    save_parameter(STRIPE_KEY, key)

    with pytest.raises(NotASandboxKeyError):
        load("api")


def test_everything_without_stripe_works_before_the_key_is_saved(api: Api) -> None:
    claims = claims_in(api.start_demo().body["access_token"])
    save_parameter(STRIPE_KEY, "not saved yet")
    api.module = load("api")

    assert api.call("GET", "/v1/version").status == 200
    assert api.call("GET", "/v1/me", claims=claims).status == 200
    answer = api.call("POST", "/v1/portal", claims=claims)
    assert (answer.status, answer.body["type"]) == (503, problem("billing-unavailable"))
    assert answer.body["detail"] == "This environment has no Stripe key yet."

    save_parameter(STRIPE_KEY, KEY)
    api.module = load("api")
    assert api.call("POST", "/v1/portal", claims=claims).status == 200


def test_a_table_that_is_down_is_our_own_error(api: Api) -> None:
    boto3.client("dynamodb").delete_table(TableName=ANSWERS)

    answer = api.start_demo(key=new_key())

    assert (answer.status, answer.body["type"]) == (500, problem("server-error"))
    with pytest.raises(ClientError):
        saved_answers()
