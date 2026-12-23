import json
import os
import time
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

REFUSED = (401, {"message": "Unauthorized"})


def ask(method: str, path: str, headers: dict[str, str]) -> tuple[int, Any]:
    request = Request(  # noqa: S310
        f"{os.environ['BASE_URL']}{path}", headers=headers, method=method
    )
    try:
        with urlopen(request, timeout=10) as response:  # noqa: S310
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer made.up.token"}], ids=["missing", "made-up"]
)
@pytest.mark.parametrize(("method", "path"), [("GET", "/v1/me"), ("POST", "/v1/checkout")])
def test_api_gateway_refuses_a_request_without_a_good_token(
    method: str, path: str, headers: dict[str, str]
) -> None:
    deadline = time.monotonic() + 60
    answer = ask(method, path, headers)
    while answer != REFUSED and time.monotonic() < deadline:
        time.sleep(1)
        answer = ask(method, path, headers)
    assert answer == REFUSED
