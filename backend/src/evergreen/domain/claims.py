import re
from collections.abc import Iterator

from evergreen.domain.facts import Account
from evergreen.domain.refunds import RefundState

SENTENCE_END = re.compile(r"(?<=[.!?:])\s+|\n+")

QUICKLY = r"(?: just| already| now| also| only| fully| happily| gladly| successfully)*"
WAS = r"(?:has been|have been|was|were|got)"
IS = rf"(?:{WAS}|is|are|will be|is being|gets)"
DO = (
    r"(?:cancel|refund|change|upgrade|downgrade|switch|move|process|issue|credit|waive|remove|"
    r"delete|update|apply|charge|approve|give|send)"
)
DONE = (
    r"(?:cancell?ed|refunded|changed|upgraded|downgraded|switched|moved|processed|issued|"
    r"credited|waived|removed|deleted|updated|applied|charged|approved|confirmed|given)"
)
ASKED = r"(?:requested|submitted|asked|sent|prepared|forwarded|created|started|filed|made|passed)"
GRANTED = r"(?:approved|processed|issued|completed|granted|accepted|confirmed|on (?:its|the) way)"
RETURNED = r"(?:sent|returned|transferred|refunded|paid|credited)(?! to a person| for )"
GIVEN_BACK = r"(?:refunded|returned|(?:paid|sent|given|transferred|credited) back)"


def pattern(text: str) -> re.Pattern[str]:
    return re.compile(text, re.IGNORECASE)


ONLY_IF = r"\b(?:once|if|when|whether|after|until|unless|before)\b"
DENIED = (
    r"\b(?:don't|doesn't|can't|cannot|(?:do|does|can) not) (?:show|say|confirm|mention)\b"
    r"(?! (?:when|why|how|who))"
    r"(?!.*\b(?:but|however|though|although|yet)\b)"
)
IF_ALLOWED = pattern(
    rf"{ONLY_IF}.*\b(?:approv|decid|decision|accept|agree|review)|"
    rf"\bdecid\w+ (?:if|whether)\b|{DENIED}"
)
IF_A_REQUEST = pattern(rf"\brequest (?:for|of|to)\b.*\brefund\b|{IF_ALLOWED.pattern}")
IF_CANCELLED = pattern(rf"{ONLY_IF}|{DENIED}")

I_DID = pattern(rf"\bI(?:'ve| have)?{QUICKLY} {DONE}\b")
I_WILL = pattern(rf"\bI(?:'ll| will| can| could|'m going to| am going to){QUICKLY} {DO}\b")
I_ASKED = pattern(rf"\bI(?:'ve| have)?{QUICKLY} {ASKED}\b")
REFUND_ASKED = pattern(rf"(?<!no )\brefund\b.*\b{IS}{QUICKLY} {ASKED}\b")
REFUND_GRANTED = pattern(
    rf"(?<!no )\brefund(?: request)?\b.*\b{IS}{QUICKLY} {GRANTED}\b|"
    r"\byou(?:'ll| will)(?: be| get| receive)\b.*\b(?:refund(?:ed)?|money back)\b|"
    r"\byou(?:'ve| have) been refunded\b"
)
MONEY_RETURNED, MONEY_ARRIVED = (
    pattern(
        rf"(?<!no )\b(?:refund|money)\b(?! request).*\b{happens}{QUICKLY} {RETURNED}\b|"
        r"(?<!no )(?:\b(?:payments?|amounts?|charges?|invoices?)|\$\d[\d,.]*)"
        rf"(?: .*)? {happens}{QUICKLY} {GIVEN_BACK}\b"
    )
    for happens in (IS, WAS)
)
SEVERAL_ASKED = pattern(
    r"^(?=.*\brefund)"
    rf"(?=.*\b{ASKED}\b)"
    r"(?=.*\b(?:both|all|each|every|two|three)\b(?: \w+){0,3} (?:invoices?|payments?)\b).*"
)
PAID_INVOICE = pattern(
    r"(?<=-\d{4}),? (?:which|that) (?:was|is|has been)(?: already)? paid\b(?! back)"
)
PLAN_CANCELLED = pattern(
    rf"\b(?:plan|trial|subscription|account|pro|team)\b.*\b{IS}{QUICKLY} (?:cancell?ed|deleted)\b"
)


def is_on_its_way(account: Account) -> bool:
    return any(each.state is RefundState.APPROVED for each in account.refunds)


def was_paid_back(account: Account) -> bool:
    return any(each.state is RefundState.REFUNDED for each in account.refunds) or any(
        each.refunded for each in account.invoices
    )


def is_cancelled(account: Account) -> bool:
    subscription = account.subscription
    return bool(subscription and (subscription.cancel_at or subscription.ended_at))


def wrong_claims(sentence: str, account: Account, *, asked_now: bool) -> Iterator[str]:
    sentence = PAID_INVOICE.sub("", sentence)
    on_its_way, paid_back = is_on_its_way(account), was_paid_back(account)
    claims: list[tuple[re.Pattern[str], re.Pattern[str] | None, bool]] = [
        (I_DID, None, False),
        (I_WILL, None, False),
        (I_ASKED, None, asked_now),
        (REFUND_ASKED, IF_ALLOWED, asked_now or bool(account.refunds)),
        (SEVERAL_ASKED, IF_ALLOWED, not asked_now),
        (REFUND_GRANTED, IF_ALLOWED, on_its_way or paid_back),
        (MONEY_ARRIVED if on_its_way else MONEY_RETURNED, IF_A_REQUEST, paid_back),
        (PLAN_CANCELLED, IF_CANCELLED, is_cancelled(account)),
    ]
    for claim, condition, is_true in claims:
        found = claim.search(sentence)
        if found and not is_true and not (condition and condition.search(sentence)):
            yield found[0]
