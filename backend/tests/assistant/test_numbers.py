from datetime import date

import pytest

from evergreen.assistant.numbers import read_numbers, without_numbers


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("$10", [1000]),
        ("$10.00 and 13.55 dollars", [1000, 1355]),
        ("USD 1,234.50", [123450]),
        ("10$, 20 USD and 5 cents", [1000, 2000, 5]),
        ("-$6.77", [677]),
        ("10 seats for 5 people", []),
    ],
)
def test_amounts(text: str, cents: list[int]) -> None:
    assert sorted(read_numbers(text).amounts) == sorted(cents)


@pytest.mark.parametrize(
    "text",
    [
        *("5 January 2027", "5th of January 2027", "January 5, 2027", "Jan. 5th 2027"),
        *("2027-01-05", "05 jan 2027"),
    ],
)
def test_whole_dates(text: str) -> None:
    assert read_numbers(f"It ends on {text}.").days == {date(2027, 1, 5)}


@pytest.mark.parametrize(
    "text", ["5 January", "January 5", "January 2027", "the 5th", "in January", "2027"]
)
def test_parts_of_a_date(text: str) -> None:
    numbers = read_numbers(f"It ends {text}.")
    assert not numbers.days
    assert [each.fits(date(2027, 1, 5)) for each in numbers.dates] == [True]
    assert not any(each.fits(date(2028, 2, 6)) for each in numbers.dates)


def test_a_date_that_does_not_exist() -> None:
    assert not read_numbers("It ends on 31 February 2027.").days


def test_counts_and_invoices() -> None:
    numbers = read_numbers("OAKTR9P2-0004 has 12 seats for seven days, not two free weeks.")
    assert numbers.invoices == {"OAKTR9P2-0004"}
    assert set(numbers.counts) == {(12, "seat"), (7, "day"), (2, "week")}
    assert not numbers.dates


def test_words_stay_when_the_numbers_are_taken_out() -> None:
    words = without_numbers("OAKTR9P2-0004: $10.00 on 12 January 2027").split()
    assert words == [":", "on"]
