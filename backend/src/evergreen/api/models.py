from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from evergreen.domain.access import Access, Banner
from evergreen.domain.customers import Customer, access_now
from evergreen.domain.dead_letters import MoveStatus, QueueState
from evergreen.domain.emails import EmailKind
from evergreen.domain.experiments import Experiment, ExperimentKind
from evergreen.domain.invoices import InvoiceStatus
from evergreen.domain.late_payments import Step
from evergreen.domain.plan_changes import CheckoutPage, Choice, Preview, next_payment
from evergreen.domain.plans import FREE, MAX_SEATS, PLANS, Feature
from evergreen.domain.questions import (
    MAX_NOTE_LENGTH,
    MAX_PERSON_ANSWER_LENGTH,
    MAX_QUESTION_LENGTH,
    QuestionState,
    visible,
)
from evergreen.domain.records import Record, read_refund
from evergreen.domain.refunds import Refund, RefundState
from evergreen.domain.subscriptions import Status, Subscription
from evergreen.domain.time_travel import Skip
from evergreen.domain.workflows import RunStatus, Workflow

type PlanName = Literal["free", "pro", "team"]
type PaidPlanName = Literal["pro", "team"]


class Answer(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    @classmethod
    def read(cls, record: dict[str, Any]) -> Self:
        return cls.model_validate(record)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Version(Answer):
    environment: str
    release: str


class AccessToken(Answer):
    access_token: str = Field(repr=False)
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105
    expires_in: int = Field(description="Seconds until the access token ends")


class NextPage(Answer):
    url: str = Field(repr=False, description="Where the browser that asked goes next")


class LoginCode(Request):
    code: str = Field(min_length=1, max_length=2048, repr=False)
    state: str = Field(max_length=255, repr=False, pattern=r"^[A-Za-z0-9_-]+$")


class DemoAccount(Answer):
    customer_id: str
    expires_at: datetime


class DemoSession(AccessToken):
    customer_id: str
    expires_at: datetime = Field(description="When the demo account ends")


class OperatorSession(AccessToken):
    expires_at: datetime = Field(description="When the operator has to log in again")


class FeatureAccess(Answer):
    feature: Feature
    allowed: bool
    read_only: bool


class ExperimentState(Answer):
    kind: ExperimentKind
    event_type: str | None = Field(
        description="The type of the event that was sent again, or that crashed"
    )
    started_at: datetime
    sent: int = Field(description="How many events it's about")
    handled: int = Field(description="How many of them are handled")
    changed: int = Field(description="How many of them changed something, because Stripe had news")
    crashed_at: datetime | None
    handled_at: datetime | None = Field(description="When the last one of them was handled")

    @classmethod
    def of(cls, experiment: Experiment) -> Self:
        return cls.read(asdict(experiment))


class Me(Answer):
    id: str
    plan: PlanName
    seats: int | None
    projects: int | None = Field(description="How many projects fit in the plan, or null for any")
    features: list[FeatureAccess]
    read_only: bool
    banner: Banner | None
    status: Status | None
    credit: int = Field(
        description="What lowers the next payments, in cents. It's below zero when an amount was "
        "too small to be charged alone and comes on top of the next payment"
    )
    next_payment_at: datetime | None
    next_payment_amount: int | None = Field(
        description="What the card is charged then, after the credit, in cents"
    )
    period_ends_at: datetime | None = Field(description="When the running month or trial ends")
    trial_ends_at: datetime | None
    ends_at: datetime | None = Field(description="When a cancelled subscription ends")
    read_only_at: datetime | None = Field(description="When a late payment makes it read only")
    now: datetime = Field(description="The time of the customer, which a test clock can move")
    moving_to: datetime | None = Field(description="Where the test clock moves to right now")
    next_payment_fails: bool = Field(description="Whether POST /v1/demo/fail-payment still counts")
    experiment: ExperimentState | None = Field(
        description="The last experiment, for ten minutes or until the clock moves on"
    )
    expires_at: datetime | None = Field(description="When the demo account ends")
    version: int = Field(description="Goes up by one with every entry in the timeline")

    @classmethod
    def of(cls, customer: Customer, now: datetime) -> Self:
        access = access_now(customer.state, now)
        paid = customer.state.subscription if access.plan is not FREE else None
        is_late = paid and paid.status is Status.PAST_DUE
        late = access.banner is Banner.PAYMENT_FAILED
        last = customer.shown_experiment(now)
        payment_at = paid.next_payment_at if paid and not is_late else None
        return cls.model_validate(
            {
                "id": customer.id,
                "plan": access.plan.id,
                "seats": paid and paid.seats,
                "projects": access.plan.projects,
                "features": feature_access(access),
                "read_only": access.read_only,
                "banner": access.banner,
                "status": customer.state.subscription and customer.state.subscription.status,
                "credit": customer.credit,
                "next_payment_at": payment_at,
                "next_payment_amount": next_payment(paid, customer.credit)
                if paid and payment_at
                else None,
                "period_ends_at": paid and paid.period_end,
                "trial_ends_at": paid.trial_end
                if paid and paid.status is Status.TRIALING
                else None,
                "ends_at": paid and paid.cancel_at,
                "read_only_at": access.valid_until if late else None,
                "now": customer.state.time(now),
                "moving_to": customer.moving_to(now),
                "next_payment_fails": customer.next_payment_fails,
                "experiment": ExperimentState.of(last) if last else None,
                "expires_at": customer.expires_at,
                "version": customer.version,
            }
        )


def feature_access(access: Access) -> list[FeatureAccess]:
    return [
        FeatureAccess(
            feature=feature, allowed=feature in access.features, read_only=access.read_only
        )
        for feature in Feature
    ]


class InvoiceLine(Answer):
    description: str
    amount: int


class ChangedInvoice(Answer):
    id: str
    number: str | None
    status: InvoiceStatus
    finalized_at: datetime
    reason: str
    currency: str
    total: int
    amount_due: int
    amount_paid: int
    refunded: int = Field(default=0, description="How much of it was given back, in cents")
    paid_at: datetime | None = None
    lines: list[InvoiceLine]


class SavedInvoice(ChangedInvoice):
    page_url: str | None
    pdf_url: str | None


class InvoicePage(Answer):
    items: list[SavedInvoice]
    next_cursor: str | None


class LateInvoiceState(Answer):
    id: str
    finalized_at: datetime


class DueInvoiceState(Answer):
    amount_due: int
    charged_at: datetime


class SubscriptionState(Answer):
    id: str
    status: Status
    plan: PlanName
    seats: int
    created: datetime
    period_start: datetime
    period_end: datetime
    trial_end: datetime | None
    cancel_at: datetime | None
    cancel_reason: str | None = Field(default=None, description="The reason that Stripe gives")
    ended_at: datetime | None = None
    late_invoice: LateInvoiceState | None
    due_invoice: DueInvoiceState | None = Field(
        default=None, description="A new month's invoice, which Stripe charges an hour later"
    )


class AccessState(Answer):
    plan: PlanName
    projects: int | None
    features: list[Feature]
    read_only: bool
    banner: Banner | None
    valid_until: datetime | None


class CustomerState(Answer):
    subscription: SubscriptionState | None
    access: AccessState


class EventSummary(Answer):
    source: Literal["stripe", "evergreen", "reconciliation"] = Field(
        default="stripe",
        description="An event from Stripe, a step of Evergreen, or the comparison with Stripe",
    )
    type: str
    resource_id: str | None


class TimelineEntry(Answer):
    id: str
    version: int
    at: datetime
    tries: int = Field(default=1, description="How many tries it took to handle the event")
    again: bool = Field(
        default=False,
        description="Whether POST /v1/demo/shuffle sent an event that had been handled before",
    )
    event: EventSummary
    changed: list[str]
    before: CustomerState
    after: CustomerState
    invoices: list[ChangedInvoice]


class TimelinePage(Answer):
    items: list[TimelineEntry]
    next_cursor: str | None


class SentEmail(Answer):
    id: str
    at: datetime = Field(description="The time of the customer when it was sent")
    kind: EmailKind
    subject: str
    text: str


class InboxPage(Answer):
    items: list[SentEmail]
    next_cursor: str | None


class TimeRequest(Request):
    skip: Skip


class TimeResult(Answer):
    moving_to: datetime = Field(description="Where the test clock moves to")


class FailPaymentResult(Answer):
    next_payment_fails: bool


class PlanRequest(Request):
    plan: PaidPlanName
    seats: int | None = Field(default=None, ge=1, le=MAX_SEATS)

    @model_validator(mode="after")
    def check_seats(self) -> Self:
        if self.plan == "pro" and self.seats not in {None, 1}:
            raise ValueError("Pro has one seat.")
        return self

    @property
    def choice(self) -> Choice:
        plan = PLANS[self.plan]
        return Choice(plan, self.seats or plan.seats_per_price)


class Checkout(Answer):
    url: str = Field(repr=False)
    expires_at: datetime
    trial_days: int | None

    @classmethod
    def of(cls, page: CheckoutPage) -> Self:
        return cls(url=page.url, expires_at=page.expires_at, trial_days=page.trial_days)


class Portal(Answer):
    url: str = Field(repr=False)


class ChangePreview(Answer):
    id: str
    plan: PaidPlanName
    seats: int
    currency: str
    due_today: int = Field(description="What the customer pays today, in cents")
    credit: int = Field(
        description="What stays as credit for the next invoices, in cents. It's below zero when "
        "today's price is too small to be charged alone and comes on top of the next invoice"
    )
    monthly_price: int = Field(description="The price of the new plan for a month, in cents")
    lines: list[InvoiceLine]
    ends_trial: bool
    expires_at: datetime

    @classmethod
    def of(cls, preview: Preview) -> Self:
        price = preview.price
        return cls.model_validate(
            {
                "id": preview.id,
                "plan": preview.choice.plan.id,
                "seats": preview.choice.seats,
                "currency": price.currency,
                "due_today": price.due_today,
                "credit": price.credit,
                "monthly_price": preview.choice.monthly_cents,
                "lines": [
                    {"description": line.description, "amount": line.amount}
                    for line in price.all_lines
                ],
                "ends_trial": preview.ends_trial,
                "expires_at": preview.expires_at,
            }
        )


class ChangeRequest(Request):
    preview_id: UUID


class ChangeResult(Answer):
    status: Literal["done", "payment_needed"]
    plan: PaidPlanName
    seats: int
    payment_url: str | None = Field(
        repr=False, description="Where the customer pays when the card didn't work"
    )

    @classmethod
    def of(cls, choice: Choice, payment_url: str | None) -> Self:
        return cls.model_validate(
            {
                "status": "payment_needed" if payment_url else "done",
                "plan": choice.plan.id,
                "seats": choice.seats,
                "payment_url": payment_url,
            }
        )


class CancelResult(Answer):
    ends_at: datetime | None = Field(description="When the subscription ends, or null if it stays")

    @classmethod
    def of(cls, subscription: Subscription) -> Self:
        return cls(ends_at=subscription.cancel_at)


def not_blank(text: str) -> str:
    if not (shown := visible(text)):
        raise ValueError("It needs some text.")
    return shown


class QuestionRequest(Request):
    text: Annotated[str, Field(max_length=MAX_QUESTION_LENGTH), AfterValidator(not_blank)]


class RefundDecision(Request):
    approved: bool


class OperatorDecision(RefundDecision):
    note: Annotated[str, Field(max_length=MAX_NOTE_LENGTH), AfterValidator(not_blank)] | None = (
        Field(default=None, description="Why, for the customer and for the assistant")
    )


class PersonAnswer(Request):
    text: Annotated[str, Field(max_length=MAX_PERSON_ANSWER_LENGTH), AfterValidator(not_blank)]


class SuggestedChange(Answer):
    plan: PaidPlanName
    seats: int


class RefundRequest(Answer):
    invoice_id: str
    number: str | None
    amount: int
    currency: str
    state: RefundState
    asked_at: datetime = Field(description="The time of the customer when they asked")
    decided_at: datetime | None = Field(description="The time of the customer at the decision")
    note: str | None = Field(description="What the operator wrote about the decision")

    @classmethod
    def of(cls, refund: Refund) -> Self:
        return cls.read(asdict(refund))


class SentToPerson(Answer):
    sent_at: datetime
    answer: str | None
    answered_at: datetime | None

    @classmethod
    def of(cls, row: Record) -> Self:
        return cls.read(
            {
                "sent_at": row["sent_at"],
                "answer": row.get("person_answer"),
                "answered_at": row.get("person_answered_at"),
            }
        )


class AssistantQuestion(Answer):
    id: str
    text: str
    asked_at: datetime
    state: QuestionState
    answer: str | None
    suggestion: SuggestedChange | None = Field(description="A change that the customer could make")
    refund: RefundRequest | None = Field(description="The refund that the answer asked for")
    person: SentToPerson | None = Field(description="Set after the question went to a person")

    @classmethod
    def of(cls, row: Record, state: QuestionState, refund: Refund | None) -> Self:
        return cls.model_validate(
            {
                "id": row["id"],
                "text": row["question"],
                "asked_at": row["asked_at"],
                "state": state,
                "answer": row["answer"],
                "suggestion": row.get("suggestion"),
                "refund": refund and RefundRequest.of(refund),
                "person": SentToPerson.of(row) if "sent_at" in row else None,
            }
        )


class AssistantQuestions(Answer):
    items: list[AssistantQuestion]
    left: int = Field(description="How many questions this account can still ask")


class WaitingRequest(Answer):
    customer_id: str
    question: AssistantQuestion
    facts: str | None = Field(description="What the assistant knew about the account")

    @classmethod
    def of(cls, row: Record) -> Self:
        refund = read_refund(row["refund"]) if row.get("refund") else None
        state = QuestionState(row["question_state"])
        return cls(
            customer_id=row["customer_id"],
            question=AssistantQuestion.of(row, state, refund),
            facts=row.get("facts"),
        )


class RequestPage(Answer):
    items: list[WaitingRequest]
    next_cursor: str | None


class CustomerSummary(Answer):
    id: str
    stripe_id: str
    clock_id: str | None
    created_at: datetime
    expires_at: datetime | None = Field(description="When the demo account ends")
    plan: PlanName
    status: Status | None
    read_only: bool
    banner: Banner | None

    @classmethod
    def of(cls, customer: Customer, now: datetime) -> Self:
        access, subscription = access_now(customer.state, now), customer.state.subscription
        return cls.model_validate(
            {
                "id": customer.id,
                "stripe_id": customer.stripe_id,
                "clock_id": customer.clock_id,
                "created_at": customer.created_at,
                "expires_at": customer.expires_at,
                "plan": access.plan.id,
                "status": subscription and subscription.status,
                "read_only": access.read_only,
                "banner": access.banner,
            }
        )


class CustomerPage(Answer):
    items: list[CustomerSummary]
    next_cursor: str | None


class WorkflowState(Answer):
    invoice_id: str
    status: RunStatus
    started_at: datetime
    ended_at: datetime | None
    next_step: Step | None = Field(description="What the workflow does next")
    due_at: datetime | None = Field(description="When it does that, in the time of the customer")

    @classmethod
    def of(cls, workflow: Workflow) -> Self:
        steps = {"next_step": workflow.next_step, "due_at": workflow.due_at}
        return cls.read(asdict(workflow.run) | steps)


class CustomerDetails(Answer):
    stripe_id: str
    clock_id: str | None
    created_at: datetime
    account: Me
    workflows: list[WorkflowState] = Field(
        description="The workflows that wait for a late payment, and the one of the unpaid invoice"
    )

    @classmethod
    def of(cls, customer: Customer, workflows: list[Workflow], now: datetime) -> Self:
        return cls.model_validate(
            {
                "stripe_id": customer.stripe_id,
                "clock_id": customer.clock_id,
                "created_at": customer.created_at,
                "account": Me.of(customer, now),
                "workflows": [WorkflowState.of(workflow) for workflow in workflows],
            }
        )


class FailedEvent(Answer):
    id: str
    type: str
    customer_id: str | None = Field(description="Our ID of the customer, or null if we have none")
    received_at: datetime
    failed_at: datetime
    failed_with: str = Field(description="The name of the error that the last try ended with")
    tries: int


class MoveState(Answer):
    status: MoveStatus
    started_at: datetime
    moved: int = Field(description="About how many events it has sent back")


class DeadLetters(Answer):
    waiting: int = Field(description="About how many events are in the dead-letter queue")
    last_move: MoveState | None = Field(description="The last time that events were sent back")


class FailedEventPage(Answer):
    items: list[FailedEvent]
    next_cursor: str | None
    queue: DeadLetters | None = Field(description="Only for operators")

    @classmethod
    def of(cls, rows: list[Record], next_cursor: str | None, queue: QueueState | None) -> Self:
        return cls.read(
            {"items": rows, "next_cursor": next_cursor, "queue": queue and asdict(queue)}
        )


class Redrive(Answer):
    events: int = Field(description="About how many events are on their way back")
