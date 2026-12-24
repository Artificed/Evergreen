import os
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Cookie, Path, Response

from evergreen.adapters.cognito_users import SessionOverError
from evergreen.api.auth import PUBLIC
from evergreen.api.cookies import COOKIE_SHAPE, GUEST_SESSION
from evergreen.api.cursors import Cursor, Limit, to_cursor, to_position
from evergreen.api.errors import Problem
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
    Hello,
    InboxPage,
    InvoicePage,
    Me,
    PlanRequest,
    Portal,
    QuestionRequest,
    RefundDecision,
    RefundRequest,
    TimelinePage,
    TimeRequest,
    TimeResult,
    feature_access,
)
from evergreen.api.once import Once
from evergreen.api.questions import Shown
from evergreen.api.services import Account, Repeatable, Services, Used, Visitor
from evergreen.domain.customers import Customer, access_now
from evergreen.domain.experiments import ExperimentKind
from evergreen.domain.plans import Feature

v1 = APIRouter(prefix="/v1")

SavedId = Annotated[str, Path(max_length=255, pattern=r"^[A-Za-z0-9_-]+$")]


@v1.get("/hello", openapi_extra=PUBLIC)
def hello() -> Hello:
    return Hello(
        message="Hello from Evergreen",
        environment=os.environ["ENVIRONMENT"],
        release=os.environ["RELEASE"],
    )


@v1.post("/demo/session", status_code=HTTPStatus.CREATED, openapi_extra=PUBLIC)
def start_demo(response: Response, visitor: Visitor, used: Used, once: Repeatable) -> DemoSession:
    def create() -> DemoAccount:
        customer = used.accounts.create(visitor)
        return DemoAccount.read({"customer_id": customer.id, "expires_at": customer.expires_at})

    demo = once.run("start-demo", visitor, create, DemoAccount)
    tokens = used.users.sign_in(demo.customer_id)
    GUEST_SESSION.keep(response, tokens.refresh)
    return DemoSession(
        access_token=tokens.access,
        expires_in=tokens.expires_in,
        customer_id=demo.customer_id,
        expires_at=demo.expires_at,
    )


@v1.post("/demo/time")
def skip_time(wanted: TimeRequest, customer: Account, used: Used, once: Repeatable) -> TimeResult:
    def skip() -> TimeResult:
        return TimeResult(moving_to=used.controls.skip(customer, wanted.skip))

    return once.run("skip-time", customer.id, skip, TimeResult, wanted)


@v1.post("/demo/fail-payment")
def fail_payment(customer: Account, used: Used, once: Repeatable) -> FailPaymentResult:
    def fail() -> FailPaymentResult:
        used.controls.fail_the_next_payment(customer)
        return FailPaymentResult(next_payment_fails=True)

    return once.run("fail-payment", customer.id, fail, FailPaymentResult)


def start_experiment(
    kind: ExperimentKind, customer: Customer, used: Services, once: Once
) -> ExperimentState:
    def start() -> ExperimentState:
        return ExperimentState.of(used.experiments.start(customer, kind))

    return once.run(kind.value, customer.id, start, ExperimentState)


@v1.post("/demo/resend")
def resend(customer: Account, used: Used, once: Repeatable) -> ExperimentState:
    return start_experiment(ExperimentKind.RESEND, customer, used, once)


@v1.post("/demo/shuffle")
def shuffle(customer: Account, used: Used, once: Repeatable) -> ExperimentState:
    return start_experiment(ExperimentKind.SHUFFLE, customer, used, once)


@v1.post("/demo/crash")
def crash(customer: Account, used: Used, once: Repeatable) -> ExperimentState:
    return start_experiment(ExperimentKind.CRASH, customer, used, once)


@v1.post("/demo/refunds/{invoice_id}/decision")
def decide_own_refund(
    invoice_id: SavedId, wanted: RefundDecision, customer: Account, used: Used, once: Repeatable
) -> RefundRequest:
    def decide() -> RefundRequest:
        approved = wanted.approved
        return RefundRequest.of(used.questions.decide(customer, invoice_id, approved=approved))

    owner = f"{customer.id} {invoice_id}"
    return once.run("decide-own-refund", owner, decide, RefundRequest, wanted)


@v1.post("/session/refresh", openapi_extra=PUBLIC)
def refresh_session(
    response: Response,
    used: Used,
    token: Annotated[str | None, Cookie(alias=GUEST_SESSION.name, pattern=COOKIE_SHAPE)] = None,
) -> AccessToken:
    if token is None:
        raise Problem("session-over")
    try:
        tokens = used.users.refresh(token)
    except SessionOverError:
        raise Problem("session-over") from None
    GUEST_SESSION.keep(response, tokens.refresh)
    return AccessToken(access_token=tokens.access, expires_in=tokens.expires_in)


@v1.get("/me")
def me(customer: Account, used: Used) -> Me:
    return Me.of(customer, used.clock())


@v1.get("/access/{feature}")
def access(feature: Feature, customer: Account, used: Used) -> FeatureAccess:
    listed = feature_access(access_now(customer.state, used.clock()))
    return next(each for each in listed if each.feature is feature)


@v1.get("/invoices")
def invoices(
    customer: Account, used: Used, limit: Limit = 20, cursor: Cursor = None
) -> InvoicePage:
    page = used.store.newest(customer.id, "INVOICE", limit, to_position(cursor))
    return InvoicePage.read({"items": page.items, "next_cursor": to_cursor(page.next_position)})


@v1.get("/timeline")
def timeline(
    customer: Account, used: Used, limit: Limit = 20, cursor: Cursor = None
) -> TimelinePage:
    page = used.store.newest(customer.id, "TIMELINE", limit, to_position(cursor))
    return TimelinePage.read({"items": page.items, "next_cursor": to_cursor(page.next_position)})


@v1.get("/inbox")
def inbox(customer: Account, used: Used, limit: Limit = 20, cursor: Cursor = None) -> InboxPage:
    page = used.store.newest(customer.id, "INBOX", limit, to_position(cursor))
    return InboxPage.read({"items": page.items, "next_cursor": to_cursor(page.next_position)})


@v1.post("/checkout")
def start_checkout(
    wanted: PlanRequest, customer: Account, used: Used, once: Repeatable
) -> Checkout:
    def start() -> Checkout:
        return Checkout.of(used.subscriptions.start(customer, wanted.choice))

    return once.run("start-checkout", customer.id, start, Checkout, wanted)


@v1.post("/portal")
def open_portal(customer: Account, used: Used) -> Portal:
    return Portal(url=used.subscriptions.pages.open_portal(customer))


@v1.post("/subscription/preview")
def preview_change(wanted: PlanRequest, customer: Account, used: Used) -> ChangePreview:
    return ChangePreview.of(used.subscriptions.preview(customer, wanted.choice))


@v1.post("/subscription/change")
def change_plan(
    wanted: ChangeRequest, customer: Account, used: Used, once: Repeatable
) -> ChangeResult:
    def change() -> ChangeResult:
        return ChangeResult.of(*used.subscriptions.change(customer, str(wanted.preview_id)))

    return once.run("change-plan", customer.id, change, ChangeResult, wanted)


@v1.post("/subscription/cancel")
def cancel_subscription(customer: Account, used: Used, once: Repeatable) -> CancelResult:
    def cancel() -> CancelResult:
        return CancelResult.of(used.subscriptions.set_to_cancel(customer, cancel=True))

    return once.run("cancel-subscription", customer.id, cancel, CancelResult)


@v1.post("/subscription/resume")
def resume_subscription(customer: Account, used: Used, once: Repeatable) -> CancelResult:
    def resume() -> CancelResult:
        return CancelResult.of(used.subscriptions.set_to_cancel(customer, cancel=False))

    return once.run("resume-subscription", customer.id, resume, CancelResult)


def as_answer(found: Shown) -> AssistantQuestion:
    return AssistantQuestion.of(found.row, found.state, found.refund)


@v1.get("/assistant/questions")
def assistant_questions(customer: Account, used: Used) -> AssistantQuestions:
    found, left = used.questions.every(customer)
    return AssistantQuestions(items=list(map(as_answer, found)), left=left)


@v1.post("/assistant/questions", status_code=HTTPStatus.ACCEPTED)
def ask_the_assistant(
    wanted: QuestionRequest, customer: Account, used: Used, once: Repeatable
) -> AssistantQuestion:
    def ask() -> AssistantQuestion:
        return as_answer(used.questions.ask(customer, wanted.text))

    return once.run("ask-the-assistant", customer.id, ask, AssistantQuestion, wanted)


@v1.post("/assistant/questions/{question_id}/person")
def ask_a_person(question_id: SavedId, customer: Account, used: Used) -> AssistantQuestion:
    return as_answer(used.questions.send_to_a_person(customer, question_id))
