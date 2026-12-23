from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any

from fastapi import Depends, Request, Security
from fastapi.security import HTTPBearer

from evergreen.api.errors import Problem

PUBLIC: dict[str, Any] = {"security": []}


class Role(StrEnum):
    GUEST = "guest"
    OPERATOR = "operator"


@dataclass(frozen=True, slots=True)
class Caller:
    id: str
    groups: frozenset[str]


def token_of(role: Role, description: str) -> HTTPBearer:
    return HTTPBearer(
        scheme_name=role, bearerFormat="JWT", description=description, auto_error=False
    )


guest_token = token_of(Role.GUEST, "The access token of a demo account")
operator_token = token_of(Role.OPERATOR, "The access token of an operator")


def read_groups(claim: Any) -> frozenset[str]:  # noqa: ANN401
    names = claim if isinstance(claim, list) else str(claim or "").strip("[]").split()
    return frozenset(names)


def caller(request: Request, *allowed: Role) -> Caller:
    context = request.scope.get("aws.event", {}).get("requestContext", {})
    claims = context.get("authorizer", {}).get("jwt", {}).get("claims", {})
    if claims.get("token_use") != "access":
        raise Problem("login-needed")
    who = Caller(claims["username"], read_groups(claims.get("cognito:groups")))
    if who.groups.isdisjoint(allowed):
        raise Problem("not-allowed")
    return who


def guest(request: Request, _token: Annotated[object, Security(guest_token)]) -> Caller:
    return caller(request, Role.GUEST)


def operator(request: Request, _token: Annotated[object, Security(operator_token)]) -> Caller:
    return caller(request, Role.OPERATOR)


def anybody(
    request: Request,
    _guest: Annotated[object, Security(guest_token)],
    _operator: Annotated[object, Security(operator_token)],
) -> Caller:
    return caller(request, *Role)


Guest = Annotated[Caller, Depends(guest)]
Operator = Annotated[Caller, Depends(operator)]
Anybody = Annotated[Caller, Depends(anybody)]
