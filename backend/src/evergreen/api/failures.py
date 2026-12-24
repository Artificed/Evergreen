from http import HTTPStatus
from time import perf_counter
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from evergreen.adapters.cognito_users import SessionOverError
from evergreen.adapters.stripe_client import (
    MissingStripeKeyError,
    StripeBusyError,
    StripeDownError,
)
from evergreen.api.errors import Problem, answer
from evergreen.domain.demo import DemoLimitError, VisitorLimitError
from evergreen.domain.refusals import RefusedError
from evergreen.log import log_failure, logger
from evergreen.time_left import OutOfTimeError


def field_errors(error: RequestValidationError) -> list[dict[str, str]]:
    return [
        {"field": ".".join(str(part) for part in each["loc"]), "message": each["msg"]}
        for each in error.errors()
    ]


UNREADABLE = {"field": "body", "message": "The body has to be JSON in UTF-8."}
KNOWN: dict[type[Exception], tuple[str, str | None]] = {
    DemoLimitError: ("demo-limit", None),
    VisitorLimitError: ("visitor-limit", None),
    HTTPException: ("not-found", None),
    SessionOverError: ("session-over", None),
    MissingStripeKeyError: ("billing-unavailable", "This environment has no Stripe key yet."),
    StripeBusyError: (
        "billing-unavailable",
        "Stripe is still busy with this customer. Try again in a few seconds.",
    ),
    StripeDownError: ("billing-unavailable", None),
    OutOfTimeError: ("billing-unavailable", None),
}


def to_problem(error: Exception) -> Problem:
    if isinstance(error, Problem):
        return error
    if isinstance(error, RefusedError):
        return Problem(error.reason)
    if isinstance(error, RequestValidationError):
        return Problem("invalid-request", errors=field_errors(error))
    if isinstance(error, HTTPException) and error.status_code == HTTPStatus.BAD_REQUEST:
        return Problem("invalid-request", errors=[UNREADABLE])
    for kind, (name, detail) in KNOWN.items():
        if isinstance(error, kind):
            return Problem(name, detail)
    return Problem("server-error")


def respond(request: Request, error: Exception) -> JSONResponse:
    problem = to_problem(error)
    logger.append_keys(problem=problem.name)
    if problem.kind.status.is_server_error:
        log_failure("Could not answer a request", error)
    return answer(request, problem)


def log_fields(scope: Scope, status: int, started: float) -> dict[str, Any]:
    route = scope.get("route")
    return {
        "method": scope["method"],
        "route": route.path if route else "unknown",
        "status": status,
        "duration_ms": round((perf_counter() - started) * 1000),
    }


class RequestLogMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = perf_counter()

        async def log_and_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                logger.info(
                    "Answered a request", extra=log_fields(scope, message["status"], started)
                )
            await send(message)

        try:
            await self.app(scope, receive, log_and_send)
        except Exception as error:  # noqa: BLE001
            response = respond(Request(scope), error)
            await response(scope, receive, log_and_send)
