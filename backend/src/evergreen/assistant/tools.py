from dataclasses import dataclass, field
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evergreen.assistant.facts import ASK_A_PERSON, FIX_CARD, describe_credit, named
from evergreen.assistant.numbers import amounts_in_question
from evergreen.domain.accounts import Account
from evergreen.domain.emails import day, dollars
from evergreen.domain.invoices import Invoice
from evergreen.domain.plan_changes import TRIAL_DAYS, Choice
from evergreen.domain.plans import FREE, MAX_SEATS, PLANS, PRO
from evergreen.domain.refunds import NoRefund, NoRefundError, Refund, check_refund, refund_ends
from evergreen.domain.subscriptions import Status, Subscription


class ChangeArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: Literal["pro", "team"]
    seats: Annotated[int, Field(ge=1, le=MAX_SEATS)] | None = None


class RefundArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_number: str
    amount: Annotated[Decimal, Field(gt=0, decimal_places=2)] | None = None


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    description: str
    properties: dict[str, dict[str, Any]]
    required: tuple[str, ...]


PREVIEW_CHANGE = Tool(
    "preview_change",
    "Shows the customer the exact price of another paid plan or number of seats right below your "
    "answer, with a button to change. Nothing changes until they press it.",
    {
        "plan": {"type": "string", "enum": ["pro", "team"], "description": "The plan they want."},
        "seats": {
            "type": "integer",
            "description": "The number of people on Team. Leave it out if they didn't say it.",
        },
    },
    ("plan",),
)
REQUEST_REFUND = Tool(
    "request_refund",
    "Asks a person at Evergreen to give back the money of one invoice of this customer.",
    {
        "invoice_number": {
            "type": "string",
            "description": "The number of the invoice from the facts, like ABCD1234-0002.",
        },
        "amount": {
            "type": "number",
            "description": "Dollars, only if the customer wants less than the whole payment.",
        },
    },
    ("invoice_number",),
)
TOOLS = (PREVIEW_CHANGE, REQUEST_REFUND)


def why_no_change(account: Account, subscription: Subscription, choice: Choice) -> str | None:
    now = subscription.plan.name
    if account.access.banner:
        return (
            f'The open payment of {now} has to arrive before a change, so press "{FIX_CARD}" first.'
        )
    if subscription.cancel_at:
        return f'{now} is cancelled, so press "Keep {now}" first.'
    if choice == Choice(subscription.plan, subscription.seats):
        return "That's the plan of this account already."
    if subscription.due_invoice:
        return "The payment for the new month has to arrive first, and that takes up to an hour."
    return None


def why_no_refund(reason: NoRefund, account: Account, invoice: Invoice) -> str:
    number, ends, credit = invoice.number, refund_ends(invoice), ""
    match reason:
        case NoRefund.ALREADY_ASKED:
            why = "one was already asked for. The facts say when that was and what a person decided"
        case NoRefund.NOTHING_PAID:
            why = "there is no payment to give back"
        case NoRefund.TOO_LATE if ends:
            why = f"that was only possible until {day(ends)} and today is {day(account.time)}"
        case _:
            why = f"at most {dollars(account.refundable(invoice))} can be given back"
            credit = describe_credit(account, invoice)
    return f"No refund was requested for invoice {number}, because {why}.{credit}"


def requested_amount(amount: Decimal | None, question: str, limit: int) -> int | None:
    named = min(amounts_in_question(question), default=0)
    if named > limit:
        return named
    return None if amount is None else int(amount * 100)


@dataclass(frozen=True, slots=True)
class Result:
    text: str
    ok: bool = True


@dataclass(slots=True)
class Toolbox:
    account: Account
    question_id: str
    question: str = ""
    suggestion: Choice | None = None
    refund: Refund | None = None
    used: list[tuple[str, Result]] = field(default_factory=list)

    def use(self, name: str, arguments: object) -> Result:
        result = self._run(name, arguments)
        self.used.append((name, result))
        return result

    def _run(self, name: str, arguments: object) -> Result:
        try:
            match name:
                case PREVIEW_CHANGE.name:
                    return self._preview_change(ChangeArguments.model_validate(arguments))
                case REQUEST_REFUND.name:
                    return self._request_refund(RefundArguments.model_validate(arguments))
        except ValidationError:
            return Result("The arguments don't fit the description of the tool.", ok=False)
        return Result("There is no tool with that name.", ok=False)

    def _preview_change(self, arguments: ChangeArguments) -> Result:
        subscription, plan = self.account.subscription, PLANS[arguments.plan]
        if plan is PRO and arguments.seats not in {None, 1}:
            return Result(f"{PRO.name} is for one person. More people need Team.", ok=False)
        choice = Choice(plan, arguments.seats or plan.seats_per_price)
        price = f"{named(plan, choice.seats)} costs {dollars(choice.monthly_cents)} a month."
        if subscription is None or self.account.access.plan is FREE:
            first = plan is PRO and subscription is None
            trial = f" It starts with a free trial of {TRIAL_DAYS} days." if first else ""
            return Result(
                f'{price}{trial} You can start it under "Pick a plan" on the account page.'
            )
        if why := why_no_change(self.account, subscription, choice):
            return Result(f"{price} {why}")
        self.suggestion = choice
        trial = " The trial ends then." if subscription.status is Status.TRIALING else ""
        return Result(
            f"Tell the customer: {price}{trial} You can see what you pay today right below this "
            'answer, with a button to change. Leave out "Change plan".'
        )

    def _request_refund(self, arguments: RefundArguments) -> Result:
        if self.refund:
            return Result("Only one refund can be asked for in one answer.", ok=False)
        number = arguments.invoice_number.strip().upper()
        invoice = self.account.invoice(number)
        if invoice is None:
            return Result("This account has no invoice with that number.", ok=False)
        account, limit = self.account, self.account.refundable(invoice)
        subscription = account.subscription
        amount = requested_amount(arguments.amount, self.question, limit)
        try:
            cents = check_refund(invoice, amount, account.refunds, limit, account.time)
        except NoRefundError as error:
            return Result(why_no_refund(error.reason, account, invoice), ok=False)
        self.refund = Refund(
            invoice_id=invoice.id,
            number=number,
            amount=cents,
            currency=invoice.currency,
            asked_at=self.account.time,
            question_id=self.question_id,
        )
        plan = self.account.access.plan
        goes_on = plan is not FREE and not (subscription and subscription.cancel_at)
        cancelling = (
            f" If they wrote about cancelling, say that {plan.name} isn't cancelled and which "
            "button does that."
        )
        credit = describe_credit(account, invoice) if cents == limit else ""
        return Result(
            f"Tell the customer: A refund of {dollars(cents)} for invoice {number} is requested."
            f"{credit} A person at Evergreen decides about it, and the decision shows up right "
            f"below this answer. Nothing was paid back yet.{cancelling if goes_on else ''} "
            f'Leave out "{ASK_A_PERSON}".'
        )
