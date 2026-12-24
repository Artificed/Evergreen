from urllib.parse import urljoin, urlsplit

import pytest
from http_client import PAGE, request, wait_until


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer made.up.token"}], ids=["missing", "made-up"]
)
@pytest.mark.parametrize(("method", "path"), [("GET", "/v1/me"), ("POST", "/v1/checkout")])
def test_api_gateway_refuses_a_request_without_a_good_token(
    method: str, path: str, headers: dict[str, str]
) -> None:
    wait_until(lambda: request(f"{PAGE}{path}", method, headers).status == 401)

    response = request(f"{PAGE}{path}", method, headers)

    assert (response.status, response.json) == (401, {"message": "Unauthorized"})


def test_operators_reach_the_login_page() -> None:
    start = f"{PAGE}/v1/session/operator/start"
    wait_until(lambda: request(start, "POST").status == 200)

    address = request(start, "POST").json["url"]
    response = request(address)
    login_page = urljoin(address, response.headers["location"])

    assert (response.status, urlsplit(login_page).path) == (302, "/login")
    assert request(login_page).status == 200


def test_operators_come_back_from_the_logout_page() -> None:
    end = f"{PAGE}/v1/session/operator"
    wait_until(lambda: request(end, "DELETE").status == 200)

    response = request(request(end, "DELETE").json["url"])

    assert (response.status, response.headers["location"]) == (302, f"{PAGE}/operator")
