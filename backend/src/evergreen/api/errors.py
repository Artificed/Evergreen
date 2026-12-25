from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

DOCS = "https://github.com/Artificed/Evergreen/blob/main/docs/errors.md"


@dataclass(frozen=True, slots=True)
class Kind:
    status: HTTPStatus
    title: str
    detail: str


KINDS = {
    "account-gone": Kind(
        HTTPStatus.GONE,
        "The demo account is gone",
        "A demo account lasts 24 hours. A new one starts with POST /v1/demo/session.",
    ),
    "already-subscribed": Kind(
        HTTPStatus.CONFLICT,
        "The customer already has a subscription",
        "Change the plan with POST /v1/subscription/preview and /v1/subscription/change.",
    ),
    "billing-unavailable": Kind(
        HTTPStatus.SERVICE_UNAVAILABLE,
        "There is no answer from Stripe",
        "The request may have worked anyway. Look at the account before sending it again.",
    ),
    "change-in-progress": Kind(
        HTTPStatus.CONFLICT,
        "Another change is still running",
        "Only one change at a time is possible. Look at the plan again before trying once more.",
    ),
    "clock-moving": Kind(
        HTTPStatus.CONFLICT,
        "The test clock is still moving",
        "GET /v1/me shows moving_to until the clock has arrived. Try again after that.",
    ),
    "customer-not-found": Kind(
        HTTPStatus.NOT_FOUND,
        "There is no customer with this ID",
        "GET /v1/admin/customers shows all customers that this account may see.",
    ),
    "demo-limit": Kind(
        HTTPStatus.TOO_MANY_REQUESTS,
        "There are no demo accounts left today",
        "New demo accounts are possible again after midnight UTC.",
    ),
    "experiment-limit": Kind(
        HTTPStatus.TOO_MANY_REQUESTS,
        "This demo account can't start another experiment",
        "Every demo account has 20. A new one starts with POST /v1/demo/session.",
    ),
    "experiment-running": Kind(
        HTTPStatus.CONFLICT,
        "Another experiment is still running",
        "GET /v1/me shows how far it is. Try again when it's finished.",
    ),
    "invalid-request": Kind(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "The request isn't valid",
        "The list of errors says which fields are wrong.",
    ),
    "key-reused": Kind(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "The Idempotency-Key was used for another request",
        "Use a new key for every new request, and the same key only for the same request.",
    ),
    "login-failed": Kind(
        HTTPStatus.UNAUTHORIZED,
        "The login didn't work",
        "Start again with POST /v1/session/operator/start, in the same browser.",
    ),
    "login-needed": Kind(
        HTTPStatus.UNAUTHORIZED,
        "This needs an access token",
        "Send the access token in the Authorization header.",
    ),
    "no-events": Kind(
        HTTPStatus.CONFLICT,
        "There is no event to send again",
        "Stripe sends the first ones after POST /v1/checkout.",
    ),
    "no-subscription": Kind(
        HTTPStatus.CONFLICT,
        "There is no subscription to change",
        "Start one with POST /v1/checkout.",
    ),
    "not-allowed": Kind(
        HTTPStatus.FORBIDDEN,
        "This account can't do that",
        "The role of this account doesn't allow the request, or the account has no test clock.",
    ),
    "not-found": Kind(
        HTTPStatus.NOT_FOUND,
        "This doesn't exist",
        "There is nothing at this address.",
    ),
    "payment-due": Kind(
        HTTPStatus.CONFLICT,
        "The new month isn't paid yet",
        "Stripe charges it within an hour. The plan can change after that.",
    ),
    "payment-overdue": Kind(
        HTTPStatus.CONFLICT,
        "The last payment failed",
        "Update the card with POST /v1/portal first. This works again after the payment.",
    ),
    "preview-gone": Kind(
        HTTPStatus.CONFLICT,
        "The preview doesn't exist anymore",
        "A preview lasts 15 minutes. Ask for a new one with POST /v1/subscription/preview.",
    ),
    "preview-outdated": Kind(
        HTTPStatus.CONFLICT,
        "The subscription changed after the preview",
        "The price could be different now. Ask for a new preview.",
    ),
    "question-answered": Kind(
        HTTPStatus.CONFLICT,
        "The question doesn't wait for a person",
        "Somebody answered it already. GET /v1/admin/requests shows what still waits.",
    ),
    "question-limit": Kind(
        HTTPStatus.TOO_MANY_REQUESTS,
        "This demo account has no questions left",
        "Every demo account has 10. A new one starts with POST /v1/demo/session.",
    ),
    "question-not-found": Kind(
        HTTPStatus.NOT_FOUND,
        "There is no question with this ID",
        "GET /v1/assistant/questions shows all questions of the account.",
    ),
    "question-waiting": Kind(
        HTTPStatus.CONFLICT,
        "Another question still waits for its answer",
        "GET /v1/assistant/questions shows when the answer is there.",
    ),
    "redrive-running": Kind(
        HTTPStatus.CONFLICT,
        "The failed events are already on their way back",
        "GET /v1/admin/dead-letters shows how far that is. Try again when it's finished.",
    ),
    "refund-decided": Kind(
        HTTPStatus.CONFLICT,
        "Somebody already decided about this refund",
        "GET /v1/assistant/questions and GET /v1/admin/requests show how it went on.",
    ),
    "refund-not-found": Kind(
        HTTPStatus.NOT_FOUND,
        "Nobody asked for a refund of this invoice",
        "GET /v1/admin/requests shows the refunds that wait for a decision.",
    ),
    "refund-too-much": Kind(
        HTTPStatus.CONFLICT,
        "This much can't be given back anymore",
        "A part of the payment became credit after the request, so it can only be rejected.",
    ),
    "request-in-progress": Kind(
        HTTPStatus.CONFLICT,
        "The first request with this Idempotency-Key is still running",
        "Send it again in a moment to get the same answer.",
    ),
    "same-plan": Kind(
        HTTPStatus.CONFLICT,
        "The customer already has this plan",
        "Choose another plan or another number of seats.",
    ),
    "server-error": Kind(
        HTTPStatus.INTERNAL_SERVER_ERROR,
        "Something went wrong",
        "The request ID leads to the details in the logs.",
    ),
    "session-over": Kind(
        HTTPStatus.UNAUTHORIZED,
        "The session is over",
        "A new demo account starts with POST /v1/demo/session.",
    ),
    "set-to-cancel": Kind(
        HTTPStatus.CONFLICT,
        "The subscription is set to cancel",
        "Undo the cancellation with POST /v1/subscription/resume first.",
    ),
    "visitor-limit": Kind(
        HTTPStatus.TOO_MANY_REQUESTS,
        "This network can't start another demo account today",
        "One address gets 10 a day. The next one is possible after midnight UTC.",
    ),
    "wrong-address": Kind(
        HTTPStatus.FORBIDDEN,
        "The API doesn't answer at this address",
        "Send the request to the same path at the address of the page.",
    ),
}


TEXT = {"type": "string"}
PROBLEM_SCHEMA: dict[str, Any] = {
    "title": "Problem",
    "type": "object",
    "required": ["type", "title", "status", "detail", "request_id"],
    "properties": {
        "type": {"type": "string", "enum": [f"{DOCS}#{name}" for name in KINDS]},
        "title": TEXT,
        "status": {"type": "integer"},
        "detail": TEXT,
        "request_id": TEXT,
        "errors": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["field", "message"],
                "properties": {"field": TEXT, "message": TEXT},
            },
        },
    },
}
PROBLEM_RESPONSE: dict[str, Any] = {
    "description": "What went wrong, in the format of RFC 9457",
    "content": {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}},
}


class Problem(Exception):  # noqa: N818
    def __init__(self, name: str, detail: str | None = None, **more: Any) -> None:  # noqa: ANN401
        super().__init__(name)
        self.name = name
        self.kind = KINDS[name]
        self.detail = detail or self.kind.detail
        self.more = more


def request_id(request: Request) -> str:
    event = request.scope.get("aws.event", {})
    return str(event.get("requestContext", {}).get("requestId", "local"))


def answer(request: Request, problem: Problem) -> JSONResponse:
    return JSONResponse(
        {
            "type": f"{DOCS}#{problem.name}",
            "title": problem.kind.title,
            "status": problem.kind.status.value,
            "detail": problem.detail,
            "request_id": request_id(request),
            **problem.more,
        },
        status_code=problem.kind.status,
        media_type="application/problem+json",
    )
