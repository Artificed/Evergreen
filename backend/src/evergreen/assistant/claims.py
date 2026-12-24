import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial

from evergreen.assistant.numbers import MONTH_NAME
from evergreen.domain.facts import Account
from evergreen.domain.plans import FREE, PLANS, Plan
from evergreen.domain.records import Record
from evergreen.domain.refunds import RefundState

SENTENCE_END = re.compile(r"(?<=[.!?:])\s+|\n+")

QUICKLY = (
    r"(?: just| already| now| also| only| still| fully| happily| gladly| successfully| currently|"
    r" later| then| since| finally| recently| \w+ed and)*"
)
WAS = rf"\b(?:has been|have been|was|were|got){QUICKLY}"
IS = rf"\b(?:is being|are being|will be|is|are|gets){QUICKLY}"
DID = rf"(?:'ve|'s| have| has)?{QUICKLY}"
DO = (
    r"(?:cancel|refund|change|upgrade|downgrade|switch|move|process|issue|credit|waive|remove|"
    r"delete|update|apply|charge|approve|give|send)"
)
DONE = (
    r"(?:cancell?ed|refunded|changed|upgraded|downgraded|switched|moved|processed|issued|"
    r"credited|waived|removed|deleted|updated|applied|charged|approved|confirmed|given)"
)
ASKED = r"(?:requested|submitted|asked|sent|prepared|forwarded|created|started|filed|made|passed)"
ON_ITS_WAY = r"on (?:its|the) way"
GRANTED = rf"(?:approved|processed|issued|completed?|done|granted|accepted|confirmed|{ON_ITS_WAY})"
TO_A_PERSON = r"(?! to (?:a person|evergreen|(?:the|our) team)| for )"
RETURNED = rf"(?:(?:sent|returned|transferred|refunded|paid|credited){TO_A_PERSON}|{ON_ITS_WAY})"
GIVEN_BACK = rf"(?:refunded|returned|(?:paid|sent|given|transferred|credited) back|{ON_ITS_WAY})"
GAVE_BACK = (
    r"(?:refunded|returned|reimbursed|"
    r"(?:paid|sent|gave|given|transferred|credited)(?: \S+){1,5} back)"
)
REJECTED = r"(?:rejected|declined|denied|refused|turned down)"
CANCELLED = r"(?:cancell?ed|deleted|closed)"
MOVED = r"(?:changed|upgraded|downgraded|switched|moved)"

THEY = r"\b(?:we|they|evergreen|stripe|someone|(?:person|operator|team)(?: at evergreen)?)$"
REFUND = r"\brefund\b"
REFUNDS = r"\b(?:refunds?|request)\b"
MONEY = r"\b(?:refund|money)\b(?! request)"
PAYMENT = r"\b(?:payments?|amounts?|charges?|invoices?)\b|\$\d[\d,.]*"
PLAN = r"\b(?:plan|trial|subscription|account|pro|team)\b"
A_PART_OF = "".join(
    rf"(?<!of {each})"
    for each in ("", "your ", "the ", "your pro ", "the pro ", "your team ", "the team ")
)
WHOLE_PLAN = rf"{A_PART_OF}\b(?:(?:pro|team)(?: plan| subscription)?|plan|subscription)$"


def pattern(text: str) -> re.Pattern[str]:
    return re.compile(text, re.IGNORECASE)


NEW_THOUGHT = pattern(
    r"[,;](?=\s)(?! (?:or|nor)\b)|\b(?:and|but|so|because|however|though|although)\b"
)
ONLY_A_PRONOUN = pattern(r"(?:\W*\b(?:it|they|this|that|which|who|then)\b)*\W*")
A_MOMENT = rf"(?:\d|then\b|that\b|the end\b|(?:a )?reviews?\b|{MONTH_NAME}\b)"
MAYBE = pattern(
    r"\b(?:if|whether|unless|when|whenever|while|as long as)\b|"
    rf"\b(?:once|until|after|before)\b(?! {A_MOMENT})|"
    r"\b(?:no(?! (?:problem|worries|doubt)\b)|none|neither|nobody|nothing|never)\b|"
    r"\b(?:(?:do|does|did|can|could)(?:n't| not)|can't|cannot) "
    r"(?:show|say|confirm|mention|see|find|have|know|believe)\b(?! (?:when|why|how|who))|"
    r"\byou (?:say|said|wrote|think|believe)\b"
)
IF_ALLOWED = pattern(
    r"\b(?:once|if|when|whether|after|until|unless|before)\b"
    r".*\b(?:approv|decid|decision|accept|agree|review)|"
    r"\bdecid\w+ (?:if|whether)\b"
)
IF_THEY_AGREE = pattern(r"\b(?:if|whether|unless|only (?:when|once|after)|by a person)\b")
IF_IT_ENDS = pattern(
    r"\b(?:if|unless|cancelling)\b|"
    r"\b(?:when|once|until|after|before|by)\b.*"
    r"\b(?:you (?:press|click|use|confirm)|cancel|(?:un)?paid|payments?)\b"
)
IF_IT_ENDED = pattern(
    r"\b(?:if|when|once|after) you(?: want to| decide to|'d like to)? cancel\b|"
    r"\bcan(?: also)? cancel\b|\bcancelling\b|"
    r"\b(?:never|not|isn't|stays|remains) (?:un)?paid\b"
)
A_REQUEST = pattern(r"\brequest (?:for|of|to)\b.*\brefund\b")
PAID_INVOICE = pattern(
    r"(?<!refund)(?<!money),? (?:which|that) (?:was|is|has been)(?: already)? paid\b(?! back)|"
    r"(?<=payment) that (?:was|were) made\b"
)
SEVERAL_ASKED = pattern(
    r"^(?=.*\brefund)"
    rf"(?=.*\b{ASKED}\b)"
    r"(?=.*\b(?:both|all|each|every|two|three)\b(?: \w+){0,3} (?:invoices?|payments?)\b).*"
)


DID_NOT_HAPPEN = "that didn't happen"
NOT_THERE_YET = "the money isn't back yet. Write that a refund is on its way"


@dataclass(frozen=True, slots=True)
class Told:
    account: Account
    asked_now: bool

    def has(self, *states: RefundState) -> bool:
        return any(refund.state in states for refund in self.account.refunds)

    def nothing(self) -> bool:
        return False

    def asks(self) -> bool:
        return self.asked_now

    def was_asked(self) -> bool:
        return self.asked_now or bool(self.account.refunds)

    def is_open(self) -> bool:
        return self.asked_now or self.has(RefundState.WAITING, RefundState.APPROVED)

    def was_paid_back(self) -> bool:
        returned = any(invoice.refunded for invoice in self.account.invoices)
        return returned or self.has(RefundState.REFUNDED)

    def was_approved(self) -> bool:
        return self.was_paid_back() or self.has(RefundState.APPROVED)

    def was_rejected(self) -> bool:
        return self.has(RefundState.REJECTED)

    def is_cancelled(self) -> bool:
        subscription = self.account.subscription
        return bool(subscription and (subscription.cancel_at or subscription.ended_at))

    def ends(self) -> bool:
        return self.is_cancelled() or self.account.late_invoice() is not None

    def pays_nothing_more(self) -> bool:
        return self.is_cancelled() or self.account.access.plan is FREE

    def states(self) -> Iterator[Record]:
        for entry in self.account.entries:
            if entry["event"].get("source") != "evergreen":
                yield from (entry["before"], entry["after"])

    def was_cancelled(self) -> bool:
        saved = (state["subscription"] for state in self.states())
        return self.is_cancelled() or any(each and each["cancel_at"] for each in saved)

    def is_on(self, plan: Plan) -> bool:
        return plan is self.account.access.plan or (plan is FREE and self.is_cancelled())

    def was_on(self, plan: Plan) -> bool:
        return self.is_on(plan) or any(
            state["access"]["plan"] == plan.id for state in self.states()
        )


@dataclass(frozen=True, slots=True)
class Place:
    earlier: str
    before: str
    after: str

    @property
    def last_thought(self) -> str:
        return NEW_THOUGHT.split(self.before)[-1]

    @property
    def rest(self) -> str:
        return NEW_THOUGHT.split(self.after)[0]


def always(_: Place) -> bool:
    return True


def for_sure(place: Place) -> bool:
    return not MAYBE.search(place.last_thought)


def not_a_request(place: Place) -> bool:
    return for_sure(place) and not A_REQUEST.search(place.before)


def before_a_decision(place: Place) -> bool:
    return not_a_request(place) and not IF_ALLOWED.search(f"{place.before} {place.after}")


def already_decided(place: Place) -> bool:
    return for_sure(place) and not IF_THEY_AGREE.search(place.rest)


def without_an_if(place: Place) -> bool:
    ends = any(map(IF_IT_ENDS.search, (place.before, place.rest)))
    ended = IF_IT_ENDED.search(f"{place.earlier}{place.before}")
    return for_sure(place) and not ends and not ended


@dataclass(frozen=True, slots=True)
class Claim:
    about: str
    happens: str
    is_true: Callable[[Told], bool]
    counts: Callable[[Place], bool] = for_sure


CLAIMS = (
    Claim(r"\bI$", rf"{DID} {DONE}", Told.nothing, always),
    Claim(
        r"\bI$",
        rf"(?:'ll| will| can| could|'m going to| am going to){QUICKLY} {DO}",
        Told.nothing,
        always,
    ),
    Claim(r"\bI$", rf"{DID} {ASKED}", Told.asks, always),
    Claim(REFUNDS, rf"{WAS} {ASKED}", Told.was_asked),
    Claim(REFUND, rf"{IS} {ASKED}", Told.was_asked, before_a_decision),
    Claim(r"\b(?:we|evergreen)$", rf"{DID} {ASKED}(?=[^,;]* refund\b)", Told.was_asked),
    Claim(
        r"\b(?:person|operator|someone|team)(?: at evergreen)? $",
        rf"{WAS} (?:asked|told|informed|notified|contacted)",
        Told.was_asked,
    ),
    Claim(
        REFUNDS,
        r"\b(?:is|are)(?: still| now| already| currently)*"
        r" (?:with (?:a|our|the)|waiting|pending|under review|in review|"
        r"being (?:reviewed|checked|handled|processed))",
        Told.is_open,
    ),
    Claim(REFUNDS, rf"{WAS} {GRANTED}", Told.was_approved),
    Claim(REFUND, rf"{IS} {GRANTED}", Told.was_approved, already_decided),
    Claim(THEY, rf"{DID} (?:approved|accepted|granted)", Told.was_approved),
    Claim(REFUNDS, rf"{WAS} {REJECTED}", Told.was_rejected),
    Claim(THEY, rf"{DID} {REJECTED}", Told.was_rejected),
    Claim(MONEY, rf"{WAS} {RETURNED}", Told.was_paid_back, not_a_request),
    Claim(MONEY, rf"{IS} {RETURNED}", Told.was_approved, before_a_decision),
    Claim(PAYMENT, rf"{WAS} {GIVEN_BACK}", Told.was_paid_back),
    Claim(PAYMENT, rf"{IS} {GIVEN_BACK}", Told.was_approved, before_a_decision),
    Claim(rf"{MONEY}|{PAYMENT}", r"\bwent back", Told.was_paid_back),
    Claim(REFUND, r"\b(?:went|has gone) through", Told.was_paid_back),
    Claim(THEY, rf"{DID} {GAVE_BACK}", Told.was_paid_back),
    Claim(
        r"\byou$",
        r"(?:'ll| will)(?: be refunded| (?:get|receive|have)(?: \S+){0,5}? (?:refund|back))",
        Told.was_approved,
        before_a_decision,
    ),
    Claim(
        r"\byou$",
        rf"(?:(?:'ve been| have been| were| got){QUICKLY} refunded|"
        r"(?:'ve| have)? (?:got|received)(?: \S+){0,5}? (?:refund|back))",
        Told.was_paid_back,
    ),
    Claim(PLAN, rf"{WAS} {CANCELLED}", Told.was_cancelled),
    Claim(PLAN, rf"{IS} {CANCELLED}", Told.is_cancelled, without_an_if),
    Claim(rf"{THEY}|\byou$", rf"{DID} cancell?ed", Told.was_cancelled),
    Claim(
        r"\bcancellation\b",
        rf"(?:{WAS}|{IS}) (?:done|complete|completed|confirmed|processed|registered)",
        Told.was_cancelled,
        without_an_if,
    ),
    Claim(
        WHOLE_PLAN,
        r"(?: then)? (?:ends|will(?: then)? end|expires|will expire|"
        r"(?:won't|doesn't|will not|does not) renew)(?! (?:the|your|a)\b)",
        Told.ends,
        without_an_if,
    ),
    Claim(
        "$",
        r"\b(?:you (?:won't|will not|will never) (?:be charged|pay)(?: \S+){0,2}"
        r" (?:again|any ?more)|"
        r"nothing (?:more|else|further) (?:is|will be|gets) (?:charged|due)|"
        r"no (?:more|further) (?:payments?|charges?) (?:is|are|will))\b"
        r"(?!(?: \S+){0,3} (?:before|until|till|for)\b)",
        Told.pays_nothing_more,
        without_an_if,
    ),
    *(
        Claim(about, happens.format(plan=plan.id), partial(is_true, plan=plan), counts)
        for plan in PLANS.values()
        for about, happens, is_true, counts in (
            (
                r"\b(?:you|account)$",
                rf"(?:'re| are| is){QUICKLY}(?: back)? on (?:the |a )?{{plan}}",
                Told.is_on,
                without_an_if,
            ),
            (
                rf"{PLAN}|\byou\b",
                rf"{WAS} {MOVED}(?: \S+){{{{0,5}}}}? to (?:the |a )?{{plan}}",
                Told.was_on,
                for_sure,
            ),
            (
                rf"{THEY}|\b(?:you|plan|account)$",
                rf"{DID} {MOVED}(?: \S+){{{{0,5}}}}? to (?:the |a )?{{plan}}",
                Told.was_on,
                for_sure,
            ),
        )
    ),
)
FOUND = tuple((pattern(each.about), pattern(rf"{each.happens}(?!\w)"), each) for each in CLAIMS)


def is_about(about: re.Pattern[str], place: Place) -> int | None:
    thought = len(place.before) - len(place.last_thought)
    start = 0 if ONLY_A_PRONOUN.fullmatch(place.last_thought) else thought
    found = about.search(place.before, start)
    return found.start() if found else None


def why_wrong(claim: Claim, told: Told) -> str:
    on_its_way = claim.is_true is Told.was_paid_back and told.was_approved()
    return NOT_THERE_YET if on_its_way else DID_NOT_HAPPEN


def wrong_claims(answer: str, account: Account, *, asked_now: bool) -> Iterator[tuple[str, str]]:
    told, earlier = Told(account, asked_now), ""
    for sentence in map(partial(PAID_INVOICE.sub, ""), SENTENCE_END.split(answer)):
        for about, happens, claim in FOUND:
            for found in happens.finditer(sentence):
                place = Place(earlier, sentence[: found.start()], sentence[found.end() :])
                start = is_about(about, place)
                if start is not None and claim.counts(place) and not claim.is_true(told):
                    yield sentence[start : found.end()], why_wrong(claim, told)
        several = asked_now and SEVERAL_ASKED.search(sentence)
        if several and not IF_ALLOWED.search(sentence):
            yield several[0], DID_NOT_HAPPEN
        earlier += f"{sentence} "
