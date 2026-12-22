import json
import os
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import pytest

BASE_URL = os.environ["BASE_URL"]


def get(path: str) -> dict[str, Any]:
    with urlopen(f"{BASE_URL}{path}", timeout=10) as response:  # noqa: S310
        body: dict[str, Any] = json.load(response)
    return body


def test_the_new_release_answers() -> None:
    expected = {
        "message": "Hello from Evergreen",
        "environment": os.environ["ENVIRONMENT"],
        "release": os.environ["RELEASE"],
    }
    deadline = time.monotonic() + 120
    answer: object = None
    while answer != expected and time.monotonic() < deadline:
        try:
            answer = get("/v1/hello")
        except URLError as error:
            answer = error
            time.sleep(1)
    assert answer == expected


@pytest.mark.parametrize("path", ["/", "/docs", "/openapi.json"])
def test_only_the_listed_routes_are_public(path: str) -> None:
    with pytest.raises(HTTPError, match="404"):
        get(path)
