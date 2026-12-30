"""Number sequences for documents and master data.

A pattern such as ``R{YYYY}{NNNN}`` is expanded with the date and a counter.
The date is the day the number is assigned: for documents the day of issuing.
The year of a number is its fiscal year, named by the calendar year in which that
fiscal year began; with the default start in January it is the calendar year (ADR 0047).
Document numbers are only assigned when a document is issued, inside the
issuing transaction with a row lock (``SELECT ... FOR UPDATE``), so that
numbers are gapless and unique.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING

from rhinvoice.domain.company.company import JANUARY
from rhinvoice.domain.shared.errors import ValidationError

if TYPE_CHECKING:
    from datetime import date

MAX_PATTERN_LENGTH = 40
MAX_COUNTER = 10**12
_PLACEHOLDER = re.compile(r"\{([A-Z]+(?:\+1)?)\}")
_ALLOWED_LITERAL = re.compile(r"^[A-Za-z0-9\-_/.]*$")
YEAR_PLACEHOLDERS = frozenset({"YYYY", "YY", "YYYY+1", "YY+1"})
"""The fiscal year and the year after it (``{YYYY}{YY+1}`` gives 202627 for 2026/27)."""
_DATE_PLACEHOLDERS = YEAR_PLACEHOLDERS | {"MM", "DD"}


class SequenceKind(StrEnum):
    INVOICE = "invoice"
    QUOTE = "quote"
    CANCELLATION = "cancellation"
    DELIVERY_NOTE = "delivery_note"
    CUSTOMER = "customer"
    ARTICLE = "article"


MAX_NUMBER_LENGTH: dict[SequenceKind, int] = {
    SequenceKind.INVOICE: 30,
    SequenceKind.QUOTE: 30,
    SequenceKind.CANCELLATION: 30,
    SequenceKind.DELIVERY_NOTE: 30,
    SequenceKind.CUSTOMER: 20,
    SequenceKind.ARTICLE: 30,
}
"""Length of the number columns; longer numbers cannot be stored."""

DEFAULT_PATTERNS: dict[SequenceKind, tuple[str, int, bool]] = {
    SequenceKind.INVOICE: ("R{YYYY}{NNNN}", 1, True),
    SequenceKind.QUOTE: ("A{YYYY}{NNNN}", 1, True),
    SequenceKind.CANCELLATION: ("S{YYYY}{NNNN}", 1, True),
    SequenceKind.DELIVERY_NOTE: ("L{YYYY}{NNNN}", 1, True),
    SequenceKind.CUSTOMER: ("{NNNN}", 1001, False),
    SequenceKind.ARTICLE: ("{N}", 1, False),
}


def validate_pattern(pattern: str, *, yearly_reset: bool) -> None:
    if not pattern or len(pattern) > MAX_PATTERN_LENGTH:
        raise ValidationError("pattern", f"pattern must have 1 to {MAX_PATTERN_LENGTH} characters")
    placeholders = _PLACEHOLDER.findall(pattern)
    counters = [name for name in placeholders if set(name) == {"N"}]
    unknown = [
        name for name in placeholders if name not in _DATE_PLACEHOLDERS and set(name) != {"N"}
    ]
    if unknown:
        raise ValidationError("pattern", f"unknown placeholder {{{unknown[0]}}}")
    if len(counters) != 1:
        raise ValidationError("pattern", "pattern must contain exactly one counter such as {NNNN}")
    literals = _PLACEHOLDER.split(pattern)[::2]
    if not all(_ALLOWED_LITERAL.fullmatch(literal) for literal in literals):
        raise ValidationError(
            "pattern",
            "pattern may only contain letters, digits and - _ / . besides placeholders",
        )
    if yearly_reset and not YEAR_PLACEHOLDERS & set(placeholders):
        raise ValidationError(
            "pattern",
            "a yearly reset needs a year such as {YYYY} or {YY} in the pattern,"
            " otherwise numbers repeat",
        )


def fiscal_year(on: date, start_month: int) -> int:
    """Calendar year in which the fiscal year that contains ``on`` began."""
    return on.year if on.month >= start_month else on.year - 1


def year_label(year: int, start_month: int) -> str:
    """Name of a fiscal year: ``2027``, or ``2027/28`` when it does not begin in January."""
    if start_month == JANUARY:
        return str(year)
    return f"{year}/{(year + 1) % 100:02d}"


def format_number(pattern: str, counter: int, on: date, *, start_month: int) -> str:
    year = fiscal_year(on, start_month)
    dates = {
        "YYYY": f"{year:04d}",
        "YY": f"{year % 100:02d}",
        "YYYY+1": f"{year + 1:04d}",
        "YY+1": f"{(year + 1) % 100:02d}",
        "MM": f"{on.month:02d}",
        "DD": f"{on.day:02d}",
    }

    def expand(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in dates:
            return dates[name]
        return f"{counter:0{len(name)}d}"

    return _PLACEHOLDER.sub(expand, pattern)


@dataclass(frozen=True, slots=True)
class NumberSequence:
    kind: SequenceKind
    pattern: str
    start_value: int
    yearly_reset: bool
    next_value: int
    """Counter used for the next number (before a possible yearly reset)."""
    last_year: int | None = None
    """Fiscal year of the last assigned number (see ``fiscal_year``); drives the yearly reset."""

    def __post_init__(self) -> None:
        validate_pattern(self.pattern, yearly_reset=self.yearly_reset)
        if not 1 <= self.start_value < MAX_COUNTER:
            raise ValidationError("start_value", "start value must be a positive number")
        if not 1 <= self.next_value < MAX_COUNTER:
            raise ValidationError("next_value", "next value must be a positive number")

    @classmethod
    def default(cls, kind: SequenceKind) -> NumberSequence:
        pattern, start, reset = DEFAULT_PATTERNS[kind]
        return cls(
            kind=kind, pattern=pattern, start_value=start, yearly_reset=reset, next_value=start
        )

    def next_counter(self, on: date, *, start_month: int) -> int:
        """Counter the next allocation on ``on`` uses (after a possible yearly reset)."""
        return self._counter_for(on, start_month)

    def starts_new_year(self, on: date, *, start_month: int) -> bool:
        """Whether a number on ``on`` is the first of its fiscal year (an earlier one exists)."""
        return self.last_year is not None and fiscal_year(on, start_month) != self.last_year

    def _counter_for(self, on: date, start_month: int) -> int:
        if self.yearly_reset and self.starts_new_year(on, start_month=start_month):
            return self.start_value
        return self.next_value

    def preview(self, on: date, *, start_month: int) -> str:
        """Return the number the next allocation on ``on`` would produce."""
        number = format_number(
            self.pattern, self._counter_for(on, start_month), on, start_month=start_month
        )
        limit = MAX_NUMBER_LENGTH[self.kind]
        if len(number) > limit:
            raise ValidationError(
                "pattern", f"numbers of this sequence must have at most {limit} characters"
            )
        return number

    def allocate(self, on: date, *, start_month: int) -> tuple[str, NumberSequence]:
        counter = self._counter_for(on, start_month)
        if counter + 1 >= MAX_COUNTER:
            raise ValidationError(
                "next_value", "the number sequence is exhausted, please reconfigure it"
            )
        number = self.preview(on, start_month=start_month)
        return number, replace(self, next_value=counter + 1, last_year=fiscal_year(on, start_month))

    def reconfigure(  # noqa: PLR0913 - the settings of a sequence and the day they apply
        self,
        *,
        pattern: str,
        start_value: int,
        yearly_reset: bool,
        next_value: int,
        on: date,
        start_month: int,
    ) -> NumberSequence:
        """Change the format, e.g. to continue seamlessly after a previous program.

        ``next_value`` is the counter of the next number in the fiscal year of ``on``;
        a yearly reset still happens when the next number falls into a later fiscal year.
        """
        return replace(
            self,
            pattern=pattern,
            start_value=start_value,
            yearly_reset=yearly_reset,
            next_value=next_value,
            last_year=fiscal_year(on, start_month),
        )

    def with_start_month(self, *, previous: int, new: int, today: date) -> NumberSequence:
        """Carry the sequence over to another start of the fiscal year (ADR 0047).

        A counter that runs in the fiscal year in progress keeps running: its year becomes
        the year in progress under the new start month, so the change itself never resets
        it. A counter whose last number lies in an earlier fiscal year keeps that year; the
        next number then resets exactly when its fiscal year differs from it.
        """
        if self.last_year != fiscal_year(today, previous):
            return self
        return replace(self, last_year=fiscal_year(today, new))
