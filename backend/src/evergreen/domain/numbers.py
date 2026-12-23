import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

MONTHS = (
    *("january", "february", "march", "april", "may", "june"),
    *("july", "august", "september", "october", "november", "december"),
)
WORDS = {
    word: number
    for number, word in enumerate(
        (
            *("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"),
            *("ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen"),
            *("seventeen", "eighteen", "nineteen", "twenty"),
        )
    )
} | {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90, "hundred": 100}
WRITTEN = "|".join(WORDS)

MONTH = (
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
YEAR = r"(?P<year>20\d{2})"
BEFORE_A_MONTH = "in|of|since|until|till|from|for|before|after|by|to|during|through"
DATES = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"\b{DAY}\s+(?:of\s+)?{MONTH},?\s+{YEAR}\b",
        rf"\b{MONTH}\s+{DAY},?\s+{YEAR}\b",
        rf"\b{YEAR}-(?P<number>\d{{2}})-(?P<day>\d{{2}})\b",
        rf"\b{DAY}\s+(?:of\s+)?{MONTH}",
        rf"\b{MONTH}\s+{DAY}\b",
        rf"\b{MONTH},?\s+{YEAR}\b",
        r"\b(?P<day>\d{1,2})(?:st|nd|rd|th)\b",
        rf"\b(?:{BEFORE_A_MONTH})\s+{MONTH}",
        rf"\b{YEAR}\b",
    )
)
AMOUNT = r"(?P<amount>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
AMOUNTS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"\$\s*{AMOUNT}(?:\s*(?:usd|dollars?)\b)?",
        rf"\b(?:usd|us\$)\s*{AMOUNT}",
        rf"\b{AMOUNT}\s*(?:\$|(?:usd|dollars?|bucks?)\b)",
    )
)
CENTS = re.compile(r"\b(?P<cents>\d+)\s*(?:cents?\b|¢)", re.IGNORECASE)
INVOICE_NUMBER = re.compile(r"\b[A-Z0-9]{4,12}-\d{4}\b")
COUNT = re.compile(
    rf"\b(?P<count>\d+|{WRITTEN})[\s-]+(?:\w+\s+)?"
    r"(?P<unit>minute|hour|day|week|month|year|seat|project|percent)s?\b",
    re.IGNORECASE,
)

type Count = tuple[int, str]


@dataclass(frozen=True, slots=True)
class PartOfDate:
    text: str
    day: int | None = None
    month: int | None = None
    year: int | None = None

    def fits(self, known: date) -> bool:
        parts = ((self.day, known.day), (self.month, known.month), (self.year, known.year))
        return all(own in {None, other} for own, other in parts)

    @property
    def exact(self) -> date | None:
        if self.day is None or self.month is None or self.year is None:
            return None
        try:
            return date(self.year, self.month, self.day)
        except ValueError:
            return None


@dataclass(frozen=True, slots=True)
class Numbers:
    invoices: frozenset[str]
    amounts: dict[int, str]
    dates: tuple[PartOfDate, ...]
    counts: dict[Count, str]

    @property
    def days(self) -> frozenset[date]:
        return frozenset(day for each in self.dates if (day := each.exact))


class Reader:
    def __init__(self, text: str) -> None:
        self.rest = text

    def take(self, *patterns: re.Pattern[str]) -> Iterator[re.Match[str]]:
        for pattern in patterns:
            found = list(pattern.finditer(self.rest))
            self.rest = pattern.sub(lambda match: " " * len(match[0]), self.rest)
            yield from found


def read_month(name: str) -> int:
    return [month[:3] for month in MONTHS].index(name[:3].lower()) + 1


def read_date(match: re.Match[str]) -> PartOfDate:
    parts = match.groupdict()
    name = parts.get("month")
    day, month, year = (int(parts.get(each) or 0) for each in ("day", "number", "year"))
    if name:
        month = read_month(name)
    return PartOfDate(match[0].strip(" ."), day or None, month or None, year or None)


def read_amount(text: str) -> int:
    return round(float(text.replace(",", "")) * 100)


def read_count(text: str) -> int:
    return int(text) if text.isdigit() else WORDS[text.lower()]


def read_numbers(text: str) -> Numbers:
    reader = Reader(text)
    invoices = frozenset(match[0] for match in reader.take(INVOICE_NUMBER))
    amounts = {read_amount(match["amount"]): match[0].strip() for match in reader.take(*AMOUNTS)}
    amounts |= {int(match["cents"]): match[0] for match in reader.take(CENTS)}
    dates = tuple(map(read_date, reader.take(*DATES)))
    counts = {
        (read_count(match["count"]), match["unit"].lower()): match[0]
        for match in reader.take(COUNT)
    }
    return Numbers(invoices, amounts, dates, counts)


def without_numbers(text: str) -> str:
    reader = Reader(text)
    for _ in reader.take(INVOICE_NUMBER, *AMOUNTS, *DATES):
        pass
    return reader.rest
