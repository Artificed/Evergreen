from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any

from fastapi import Depends, Request, Security
from fastapi.security import HTTPBearer

from evergreen.api.errors import Problem
from evergreen.api.log import logger

access_token = HTTPBearer(auto_error=False, bearerFormat="JWT")


class Role(StrEnum):
    GUEST = "guest"
    OPERATOR = "operator"


@dataclass(frozen=True, slots=True)
class Caller:
    id: str
    groups: frozenset[str]


def read_groups(claim: Any) -> frozenset[str]:  # noqa: ANN401
    names = claim if isinstance(claim, list) else str(claim or "").strip("[]").split()
    return frozenset(names)


def caller(request: Request, _token: Annotated[object, Security(access_token)]) -> Caller:
    context = request.scope.get("aws.event", {}).get("requestContext", {})
    claims = context.get("authorizer", {}).get("jwt", {}).get("claims", {})
    if claims.get("token_use") != "access":
        raise Problem("login-needed")
    logger.append_keys(customer=claims["username"])
    return Caller(claims["username"], read_groups(claims.get("cognito:groups")))


def only(role: Role) -> Callable[[Caller], Caller]:
    def check(who: Annotated[Caller, Depends(caller)]) -> Caller:
        if role not in who.groups:
            raise Problem("not-allowed")
        return who

    return check


Guest = Annotated[Caller, Depends(only(Role.GUEST))]
