import os

import pytest
from http_client import API, PAGE, request, wait_until


def test_the_new_release_answers() -> None:
    expected = {"environment": os.environ["ENVIRONMENT"], "release": os.environ["RELEASE"]}

    wait_until(lambda: request("GET", f"{PAGE}/v1/version").json() == expected)

    assert request("GET", f"{PAGE}/v1/version").json() == expected


def test_nobody_gets_around_the_site() -> None:
    guess = {"x-origin-secret": "a guess", "x-visitor-address": "192.0.2.1"}

    response = request("GET", f"{API}/v1/version", headers=guess)

    assert response.status_code == 403
    assert response.json()["type"].endswith("#wrong-address")


@pytest.mark.parametrize("path", ["/", "/docs", "/openapi.json"])
def test_only_the_listed_routes_are_public(path: str) -> None:
    assert request("GET", f"{API}{path}").status_code == 404
