import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

MONTHS = (
    *("january", "february", "march", "april", "may", "june"),
    *("july", "august", "september", "october", "november", "december"),
)
ONES = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
TEENS = (
    *("ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen"),
    *("seventeen", "eighteen", "nineteen"),
)
TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
WORDS = {word: number for number, word in enumerate(("zero", *ONES, *TEENS))} | {
    word: 10 * number for number, word in enumerate(TENS, 2)
}
WRITTEN = rf"(?:{'|'.join(TENS)})[\s-](?:{'|'.join(ONES)})|{'|'.join(WORDS)}"

MONTH_NAME = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
MONTH = rf"(?P<month>{MONTH_NAME})\b\.?"
OWN_NAME = (
    r"(?-i:(?P<month>(?:Jan|Febr)uary|March|April|June|July|August|(?:Septem|Octo|Novem|Decem)ber|"
    r"(?<=[a-z,] )May))\b"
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
        rf"\b{OWN_NAME}",
        rf"\b{YEAR}\b",
    )
)
NUMERIC_DATE = re.compile(r"\b\d{1,2}([/.-])\d{1,2}\1\d{2,4}\b|\b\d{1,2}/\d{1,2}\b")
AMOUNT = r"(?P<amount>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
DOLLARS = r"(?:usd|(?:us )?d[oó]ll?ar(?:s|es|i)?|bucks?)\b"
AMOUNTS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"\$\s*{AMOUNT}(?:\s*{DOLLARS})?",
        rf"\b(?:usd|us\$)\s*{AMOUNT}",
        rf"\b{AMOUNT}[\s-]*(?:\$|{DOLLARS})",
    )
)
NUMBER_WORD = rf"(?:{'|'.join((*WORDS, 'hundred', 'thousand'))})"
WRITTEN_AMOUNT = re.compile(
    rf"\b(?P<words>(?:a[\s-]+)?{NUMBER_WORD}(?:[\s-]+(?:and[\s-]+)?{NUMBER_WORD})*)[\s-]+{DOLLARS}",
    re.IGNORECASE,
)
WISH = re.compile(
    r"\b(?:refund|give|send|pay|return|transfer|get|want|need)"
    r"(?:\s+(?:me|us|back|my|the|just|only|about|another))*"
    rf"\s+{AMOUNT}\b",
    re.IGNORECASE,
)
CENTS = re.compile(r"\b(?P<cents>\d+)\s*(?:cents?\b|¢)", re.IGNORECASE)
INVOICE_NUMBER = re.compile(
    r"\b(?=[A-Z0-9]*[A-Z])[A-Z0-9]{4,12}(?:-[A-Z0-9]{1,8})?-\d+\b|"
    r"\b(?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{6,16}(?:-\d+)?\b"
)
TIMES = "\u00d7"
SAME_UNIT = dict.fromkeys(
    (
        *("person", "people", "user", "member", "colleague", "teammate"),
        *(f"{TIMES} pro", f"{TIMES} team"),
    ),
    "seat",
) | {"charge": "payment"}
UNIT = "|".join(
    (
        *("minute", "hour", "day", "week", "month", "year", "percent"),
        *("seat", "project", "payment", "invoice", *SAME_UNIT),
    )
)
ADDED = "more|other|further|additional|extra|full|whole|separate|different|business|working"
COUNT = re.compile(
    rf"\b(?P<count>\d{{1,3}}(?:,\d{{3}})+|\d+|{WRITTEN})[\s-]+"
    rf"(?:(?:{ADDED})\s+)*(?:\w+\s+)?(?P<unit>{UNIT})s?\b",
    re.IGNORECASE,
)
LIST_MARK = re.compile(r"^[ \t]*\d{1,2}[.)](?=\s)", re.MULTILINE)
LOOSE = re.compile(rf"(?<![A-Za-z])(?<![A-Za-z]-){AMOUNT}")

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
    others: dict[int, str]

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


def read_words(text: str) -> int:
    thousands = rest = 0
    for word in re.split(r"[\s-]+", text.lower()):
        if word == "thousand":
            thousands, rest = 1_000 * max(rest, 1), 0
        elif word == "hundred":
            rest = 100 * max(rest, 1)
        else:
            rest += WORDS.get(word, 0)
    return thousands + rest


def read_count(text: str) -> int:
    number = text.replace(",", "")
    if number.isdigit():
        return int(number)
    return sum(WORDS[word] for word in re.split(r"[\s-]", number.lower()))


def read_unit(name: str) -> str:
    return SAME_UNIT.get(name.lower(), name.lower())


def read_numbers(text: str) -> Numbers:
    reader = Reader(LIST_MARK.sub("", text))
    invoices = frozenset(match[0] for match in reader.take(INVOICE_NUMBER))
    amounts = {read_amount(match["amount"]): match[0].strip() for match in reader.take(*AMOUNTS)}
    amounts |= {100 * read_words(match["words"]): match[0] for match in reader.take(WRITTEN_AMOUNT)}
    amounts |= {int(match["cents"]): match[0] for match in reader.take(CENTS)}
    dates = tuple(map(read_date, reader.take(*DATES)))
    counts = {
        (read_count(match["count"]), read_unit(match["unit"])): match[0]
        for match in reader.take(COUNT)
    }
    others = {read_amount(match["amount"]): match[0] for match in reader.take(LOOSE)}
    return Numbers(invoices, amounts, dates, counts, others)


def wished_amounts(question: str) -> set[int]:
    reader = Reader(question)
    for _ in reader.take(INVOICE_NUMBER, NUMERIC_DATE, *DATES, COUNT):
        pass
    bare = {read_amount(match["amount"]) for match in reader.take(WISH)}
    return bare | read_numbers(question).amounts.keys()


def without_numbers(text: str) -> str:
    reader = Reader(text)
    for _ in reader.take(INVOICE_NUMBER, *AMOUNTS, *DATES):
        pass
    return reader.rest
