import json
from base64 import urlsafe_b64encode
from contextlib import suppress
from dataclasses import dataclass
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

from api_tools import OPERATOR_CLIENT, OPERATOR_PAGE

SCOPE = "openid evergreen/operate"


@dataclass(frozen=True)
class User:
    name: str = "paul"
    groups: tuple[str, ...] = ("operator",)
    ways: tuple[str, ...] = ("mfa", "otp", "pwd")

    @property
    def token(self) -> str:
        claims = {
            "sub": str(uuid4()),
            "username": self.name,
            "client_id": OPERATOR_CLIENT,
            "scope": SCOPE,
            "token_use": "access",
            **({"cognito:groups": self.groups} if self.groups else {}),
            **({"amr": self.ways} if self.ways else {}),
        }
        parts = ({"alg": "RS256"}, claims)
        encoded = [
            urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=") for part in parts
        ]
        return ".".join([*encoded, "signature"])


class Refused(Exception):  # noqa: N818
    pass


def check(*, fine: bool, error: str) -> None:
    if not fine:
        raise Refused(error)


class FakeLogin:
    def __init__(self) -> None:
        self.codes: dict[str, tuple[str, User]] = {}
        self.sessions: dict[str, User] = {}
        self.access_tokens: list[str] = []
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.broken = ""

    def log_in(self, address: str, user: User | None = None) -> dict[str, str]:
        asked = dict(parse_qsl(urlsplit(address).query))
        assert urlsplit(address).path == "/oauth2/authorize"
        assert (asked["client_id"], asked["redirect_uri"]) == (OPERATOR_CLIENT, OPERATOR_PAGE)
        assert (asked["response_type"], asked["code_challenge_method"]) == ("code", "S256")
        code = str(uuid4())
        self.codes[code] = (asked["code_challenge"], user or User())
        return {"code": code, "state": asked["state"]}

    def session_of(self, user: User) -> dict[str, Any]:
        refresh = f"{uuid4()}.{uuid4()}"
        self.sessions[refresh] = user
        self.access_tokens.append(user.token)
        return {
            "access_token": self.access_tokens[-1],
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expires_in": 900,
        }

    def answer(self, path: str, form: dict[str, str]) -> dict[str, Any]:
        self.asked.append((path, form))
        check(fine=not self.broken, error=self.broken)
        check(fine=form.get("client_id") == OPERATOR_CLIENT, error="invalid_client")
        if path == "/oauth2/revoke":
            check(fine=form["token"] not in self.access_tokens, error="unsupported_token_type")
            self.sessions.pop(form["token"], None)
            return {}
        if form["grant_type"] == "refresh_token":
            check(fine=form["refresh_token"] in self.sessions, error="invalid_grant")
            return self.session_of(self.sessions.pop(form["refresh_token"]))
        check(fine=form["grant_type"] == "authorization_code", error="unsupported_grant_type")
        check(fine=form["code"] in self.codes, error="invalid_grant")
        challenge, user = self.codes.pop(form["code"])
        digest = sha256(form["code_verifier"].encode()).digest()
        proof = urlsafe_b64encode(digest).decode().rstrip("=")
        check(
            fine=(proof, form["redirect_uri"]) == (challenge, OPERATOR_PAGE), error="invalid_grant"
        )
        return self.session_of(user)


def serve(login: FakeLogin) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            assert self.headers["content-type"] == "application/x-www-form-urlencoded"
            form = dict(parse_qsl(self.rfile.read(int(self.headers["content-length"])).decode()))
            status, body = 200, {}
            try:
                body = login.answer(self.path, form)
            except Refused as error:
                status, body = 400, {"error": str(error)}
            text = json.dumps(body).encode() if body else b""
            with suppress(BrokenPipeError):
                self.send_response(status)
                self.send_header("content-length", str(len(text)))
                self.end_headers()
                self.wfile.write(text)

        def log_message(self, *_: object) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)
