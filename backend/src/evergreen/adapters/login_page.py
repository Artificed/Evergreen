import secrets
from base64 import urlsafe_b64encode
from contextlib import suppress
from dataclasses import dataclass, field
from hashlib import sha256
from http import HTTPStatus
from typing import Self
from urllib.parse import urlencode

import requests

from evergreen.adapters.cognito_users import Tokens

CONNECT_SECONDS = 2
READ_SECONDS = 5
NOT_ACCEPTED = {"invalid_grant", "unsupported_token_type"}


class LoginRefusedError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class LoginTry:
    state: str = field(repr=False)
    verifier: str = field(repr=False)

    @classmethod
    def new(cls) -> Self:
        return cls(secrets.token_urlsafe(24), secrets.token_urlsafe(48))

    @property
    def challenge(self) -> str:
        digest = sha256(self.verifier.encode()).digest()
        return urlsafe_b64encode(digest).decode().rstrip("=")


class LoginPage:
    def __init__(self, url: str, client_id: str, back_to: str) -> None:
        self._url = url
        self._client_id = client_id
        self._back_to = back_to

    def address(self, login: LoginTry) -> str:
        query = {
            "response_type": "code",
            "client_id": self._client_id,
            "redirect_uri": self._back_to,
            "state": login.state,
            "code_challenge": login.challenge,
            "code_challenge_method": "S256",
            "prompt": "login",
        }
        return f"{self._url}/oauth2/authorize?{urlencode(query)}"

    def logout_address(self) -> str:
        query = {"client_id": self._client_id, "logout_uri": self._back_to}
        return f"{self._url}/logout?{urlencode(query)}"

    def finish(self, code: str, login: LoginTry) -> Tokens:
        return self._tokens(
            grant_type="authorization_code",
            code=code,
            code_verifier=login.verifier,
            redirect_uri=self._back_to,
        )

    def refresh(self, token: str) -> Tokens:
        return self._tokens(grant_type="refresh_token", refresh_token=token)

    def end(self, token: str) -> None:
        with suppress(LoginRefusedError):
            self._post("revoke", token=token)

    def _tokens(self, **fields: str) -> Tokens:
        answer = self._post("token", **fields).json()
        return Tokens(answer["access_token"], answer["refresh_token"], answer["expires_in"])

    def _post(self, action: str, **fields: str) -> requests.Response:
        answer = requests.post(
            f"{self._url}/oauth2/{action}",
            data={"client_id": self._client_id, **fields},
            timeout=(CONNECT_SECONDS, READ_SECONDS),
            allow_redirects=False,
        )
        refused = answer.status_code == HTTPStatus.BAD_REQUEST
        if refused and answer.json().get("error") in NOT_ACCEPTED:
            raise LoginRefusedError
        answer.raise_for_status()
        return answer
