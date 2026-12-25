import os
import time
from collections.abc import Callable

import requests

API = os.environ["API_URL"]
PAGE = os.environ["PAGE_URL"]
MAX_WAIT_SECONDS = 120


def request(
    method: str, url: str, headers: dict[str, str] | None = None, json: object = None
) -> requests.Response:
    return requests.request(
        method,
        url,
        headers={"User-Agent": "Evergreen smoke tests", **(headers or {})},
        json=json,
        timeout=10,
        allow_redirects=False,
    )


def wait_until(is_ready: Callable[[], bool]) -> None:
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            if is_ready():
                return
        except OSError, ValueError:
            pass
        time.sleep(1)
