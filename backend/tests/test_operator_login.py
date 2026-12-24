from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Thread
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
from api_tools import LOGIN_URL, OPERATOR_CLIENT, OPERATOR_PAGE, Answer, Api, claims_in
from fake_login import SCOPE, FakeLogin, User, serve

from evergreen.adapters.login_page import LoginPage
from evergreen.api.cookies import LOGIN, OPERATOR_SESSION
from evergreen.api.errors import DOCS

SESSION = "/v1/session/operator"
START, REFRESH = f"{SESSION}/start", f"{SESSION}/refresh"
LOGIN_FAILED = (401, f"{DOCS}#login-failed")
NOT_ALLOWED = (403, f"{DOCS}#not-allowed")
SESSION_OVER = (401, f"{DOCS}#session-over")


@pytest.fixture
def login(api: Api) -> Iterator[FakeLogin]:
    fake = FakeLogin()
    with serve(fake) as server:
        Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        state = api.module.app.state
        page = LoginPage(f"http://127.0.0.1:{server.server_port}", OPERATOR_CLIENT, OPERATOR_PAGE)
        state.services = replace(state.services, login_page=page)
        yield fake
        server.shutdown()


def refusal(answer: Answer) -> tuple[int, str]:
    return answer.status, answer.body["type"]


def cookie(answer: Answer, name: str) -> str:
    [found] = [each for each in answer.cookies if each.startswith(f"{name}=")]
    return found.split(";")[0]


def flags(answer: Answer, name: str) -> list[str]:
    [found] = [each for each in answer.cookies if each.startswith(f"{name}=")]
    return sorted(found.split("; ")[1:])


def log_in(api: Api, login: FakeLogin, user: User | None = None) -> Answer:
    started = api.call("POST", START)
    came_back = login.log_in(started.body["url"], user)
    return api.call("POST", SESSION, body=came_back, cookies=[cookie(started, LOGIN.name)])


def test_an_operator_logs_in_on_the_login_page(api: Api, login: FakeLogin) -> None:
    answer = log_in(api, login)

    assert answer.status == 200
    assert (answer.body["token_type"], answer.body["expires_in"]) == ("Bearer", 900)
    ends = datetime.fromisoformat(answer.body["expires_at"])
    assert abs(ends - datetime.now(UTC) - timedelta(hours=8)) < timedelta(seconds=5)
    claims = claims_in(answer.body["access_token"])
    assert (claims["username"], claims["scope"]) == ("paul", SCOPE)
    seen = api.call("GET", "/v1/admin/dead-letters", claims=claims)
    assert (seen.status, seen.body["queue"]["waiting"]) == (200, 0)


def test_the_login_page_is_asked_for_a_new_login_and_a_proof(api: Api) -> None:
    answer = api.call("POST", START)

    address = urlsplit(answer.body["url"])
    asked = dict(parse_qsl(address.query))
    state, verifier = cookie(answer, LOGIN.name).removeprefix(f"{LOGIN.name}=").split(".")
    assert f"{address.scheme}://{address.netloc}{address.path}" == f"{LOGIN_URL}/oauth2/authorize"
    assert "acr_values" not in asked
    assert (asked["prompt"], asked["state"]) == ("login", state)
    assert asked["code_challenge_method"] == "S256"
    assert len(verifier) >= 43
    assert verifier not in str(answer.body)
    assert flags(answer, LOGIN.name) == [
        "HttpOnly",
        "Max-Age=600",
        "Path=/v1/session/operator",
        "SameSite=strict",
        "Secure",
    ]


def test_every_login_has_its_own_secrets(api: Api) -> None:
    logins = [cookie(api.call("POST", START), LOGIN.name) for _ in range(20)]

    parts = [part for each in logins for part in each.split("=", 1)[1].split(".")]
    assert len(set(parts)) == 40


def test_the_refresh_token_of_an_operator_only_leaves_in_a_cookie(
    api: Api, login: FakeLogin
) -> None:
    answer = log_in(api, login)

    [token] = login.sessions
    assert cookie(answer, OPERATOR_SESSION.name) == f"{OPERATOR_SESSION.name}={token}"
    assert flags(answer, OPERATOR_SESSION.name) == [
        "HttpOnly",
        "Max-Age=28800",
        "Path=/v1/session/operator",
        "SameSite=strict",
        "Secure",
    ]
    assert token not in str(answer.body)
    assert "Max-Age=0" in flags(answer, LOGIN.name)


@pytest.mark.parametrize("cookies", [[], ["another"]], ids=["no cookie", "another login"])
def test_a_login_only_works_in_the_browser_that_started_it(
    api: Api, login: FakeLogin, cookies: list[str]
) -> None:
    came_back = login.log_in(api.call("POST", START).body["url"])
    others = [cookie(api.call("POST", START), LOGIN.name) for _ in cookies]

    answer = api.call("POST", SESSION, body=came_back, cookies=others)

    assert refusal(answer) == LOGIN_FAILED
    assert (login.asked, answer.cookies) == ([], [])


def test_a_code_works_once(api: Api, login: FakeLogin) -> None:
    started = api.call("POST", START)
    came_back = login.log_in(started.body["url"])
    cookies = [cookie(started, LOGIN.name)]

    answers = [api.call("POST", SESSION, body=came_back, cookies=cookies) for _ in range(2)]

    assert answers[0].status == 200
    assert refusal(answers[1]) == LOGIN_FAILED


def test_a_code_needs_the_proof_of_its_own_login(api: Api, login: FakeLogin) -> None:
    started = api.call("POST", START)
    came_back = login.log_in(started.body["url"])
    state, _ = cookie(started, LOGIN.name).split(".")

    answer = api.call("POST", SESSION, body=came_back, cookies=[f"{state}.{'a' * 64}"])

    assert refusal(answer) == LOGIN_FAILED
    assert login.sessions == {}


@pytest.mark.parametrize(
    "user",
    [User(groups=()), User(groups=("guest",)), User(ways=("pwd",)), User(ways=())],
    ids=["no role", "guest", "no second factor", "nothing about a second factor"],
)
def test_nobody_else_gets_a_session(api: Api, login: FakeLogin, user: User) -> None:
    answer = log_in(api, login, user)

    assert refusal(answer) == NOT_ALLOWED
    assert answer.cookies == []
    assert login.sessions == {}


@pytest.mark.parametrize("ways", [("pwd",), ()], ids=["only a password", "nothing"])
def test_an_operator_without_a_second_factor_is_refused_on_every_route(
    api: Api, ways: tuple[str, ...]
) -> None:
    claims = claims_in(User(ways=ways).token)

    answer = api.call("GET", "/v1/admin/customers", claims=claims)

    assert refusal(answer) == NOT_ALLOWED


def test_the_session_of_an_operator_goes_on_with_a_new_cookie_each_time(
    api: Api, login: FakeLogin
) -> None:
    first = cookie(log_in(api, login), OPERATOR_SESSION.name)

    answer = api.call("POST", REFRESH, cookies=[first])
    second = cookie(answer, OPERATOR_SESSION.name)

    assert (answer.status, answer.body["expires_in"]) == (200, 900)
    assert claims_in(answer.body["access_token"])["username"] == "paul"
    assert second != first
    assert api.call("POST", REFRESH, cookies=[second]).status == 200
    for old in ([first], []):
        over = api.call("POST", REFRESH, cookies=old)
        assert refusal(over) == SESSION_OVER
        assert over.body["detail"].startswith("Log in again")


def test_a_session_ends_when_the_role_is_taken_away(api: Api, login: FakeLogin) -> None:
    session = cookie(log_in(api, login), OPERATOR_SESSION.name)
    login.sessions = dict.fromkeys(login.sessions, User(groups=()))

    assert refusal(api.call("POST", REFRESH, cookies=[session])) == SESSION_OVER
    assert not login.sessions


def test_logging_out_ends_the_session(api: Api, login: FakeLogin) -> None:
    session = cookie(log_in(api, login), OPERATOR_SESSION.name)

    answer = api.call("DELETE", SESSION, cookies=[session])

    assert answer.status == 200
    assert "Max-Age=0" in flags(answer, OPERATOR_SESSION.name)
    assert login.sessions == {}
    assert refusal(api.call("POST", REFRESH, cookies=[session])) == SESSION_OVER


def test_the_login_page_logs_out_too_and_sends_the_browser_back(api: Api) -> None:
    address = urlsplit(api.call("DELETE", SESSION).body["url"])

    assert f"{address.scheme}://{address.netloc}{address.path}" == f"{LOGIN_URL}/logout"
    assert dict(parse_qsl(address.query)) == {
        "client_id": OPERATOR_CLIENT,
        "logout_uri": OPERATOR_PAGE,
    }


def test_logging_out_with_a_token_that_can_not_end_is_no_error(api: Api, login: FakeLogin) -> None:
    token = log_in(api, login).body["access_token"]

    answer = api.call("DELETE", SESSION, cookies=[f"{OPERATOR_SESSION.name}={token}"])

    assert answer.status == 200
    assert "Max-Age=0" in flags(answer, OPERATOR_SESSION.name)
    assert {line["level"] for line in api.log} == {"INFO"}


def test_logging_out_without_a_session_changes_nothing(api: Api, login: FakeLogin) -> None:
    assert api.call("DELETE", SESSION).status == 200
    assert login.asked == []


@pytest.mark.parametrize("error", ["invalid_client", "invalid_request", "unauthorized_client"])
def test_a_wrong_setting_is_our_own_error(api: Api, login: FakeLogin, error: str) -> None:
    session = cookie(log_in(api, login), OPERATOR_SESSION.name)
    login.broken = error

    answer = api.call("POST", REFRESH, cookies=[session])

    assert refusal(answer) == (500, f"{DOCS}#server-error")
    assert answer.cookies == []


@pytest.mark.parametrize(
    "call",
    [
        {"method": "POST", "path": REFRESH, "cookies": [f"{OPERATOR_SESSION.name}=not a token"]},
        {"method": "POST", "path": REFRESH, "cookies": [f"{OPERATOR_SESSION.name}=caf\xe9"]},
        {"method": "DELETE", "path": SESSION, "cookies": [f"{OPERATOR_SESSION.name}=not a token"]},
        {"method": "POST", "path": SESSION, "body": {"code": "", "state": "a"}},
        {"method": "POST", "path": SESSION, "body": {"code": "a", "state": "not a state"}},
        {"method": "POST", "path": SESSION, "body": {"code": "a", "state": "\u00e9"}},
        {
            "method": "POST",
            "path": SESSION,
            "body": {"code": "a", "state": "a"},
            "cookies": [f"{LOGIN.name}=without a dot"],
        },
    ],
)
def test_what_can_not_be_from_a_login_is_never_sent_to_cognito(
    api: Api, login: FakeLogin, call: dict[str, Any]
) -> None:
    answer = api.call(**call)

    assert refusal(answer) == (422, f"{DOCS}#invalid-request")
    assert "not a" not in str(answer.body)
    assert login.asked == []


def test_the_log_says_who_logged_in_and_never_how(api: Api, login: FakeLogin) -> None:
    answers = [log_in(api, login), log_in(api, login, User("eve", groups=()))]
    answers.append(api.call("POST", REFRESH, cookies=[cookie(answers[0], OPERATOR_SESSION.name)]))

    written = api.output.getvalue()
    lines = [(line["message"], line.get("operator"), line.get("problem")) for line in api.log]
    assert ("An operator logged in", "paul", None) in lines
    assert ("Answered a request", "eve", "not-allowed") in lines
    secrets = {value for _, form in login.asked for value in form.values()} - {
        OPERATOR_CLIENT,
        OPERATOR_PAGE,
        "authorization_code",
        "refresh_token",
    }
    tokens = {answer.body.get("access_token", "none") for answer in answers} - {"none"}
    assert len(secrets) >= 6
    assert not {each for each in secrets | tokens | set(login.sessions) if each in written}
