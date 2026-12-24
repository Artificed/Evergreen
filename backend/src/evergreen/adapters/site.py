import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http import HTTPStatus
from time import time

import requests
from stripe import WebhookSignature

from evergreen.domain.records import Record

NAME = {"User-Agent": "Evergreen canary"}
CONNECT_SECONDS = 2
READ_SECONDS = 29
MAX_TEXT_LENGTH = 300


class WrongAnswerError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Session:
    token: str = field(repr=False)
    cookies: Mapping[str, str] = field(repr=False)


def check(answer: requests.Response) -> requests.Response:
    if not HTTPStatus(answer.status_code).is_success:
        asked = f"{answer.request.method} {answer.request.path_url}"
        text = answer.text[:MAX_TEXT_LENGTH]
        raise WrongAnswerError(f"{asked} answered with {answer.status_code}: {text}")
    return answer


def login(token: str) -> Mapping[str, str]:
    return {"Authorization": f"Bearer {token}"}


def read_session(answer: requests.Response) -> Session:
    return Session(answer.json()["access_token"], answer.cookies.get_dict())


class Site:
    def __init__(self, url: str) -> None:
        self._url = url

    def start(self) -> tuple[Record, Session]:
        answer = check(self._send("POST", "/v1/demo/session"))
        return answer.json(), read_session(answer)

    def refresh_session(self, cookies: Mapping[str, str]) -> Session | None:
        answer = self._send("POST", "/v1/session/refresh", cookies=cookies)
        if answer.status_code == HTTPStatus.UNAUTHORIZED:
            return None
        return read_session(check(answer))

    def skip_day(self, token: str) -> None:
        answer = self._send("POST", "/v1/demo/time", headers=login(token), body={"skip": "day"})
        if answer.status_code != HTTPStatus.CONFLICT:
            check(answer)

    def ask(self, method: str, path: str, token: str) -> Record:
        answer: Record = check(self._send(method, path, headers=login(token))).json()
        return answer

    def _send(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str] | None = None,
        cookies: Mapping[str, str] | None = None,
        body: Record | None = None,
    ) -> requests.Response:
        return requests.request(
            method,
            f"{self._url}{path}",
            headers={**NAME, **(headers or {})},
            cookies=dict(cookies or {}),
            json=body,
            timeout=(CONNECT_SECONDS, READ_SECONDS),
            allow_redirects=False,
        )


class SignedEvents:
    def __init__(self, url: str, secret: Callable[[], str]) -> None:
        self._url = url
        self._secret = secret

    def deliver(self, event: Record) -> None:
        body = json.dumps(event)
        signature = WebhookSignature.generate_signature_header(body, self._secret(), int(time()))
        check(
            requests.post(
                self._url,
                data=body.encode(),
                headers={
                    **NAME,
                    "Content-Type": "application/json",
                    "Stripe-Signature": signature,
                },
                timeout=(CONNECT_SECONDS, READ_SECONDS),
                allow_redirects=False,
            )
        )
