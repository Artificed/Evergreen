import os

import pytest
from asking import API, PAGE, ask, wait_for


def test_the_new_release_answers() -> None:
    expected = {
        "message": "Hello from Evergreen",
        "environment": os.environ["ENVIRONMENT"],
        "release": os.environ["RELEASE"],
    }

    wait_for(lambda: ask(f"{PAGE}/v1/hello").json == expected)

    assert ask(f"{PAGE}/v1/hello").json == expected


def test_nobody_gets_around_the_site() -> None:
    guess = {"x-origin-secret": "a guess", "x-visitor-address": "192.0.2.1"}

    answer = ask(f"{API}/v1/hello", headers=guess)

    assert answer.status == 403
    assert answer.json["type"].endswith("#wrong-address")


@pytest.mark.parametrize("path", ["/", "/docs", "/openapi.json"])
def test_only_the_listed_routes_are_public(path: str) -> None:
    assert ask(f"{API}{path}").status == 404
