from datetime import date
from typing import Self

from fastapi import APIRouter
from pydantic import Field

from rhinvoice.api.dependencies import ContainerDep, CurrentUser
from rhinvoice.api.schemas import ERROR_RESPONSES, ApiModel
from rhinvoice.application.numbering.handlers import ConfigureSequence, NextNumber, SequenceView
from rhinvoice.domain.company.company import DECEMBER, JANUARY
from rhinvoice.domain.numbering.sequence import (
    MAX_COUNTER,
    MAX_PATTERN_LENGTH,
    SequenceKind,
    year_label,
)

router = APIRouter(prefix="/api/number-sequences", tags=["numbering"], responses=ERROR_RESPONSES)


class SequenceRequest(ApiModel):
    pattern: str = Field(min_length=1, max_length=MAX_PATTERN_LENGTH)
    start_value: int = Field(ge=1, lt=MAX_COUNTER)
    yearly_reset: bool
    next_value: int = Field(ge=1, lt=MAX_COUNTER)

    def to_command(self, kind: SequenceKind) -> ConfigureSequence:
        return ConfigureSequence(
            kind=kind,
            pattern=self.pattern,
            start_value=self.start_value,
            yearly_reset=self.yearly_reset,
            next_value=self.next_value,
        )


class SequenceResponse(ApiModel):
    kind: SequenceKind
    pattern: str
    start_value: int
    yearly_reset: bool
    next_value: int
    """Effective counter of the next number (after a possible yearly reset)."""
    next_number: str

    @classmethod
    def of(cls, view: SequenceView) -> Self:
        return cls(
            kind=view.sequence.kind,
            pattern=view.sequence.pattern,
            start_value=view.sequence.start_value,
            yearly_reset=view.sequence.yearly_reset,
            next_value=view.next_counter,
            next_number=view.next_number,
        )


class PreviewResponse(ApiModel):
    next_number: str


class FiscalYearSchema(ApiModel):
    start_month: int = Field(ge=JANUARY, le=DECEMBER)
    """Month in which the fiscal year begins (1 = January, the calendar year)."""


class NextNumberResponse(ApiModel):
    number: str
    new_year: bool
    """The first number of its fiscal year after numbers of an earlier one."""
    year_label: str
    """The fiscal year, e.g. "2027", or "2027/28" when it does not begin in January."""
    start_month: int

    @classmethod
    def of(cls, next_number: NextNumber) -> Self:
        return cls(
            number=next_number.number,
            new_year=next_number.new_year,
            year_label=year_label(next_number.fiscal_year, next_number.start_month),
            start_month=next_number.start_month,
        )


@router.get("")
def list_sequences(_user: CurrentUser, container: ContainerDep) -> list[SequenceResponse]:
    return [SequenceResponse.of(view) for view in container.numbering.list()]


@router.get("/fiscal-year")
def get_fiscal_year(_user: CurrentUser, container: ContainerDep) -> FiscalYearSchema:
    return FiscalYearSchema(start_month=container.numbering.fiscal_year_start())


# Declared before PUT /{kind}, which would otherwise take "fiscal-year" for a kind.
@router.put("/fiscal-year")
def set_fiscal_year(
    body: FiscalYearSchema, _user: CurrentUser, container: ContainerDep
) -> FiscalYearSchema:
    """Let the fiscal year begin in another month; numbers count by it (ADR 0047)."""
    return FiscalYearSchema(start_month=container.numbering.set_fiscal_year_start(body.start_month))


@router.put("/{kind}")
def configure_sequence(
    kind: SequenceKind,
    body: SequenceRequest,
    _user: CurrentUser,
    container: ContainerDep,
) -> SequenceResponse:
    return SequenceResponse.of(container.numbering.configure(body.to_command(kind)))


@router.post("/{kind}/preview")
def preview_sequence(
    kind: SequenceKind,
    body: SequenceRequest,
    _user: CurrentUser,
    container: ContainerDep,
) -> PreviewResponse:
    """Next number for an unsaved configuration (live preview in the settings)."""
    return PreviewResponse(next_number=container.numbering.preview(body.to_command(kind)))


@router.get("/{kind}/next")
def next_number(
    kind: SequenceKind,
    _user: CurrentUser,
    container: ContainerDep,
    on: date | None = None,
) -> NextNumberResponse:
    """Tell the number a document dated ``on`` (default today) gets, for the issue dialog."""
    return NextNumberResponse.of(container.numbering.next_number(kind, on))
