import re
from collections.abc import Iterator
from dataclasses import dataclass

from evergreen.domain.accounts import Account
from evergreen.domain.refunds import RefundState


def pattern(words: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{words})\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Claim:
    words: re.Pattern[str]
    truth: str


GIVEN_BACK = r"(?:refunded|returned|(?:sent|paid|given) back)"
DID_IT = Claim(
    pattern(r"I(?:'ve|'ll| have| will| asked| requested)"),
    "You didn't do that",
)
REQUESTED = Claim(
    pattern(r"(?:request|refund|person|team)\b.* (?:requested|asked|sent|submitted|forwarded)"),
    "No refund was requested",
)
APPROVED = Claim(
    pattern(rf"approved|on (?:its|the) way|(?:is|are) being {GIVEN_BACK}"),
    "No refund was approved",
)
REFUNDED = Claim(
    pattern(
        rf"(?:was|were|been|have|'ve|already)\b.* {GIVEN_BACK}|(?:went|got .*) back|went through"
    ),
    "The money isn't back yet",
)
CANCELLED = Claim(
    pattern(r"cancell?ed|(?:not|won't) be charged again"),
    "The plan isn't cancelled",
)

CLAUSE_END = re.compile(r"[.!?:;]\s+|\n+|,? (?:and|but|so) ")
NOT_CLAIMED = re.compile(
    r"\b(?:if|once|when|whether|until|unless|after|before|can|cannot|could|may|must|only|"
    r"no|none|nobody|nothing|never)\b|(?:\bnot|n't)\b(?! be charged)",
    re.IGNORECASE,
)


def untrue_claims(account: Account, *, asked_now: bool) -> Iterator[Claim]:
    states = {refund.state for refund in account.refunds}
    refunded = RefundState.REFUNDED in states or any(each.refunded for each in account.invoices)
    subscription = account.subscription
    if not asked_now:
        yield DID_IT
    if not asked_now and not states:
        yield REQUESTED
    if not refunded and RefundState.APPROVED not in states:
        yield APPROVED
    if not refunded:
        yield REFUNDED
    if not (subscription and (subscription.cancel_at or subscription.ended_at)):
        yield CANCELLED


def wrong_claims(answer: str, account: Account, *, asked_now: bool) -> Iterator[str]:
    untrue = list(untrue_claims(account, asked_now=asked_now))
    for clause in CLAUSE_END.split(answer):
        for claim in untrue:
            found = claim.words.search(clause)
            if found and not NOT_CLAIMED.search(clause, 0, found.end()):
                yield f'{claim.truth}, so don\'t write "{clause}".'
