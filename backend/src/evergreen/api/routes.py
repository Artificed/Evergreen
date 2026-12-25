import os
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Cookie, Path, Response

from evergreen.api.auth import PUBLIC
from evergreen.api.cookies import COOKIE_SHAPE, GUEST_SESSION
from evergreen.api.cursors import Cursor, Limit, to_cursor, to_position
from evergreen.api.errors import Problem
from evergreen.api.health import SiteHealth
from evergreen.api.idempotency import Once
from evergreen.api.models import (
    AccessToken,
    AssistantQuestion,
    AssistantQuestions,
    CancelResult,
    ChangePreview,
    ChangeRequest,
    ChangeResult,
    Checkout,
    DemoAccount,
    DemoSession,
    ExperimentState,
    FailPaymentResult,
    FeatureAccess,
    InboxPage,
    InvoicePage,
    Me,
    PersonAnswer,
    PlanRequest,
    Portal,
    QuestionRequest,
    RefundDecision,
    RefundRequest,
    TimelinePage,
    TimeRequest,
    TimeResult,
    Version,
    feature_access,
)
from evergreen.api.questions import QuestionDetails
from evergreen.api.services import Account, Repeatable, Services, ServicesDep, Visitor
from evergreen.domain.customers import Customer, access_now
from evergreen.domain.experiments import ExperimentKind
from evergreen.domain.plans import Feature

site = APIRouter(prefix="/v1", tags=["Site"])
demo = APIRouter(prefix="/v1", tags=["Demo"])
account = APIRouter(prefix="/v1", tags=["Account"])
subscription = APIRouter(prefix="/v1", tags=["Subscription"])
assistant = APIRouter(prefix="/v1", tags=["Assistant"])

SavedId = Annotated[str, Path(max_length=255, pattern=r"^[A-Za-z0-9_-]+$")]


@site.get("/version", summary="Get the environment and the release", openapi_extra=PUBLIC)
def version() -> Version:
    return Version(environment=os.environ["ENVIRONMENT"], release=os.environ["RELEASE"])


@site.get("/health", summary="Get the health of the site", openapi_extra=PUBLIC)
def health(services: ServicesDep) -> SiteHealth:
    reports = services.reports
    return SiteHealth.of(reports.health(), reports.comparison(), for_operators=False)


@demo.post(
    "/demo/session",
    summary="Start a demo account",
    status_code=HTTPStatus.CREATED,
    openapi_extra=PUBLIC,
)
def start_demo(
    response: Response, visitor: Visitor, services: ServicesDep, once: Repeatable
) -> DemoSession:
    def create() -> DemoAccount:
        customer = services.accounts.create(visitor)
        return DemoAccount.model_validate(
            {"customer_id": customer.id, "expires_at": customer.expires_at}
        )

    created = once.run("start-demo", visitor, create, DemoAccount)
    tokens = services.users.sign_in(created.customer_id)
    GUEST_SESSION.keep(response, tokens.refresh)
    return DemoSession(
        access_token=tokens.access,
        expires_in=tokens.expires_in,
        customer_id=created.customer_id,
        expires_at=created.expires_at,
    )


@demo.post("/demo/time", summary="Skip a day, a week or the time until the next payment")
def skip_time(
    wanted: TimeRequest, customer: Account, services: ServicesDep, once: Repeatable
) -> TimeResult:
    def skip() -> TimeResult:
        return TimeResult(moving_to=services.controls.skip(customer, wanted.skip))

    return once.run("skip-time", customer.id, skip, TimeResult, wanted)


@demo.post("/demo/fail-payment", summary="Let the next payment fail")
def fail_payment(customer: Account, services: ServicesDep, once: Repeatable) -> FailPaymentResult:
    def fail() -> FailPaymentResult:
        services.controls.fail_the_next_payment(customer)
        return FailPaymentResult(next_payment_fails=True)

    return once.run("fail-payment", customer.id, fail, FailPaymentResult)


def start_experiment(
    kind: ExperimentKind, customer: Customer, services: Services, once: Once
) -> ExperimentState:
    def start() -> ExperimentState:
        return ExperimentState.of(services.experiments.start(customer, kind))

    return once.run(kind.value, customer.id, start, ExperimentState)


@demo.post("/demo/resend", summary="Send the last event again")
def resend(customer: Account, services: ServicesDep, once: Repeatable) -> ExperimentState:
    return start_experiment(ExperimentKind.RESEND, customer, services, once)


@demo.post("/demo/shuffle", summary="Shuffle the events and send them again")
def shuffle(customer: Account, services: ServicesDep, once: Repeatable) -> ExperimentState:
    return start_experiment(ExperimentKind.SHUFFLE, customer, services, once)


@demo.post("/demo/crash", summary="Crash the processor in the middle of an event")
def crash(customer: Account, services: ServicesDep, once: Repeatable) -> ExperimentState:
    return start_experiment(ExperimentKind.CRASH, customer, services, once)


@demo.post(
    "/demo/refunds/{invoice_id}/decision", summary="Approve or reject a refund without an operator"
)
def decide_own_refund(
    invoice_id: SavedId,
    wanted: RefundDecision,
    customer: Account,
    services: ServicesDep,
    once: Repeatable,
) -> RefundRequest:
    def decide() -> RefundRequest:
        approved = wanted.approved
        return RefundRequest.of(services.refunds.decide(customer, invoice_id, approved=approved))

    owner = f"{customer.id} {invoice_id}"
    return once.run("decide-own-refund", owner, decide, RefundRequest, wanted)


@demo.post("/demo/questions/{question_id}/answer", summary="Answer a question without an operator")
def answer_own_question(
    question_id: SavedId,
    wanted: PersonAnswer,
    customer: Account,
    services: ServicesDep,
    once: Repeatable,
) -> AssistantQuestion:
    def send() -> AssistantQuestion:
        return as_answer(services.questions.answer(customer, question_id, wanted.text))

    owner = f"{customer.id} {question_id}"
    return once.run("answer-own-question", owner, send, AssistantQuestion, wanted)


@demo.post("/session/refresh", summary="Get a new access token", openapi_extra=PUBLIC)
def refresh_session(
    response: Response,
    services: ServicesDep,
    token: Annotated[str | None, Cookie(alias=GUEST_SESSION.name, pattern=COOKIE_SHAPE)] = None,
) -> AccessToken:
    if token is None:
        raise Problem("session-over")
    tokens = services.users.refresh(token)
    GUEST_SESSION.keep(response, tokens.refresh)
    return AccessToken(access_token=tokens.access, expires_in=tokens.expires_in)


@account.get("/me", summary="Get the plan and the access of the account")
def me(customer: Account, services: ServicesDep) -> Me:
    return Me.of(customer, services.clock())


@account.get("/access/{feature}", summary="Check the access to a feature")
def access(feature: Feature, customer: Account, services: ServicesDep) -> FeatureAccess:
    listed = feature_access(access_now(customer.state, services.clock()))
    return next(each for each in listed if each.feature is feature)


@account.get("/invoices", summary="List the invoices")
def invoices(
    customer: Account, services: ServicesDep, limit: Limit = 20, cursor: Cursor = None
) -> InvoicePage:
    page = services.store.newest(customer.id, "INVOICE", limit, to_position(cursor))
    return InvoicePage.model_validate(
        {"items": page.items, "next_cursor": to_cursor(page.next_position)}
    )


@account.get("/timeline", summary="List what happened to the account")
def timeline(
    customer: Account, services: ServicesDep, limit: Limit = 20, cursor: Cursor = None
) -> TimelinePage:
    page = services.store.newest(customer.id, "TIMELINE", limit, to_position(cursor))
    return TimelinePage.model_validate(
        {"items": page.items, "next_cursor": to_cursor(page.next_position)}
    )


@account.get("/inbox", summary="List the emails")
def inbox(
    customer: Account, services: ServicesDep, limit: Limit = 20, cursor: Cursor = None
) -> InboxPage:
    page = services.store.newest(customer.id, "INBOX", limit, to_position(cursor))
    return InboxPage.model_validate(
        {"items": page.items, "next_cursor": to_cursor(page.next_position)}
    )


@subscription.post("/checkout", summary="Open Stripe's checkout for a plan")
def start_checkout(
    wanted: PlanRequest, customer: Account, services: ServicesDep, once: Repeatable
) -> Checkout:
    def start() -> Checkout:
        return Checkout.of(services.subscriptions.start(customer, wanted.choice))

    return once.run("start-checkout", customer.id, start, Checkout, wanted)


@subscription.post("/portal", summary="Open Stripe's page for another card")
def open_portal(customer: Account, services: ServicesDep) -> Portal:
    return Portal(url=services.subscriptions.open_portal(customer))


@subscription.post("/subscription/preview", summary="Get the price of a plan change")
def preview_change(wanted: PlanRequest, customer: Account, services: ServicesDep) -> ChangePreview:
    return ChangePreview.of(services.subscriptions.preview(customer, wanted.choice))


@subscription.post("/subscription/change", summary="Change the plan")
def change_plan(
    wanted: ChangeRequest, customer: Account, services: ServicesDep, once: Repeatable
) -> ChangeResult:
    def change() -> ChangeResult:
        return ChangeResult.of(*services.subscriptions.change(customer, str(wanted.preview_id)))

    return once.run("change-plan", customer.id, change, ChangeResult, wanted)


@subscription.post(
    "/subscription/cancel", summary="Cancel the subscription at the end of the period"
)
def cancel_subscription(customer: Account, services: ServicesDep, once: Repeatable) -> CancelResult:
    def cancel() -> CancelResult:
        return CancelResult.of(services.subscriptions.set_to_cancel(customer, cancel=True))

    return once.run("cancel-subscription", customer.id, cancel, CancelResult)


@subscription.post("/subscription/resume", summary="Undo the cancellation")
def resume_subscription(customer: Account, services: ServicesDep, once: Repeatable) -> CancelResult:
    def resume() -> CancelResult:
        return CancelResult.of(services.subscriptions.set_to_cancel(customer, cancel=False))

    return once.run("resume-subscription", customer.id, resume, CancelResult)


def as_answer(found: QuestionDetails) -> AssistantQuestion:
    return AssistantQuestion.of(found.row, found.state, found.refund)


@assistant.get("/assistant/questions", summary="List the questions and answers")
def assistant_questions(customer: Account, services: ServicesDep) -> AssistantQuestions:
    found, left = services.questions.every(customer)
    return AssistantQuestions(items=list(map(as_answer, found)), left=left)


@assistant.post(
    "/assistant/questions", summary="Ask the assistant", status_code=HTTPStatus.ACCEPTED
)
def ask_the_assistant(
    wanted: QuestionRequest, customer: Account, services: ServicesDep, once: Repeatable
) -> AssistantQuestion:
    def ask() -> AssistantQuestion:
        return as_answer(services.questions.ask(customer, wanted.text))

    return once.run("ask-the-assistant", customer.id, ask, AssistantQuestion, wanted)


@assistant.post("/assistant/questions/{question_id}/person", summary="Send a question to a person")
def ask_a_person(
    question_id: SavedId, customer: Account, services: ServicesDep
) -> AssistantQuestion:
    return as_answer(services.questions.send_to_a_person(customer, question_id))
