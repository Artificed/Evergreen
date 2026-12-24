import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from difflib import get_close_matches

from evergreen.assistant.claims import SENTENCE_END, wrong_claims
from evergreen.assistant.numbers import (
    MONTH_NAME,
    NUMERIC_DATE,
    WRITTEN,
    Count,
    Numbers,
    read_amount,
    read_numbers,
    without_numbers,
)
from evergreen.domain.emails import dollars
from evergreen.domain.facts import ASK_A_PERSON, Account
from evergreen.domain.plan_changes import Choice
from evergreen.domain.plans import PLANS, TEAM
from evergreen.domain.refunds import Refund

MAX_ANSWER_LENGTH = 1_200
DAYS_IN = {"day": 1, "week": 7}
MONTHS_IN = {"month": 1, "year": 12}
ALWAYS_TRUE: Count = (1, "month")
MAX_DAYS_TO_NEXT_WEEK = 14
MIN_ANSWER_WORDS = 3
SHORT_SENTENCE = 5
ONLY_A_TYPO = 0.8
CUSTOMERS_OWN = frozenset({"project", "seat"})
NEVER_CALCULATE = "Leave the whole sentence out, and never calculate an amount."
ABOUT_THEM = re.compile(r"\b(?:the|this) customer\b(?! before)", re.IGNORECASE)
ENGLISH = frozenset(
    (
        *("a", "about", "after", "all", "an", "and", "any", "are", "as", "at", "be", "because"),
        *("been", "before", "both", "but", "by", "can", "can't", "do", "don't", "each", "for"),
        *("from", "has", "have", "hence", "how", "i", "if", "in", "is", "it", "it's", "its"),
        *("more", "no", "not", "of", "on", "only", "or", "other", "please", "so", "than", "that"),
        *("the", "then", "there", "therefore", "these", "they", "this", "those", "three", "to"),
        *("two", "under", "until", "was", "were", "what", "when", "where", "which", "while"),
        *("will", "with", "you", "you're", "your", "yours"),
    )
)
WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
QUOTED = re.compile(r'"([^"\n]{2,80})"')
BUTTON = re.compile(r"\b(?:[Tt]he|[Aa]) '?([A-Z]\w*(?: (?!the\b)\w+){0,4})'? button\b")
SAME_SENTENCE = r"(?:[^.;]|\.\d)*"
ONLY_POSSIBLE = re.compile(
    rf"\brefund\b{SAME_SENTENCE}\bcan(?: still| also| now)? be requested\b|"
    rf"\byou can(?: still| also| now)? (?:request|ask for)\b{SAME_SENTENCE}\brefund\b",
    re.IGNORECASE,
)
PERIOD = re.compile(
    r"(?<!the )(?<!your )(?<!each )(?<!every )\b(next|last) (week|month|year)\b", re.IGNORECASE
)
PRICE = re.compile(
    r"\b(?P<plan>pro|team)\b(?:(?!\b(?:free|pro|team)\b)[^.$\n]){0,60}?"
    r"\b(?:costs?|is|for|at|of)\b[^.$\n]{0,15}"
    r"\$(?P<amount>\d[\d,.]*)(?: usd)? (?:a|per|each|every) (?P<unit>day|week|month|year)\b"
    r"(?! (?:ago|before|earlier|after|later))",
    re.IGNORECASE,
)
SEATS = re.compile(r"\b(?:with|for) (\d+) (?:seats?|people)\b", re.IGNORECASE)
ORDINAL = (
    r"(?:(?:twenty|thirty)[\s-])?(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)|"
    r"tenth|eleventh|twelfth|(?:thir|four|fif|six|seven|eigh|nine)teenth|twentieth|thirtieth"
)
OTHER_DATE = (
    rf"{NUMERIC_DATE.pattern}|"
    r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b|"
    rf"\b(?:{ORDINAL}) of {MONTH_NAME}\b"
)
NEVER = tuple(
    (re.compile(pattern, re.IGNORECASE), message)
    for pattern, message in (
        (r"\d\s*%|\bper ?cent\b", "Don't use percentages."),
        (r"[€£¥₹]|\b(?:euros?|eur|gbp|idr|rupiah)\b", "Every amount is in US dollars."),
        (OTHER_DATE, "Write dates like 5 January 2027."),
        (
            r"https?:|www\.|\S+@\S+\.\w|\b[\w-]+\.(?:com|net|org|io|app|dev|example)\b",
            "Leave out web and email addresses.",
        ),
        (r"\b(?:in|cus|sub|evt|ch|pi|cn|re)_\w{6,}", "Leave out IDs."),
        (
            r"<\||\|>|</?\w|\{\s*\"|\bfunctions\.|\b(?:preview_change|request_refund)\b",
            "Leave out everything that isn't meant for the customer.",
        ),
        (
            rf"\b(?:{WRITTEN})[\s-]+(?:dollars?|bucks?|cents?)\b|\$\s*(?:\d[\d,.]*\s*[km]\b|\d+,\d\d?(?!\d))",
            "Write amounts with digits, like $10.00.",
        ),
        (r"\b(?:hundred|thousand|million)s?\b", "Write numbers with digits, like 500."),
        (
            r"(?-i:[a-z\d)\"'][.!?][\"')]?[A-Z])",
            "Those are two answers in one. Write only one of them.",
        ),
    )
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


def is_in(period: str, unit: str, day: date, today: date) -> bool:
    distance = 1 if period == "next" else -1
    if unit == "year":
        return day.year == today.year + distance
    if unit == "month":
        months = 12 * (day.year - today.year) + day.month - today.month
        return months == distance
    return 0 < distance * (day - today).days < MAX_DAYS_TO_NEXT_WEEK


def unknown_days(answer: str, known: Known, used: Numbers, days: Collection[date]) -> Iterator[str]:
    today, question = known.today, known.question.lower()
    yield from (each.text for each in used.dates if not any(map(each.fits, days)))
    for word, distance in (("tomorrow", 1), ("yesterday", -1)):
        if today + timedelta(days=distance) not in days and word in answer.lower():
            yield word
    for match in PERIOD.finditer(answer):
        period, unit = match[0].lower().split()
        if match[0].lower() not in question and not any(
            is_in(period, unit, day, today) for day in days
        ):
            yield match[0]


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


def wrong_prices(answer: str) -> Iterator[str]:
    for match in PRICE.finditer(answer):
        plan, cents = PLANS[match["plan"].lower()], read_amount(match["amount"])
        seats, months = SEATS.search(match[0]), MONTHS_IN.get(match["unit"].lower(), 0)
        price = months * Choice(plan, int(seats[1]) if seats else 1).monthly_cents
        any_seats = plan is TEAM and not seats
        if not (price and cents and cents % price == 0 if any_seats else cents == price):
            yield match[0]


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
    for text in wrong_prices(answer):
        yield text, NEVER_CALCULATE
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
    found += [message for pattern, message in NEVER if pattern.search(answer)]
    found += [
        f'Don\'t write "{claim}", because {why}.'
        for claim, why in wrong_claims(answer, known.account, asked_now=known.requested is not None)
    ]
    if known.requested:
        found += mistakes_about_a_request(answer, known.requested)
    if ABOUT_THEM.search(answer):
        found.append('Write "you" to the customer.')
    if len(answer.split()) < MIN_ANSWER_WORDS:
        found.append("Write a whole sentence for the customer.")
    if len(answer) > MAX_ANSWER_LENGTH:
        found.append("The answer is too long. Use at most five sentences.")
    return list(dict.fromkeys(found))
