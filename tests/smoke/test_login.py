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
    wait_until(lambda: request(method, f"{PAGE}{path}", headers=headers).status_code == 401)

    response = request(method, f"{PAGE}{path}", headers=headers)

    assert (response.status_code, response.json()) == (401, {"message": "Unauthorized"})


def test_operators_reach_the_login_page() -> None:
    start = f"{PAGE}/v1/session/operator/start"
    wait_until(lambda: request("POST", start).status_code == 200)

    address = request("POST", start).json()["url"]
    response = request("GET", address)
    login_page = urljoin(address, response.headers["location"])

    assert (response.status_code, urlsplit(login_page).path) == (302, "/login")
    assert request("GET", login_page).status_code == 200


def test_operators_come_back_from_the_logout_page() -> None:
    end = f"{PAGE}/v1/session/operator"
    wait_until(lambda: request("DELETE", end).status_code == 200)

    response = request("GET", request("DELETE", end).json()["url"])

    assert (response.status_code, response.headers["location"]) == (302, f"{PAGE}/operator")
