from datetime import UTC, datetime, timedelta, timezone

import pytest

from evergreen.domain import emails
from evergreen.domain.emails import Email, EmailKind
from evergreen.domain.plans import PRO, TEAM

WORKS_UNTIL = datetime(2027, 1, 12, 9, 30, tzinfo=UTC)
ENDED = datetime(2027, 1, 20, tzinfo=UTC)

EVERY_EMAIL = {
    EmailKind.PAYMENT_FAILED: emails.payment_failed(PRO, 1000, WORKS_UNTIL),
    EmailKind.PAYMENT_RECEIVED: emails.payment_received(1000, "EVER-0002"),
    EmailKind.PAYMENT_REMINDER: emails.payment_reminder(PRO, 1000, WORKS_UNTIL),
    EmailKind.READ_ONLY: emails.read_only(TEAM, 123456),
    EmailKind.SUBSCRIPTION_ENDED: emails.subscription_ended(PRO, ENDED, unpaid=True),
    EmailKind.TRIAL_ENDING: emails.trial_ending(TEAM, 6000, WORKS_UNTIL),
}


@pytest.mark.parametrize(
    ("kind", "words"),
    [
        (EmailKind.PAYMENT_FAILED, ["$10.00", "Evergreen Pro", "12 January 2027"]),
        (EmailKind.PAYMENT_RECEIVED, ["$10.00", "EVER-0002"]),
        (EmailKind.PAYMENT_REMINDER, ["$10.00", "Evergreen Pro", "12 January 2027"]),
        (EmailKind.READ_ONLY, ["$1,234.56", "Evergreen Team", "7 days"]),
        (EmailKind.SUBSCRIPTION_ENDED, ["Evergreen Pro", "20 January 2027", "Free", "3 oldest"]),
        (EmailKind.TRIAL_ENDING, ["Evergreen Team", "12 January 2027", "$60.00 a month"]),
    ],
)
def test_an_email_says_what_happened_and_what_to_do(kind: EmailKind, words: list[str]) -> None:
    email = EVERY_EMAIL[kind]

    assert email.kind is kind
    assert [word for word in words if word not in email.text] == []


def test_there_is_an_email_of_every_kind() -> None:
    assert EVERY_EMAIL.keys() == set(EmailKind)


@pytest.mark.parametrize("email", EVERY_EMAIL.values(), ids=EVERY_EMAIL)
def test_an_email_is_plain_text(email: Email) -> None:
    assert not {"<", ">", "&"} & {*email.subject, *email.text}
    assert "\n" not in email.subject
    assert email.text == email.text.strip()


def test_an_ended_subscription_only_mentions_the_card_when_it_was_not_paid() -> None:
    unpaid = emails.subscription_ended(PRO, ENDED, unpaid=True)
    canceled = emails.subscription_ended(PRO, ENDED, unpaid=False)

    assert unpaid.text.startswith("We couldn't charge your card, so your subscription")
    assert canceled.text.startswith("Your subscription to Evergreen Pro ended on 20 January 2027.")


def test_a_day_is_always_the_day_in_utc() -> None:
    evening_in_new_york = datetime(2027, 1, 31, 20, 0, tzinfo=timezone(timedelta(hours=-5)))

    assert emails.day(evening_in_new_york) == "1 February 2027"
