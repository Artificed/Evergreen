from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Cookie, Response

from evergreen.adapters.login_page import LoginRefusedError, LoginTry
from evergreen.api.auth import PUBLIC, Role, read_caller, read_claims
from evergreen.api.cookies import COOKIE_SHAPE, LOGIN, OPERATOR_SESSION
from evergreen.api.errors import Problem
from evergreen.api.models import AccessToken, LoginCode, NextPage, OperatorSession
from evergreen.api.services import ServicesDep
from evergreen.log import logger

LOG_IN_AGAIN = "Log in again with POST /v1/session/operator/start."

Session = Annotated[str | None, Cookie(alias=OPERATOR_SESSION.name, pattern=COOKIE_SHAPE)]
StartedLogin = Annotated[
    str | None, Cookie(alias=LOGIN.name, pattern=r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
]

login = APIRouter(prefix="/v1/session/operator", tags=["Operator login"])


@login.post("/start", summary="Start a login", openapi_extra=PUBLIC)
def start_login(response: Response, services: ServicesDep) -> NextPage:
    started = LoginTry.new()
    LOGIN.keep(response, f"{started.state}.{started.verifier}")
    return NextPage(url=services.login_page.address(started))


@login.post("", summary="Finish a login", openapi_extra=PUBLIC)
def finish_login(
    came_back: LoginCode, response: Response, services: ServicesDep, saved: StartedLogin = None
) -> OperatorSession:
    started = LoginTry(*saved.split(".")) if saved else None
    if started is None or not compare_digest(started.state, came_back.state):
        logger.warning("A login came back that this browser didn't start")
        raise Problem("login-failed")
    try:
        tokens = services.login_page.finish(came_back.code, started)
    except LoginRefusedError:
        logger.warning("Cognito didn't accept the code of a login")
        raise Problem("login-failed") from None

    who = read_caller(read_claims(tokens.access))
    logger.append_keys(operator=who.id)
    if Role.OPERATOR not in who.groups:
        services.login_page.end(tokens.refresh)
        raise Problem("not-allowed")
    logger.info("An operator logged in")
    LOGIN.forget(response)
    OPERATOR_SESSION.keep(response, tokens.refresh)
    return OperatorSession(
        access_token=tokens.access,
        expires_in=tokens.expires_in,
        expires_at=services.clock() + OPERATOR_SESSION.lasts,
    )


@login.post("/refresh", summary="Get a new access token", openapi_extra=PUBLIC)
def refresh_login(response: Response, services: ServicesDep, token: Session = None) -> AccessToken:
    if token is None:
        raise Problem("session-over", LOG_IN_AGAIN)
    try:
        tokens = services.login_page.refresh(token)
    except LoginRefusedError:
        raise Problem("session-over", LOG_IN_AGAIN) from None
    if Role.OPERATOR not in read_caller(read_claims(tokens.access)).groups:
        services.login_page.end(tokens.refresh)
        raise Problem("session-over", LOG_IN_AGAIN)
    OPERATOR_SESSION.keep(response, tokens.refresh)
    return AccessToken(access_token=tokens.access, expires_in=tokens.expires_in)


@login.delete("", summary="Log out", openapi_extra=PUBLIC)
def end_login(response: Response, services: ServicesDep, token: Session = None) -> NextPage:
    if token:
        services.login_page.end(token)
    OPERATOR_SESSION.forget(response)
    return NextPage(url=services.login_page.logout_address())
