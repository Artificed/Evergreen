from dataclasses import dataclass, field
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evergreen.domain.emails import day, dollars
from evergreen.domain.facts import Account, named
from evergreen.domain.invoices import Invoice
from evergreen.domain.numbers import read_numbers
from evergreen.domain.plan_changes import TRIAL_DAYS, Choice
from evergreen.domain.plans import FREE, MOST_SEATS, PLANS, PRO
from evergreen.domain.refunds import (
    NoRefund,
    NoRefundError,
    Refund,
    check_refund,
    refund_ends,
    refundable,
)
from evergreen.domain.subscriptions import Status


class ChangeWish(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: Literal["pro", "team"]
    seats: Annotated[int, Field(ge=1, le=MOST_SEATS)] | None = None


class RefundWish(BaseModel):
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
    "Shows the customer the exact price of another paid plan or number of seats, with a button "
    "to change. Nothing changes until they press it.",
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


def why_not(reason: NoRefund, invoice: Invoice) -> str:
    number, ends = invoice.number, refund_ends(invoice)
    match reason:
        case NoRefund.ALREADY_ASKED:
            return f"A refund for invoice {number} was asked for before. Only a person can help."
        case NoRefund.NOTHING_PAID:
            return f"There is no payment to give back for invoice {number}."
        case NoRefund.TOO_LATE if ends:
            return f"The refund for invoice {number} was only possible until {day(ends)}."
        case _:
            return f"At most {dollars(refundable(invoice))} can be given back for invoice {number}."


def asks_for_more(question: str, invoice: Invoice) -> bool:
    amounts = read_numbers(question).amounts
    return bool(amounts) and min(amounts) > refundable(invoice)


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
                    return self._preview_change(ChangeWish.model_validate(arguments))
                case REQUEST_REFUND.name:
                    return self._request_refund(RefundWish.model_validate(arguments))
        except ValidationError:
            return Result("The arguments don't fit the description of the tool.", ok=False)
        return Result("There is no tool with that name.", ok=False)

    def _preview_change(self, wish: ChangeWish) -> Result:
        subscription, plan = self.account.subscription, PLANS[wish.plan]
        if plan is PRO and wish.seats not in {None, 1}:
            return Result(f"{PRO.name} is for one person. More people need Team.", ok=False)
        choice = Choice(plan, wish.seats or plan.seats_per_price)
        price = f"{named(plan, choice.seats)} costs {dollars(choice.monthly_cents)} a month."
        if subscription is None or self.account.access.plan is FREE:
            trial = f" It starts with a free trial of {TRIAL_DAYS} days."
            return Result(
                f"{price}{trial if plan is PRO and subscription is None else ''} The customer is "
                f'on {FREE.name}, so they start it under "Pick a plan" on their account page.'
            )
        now = subscription.plan.name
        if self.account.access.banner:
            return Result(f"{price} The open payment of {now} has to arrive before a change.")
        if subscription.cancel_at:
            return Result(f'{price} {now} is cancelled, so they have to press "Keep {now}" first.')
        if choice == Choice(subscription.plan, subscription.seats):
            return Result(f"{price} That's what the customer already has.")
        self.suggestion = choice
        trial = " The trial ends then." if subscription.status is Status.TRIALING else ""
        return Result(
            f"{price}{trial} The customer sees under your answer what they'd pay today, with a "
            "button to change. Tell them the price of a month and where they see the rest."
        )

    def _request_refund(self, wish: RefundWish) -> Result:
        if self.refund:
            return Result("Only one refund can be asked for in one answer.", ok=False)
        number = wish.invoice_number.strip().upper()
        invoice = self.account.invoice(number)
        if invoice is None:
            return Result("This customer has no invoice with that number.", ok=False)
        amount = None if wish.amount is None else int(wish.amount * 100)
        try:
            cents = check_refund(invoice, amount, self.account.refunds, self.account.time)
        except NoRefundError as error:
            return Result(why_not(error.reason, invoice), ok=False)
        if asks_for_more(self.question, invoice):
            return Result(why_not(NoRefund.TOO_MUCH, invoice), ok=False)
        self.refund = Refund(
            invoice_id=invoice.id,
            number=number,
            amount=cents,
            currency=invoice.currency,
            asked_at=self.account.time,
            question_id=self.question_id,
        )
        return Result(
            f"The refund of {dollars(cents)} for invoice {number} is requested. A person "
            "at Evergreen decides about it, and the customer sees the decision on their account "
            "page. Nothing was paid back yet. If they also asked for something else, like "
            "cancelling, tell them which button does that."
        )
