"""Use cases for number sequences."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from rhinvoice.application.errors import ConflictError
from rhinvoice.domain.company.company import JANUARY
from rhinvoice.domain.document.document import DocumentType
from rhinvoice.domain.numbering.sequence import NumberSequence, SequenceKind, fiscal_year
from rhinvoice.domain.shared.errors import ValidationError

if TYPE_CHECKING:
    from datetime import date

    from rhinvoice.application.uow import UnitOfWork, UnitOfWorkFactory
    from rhinvoice.domain.shared.clock import Clock


DOCUMENT_KINDS = frozenset(
    {
        SequenceKind.INVOICE,
        SequenceKind.QUOTE,
        SequenceKind.CANCELLATION,
        SequenceKind.DELIVERY_NOTE,
    }
)
"""Customers and articles look for free numbers themselves (``next_free_*_number``)."""
MAX_SKIPPED_NUMBERS = 100_000


def fiscal_start_month(uow: UnitOfWork) -> int:
    """Month in which the company's fiscal year begins; January before there is a company."""
    company = uow.company.get()
    return JANUARY if company is None else company.fiscal_year_start_month


def allocate_number(uow: UnitOfWork, kind: SequenceKind, on: date) -> str:
    """Take the next number for the date ``on`` in the caller's transaction (row lock, gapless).

    Numbers in use are passed over: invoices taken over from another program may hold
    numbers the counter has not reached yet (ADR 0019).
    """
    sequence = uow.sequences.lock(kind)
    # Read under the lock: a new start month carries the sequences over while holding it.
    start_month = fiscal_start_month(uow)
    if kind in DOCUMENT_KINDS:
        number, advanced = first_free_number(uow, sequence, on, start_month)
    else:
        number, advanced = sequence.allocate(on, start_month=start_month)
    uow.sequences.save(advanced)
    return number


def first_free_number(
    uow: UnitOfWork, sequence: NumberSequence, on: date, start_month: int
) -> tuple[str, NumberSequence]:
    """Allocate from ``sequence`` until a number is not in use; return it and the sequence."""
    number, advanced = sequence.allocate(on, start_month=start_month)
    for _ in range(MAX_SKIPPED_NUMBERS):
        if not number_in_use(uow, sequence.kind, number):
            return number, advanced
        number, advanced = advanced.allocate(on, start_month=start_month)
    raise ConflictError("no free number found, please check the number sequence")


@dataclass(frozen=True, slots=True)
class ConfigureSequence:
    kind: SequenceKind
    pattern: str
    start_value: int
    yearly_reset: bool
    next_value: int


@dataclass(frozen=True, slots=True)
class SequenceView:
    sequence: NumberSequence
    next_number: str
    next_counter: int
    """Effective counter of the next number (after a possible yearly reset)."""

    @classmethod
    def of(cls, sequence: NumberSequence, on: date, start_month: int) -> SequenceView:
        return cls(
            sequence=sequence,
            next_number=sequence.preview(on, start_month=start_month),
            next_counter=sequence.next_counter(on, start_month=start_month),
        )


@dataclass(frozen=True, slots=True)
class NextNumber:
    """The number a document of a day would get, for the hint before issuing."""

    number: str
    new_year: bool
    """The first number of its fiscal year: the sequence's last number is of another year."""
    fiscal_year: int
    start_month: int


@dataclass(frozen=True, slots=True)
class NumberingHandlers:
    uow: UnitOfWorkFactory
    clock: Clock

    def list(self) -> list[SequenceView]:
        """All kinds, with defaults for kinds that were never configured."""
        with self.uow() as uow:
            stored = {sequence.kind: sequence for sequence in uow.sequences.list()}
            start_month = fiscal_start_month(uow)
        today = self.clock.today()
        result: list[SequenceView] = []
        for kind in SequenceKind:
            sequence = stored.get(kind) or NumberSequence.default(kind)
            result.append(SequenceView.of(sequence, today, start_month))
        return result

    def preview(self, command: ConfigureSequence) -> str:
        """Next number for a configuration that is not saved yet."""
        with self.uow() as uow:
            start_month = fiscal_start_month(uow)
        return self._configured(command, start_month).preview(
            self.clock.today(), start_month=start_month
        )

    def configure(self, command: ConfigureSequence) -> SequenceView:
        today = self.clock.today()
        with self.uow() as uow:
            # Lock the row so that no number is allocated while the format changes.
            uow.sequences.lock(command.kind)
            start_month = fiscal_start_month(uow)
            sequence = self._configured(command, start_month)
            next_number = sequence.preview(today, start_month=start_month)
            if number_in_use(uow, command.kind, next_number):
                message = f"the number {next_number} is already in use"
                raise ConflictError(message, details={"next_value": message})
            uow.sequences.save(sequence)
            uow.commit()
        return SequenceView.of(sequence, today, start_month)

    def next_number(self, kind: SequenceKind, on: date | None = None) -> NextNumber:
        """Tell the number the next document of ``kind`` dated ``on`` (default today) gets."""
        if kind not in DOCUMENT_KINDS:
            raise ValidationError("kind", "only documents are numbered by their date")
        day = on or self.clock.today()
        with self.uow() as uow:
            # Like issuing: no date before the last issued document. An earlier fiscal year
            # would only walk through the numbers it used.
            latest = uow.documents.latest_issue_date(DocumentType(kind.value))
            if latest is not None and day < latest:
                raise ValidationError(
                    "on", f"the date is before the last issued document ({latest.isoformat()})"
                )
            stored = {sequence.kind: sequence for sequence in uow.sequences.list()}
            start_month = fiscal_start_month(uow)
            sequence = stored.get(kind) or NumberSequence.default(kind)
            number, _ = first_free_number(uow, sequence, day, start_month)
        return NextNumber(
            number=number,
            new_year=sequence.starts_new_year(day, start_month=start_month),
            fiscal_year=fiscal_year(day, start_month),
            start_month=start_month,
        )

    def fiscal_year_start(self) -> int:
        """Month in which the fiscal year begins."""
        with self.uow() as uow:
            return fiscal_start_month(uow)

    def set_fiscal_year_start(self, month: int) -> int:
        """Let the fiscal year begin in ``month``; the sequences carry over (ADR 0047)."""
        with self.uow() as uow:
            # Locked so that saving the company meanwhile cannot bring the old month back.
            company = uow.company.get(for_update=True)
            if company is None:
                raise ValidationError("fiscal_year_start_month", "please set up the company first")
            changed = replace(company, fiscal_year_start_month=month)
            previous = company.fiscal_year_start_month
            if month != previous:
                today = self.clock.today()
                # Every kind, missing rows created by the lock: a first allocation meanwhile
                # waits for the new month instead of counting by the old one.
                for kind in SequenceKind:
                    sequence = uow.sequences.lock(kind)
                    uow.sequences.save(
                        sequence.with_start_month(previous=previous, new=month, today=today)
                    )
                uow.company.save(changed)
                uow.commit()
        return month

    def _configured(self, command: ConfigureSequence, start_month: int) -> NumberSequence:
        """Build the sequence; a reconfiguration replaces every setting."""
        return NumberSequence.default(command.kind).reconfigure(
            pattern=command.pattern.strip(),
            start_value=command.start_value,
            yearly_reset=command.yearly_reset,
            next_value=command.next_value,
            on=self.clock.today(),
            start_month=start_month,
        )


def number_in_use(uow: UnitOfWork, kind: SequenceKind, number: str) -> bool:
    """Whether a number of this kind already exists (protects against resetting a counter)."""
    if kind is SequenceKind.CUSTOMER:
        return uow.customers.number_exists(number)
    if kind is SequenceKind.ARTICLE:
        return uow.articles.number_exists(number)
    return uow.documents.number_exists(DocumentType(kind.value), number)
