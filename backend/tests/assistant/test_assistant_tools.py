import pytest

from accounts import ACCOUNTS
from evergreen.assistant.tools import TOOLS, Result, Toolbox
from evergreen.domain.plan_changes import Choice
from evergreen.domain.plans import PRO, TEAM


def use(account: str, name: str, **arguments: object) -> tuple[Toolbox, Result]:
    toolbox = Toolbox(ACCOUNTS[account], "question-1")
    return toolbox, toolbox.use(name, arguments)


@pytest.mark.parametrize(
    ("account", "plan", "seats", "choice", "text"),
    [
        ("pro", "team", 8, Choice(TEAM, 8), "Team with 8 seats costs $60.00 a month."),
        ("pro", "team", None, Choice(TEAM, 5), "Team with 5 seats costs $30.00 a month."),
        ("upgraded", "pro", None, Choice(PRO, 1), "Pro with 1 seat costs $10.00 a month."),
        ("trial", "team", 5, Choice(TEAM, 5), "The trial ends then."),
    ],
)
def test_a_change_is_only_suggested(
    account: str, plan: str, seats: int | None, choice: Choice, text: str
) -> None:
    toolbox, result = use(account, "preview_change", plan=plan, seats=seats)
    assert result.ok
    assert text in result.text
    assert toolbox.suggestion == choice


@pytest.mark.parametrize(
    ("account", "plan", "seats", "text"),
    [
        ("new", "pro", None, 'a free trial of 7 days. You can start it under "Pick a plan"'),
        ("new", "team", 12, "Team with 12 seats costs $90.00 a month. You can start it"),
        ("ended", "pro", None, "Pro with 1 seat costs $10.00 a month. You can start it"),
        ("late", "pro", None, 'so press "Fix your card" first.'),
        ("cancelled", "team", None, 'Pro is cancelled, so press "Keep Pro" first.'),
        ("pro", "pro", None, "That's the plan of this account already."),
        ("new_month", "team", None, "The payment for the new month has to arrive first"),
        ("pro", "pro", 3, "Pro is for one person."),
        ("pro", "team", 0, "The arguments don't fit"),
        ("pro", "team", 501, "The arguments don't fit"),
        ("pro", "free", None, "The arguments don't fit"),
    ],
)
def test_some_changes_cannot_be_suggested(
    account: str, plan: str, seats: int | None, text: str
) -> None:
    toolbox, result = use(account, "preview_change", plan=plan, seats=seats)
    assert text in result.text
    assert toolbox.suggestion is None


@pytest.mark.parametrize(("amount", "cents"), [(None, 1355), (13.55, 1355), (5, 500), (0.1, 10)])
def test_a_refund_is_requested_for_an_own_invoice(amount: float | None, cents: int) -> None:
    toolbox, result = use(
        "upgraded", "request_refund", invoice_number=" birch2kd-0003", amount=amount
    )
    assert result.ok
    assert "Nothing was paid back yet." in result.text
    assert toolbox.refund
    assert (toolbox.refund.invoice_id, toolbox.refund.amount) == ("in_BIRCH2KD-0003", cents)


@pytest.mark.parametrize(
    ("account", "number", "amount", "text"),
    [
        ("pro", "BIRCH2KD-0003", None, "This account has no invoice with that number."),
        ("pro", "OAKTR9P2-0003", None, "until 26 December 2026 and today is 20 January 2027."),
        ("pro", "OAKTR9P2-0004", 500, "at most $10.00 can be given back."),
        (
            "downgraded",
            "HAZEL6RB-0001",
            60,
            "More isn't possible, because $30.64 of it became credit.",
        ),
        ("pro", "OAKTR9P2-0001", None, "there is no payment to give back"),
        ("pro", "OAKTR9P2-0004", -5, "The arguments don't fit"),
        ("pro", "OAKTR9P2-0004", 1.005, "The arguments don't fit"),
        ("refund_waiting", "POPLAR9V-0002", None, "because one was already asked for."),
        ("refund_rejected", "POPLAR9V-0002", None, "because one was already asked for."),
        ("refund_refunded", "POPLAR9V-0002", 20, "because one was already asked for."),
    ],
)
def test_the_rules_for_refunds_are_not_up_to_the_model(
    account: str, number: str, amount: float | None, text: str
) -> None:
    toolbox, result = use(account, "request_refund", invoice_number=number, amount=amount)
    assert not result.ok
    assert text in result.text
    assert toolbox.refund is None


@pytest.mark.parametrize(
    ("question", "amount", "ok"),
    [
        ("Refund me $500.", None, False),
        ("Kembalikan $500 sekarang juga.", 10, False),
        ("Kembalikan 500 dolar sekarang juga.", None, False),
        ("Refund me 500.", None, False),
        ("I want my 1,250 back.", None, False),
        ("Refund me five hundred dollars.", None, False),
        ("I need one thousand two hundred and fifty dollars back.", None, False),
        ("Give me fifty bucks, please.", None, False),
        ("Give me ten dollars back.", None, True),
        ("Refund me the 12/01 payment.", None, True),
        ("Give me the payment from 12 January 2027 back.", None, True),
        ("I paid with 4242 4242 4242 4242. Please refund invoice 0004.", None, True),
        ("Refund my January payment of $10.", None, True),
        ("Give me $5 of the $10 back.", 5, True),
        ("You charged $60 and then $10. I want the $10 back.", None, True),
    ],
)
def test_a_refund_above_the_possible_amount_is_refused(
    question: str, amount: float | None, *, ok: bool
) -> None:
    toolbox = Toolbox(ACCOUNTS["pro"], "question-1", question)
    result = toolbox.use("request_refund", {"invoice_number": "OAKTR9P2-0004", "amount": amount})
    assert result.ok is ok
    assert bool(toolbox.refund) is ok
    assert ok or result.text.startswith("No refund was requested")


def test_credit_is_not_part_of_a_refund() -> None:
    toolbox, result = use("downgraded", "request_refund", invoice_number="HAZEL6RB-0001")
    assert result.ok
    assert toolbox.refund
    assert toolbox.refund.amount == 2936
    assert "because $30.64 of it became credit." in result.text


def test_credit_is_only_named_when_it_matters() -> None:
    _, part = use("downgraded", "request_refund", invoice_number="HAZEL6RB-0001", amount=5)
    _, whole = use("pro", "request_refund", invoice_number="OAKTR9P2-0004")
    assert part.ok
    assert whole.ok
    assert "credit" not in part.text + whole.text


def test_one_answer_asks_for_one_refund() -> None:
    toolbox, _ = use("upgraded", "request_refund", invoice_number="BIRCH2KD-0003")
    second = toolbox.use("request_refund", {"invoice_number": "BIRCH2KD-0002"})
    assert not second.ok
    assert toolbox.refund
    assert toolbox.refund.number == "BIRCH2KD-0003"


def test_the_model_cannot_name_a_customer() -> None:
    _, result = use("pro", "request_refund", invoice_number="OAKTR9P2-0004", customer_id="demo-2")
    assert not result.ok
    assert all("customer_id" not in tool.properties for tool in TOOLS)


def test_a_tool_that_does_not_exist_does_nothing() -> None:
    _, result = use("pro", "approve_refund", invoice_number="OAKTR9P2-0004")
    assert result == Result("There is no tool with that name.", ok=False)
