from dataclasses import replace
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from rhinvoice.domain.company.company import JANUARY
from rhinvoice.domain.numbering.sequence import (
    NumberSequence,
    SequenceKind,
    fiscal_year,
    format_number,
    validate_pattern,
    year_label,
)
from rhinvoice.domain.shared.errors import ValidationError

OCTOBER = 10
DATES = st.dates(min_value=date(2000, 1, 1), max_value=date(2098, 12, 31))
MONTHS = st.integers(min_value=1, max_value=12)


def test_format_number_placeholders() -> None:
    on = date(2026, 3, 9)
    assert format_number("R{YYYY}{NNNN}", 12, on, start_month=JANUARY) == "R20260012"
    assert format_number("{YY}-{MM}/{NNN}", 7, on, start_month=JANUARY) == "26-03/007"
    assert format_number("R{YY}{MM}{DD}-{NN}", 3, on, start_month=JANUARY) == "R260309-03"
    assert format_number("{DD}{N}", 1, date(2026, 12, 31), start_month=JANUARY) == "311"
    assert format_number("{N}", 12345, on, start_month=JANUARY) == "12345"
    assert format_number("{YY}{NN}", 5, date(2009, 1, 1), start_month=JANUARY) == "0905"


def test_default_sequences() -> None:
    for kind in SequenceKind:
        assert NumberSequence.default(kind).kind is kind
    invoice = NumberSequence.default(SequenceKind.INVOICE)
    assert (invoice.pattern, invoice.start_value, invoice.yearly_reset) == (
        "R{YYYY}{NNNN}",
        1,
        True,
    )
    customer = NumberSequence.default(SequenceKind.CUSTOMER)
    assert customer.preview(date(2026, 1, 1), start_month=JANUARY) == "1001"
    assert NumberSequence.default(SequenceKind.QUOTE).pattern == "A{YYYY}{NNNN}"
    assert NumberSequence.default(SequenceKind.CANCELLATION).pattern == "S{YYYY}{NNNN}"
    assert NumberSequence.default(SequenceKind.ARTICLE).start_value == 1


def test_allocation_counts_up_and_resets_each_year() -> None:
    sequence = NumberSequence.default(SequenceKind.INVOICE)
    first, sequence = sequence.allocate(date(2026, 12, 31), start_month=JANUARY)
    second, sequence = sequence.allocate(date(2026, 12, 31), start_month=JANUARY)
    assert (first, second) == ("R20260001", "R20260002")
    assert sequence.last_year == 2026
    assert sequence.preview(date(2027, 1, 1), start_month=JANUARY) == "R20270001"
    third, sequence = sequence.allocate(date(2027, 1, 1), start_month=JANUARY)
    assert third == "R20270001"
    assert sequence.next_value == 2


def test_no_reset_without_yearly_reset() -> None:
    sequence = NumberSequence.default(SequenceKind.CUSTOMER)
    _, sequence = sequence.allocate(date(2026, 12, 31), start_month=JANUARY)
    number, _ = sequence.allocate(date(2027, 1, 1), start_month=JANUARY)
    assert number == "1002"


def test_next_counter_reflects_the_yearly_reset() -> None:
    _, sequence = NumberSequence.default(SequenceKind.INVOICE).allocate(
        date(2026, 6, 1), start_month=JANUARY
    )
    assert sequence.next_counter(date(2026, 6, 2), start_month=JANUARY) == 2
    assert sequence.next_counter(date(2027, 1, 1), start_month=JANUARY) == 1


def test_reconfigured_next_value_applies_in_the_year_of_the_change() -> None:
    _, sequence = NumberSequence.default(SequenceKind.INVOICE).allocate(
        date(2025, 6, 1), start_month=JANUARY
    )
    sequence = sequence.reconfigure(
        pattern="R{YYYY}{NNNN}",
        start_value=1,
        yearly_reset=True,
        next_value=50,
        on=date(2026, 3, 1),
        start_month=JANUARY,
    )
    assert sequence.last_year == 2026
    number, sequence = sequence.allocate(date(2026, 3, 2), start_month=JANUARY)
    assert number == "R20260050"
    assert sequence.preview(date(2027, 1, 1), start_month=JANUARY) == "R20270001"


def test_reconfiguring_in_december_still_resets_in_january() -> None:
    sequence = NumberSequence.default(SequenceKind.INVOICE).reconfigure(
        pattern="R{YYYY}{NNNN}",
        start_value=1,
        yearly_reset=True,
        next_value=57,
        on=date(2026, 12, 20),
        start_month=JANUARY,
    )
    assert sequence.allocate(date(2027, 1, 4), start_month=JANUARY)[0] == "R20270001"


def test_numbers_must_fit_the_column() -> None:
    long = NumberSequence.default(SequenceKind.CUSTOMER).reconfigure(
        pattern="KUNDE-{YYYY}-{NNNNNNNNNNNN}",
        start_value=1,
        yearly_reset=False,
        next_value=1,
        on=date(2026, 1, 1),
        start_month=JANUARY,
    )
    with pytest.raises(ValidationError) as error:
        long.preview(date(2026, 1, 1), start_month=JANUARY)
    assert error.value.details == {
        "pattern": "numbers of this sequence must have at most 20 characters"
    }
    with pytest.raises(ValidationError):
        long.allocate(date(2026, 1, 1), start_month=JANUARY)
    longest = NumberSequence.default(SequenceKind.CUSTOMER).reconfigure(
        pattern="KUNDE-{YYYY}-{NNNNNNNNN}",
        start_value=1,
        yearly_reset=False,
        next_value=1,
        on=date(2026, 1, 1),
        start_month=JANUARY,
    )
    assert longest.preview(date(2026, 1, 1), start_month=JANUARY) == "KUNDE-2026-000000001"


def test_an_exhausted_sequence_is_reported() -> None:
    last = NumberSequence.default(SequenceKind.ARTICLE).reconfigure(
        pattern="{N}",
        start_value=1,
        yearly_reset=False,
        next_value=10**12 - 2,
        on=date(2026, 1, 1),
        start_month=JANUARY,
    )
    number, last = last.allocate(date(2026, 1, 1), start_month=JANUARY)
    assert number == str(10**12 - 2)
    with pytest.raises(ValidationError) as error:
        last.allocate(date(2026, 1, 1), start_month=JANUARY)
    assert error.value.details == {
        "next_value": "the number sequence is exhausted, please reconfigure it"
    }


def test_reconfigure_continues_after_previous_program() -> None:
    sequence = NumberSequence.default(SequenceKind.INVOICE).reconfigure(
        pattern="RE-{YY}-{NNNNN}",
        start_value=1,
        yearly_reset=True,
        next_value=345,
        on=date(2026, 1, 1),
        start_month=JANUARY,
    )
    assert sequence.preview(date(2026, 5, 1), start_month=JANUARY) == "RE-26-00345"
    assert (sequence.pattern, sequence.start_value, sequence.yearly_reset, sequence.next_value) == (
        "RE-{YY}-{NNNNN}",
        1,
        True,
        345,
    )
    plain = sequence.reconfigure(
        pattern="{NNN}",
        start_value=7,
        yearly_reset=False,
        next_value=9,
        on=date(2026, 1, 1),
        start_month=JANUARY,
    )
    assert (plain.start_value, plain.yearly_reset) == (7, False)


def test_sequence_validates_its_pattern_with_reset_flag() -> None:
    with pytest.raises(ValidationError):
        NumberSequence(
            kind=SequenceKind.INVOICE,
            pattern="{NNNN}",
            start_value=1,
            yearly_reset=True,
            next_value=1,
        )


@pytest.mark.parametrize(
    ("pattern", "reset", "message"),
    [
        ("", False, "pattern must have 1 to 40 characters"),
        ("{N}" + "x" * 38, False, "pattern must have 1 to 40 characters"),
        ("R{YYYY}", False, "pattern must contain exactly one counter such as {NNNN}"),
        ("{NN}{NNN}", False, "pattern must contain exactly one counter such as {NNNN}"),
        ("{D}{NNN}", False, "unknown placeholder {D}"),
        ("{MM+1}{NNN}", False, "unknown placeholder {MM+1}"),
        ("{N+1}", False, "unknown placeholder {N+1}"),
        (
            "{YY+2}{NNN}",
            False,
            "pattern may only contain letters, digits and - _ / . besides placeholders",
        ),
        (
            "R {NNN}",
            False,
            "pattern may only contain letters, digits and - _ / . besides placeholders",
        ),
        (
            "{NNN} x",
            False,
            "pattern may only contain letters, digits and - _ / . besides placeholders",
        ),
        (
            "{YY}-{NNN} x{MM}",
            False,
            "pattern may only contain letters, digits and - _ / . besides placeholders",
        ),
        (
            "{NNNN}",
            True,
            (
                "a yearly reset needs a year such as {YYYY} or {YY} in the pattern,"
                " otherwise numbers repeat"
            ),
        ),
    ],
)
def test_invalid_patterns(pattern: str, reset: bool, message: str) -> None:
    with pytest.raises(ValidationError) as error:
        validate_pattern(pattern, yearly_reset=reset)
    assert error.value.details == {"pattern": message}


def test_valid_patterns() -> None:
    validate_pattern("{N}" + "x" * 37, yearly_reset=False)
    validate_pattern("RE/{YY}.{MM}-{NNNN}_x", yearly_reset=True)
    validate_pattern("R{YYYY}{MM}{DD}-{NN}", yearly_reset=True)
    validate_pattern("{YYYY}{YY+1}-{NNN}", yearly_reset=True)
    validate_pattern("R{YY+1}{NNN}", yearly_reset=True)
    validate_pattern("R{YYYY+1}/{NNN}", yearly_reset=True)


@pytest.mark.parametrize(
    ("field", "values", "message"),
    [
        ("start_value", {"start_value": 0}, "start value must be a positive number"),
        ("start_value", {"start_value": 10**12}, "start value must be a positive number"),
        ("next_value", {"next_value": 0}, "next value must be a positive number"),
        ("next_value", {"next_value": 10**12}, "next value must be a positive number"),
    ],
)
def test_counter_bounds(field: str, values: dict[str, int], message: str) -> None:
    arguments: dict[str, object] = {
        "kind": SequenceKind.INVOICE,
        "pattern": "{NNNN}",
        "start_value": 1,
        "yearly_reset": False,
        "next_value": 1,
        **values,
    }
    with pytest.raises(ValidationError) as error:
        NumberSequence(**arguments)  # type: ignore[arg-type]  # dynamic test values
    assert error.value.details == {field: message}
    assert NumberSequence(**{**arguments, field: 10**12 - 1}).pattern == "{NNNN}"  # type: ignore[arg-type]


@given(
    st.integers(min_value=1, max_value=500),
    st.dates(min_value=date(2000, 1, 1), max_value=date(2099, 12, 31)),
)
def test_allocated_numbers_are_unique_within_a_year(count: int, on: date) -> None:
    sequence = NumberSequence.default(SequenceKind.INVOICE)
    numbers: list[str] = []
    for _ in range(count):
        number, sequence = sequence.allocate(on, start_month=JANUARY)
        numbers.append(number)
    assert len(set(numbers)) == count
    assert numbers[0] == f"R{on.year}0001"


# --- Fiscal years (ADR 0047) --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("on", "start_month", "year"),
    [
        (date(2026, 1, 1), JANUARY, 2026),
        (date(2026, 12, 31), JANUARY, 2026),
        (date(2026, 9, 30), OCTOBER, 2025),
        (date(2026, 10, 1), OCTOBER, 2026),
        (date(2027, 9, 30), OCTOBER, 2026),
        (date(2026, 11, 30), 12, 2025),
        (date(2026, 12, 1), 12, 2026),
        (date(2026, 1, 31), 2, 2025),
        (date(2026, 2, 1), 2, 2026),
    ],
)
def test_fiscal_year_is_the_year_it_began(on: date, start_month: int, year: int) -> None:
    assert fiscal_year(on, start_month) == year


@given(DATES, MONTHS)
def test_a_fiscal_year_holds_the_twelve_months_from_its_start(on: date, start_month: int) -> None:
    year = fiscal_year(on, start_month)
    assert date(year, start_month, 1) <= on < date(year + 1, start_month, 1)


@given(DATES)
def test_a_fiscal_year_from_january_is_the_calendar_year(on: date) -> None:
    assert fiscal_year(on, JANUARY) == on.year


@pytest.mark.parametrize(
    ("year", "start_month", "label"),
    [
        (2027, JANUARY, "2027"),
        (2027, OCTOBER, "2027/28"),
        (2027, 2, "2027/28"),
        (2099, 7, "2099/00"),
    ],
)
def test_year_label(year: int, start_month: int, label: str) -> None:
    assert year_label(year, start_month) == label


def test_format_number_uses_the_fiscal_year_and_the_year_after_it() -> None:
    pattern = "{YYYY}{YY+1}-{NNN}"
    assert format_number(pattern, 2, date(2026, 11, 5), start_month=OCTOBER) == "202627-002"
    assert format_number(pattern, 2, date(2026, 9, 30), start_month=OCTOBER) == "202526-002"
    assert format_number(pattern, 2, date(2026, 9, 30), start_month=JANUARY) == "202627-002"
    assert format_number("{YY}{YYYY+1}{N}", 1, date(2027, 3, 1), start_month=OCTOBER) == "2620271"
    assert format_number("{YY+1}{N}", 1, date(2099, 12, 1), start_month=JANUARY) == "001"
    # Month and day stay those of the calendar.
    on = date(2027, 3, 5)
    assert format_number("{YYYY}-{MM}{DD}-{N}", 1, on, start_month=OCTOBER) == "2026-0305-1"


def _issue_numbers(start_month: int) -> NumberSequence:
    """Return the sequence of issue #101: ``202627-003`` comes next on 29 November 2026."""
    return NumberSequence.default(SequenceKind.INVOICE).reconfigure(
        pattern="{YYYY}{YY+1}-{NNN}",
        start_value=1,
        yearly_reset=True,
        next_value=3,
        on=date(2026, 11, 29),
        start_month=start_month,
    )


def test_numbers_restart_with_each_fiscal_year() -> None:
    sequence = _issue_numbers(OCTOBER)
    assert sequence.last_year == 2026
    number, sequence = sequence.allocate(date(2027, 9, 30), start_month=OCTOBER)
    assert number == "202627-003"
    assert not sequence.starts_new_year(date(2027, 9, 30), start_month=OCTOBER)
    assert sequence.starts_new_year(date(2027, 10, 1), start_month=OCTOBER)
    assert sequence.next_counter(date(2027, 10, 1), start_month=OCTOBER) == 1
    number, sequence = sequence.allocate(date(2027, 10, 1), start_month=OCTOBER)
    assert number == "202728-001"
    assert sequence.last_year == 2027
    assert sequence.allocate(date(2028, 1, 3), start_month=OCTOBER)[0] == "202728-002"


def test_a_new_year_needs_an_earlier_number() -> None:
    sequence = NumberSequence.default(SequenceKind.INVOICE)
    assert not sequence.starts_new_year(date(2027, 10, 1), start_month=OCTOBER)
    _, sequence = sequence.allocate(date(2026, 12, 1), start_month=JANUARY)
    assert not sequence.starts_new_year(date(2026, 12, 2), start_month=JANUARY)
    assert sequence.starts_new_year(date(2027, 1, 1), start_month=JANUARY)


def test_a_new_year_without_reset_keeps_counting() -> None:
    sequence = _issue_numbers(OCTOBER)
    sequence = replace(sequence, pattern="{YYYY}-{NNN}", yearly_reset=False)
    assert sequence.starts_new_year(date(2027, 10, 1), start_month=OCTOBER)
    assert sequence.preview(date(2027, 10, 1), start_month=OCTOBER) == "2027-003"


@given(st.lists(DATES, min_size=1, max_size=60), MONTHS)
def test_the_counter_restarts_exactly_with_a_new_fiscal_year(
    days: list[date], start_month: int
) -> None:
    sequence = NumberSequence.default(SequenceKind.INVOICE)
    numbers: list[str] = []
    counter, last = 0, None
    for on in sorted(days):
        year = fiscal_year(on, start_month)
        counter = 1 if year != last else counter + 1
        last = year
        number, sequence = sequence.allocate(on, start_month=start_month)
        assert number == f"R{year}{counter:04d}"
        numbers.append(number)
    assert len(set(numbers)) == len(numbers)


@given(st.lists(DATES, min_size=1, max_size=60))
def test_january_numbers_as_before_fiscal_years(days: list[date]) -> None:
    """With the start in January a number depends on the calendar year only, as before."""
    sequence = NumberSequence.default(SequenceKind.QUOTE)
    counter, last = 0, None
    for on in sorted(days):
        counter = 1 if on.year != last else counter + 1
        last = on.year
        number, sequence = sequence.allocate(on, start_month=JANUARY)
        assert number == f"A{on.year}{counter:04d}"
        assert sequence.last_year == on.year


# --- Another start month (ADR 0047) ---------------------------------------------------------------


def _running(on: date, start_month: int, next_value: int = 51) -> NumberSequence:
    """Return an invoice sequence whose last number was given on ``on``."""
    sequence = replace(NumberSequence.default(SequenceKind.INVOICE), next_value=next_value)
    return sequence.allocate(on, start_month=start_month)[1]


def test_moving_the_start_in_the_running_year_keeps_counting() -> None:
    # Issue #101: the fiscal year 2026/27 is in progress when the start moves to October.
    sequence = _running(date(2026, 11, 2), JANUARY).with_start_month(
        previous=JANUARY, new=OCTOBER, today=date(2026, 11, 29)
    )
    assert sequence.last_year == 2026
    assert sequence.preview(date(2026, 11, 29), start_month=OCTOBER) == "R20260052"
    assert sequence.preview(date(2027, 9, 30), start_month=OCTOBER) == "R20260052"
    assert sequence.preview(date(2027, 10, 1), start_month=OCTOBER) == "R20270001"


def test_moving_the_start_before_today_keeps_the_counter_of_the_year_in_progress() -> None:
    # On 20 September the fiscal year from October is still 2025/26.
    sequence = _running(date(2026, 9, 15), JANUARY).with_start_month(
        previous=JANUARY, new=OCTOBER, today=date(2026, 9, 20)
    )
    assert sequence.last_year == 2025
    assert not sequence.starts_new_year(date(2026, 9, 20), start_month=OCTOBER)
    assert sequence.next_counter(date(2026, 9, 30), start_month=OCTOBER) == 52
    assert sequence.next_counter(date(2026, 10, 1), start_month=OCTOBER) == 1


def test_moving_the_start_back_to_january_keeps_counting_until_next_january() -> None:
    sequence = _running(date(2027, 2, 1), OCTOBER).with_start_month(
        previous=OCTOBER, new=JANUARY, today=date(2027, 3, 1)
    )
    assert sequence.last_year == 2027
    assert sequence.preview(date(2027, 3, 1), start_month=JANUARY) == "R20270052"
    assert sequence.preview(date(2028, 1, 1), start_month=JANUARY) == "R20280001"


def test_a_counter_of_an_earlier_year_keeps_its_year() -> None:
    sequence = _running(date(2025, 11, 3), JANUARY)
    moved = sequence.with_start_month(previous=JANUARY, new=OCTOBER, today=date(2026, 11, 29))
    assert moved == sequence
    assert moved.next_counter(date(2026, 11, 29), start_month=OCTOBER) == 1
    unused = NumberSequence.default(SequenceKind.INVOICE)
    assert unused.with_start_month(previous=JANUARY, new=OCTOBER, today=date(2026, 1, 5)) == unused


@given(DATES, DATES, MONTHS, MONTHS)
def test_a_new_start_month_never_resets_a_running_counter(
    first: date, second: date, previous: int, new: int
) -> None:
    last, today = sorted((first, second))
    sequence = _running(last, previous)
    moved = sequence.with_start_month(previous=previous, new=new, today=today)
    if sequence.last_year == fiscal_year(today, previous):
        # Counting on in the year in progress, whatever the new month.
        assert moved.next_counter(today, start_month=new) == 52
        assert not moved.starts_new_year(today, start_month=new)
    else:
        assert moved == sequence
