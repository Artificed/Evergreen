import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from evergreen.domain.facts import Account
from evergreen.domain.plans import FREE
from evergreen.domain.refunds import RefundState

DID_NOT_HAPPEN = "that didn't happen"
NOT_REFUNDED_YET = "the money isn't back yet. Write that a refund is on its way"


class Fact(StrEnum):
    REQUESTED_NOW = "requested_now"
    REQUESTED = "requested"
    APPROVED = "approved"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"
    NO_MORE_PAYMENTS = "no_more_payments"


@dataclass(frozen=True, slots=True)
class Claim:
    subject: str
    action: str
    fact: Fact | None
    conditional: bool = False


ADVERBS = r"(?: just| already| now| also| only| later| fully| \w+ed and)*"
WAS = rf"\b(?:has been|have been|was|were|got){ADVERBS}"
IS = rf"\b(?:is being|are being|will be|is|are|gets){ADVERBS}"
DID = rf"(?:'ve|'s| have| has)?{ADVERBS}"
WILL = rf"(?:'ll| will| can| could|'m going to| am going to){ADVERBS}"
CHANGE = (
    r"(?:appl|approv|cancel|chang|charg|credit|delet|downgrad|issu|mov|process|refund|remov|"
    r"switch|updat|upgrad|waiv)"
)
REQUESTED = (
    r"(?:requested|submitted|asked|sent|prepared|forwarded|created|started|filed|made|passed)"
)
APPROVED = r"(?:approved|processed|issued|completed?|done|granted|accepted|confirmed)"
PAID_BACK = (
    r"(?:refunded|returned|(?:paid|sent|given|transferred|credited)(?: back|(?= to your))|"
    r"on (?:its|the) way)"
)
REFUND = r"\b(?:refunds?|request)\b"
MONEY = r"\b(?:refunds?|money|payments?|amounts?|charges?|invoices?)\b|\$\d[\d,.]*"
PERSON = r"(?:someone|(?:person|operator|team)(?: at evergreen)?)"
EVERGREEN = rf"\b(?:we|they|evergreen|stripe|{PERSON})$"

CLAIMS = (
    Claim(r"\bI$", rf"{DID} (?:{CHANGE}\w*ed|confirmed|given)", None),
    Claim(r"\bI$", rf"{WILL} (?:{CHANGE}|give|send)\w*", None),
    Claim(r"\bI$", rf"{DID} {REQUESTED}", Fact.REQUESTED_NOW),
    Claim(REFUND, rf"{WAS} {REQUESTED}", Fact.REQUESTED),
    Claim(
        REFUND,
        r"\b(?:is|are)(?: now| already| still| currently)* "
        r"(?:requested|submitted|waiting|pending|under review)",
        Fact.REQUESTED,
    ),
    Claim(rf"\b{PERSON} $", rf"{WAS} (?:asked|told|informed|notified|contacted)", Fact.REQUESTED),
    Claim(REFUND, rf"{WAS} {APPROVED}", Fact.APPROVED),
    Claim(REFUND, rf"{IS} {APPROVED}", Fact.APPROVED, conditional=True),
    Claim(REFUND, rf"(?:{WAS} paid|\b(?:went|has gone) through)", Fact.REFUNDED),
    Claim(MONEY, rf"(?:{WAS} {PAID_BACK}|\bwent back)", Fact.REFUNDED),
    Claim(MONEY, rf"{IS} {PAID_BACK}", Fact.APPROVED, conditional=True),
    Claim(
        EVERGREEN,
        rf"{DID} (?:refunded|returned|reimbursed|"
        r"(?:paid|sent|gave|given|transferred|credited)(?: \S+){1,5} back)",
        Fact.REFUNDED,
    ),
    Claim(
        r"\byou$",
        r"(?:'ll| will)(?: be refunded| (?:get|receive|have)(?: \S+){0,5}? (?:refund|back))",
        Fact.APPROVED,
        conditional=True,
    ),
    Claim(
        r"\byou$",
        rf"(?:(?:'ve been| have been| were| got){ADVERBS} refunded|"
        r"(?:'ve| have)? (?:got|received)(?: \S+){0,5}? (?:refund|back))",
        Fact.REFUNDED,
    ),
    Claim(rf"{EVERGREEN}|\byou$", rf"{DID} cancell?ed", Fact.CANCELLED),
    Claim(
        r"\b(?:plan|trial|subscription|account)\b",
        rf"(?:{WAS}|{IS}) (?:cancell?ed|deleted|closed)",
        Fact.CANCELLED,
    ),
)


def pattern(text: str) -> re.Pattern[str]:
    return re.compile(text, re.IGNORECASE)


PATTERNS = tuple(
    (claim, pattern(claim.subject), pattern(rf"{claim.action}(?!\w)")) for claim in CLAIMS
)
SENTENCE_END = re.compile(r"(?<=[.!?:])\s+|\n+")
CLAUSE_END = pattern(r"[,;]\s|\b(?:and|but|so|because)\b")
UNCERTAIN = pattern(
    r"\b(?:if|whether|unless|when|once|until|after|before)\b|"
    r"\b(?:no|none|neither|nobody|nothing|never)\b|"
    r"\b(?:(?:do|does|did|can|could)(?:n't| not)|can't|cannot) "
    r"(?:show|say|confirm|see|find|know)\b(?! (?:when|why|how|who))|"
    r"\byou (?:say|said|wrote|think|believe)\b"
)
IF_APPROVED = pattern(
    r"\b(?:once|if|when|whether|after|until|unless|before)\b"
    r".*\b(?:approv|deci|accept|agree|review)|\bby a person\b"
)
NO_MORE_PAYMENTS = pattern(
    r"\b(?:you (?:won't|will not|will never) (?:be charged|pay)(?: \S+){0,2} (?:again|any ?more)|"
    r"nothing (?:more|else|further) (?:is|will be|gets) (?:charged|due)|"
    r"no (?:more|further) (?:payments?|charges?) (?:is|are|will))\b"
    r"(?!(?: \S+){0,3} (?:before|until|till|for)\b)"
)
IF_CANCELLED = pattern(r"\bcancel(?:ling)?\b")
SEVERAL_REFUNDS = pattern(
    rf"^(?=.*\brefund)(?=.*\b{REQUESTED}\b).*"
    r"\b(?:both|all|each|every|two|three)\b(?: \w+){0,3} (?:invoices?|payments?)\b.*"
)
PAID_INVOICE = pattern(
    r",? (?:which|that|what) (?:was|were|is|has been)(?: already)? (?:paid|made)\b(?! back)"
)


def known_facts(account: Account, *, asked_now: bool) -> set[Fact]:
    states = {refund.state for refund in account.refunds}
    refunded = RefundState.REFUNDED in states or any(each.refunded for each in account.invoices)
    subscription = account.subscription
    cancelled = bool(subscription and (subscription.cancel_at or subscription.ended_at))
    was_cancelled = any(
        state["subscription"] and state["subscription"]["cancel_at"]
        for entry in account.entries
        if entry["event"].get("source") != "evergreen"
        for state in (entry["before"], entry["after"])
    )
    facts = {
        Fact.REQUESTED_NOW: asked_now,
        Fact.REQUESTED: asked_now or bool(account.refunds),
        Fact.APPROVED: refunded or RefundState.APPROVED in states,
        Fact.REFUNDED: refunded,
        Fact.CANCELLED: cancelled or was_cancelled,
        Fact.NO_MORE_PAYMENTS: cancelled or account.access.plan is FREE,
    }
    return {fact for fact, is_true in facts.items() if is_true}


def find_claims(sentence: str) -> Iterator[tuple[Fact | None, str]]:
    for claim, subject, action in PATTERNS:
        for found in action.finditer(sentence):
            before, after = sentence[: found.start()], sentence[found.end() :]
            clause = CLAUSE_END.split(before)[-1]
            start = subject.search(before, len(before) - len(clause)) or subject.search(before)
            conditional = claim.conditional and IF_APPROVED.search(f"{before} {after}")
            if start and not conditional and not UNCERTAIN.search(clause):
                yield claim.fact, sentence[start.start() : found.end()]


def wrong_claims(answer: str, account: Account, *, asked_now: bool) -> Iterator[tuple[str, str]]:
    facts, said = known_facts(account, asked_now=asked_now), ""
    for sentence in SENTENCE_END.split(PAID_INVOICE.sub("", answer)):
        said += f"{sentence} "
        for fact, claim in find_claims(sentence):
            if fact not in facts:
                on_its_way = fact is Fact.REFUNDED and Fact.APPROVED in facts
                yield claim, NOT_REFUNDED_YET if on_its_way else DID_NOT_HAPPEN
        if asked_now and (several := SEVERAL_REFUNDS.search(sentence)):
            yield several[0], DID_NOT_HAPPEN
        if Fact.NO_MORE_PAYMENTS not in facts and not IF_CANCELLED.search(said):
            yield from ((claim, DID_NOT_HAPPEN) for claim in NO_MORE_PAYMENTS.findall(sentence))
