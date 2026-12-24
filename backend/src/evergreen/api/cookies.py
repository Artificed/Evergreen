from dataclasses import dataclass
from datetime import timedelta

from fastapi import Response

from evergreen.domain.demo import DEMO_LASTS

COOKIE_SHAPE = r"^[A-Za-z0-9_.=-]+$"


@dataclass(frozen=True, slots=True)
class SecretCookie:
    name: str
    path: str
    lasts: timedelta

    def keep(self, response: Response, value: str) -> None:
        response.set_cookie(
            self.name,
            value,
            max_age=int(self.lasts.total_seconds()),
            path=self.path,
            secure=True,
            httponly=True,
            samesite="strict",
        )

    def forget(self, response: Response) -> None:
        response.delete_cookie(
            self.name, path=self.path, secure=True, httponly=True, samesite="strict"
        )


GUEST_SESSION = SecretCookie("__Secure-evergreen-session", "/v1/session", DEMO_LASTS)
OPERATOR_SESSION = SecretCookie(
    "__Secure-evergreen-operator", "/v1/session/operator", timedelta(hours=8)
)
LOGIN = SecretCookie("__Secure-evergreen-login", "/v1/session/operator", timedelta(minutes=10))
