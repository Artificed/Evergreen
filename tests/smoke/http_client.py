import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.message import Message
from typing import Any
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = os.environ["API_URL"]
PAGE = os.environ["PAGE_URL"]
MAX_WAIT_SECONDS = 120


@dataclass(frozen=True)
class Response:
    status: int
    headers: Message
    body: bytes

    @property
    def json(self) -> Any:  # noqa: ANN401
        return json.loads(self.body)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None


opener = build_opener(NoRedirect)


def request(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> Response:
    asked = Request(url, data=body, headers=headers or {}, method=method)  # noqa: S310
    try:
        with opener.open(asked, timeout=10) as response:
            return Response(response.status, response.headers, response.read())
    except HTTPError as error:
        return Response(error.code, error.headers, error.read())


def wait_until(is_ready: Callable[[], bool]) -> None:
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            if is_ready():
                return
        except OSError, ValueError:
            pass
        time.sleep(1)
