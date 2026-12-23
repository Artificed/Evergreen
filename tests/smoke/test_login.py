from urllib.parse import urljoin, urlsplit

import pytest
from asking import PAGE, ask, wait_for


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer made.up.token"}], ids=["missing", "made-up"]
)
@pytest.mark.parametrize(("method", "path"), [("GET", "/v1/me"), ("POST", "/v1/checkout")])
def test_api_gateway_refuses_a_request_without_a_good_token(
    method: str, path: str, headers: dict[str, str]
) -> None:
    wait_for(lambda: ask(f"{PAGE}{path}", method, headers).status == 401)

    answer = ask(f"{PAGE}{path}", method, headers)

    assert (answer.status, answer.json) == (401, {"message": "Unauthorized"})


def test_operators_reach_the_login_page() -> None:
    start = f"{PAGE}/v1/session/operator/start"
    wait_for(lambda: ask(start, "POST").status == 200)

    address = ask(start, "POST").json["url"]
    answer = ask(address)
    login_page = urljoin(address, answer.headers["location"])

    assert (answer.status, urlsplit(login_page).path) == (302, "/login")
    assert ask(login_page).status == 200


def test_operators_come_back_from_the_logout_page() -> None:
    end = f"{PAGE}/v1/session/operator"
    wait_for(lambda: ask(end, "DELETE").status == 200)

    answer = ask(ask(end, "DELETE").json["url"])

    assert (answer.status, answer.headers["location"]) == (302, f"{PAGE}/operator")
