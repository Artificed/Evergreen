import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.message import Message
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = os.environ["API_URL"]
PAGE = os.environ["PAGE_URL"]
PATIENCE_SECONDS = 120


@dataclass(frozen=True)
class Answer:
    status: int
    headers: Message
    body: bytes

    @property
    def json(self) -> Any:  # noqa: ANN401
        return json.loads(self.body)


class StayHere(HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None


opener = build_opener(StayHere)


def ask(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> Answer:
    request = Request(url, data=body, headers=headers or {}, method=method)  # noqa: S310
    try:
        with opener.open(request, timeout=10) as response:
            return Answer(response.status, response.headers, response.read())
    except HTTPError as error:
        return Answer(error.code, error.headers, error.read())


def wait_for(right: Callable[[], bool]) -> None:
    deadline = time.monotonic() + PATIENCE_SECONDS
    while time.monotonic() < deadline:
        try:
            if right():
                return
        except OSError, URLError, ValueError:
            pass
        time.sleep(1)
