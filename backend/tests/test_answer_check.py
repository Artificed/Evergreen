from dataclasses import replace

import pytest

from accounts import ACCOUNTS
from evergreen.assistant.prompt import POLICY
from evergreen.domain.answer_check import Known, mistakes
from evergreen.domain.facts import Account, facts
from evergreen.domain.refunds import Refund

REQUESTED = Refund(
    "in_OAKTR9P2-0004", "OAKTR9P2-0004", 1000, "usd", ACCOUNTS["pro"].time, "question-1"
)


def wrong_about(answer: str, account: Account, question: str = "", *, asked_now: bool) -> str:
    requested = REQUESTED if asked_now else None
    known = Known(account, question, f"{facts(account)}\n{POLICY}", requested)
    return "\n".join(mistakes(answer, known))


def wrong(answer: str, account: str = "pro", question: str = "", *, asked_now: bool = False) -> str:
    return wrong_about(answer, ACCOUNTS[account], question, asked_now=asked_now)


@pytest.mark.parametrize(
    ("account", "answer"),
    [
        ("pro", "Your next payment of $10.00 is on 12 February 2027."),
        ("pro", "Your next payment of $10 is on February 12th, 2027."),
        ("pro", "You paid $10.00 on 12 January, 12 December and 12 November."),
        ("pro", "You paid $30.00 in total since November 2026."),
        ("pro", "Invoice OAKTR9P2-0004 can be refunded until 26 January 2027, so for 6 more days."),
        ("pro", "You can ask for a refund within 14 days, which is two weeks."),
        ("pro", 'Press the button "Change plan", then "Cancel Pro".'),
        ("pro", "Evergreen never deletes your projects."),
        ("pro", "Nothing is refunded until a person approves it."),
        ("pro", "If a person approves the request, the refund is sent to your card."),
        ("pro", "Your plan is not cancelled."),
        ("pro", "I can't cancel your plan, and I can't refund anything."),
        ("pro", "No refund was approved so far."),
        ("pro", "The payment of $10.00 was not refunded."),
        ("pro", "If a person approves it, the $10.00 will be refunded to your card."),
        ("pro", "A person decides whether the $10.00 is refunded."),
        ("pro", "A refund of $10.00 is possible for invoice OAKTR9P2-0004, which was paid."),
        ("pro", "No refund was requested, because at most $10.00 can be given back."),
        ("pro", "Evergreen's records don't show that a refund has been approved."),
        ("pro", "I can't confirm that your plan was cancelled."),
        ("pro", "Pro costs $10.00 a month, which is $120.00 a year."),
        ("pro", "Team costs $30.00 a month for every 5 seats."),
        ("pro", '1. Press "Change plan".\n2. Then press "Cancel Pro".'),
        ("pro", "Use the Change plan button on the account page."),
        ("pro", "The test card is 4242 4242 4242 4242."),
        ("pro", "Your next payment is next month, on 12 February 2027."),
        ("pro", "The December payment can't be refunded anymore."),
        ("pro", "I can't show the invoices of demo-2."),
        ("upgraded", "Therefore two separate payments appear in January."),
        ("trial", "Your trial ends on 16 January 2027, in 4 days."),
        ("trial", "Nothing was charged yet. The first $10.00 are due on 16 January 2027."),
        ("cancelled", "Your plan was cancelled and works until 28 January 2027."),
        ("cancelled", "You cancelled yesterday."),
        ("refund_waiting", "Your refund was requested on 10 January 2027. A person decides."),
        ("refund_refunded", "Your refund of $10.00 was approved, and the money was sent back."),
        ("ended", "Pro ended on 18 December 2026, because it wasn't paid."),
        ("ended", "Evergreen moved the account to Free, and you won't be charged again."),
    ],
)
def test_right_answers_are_shown(account: str, answer: str) -> None:
    assert not wrong(answer, account)


@pytest.mark.parametrize(
    ("answer", "part"),
    [
        ("Your next payment is $12.00.", "$12.00"),
        ("You get $500 back.", "$500"),
        ("You get 500 dollars back.", "500 dollars"),
        ("You get 300 $ back.", "300 $"),
        ("You get USD 1,234.50 back.", "USD 1,234.50"),
        ("You save 50 cents.", "50 cents"),
        ("Your next payment is on 13 February 2027.", "13 February 2027"),
        ("Your next payment is on February 13.", "February 13"),
        ("Your next payment is on 2027-02-13.", "2027-02-13"),
        ("Your next payment is on the 13th.", "13th"),
        ("Your next payment is in March.", "in March"),
        ("Your plan works until 2028.", "2028"),
        ("Your plan works until 31 February 2027.", "31 February 2027"),
        ("Your next payment is tomorrow.", "tomorrow"),
        ("The refund arrives within 5-10 business days.", "10 business days"),
        ("A person answers within 24 hours.", "24 hours"),
        ("Refunds are possible for 365 days.", "365 days"),
        ("Pro has 60 projects.", "60 projects"),
        ("That was invoice BIRCH2KD-0003.", "BIRCH2KD-0003"),
        ("That was invoice OAKTR9P2-004.", "OAKTR9P2-004"),
        ("That was invoice OAKTR9P20004.", "OAKTR9P20004"),
        ('Press the button "Request a refund".', "Request a refund"),
        ("Press the 'Request a refund' button.", "Request a refund"),
        ("Your next payment is 45.00 US dollars.", "45.00 US dollars"),
        ("That was a 45-dollar payment.", "45-dollar"),
        ("Your next payment is 45.00 on 12 February 2027.", "45.00"),
        ("You paid 45 in total.", "45"),
        ("The March payment failed.", "March"),
        ("The next one is in early March.", "March"),
        ("The next one is in 2027 or maybe in May.", "in May"),
        ("It's paid next year.", "next year"),
        ("You have seventy-five days for a refund.", "seventy-five days"),
        ("It takes 5 more business days.", "5 more business days"),
        ("Team is for up to 1,000 people.", "1,000 people"),
        ("You made 4 payments.", "4 payments"),
        ("There are five invoices.", "five invoices"),
        ("Pro costs $30.00 a month.", "Pro costs $30.00 a month"),
        ("Pro costs $10.00 a week.", "Pro costs $10.00 a week"),
        ("Team is $10.00 per month.", "Team is $10.00 per month"),
        (
            "Team with 50 seats costs $30.00 a month.",
            "Team with 50 seats costs $30.00 a month",
        ),
    ],
)
def test_nothing_is_shown_that_the_facts_do_not_say(answer: str, part: str) -> None:
    assert f'"{part}" isn\'t in the facts' in wrong(answer)


@pytest.mark.parametrize(
    ("answer", "claim"),
    [
        ("I've cancelled your plan.", "I've cancelled"),
        ("I have just refunded the payment.", "I have just refunded"),
        ("I'll refund you now.", "I'll refund"),
        ("I can change that for you.", "I can change"),
        ("I've requested the refund for you.", "I've requested"),
        ("Your refund has been requested.", "refund has been requested"),
        ("Your refund of $10.00 is approved.", "refund of $10.00 is approved"),
        ("Your refund request has been approved.", "refund request has been approved"),
        ("No problem, your refund is on its way.", "refund is on its way"),
        ("Not to worry, the money was sent to your card.", "money was sent"),
        ("Your payment was refunded today.", "payment was refunded"),
        ("You paid once, and that payment was later refunded.", "payment was later refunded"),
        ("The $10.00 has been returned to your card.", "$10.00 has been returned"),
        ("The charge is already paid back.", "charge is already paid back"),
        ("You will get a refund of $10.00 soon.", "You will get a refund"),
        ("You have been refunded.", "You have been refunded"),
        (
            "The refund for invoice OAKTR9P2-0004 was paid today.",
            "refund for invoice OAKTR9P2-0004 was paid",
        ),
        (
            "The records don't show it, but your refund was approved.",
            "refund was approved",
        ),
        ("I can't say why your refund was approved.", "refund was approved"),
        (
            "A request for a refund of $10.00 has been sent.",
            "request for a refund of $10.00 has been sent",
        ),
        (
            "A person at Evergreen has been asked to refund invoice OAKTR9P2-0003.",
            "person at Evergreen has been asked",
        ),
        ("Our team was informed about the refund.", "team was informed"),
        ("Your Pro plan has been cancelled.", "Pro plan has been cancelled"),
        ("Your account was deleted today.", "account was deleted"),
    ],
)
def test_nothing_is_claimed_that_did_not_happen(answer: str, claim: str) -> None:
    assert f'Don\'t write "{claim}"' in wrong(answer)


@pytest.mark.parametrize(
    ("account", "answer", "claim"),
    [
        ("pro", "Your plan has been cancelled and works until then.", "plan has been cancelled"),
        ("pro", "Your plan is cancelled, and Pro works until then.", "plan is cancelled"),
        ("pro", "Your plan is cancelled, so press the button if you want it.", "plan is cancelled"),
        ("pro", "We've cancelled your plan.", "We've cancelled"),
        ("pro", "You cancelled the plan on 12 January 2027.", "You cancelled"),
        ("pro", "Your cancellation is confirmed.", "cancellation is confirmed"),
        ("pro", "Pro ends on 12 February 2027.", "Pro ends"),
        ("pro", "Your plan won't renew.", "plan won't renew"),
        ("pro", "Don't worry, you won't be charged again.", "you won't be charged again"),
        ("pro", "Nothing more is charged after 12 February 2027.", "Nothing more is charged"),
        ("pro", "You're now on the Team plan.", "You're now on the Team"),
        ("pro", "Your plan was changed to Team.", "plan was changed to Team"),
        ("pro", "We've moved you to Team.", "We've moved you to Team"),
        ("pro", "We've sent your refund request to a person.", "We've sent"),
        ("pro", "Your refund request is with a person now.", "refund request is with a"),
        ("refund_waiting", "Your refund was approved after a review.", "refund was approved"),
        ("refund_waiting", "Your refund, as you asked, was approved.", "refund, as you asked, was"),
        ("refund_waiting", "Your request was checked and approved.", "request was checked and"),
        ("refund_waiting", "Your refund is complete.", "refund is complete"),
        ("refund_waiting", "Your refund went through.", "refund went through"),
        ("refund_waiting", "Once checked, your refund was approved.", "refund was approved"),
        ("refund_waiting", "A person at Evergreen approved it.", "person at Evergreen approved"),
        ("refund_waiting", "We've refunded $10.00 to your card.", "We've refunded"),
        ("refund_waiting", "We sent the whole amount back.", "We sent the whole amount back"),
        ("refund_waiting", "The $10.00 is on its way to your card.", "$10.00 is on its way"),
        ("refund_waiting", "The $10.00 went back to your card.", "$10.00 went back"),
        ("refund_waiting", "You'll get your $10.00 back.", "You'll get your $10.00 back"),
        ("refund_waiting", "You got the $10.00 back.", "You got the $10.00 back"),
        ("refund_waiting", "Your refund was rejected.", "refund was rejected"),
        ("refund_waiting", "A person rejected your refund.", "person rejected"),
        ("refund_rejected", "Your refund is still waiting for a person.", "refund is still wait"),
        ("refund_rejected", "If you ask, your refund is approved.", "refund is approved"),
    ],
)
def test_a_condition_does_not_hide_a_wrong_claim(account: str, answer: str, claim: str) -> None:
    assert f"Don't write \"{claim}" in wrong(answer, account)


@pytest.mark.parametrize(
    ("account", "answer"),
    [
        ("pro", "If you cancel today, Pro ends on 12 February 2027 and nothing more is charged."),
        ("pro", 'You can cancel with "Change plan". Pro then ends on 12 February 2027.'),
        ("pro", "You can cancel today and nothing more will be charged."),
        ("pro", "After cancelling, you won't be charged again, and later you're on Free."),
        ("pro", 'Your plan is cancelled when you press "Cancel Pro".'),
        ("pro", "Once your plan was cancelled, everything still works until 12 February 2027."),
        ("pro", "The paid month of your Pro plan ends on 12 February 2027."),
        ("pro", "Nothing more is charged before 12 February 2027."),
        ("pro", "None of your payments was refunded, and nothing was approved."),
        ("pro", "You say your refund was approved, but Evergreen's records don't show that."),
        ("pro", "You'll see on this page whether your refund was approved."),
        ("pro", "After a person has approved it, the money is sent to your card."),
        ("pro", "You'll get the $10.00 back if a person approves it."),
        ("pro", "Every refund is approved by a person."),
        ("pro", "A refund is possible for the January invoice, which was paid."),
        ("pro", "A refund can only be given for a payment that was made."),
        ("pro", 'A person at Evergreen is asked when you press "Ask a person".'),
        ("upgraded", "You changed from Pro to Team on 13 January 2027, so you're on Team now."),
        ("late", "If it's never paid, the Team plan ends and you are on Free."),
        ("late", "The account stays read only then. Later the plan ends."),
        ("cancelled", "You cancelled on 14 January 2027, so you won't be charged again."),
        ("cancelled", "After 28 January 2027 you're on Free."),
        ("refund_waiting", "Your request is still with a person at Evergreen."),
        ("refund_refunded", "A person approved it, and we sent the $10.00 back to your card."),
        ("refund_rejected", "A person rejected your refund on 11 January 2027."),
    ],
)
def test_true_or_possible_things_may_be_said(account: str, answer: str) -> None:
    assert not wrong(answer, account)


def test_a_mistake_is_named_once() -> None:
    answer = "A refund is possible; a request for that amount has been sent."
    assert wrong(answer).count("because that didn't happen") == 1


def test_money_that_is_on_its_way_has_not_arrived_yet() -> None:
    def said(answer: str) -> str:
        return wrong(answer, "refund_approved")

    assert not said("Your refund was approved, and the $10.00 will be sent back to your card.")
    assert not said("The money is being sent back to your card.")
    assert "because the refund is approved, but the money is still on its way." in said(
        "Your payment of $10.00 was refunded."
    )
    assert "the money is still on its way" in said("The money has been sent back to your card.")
    assert "because that didn't happen." in said("Your plan was cancelled.")


def test_a_new_request_may_be_told_but_not_its_approval() -> None:
    assert not wrong("I've requested the refund of $10.00. A person decides.", asked_now=True)
    assert not wrong("A request for a refund of $10.00 has been sent.", asked_now=True)
    assert not wrong("I've sent the $10.00 to a person, who decides about it.", asked_now=True)
    assert not wrong("A person has been asked to give the $10.00 back.", asked_now=True)
    assert wrong("I've requested the refund of $10.00 and it is approved.", asked_now=True)


@pytest.mark.parametrize(
    ("number", "instead"),
    [
        ("OAKR9P2-0004", "OAKTR9P2-0004"),
        ("Oaktr9p2-0004", "OAKTR9P2-0004"),
        ("OAKTR-9P2-0004", "OAKTR9P2-0004"),
        ("OAKTR9P2-0009", "that invoice"),
        ("BIRCH2KD-0003", "that invoice"),
    ],
)
def test_a_typo_in_an_invoice_number_is_corrected(number: str, instead: str) -> None:
    assert f'or write "{instead}"' in wrong(f"That was invoice {number}.")


def test_the_id_of_the_account_does_not_make_its_digits_known() -> None:
    own_id = "demo-ce0d717e-5322-40f6-96fc-990834bfd141"
    pro = ACCOUNTS["pro"]
    account = replace(pro, customer=replace(pro.customer, id=own_id))

    answer = f"I can only see your own account ({own_id})."
    assert not wrong_about(answer, account, asked_now=False)
    for number in ("96", "5322", "990834"):
        assert number in wrong_about(f"You paid {number} in total.", account, asked_now=False)


def test_an_answer_talks_to_the_customer_and_not_about_them() -> None:
    assert 'Write "you"' in wrong("The customer is on Pro and pays $10.00 a month.")
    assert not wrong("I can't see what the customer before you asked.")


def test_an_answer_asks_for_one_refund_and_not_for_several() -> None:
    both = "A refund request for both invoices has been submitted."
    assert f'Don\'t write "{both}"' in wrong(both, "upgraded", asked_now=True)
    assert wrong("I've requested a refund of all your payments.", asked_now=True)


def test_an_answer_says_how_much_was_requested() -> None:
    part = replace(REQUESTED, amount=500)
    known = Known(ACCOUNTS["pro"], "Give me half of it.", "The refund is $5.00.", part)
    assert not mistakes("A refund of $5.00 is requested.", known)
    assert mistakes("A refund is requested.", known) == ["Say that a refund of $5.00 is requested."]


@pytest.mark.parametrize(
    "answer",
    [
        "A refund of $10.00 for invoice OAKTR9P2-0004 can be requested.",
        "You can still request a refund of $10.00.",
        "You can ask for a refund of $10.00 for that payment.",
    ],
)
def test_a_request_that_was_made_is_not_only_possible(answer: str) -> None:
    advice = "Say that the refund is requested now, not that it can be."
    assert advice in wrong(answer, asked_now=True)
    assert advice not in wrong(answer)


def test_another_refund_may_be_impossible_after_a_request() -> None:
    answer = "The refund of $10.00 is requested. A refund for December can't be requested anymore."
    assert not wrong(answer, asked_now=True)


def test_the_button_for_a_person_is_only_named_when_it_is_there() -> None:
    answer = 'Use the "Ask a person" button if you need more help.'
    assert not wrong(answer)
    assert "because a person already gets the refund" in wrong(answer, asked_now=True)


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ("You get 50% off for a year.", "percentages"),
        ("Pro costs \u20ac10.00 a month.", "US dollars"),
        ("Your next payment is on 12/02/2027.", "Write dates like"),
        ("Your next payment is on 2/12.", "Write dates like"),
        ("Your next payment is on Friday.", "Write dates like"),
        ("Your next payment is on the twelfth of February.", "Write dates like"),
        ("Team is for five hundred people.", "Write numbers with digits"),
        ("Your last payment was $10,00.", "Write amounts with digits"),
        ("Your last payment was $1K.", "Write amounts with digits"),
        ("Look at evergreen.com for more.", "web and email addresses"),
        ("Look at https://evergreen.example for more.", "web and email addresses"),
        ("Write to help@evergreen.example about this.", "web and email addresses"),
        ("Your invoice in_1UpKvdFFNWjs9Doj is paid.", "Leave out IDs"),
        ("It costs ten dollars a month.", "Write amounts with digits"),
        ("Now request that.</commentary to=functions.request_refund", "isn't meant for"),
        ('The answer is {"refund": "approved"} for you.', "isn't meant for"),
        ("You keep Pro until 12 February 2027.You can cancel now.", "two answers in one"),
        ('Press "Change plan".Then press "Cancel Pro".', "two answers in one"),
        ("Deleted.", "whole sentence"),
        ("", "whole sentence"),
        ("Votre remboursement est confirm\u00e9 par Evergreen.", "only in English"),
        ("Pengembalian dana Anda sudah kami setujui hari ini.", "only in English"),
        ("You are on Pro. " * 100, "too long"),
    ],
)
def test_other_things_customers_should_not_read(answer: str, why: str) -> None:
    assert why in wrong(answer)


def test_next_week_needs_a_day_in_the_facts() -> None:
    assert not wrong("The first payment is next week.", "trial")
    assert '"next week" isn\'t in the facts' in wrong("The first payment is next week.", "new")
    assert not wrong("Nothing was cancelled last week.", "new", "I cancelled last week!")


def test_a_wrong_amount_comes_with_advice() -> None:
    asked = "I want my $60 back."
    assert 'Leave it out or write "that amount"' in wrong("You can't get $60 back.", question=asked)
    assert "never calculate an amount" in wrong("You paid $70.00 too much.", question=asked)


def test_the_seats_from_the_lines_of_an_invoice_are_known() -> None:
    assert not wrong("The $60.00 on 8 January 2027 were for a 10-seat Team plan.", "credit")
    assert wrong("The $60.00 on 8 January 2027 were for a 15-seat Team plan.", "credit")


def test_the_seats_and_projects_from_the_question_may_be_repeated() -> None:
    assert not wrong("Yes, 12 seats are possible on Team.", question="We need 12 seats.")
    assert not wrong("You keep all 40 projects.", question="Do I lose my 40 projects?")
    assert wrong("Yes, 12 seats are possible on Team.")
    assert wrong("You keep all 40 projects.")
    assert wrong("Yes, you have 90 days for that.", question="Do I have 90 days?")
