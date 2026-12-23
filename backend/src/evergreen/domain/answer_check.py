import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from difflib import get_close_matches

from evergreen.domain.claims import SENTENCE_END, wrong_claims
from evergreen.domain.facts import ASK_A_PERSON, Account
from evergreen.domain.numbers import WRITTEN, Count, Numbers, read_numbers, without_numbers

LONGEST_ANSWER = 1_200
DAYS_IN = {"day": 1, "week": 7}
ALWAYS_TRUE: Count = (1, "month")
SHORTEST_ANSWER = 3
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
NEVER = tuple(
    (re.compile(pattern, re.IGNORECASE), message)
    for pattern, message in (
        (r"\d\s*%|\bper ?cent\b", "Don't use percentages."),
        (r"[€£¥₹]|\b(?:euros?|eur|gbp|idr|rupiah)\b", "Every amount is in US dollars."),
        (r"\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b", "Write dates like 5 January 2027."),
        (r"https?:|www\.|\S+@\S+\.\w", "Leave out web and email addresses."),
        (r"\b(?:in|cus|sub|evt|ch|pi|cn|re)_\w{6,}", "Leave out IDs."),
        (
            r"<\||\|>|</?\w|\{\s*\"|\bfunctions\.|\b(?:preview_change|request_refund)\b",
            "Leave out everything that isn't meant for the customer.",
        ),
        (
            rf"\b(?:{WRITTEN}|thousand)[\s-]+(?:dollars?|bucks?|cents?)\b",
            "Write amounts with digits, like $10.00.",
        ),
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
    asked_now: bool = False

    @property
    def today(self) -> date:
        return self.account.time.date()


def is_known(count: Count, numbers: Numbers, today: date) -> bool:
    number, unit = count
    if count == ALWAYS_TRUE or count in numbers.counts:
        return True
    if unit not in DAYS_IN:
        return False
    days = number * DAYS_IN[unit]
    lengths = {known * DAYS_IN[name] for known, name in numbers.counts if name in DAYS_IN}
    return days in lengths or any(abs((day - today).days) == days for day in numbers.days)


def unknown_days(answer: str, used: Numbers, facts: Numbers, today: date) -> Iterator[str]:
    days = facts.days | {today}
    yield from (each.text for each in used.dates if not any(map(each.fits, days)))
    for word, distance in (("tomorrow", 1), ("yesterday", -1)):
        if today + timedelta(days=distance) not in days and word in answer.lower():
            yield word


def unknown_counts(used: Numbers, facts: Numbers, asked: Numbers, today: date) -> Iterator[str]:
    may_be_repeated = {count for count in asked.counts if count[1] in CUSTOMERS_OWN}
    for count, text in used.counts.items():
        if count not in may_be_repeated and not is_known(count, facts, today):
            yield text


def unknown_names(answer: str, known: Known) -> Iterator[str]:
    facts = known.text.lower()
    yield from (each for each in QUOTED.findall(answer) if each.strip(" .,").lower() not in facts)


def meant(number: str, invoices: Iterable[str]) -> str:
    _, _, last = number.rpartition("-")
    same_end = [each for each in invoices if each.endswith(f"-{last}")]
    return next(iter(get_close_matches(number, same_end, 1, ONLY_A_TYPO)), "that invoice")


def advice(instead: str) -> str:
    return f'Leave it out or write "{instead}".'


def unknown_parts(answer: str, known: Known) -> Iterator[tuple[str, str]]:
    used, facts, asked = map(read_numbers, (answer, known.text, known.question))
    for cents, amount in used.amounts.items():
        if cents not in facts.amounts:
            yield amount, advice("that amount") if cents in asked.amounts else NEVER_CALCULATE
    for text in unknown_days(answer, used, facts, known.today):
        yield text, advice("that date")
    for text in unknown_counts(used, facts, asked, known.today):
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
        f"Don't write \"{claim}\", because that didn't happen."
        for sentence in sentences
        for claim in wrong_claims(sentence, known.account, asked_now=known.asked_now)
    ]
    if known.asked_now and ASK_A_PERSON.lower() in answer.lower():
        found.append(f'Leave out "{ASK_A_PERSON}", because a person already gets the refund.')
    if ABOUT_THEM.search(answer):
        found.append('Write "you" to the customer.')
    if len(answer.split()) < SHORTEST_ANSWER:
        found.append("Write a whole sentence for the customer.")
    if len(answer) > LONGEST_ANSWER:
        found.append("The answer is too long. Use at most five sentences.")
    return list(dict.fromkeys(found))
