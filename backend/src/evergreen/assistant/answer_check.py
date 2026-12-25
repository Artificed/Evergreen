import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from difflib import get_close_matches

from evergreen.assistant.claims import wrong_claims
from evergreen.assistant.facts import ASK_A_PERSON
from evergreen.assistant.numbers import Count, Numbers, read_numbers, without_numbers
from evergreen.domain.accounts import Account
from evergreen.domain.emails import dollars
from evergreen.domain.refunds import Refund

MAX_ANSWER_LENGTH = 1_200
DAYS_IN = {"day": 1, "week": 7}
ALWAYS_TRUE: Count = (1, "month")
MIN_ANSWER_WORDS = 3
SHORT_SENTENCE = 5
ONLY_A_TYPO = 0.8
CUSTOMERS_OWN = frozenset({"project", "seat"})
NEVER_CALCULATE = "Leave the whole sentence out, and never calculate an amount."
ABOUT_THEM = re.compile(r"\b(?:the|this) customer\b(?! before)", re.IGNORECASE)
ENGLISH = frozenset(
    """
    a about after all an and any are as at be because been before both but by can can't
    do don't each for from has have hence how i if in is it it's its more no not of on
    only or other please so than that the then there therefore these they this those
    three to two under until was were what when where which while will with you you're
    your yours
    """.split()
)
SENTENCE_END = re.compile(r"(?<=[.!?:])\s+|\n+")
WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
QUOTED = re.compile(r'"([^"\n]{2,80})"')
BUTTON = re.compile(r"\b(?:[Tt]he|[Aa]) '?([A-Z]\w*(?: (?!the\b)\w+){0,4})'? button\b")
ONLY_POSSIBLE = re.compile(r"\bcan (?:still )?(?:be requested|request|ask for)\b", re.IGNORECASE)
PERCENT = re.compile(r"\d\s*%|\bper ?cent\b", re.IGNORECASE)
FOR_THE_TOOLS = re.compile(
    r"<\||\|>|</?\w|\{\s*\"|\bfunctions\.|\b(?:preview_change|request_refund)\b", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class Known:
    account: Account
    question: str
    text: str
    requested: Refund | None = None

    @property
    def today(self) -> date:
        return self.account.time.date()


def is_known(count: Count, numbers: Numbers, account: Account) -> bool:
    number, unit = count
    if count == ALWAYS_TRUE or count in numbers.counts:
        return True
    if unit == "invoice":
        return number <= len(account.invoices)
    if unit == "payment":
        return number <= sum(1 for invoice in account.invoices if invoice.amount_due)
    if unit not in DAYS_IN:
        return False
    today = account.time.date()
    days = number * DAYS_IN[unit]
    lengths = {known * DAYS_IN[name] for known, name in numbers.counts if name in DAYS_IN}
    return days in lengths or any(abs((day - today).days) == days for day in numbers.days)


def unknown_days(answer: str, known: Known, used: Numbers, days: Collection[date]) -> Iterator[str]:
    yield from (each.text for each in used.dates if not any(map(each.fits, days)))
    for word, distance in (("tomorrow", 1), ("yesterday", -1)):
        if known.today + timedelta(days=distance) not in days and word in answer.lower():
            yield word


def unknown_counts(
    used: Numbers, facts: Numbers, asked: Numbers, account: Account
) -> Iterator[str]:
    may_be_repeated = {count for count in asked.counts if count[1] in CUSTOMERS_OWN}
    for count, text in used.counts.items():
        if count not in may_be_repeated and not is_known(count, facts, account):
            yield text
    counted = {100 * number for number, _ in may_be_repeated | facts.counts.keys()}
    known = counted | facts.amounts.keys() | facts.others.keys()
    yield from (text for number, text in used.others.items() if number not in known)


def unknown_names(answer: str, known: Known) -> Iterator[str]:
    facts = known.text.lower()
    names = (*QUOTED.findall(answer), *BUTTON.findall(answer))
    yield from (each for each in names if each.strip(" .,").lower() not in facts)


def meant(number: str, invoices: Iterable[str]) -> str:
    _, _, last = number.rpartition("-")
    same_end = [each for each in invoices if each.endswith(f"-{last}")]
    return next(iter(get_close_matches(number.upper(), same_end, 1, ONLY_A_TYPO)), "that invoice")


def advice(instead: str) -> str:
    return f'Leave it out or write "{instead}".'


def unknown_parts(answer: str, known: Known) -> Iterator[tuple[str, str]]:
    own_id = known.account.customer.id
    texts = (answer, known.text, known.question)
    used, facts, asked = (read_numbers(text.replace(own_id, "")) for text in texts)
    for cents, amount in used.amounts.items():
        if cents not in facts.amounts:
            yield amount, advice("that amount") if cents in asked.amounts else NEVER_CALCULATE
    for text in unknown_days(answer, known, used, facts.days | {known.today}):
        yield text, advice("that date")
    for text in unknown_counts(used, facts, asked, known.account):
        yield text, advice("that number")
    for text in unknown_names(answer, known):
        yield text, advice("the button")
    for number in sorted(used.invoices - facts.invoices):
        yield number, advice(meant(number, facts.invoices))


def is_english(sentence: str) -> bool:
    words = [word.lower() for word in WORD.findall(without_numbers(sentence))]
    if not all(word.isascii() for word in words):
        return False
    return len(words) < SHORT_SENTENCE or any(word in ENGLISH for word in words)


def mistakes_about_a_request(answer: str, refund: Refund) -> Iterator[str]:
    if refund.amount not in read_numbers(answer).amounts:
        yield f"Say that a refund of {dollars(refund.amount)} is requested."
    if ONLY_POSSIBLE.search(answer):
        yield "Say that the refund is requested now, not that it can be."
    if ASK_A_PERSON.lower() in answer.lower():
        yield f'Leave out "{ASK_A_PERSON}", because a person already gets the refund.'


def mistakes(answer: str, known: Known) -> list[str]:
    sentences = SENTENCE_END.split(answer)
    if not all(map(is_english, sentences)):
        return ["Write only in English."]
    found = [
        f'"{part}" isn\'t in the facts. {what_to_do}'
        for part, what_to_do in unknown_parts(answer, known)
    ]
    if PERCENT.search(answer):
        found.append("Don't use percentages.")
    if FOR_THE_TOOLS.search(answer):
        found.append("Leave out everything that isn't meant for the customer.")
    found += wrong_claims(answer, known.account, asked_now=known.requested is not None)
    if known.requested:
        found += mistakes_about_a_request(answer, known.requested)
    if ABOUT_THEM.search(answer):
        found.append('Write "you" to the customer.')
    if len(answer.split()) < MIN_ANSWER_WORDS:
        found.append("Write a whole sentence for the customer.")
    if len(answer) > MAX_ANSWER_LENGTH:
        found.append("The answer is too long. Use at most five sentences.")
    return list(dict.fromkeys(found))
