from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

from rhinvoice.application.common import PageRequest, SortDirection
from rhinvoice.domain.shared.clock import DEFAULT_TIMEZONE

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date, datetime
    from uuid import UUID
    from zoneinfo import ZoneInfo

    from rhinvoice.application.common import Page
    from rhinvoice.domain.document.attachment import Attachment
    from rhinvoice.domain.document.calculation import Totals
    from rhinvoice.domain.document.document import (
        DisplayStatus,
        Document,
        DocumentOrigin,
        DocumentStatus,
        DocumentType,
    )
    from rhinvoice.domain.document.write_off import WriteOff
    from rhinvoice.domain.shared.money import Currency, Money


@dataclass(frozen=True, slots=True)
class DocumentIndex:
    """Denormalised values for lists, sorting, full-text search and the dashboard."""

    customer_name: str
    net: Money
    total: Money
    open_amount: Money
    written_off: Money
    """What is lost of a written-off invoice, else zero."""
    search_text: str


class DocumentSort(StrEnum):
    NUMBER = "number"
    ISSUE_DATE = "issue_date"
    DUE_DATE = "due_date"
    CUSTOMER = "customer"
    TOTAL = "total"
    CREATED_AT = "created_at"


@dataclass(frozen=True, slots=True)
class DocumentQuery:
    today: date
    types: frozenset[DocumentType]
    statuses: frozenset[DisplayStatus] = frozenset()
    """Empty: all statuses. "overdue" and "expired" are derived from the due date."""
    customer_id: UUID | None = None
    source_id: UUID | None = None
    """Only the documents made of this one: its delivery notes, say (ADR 0049)."""
    origin: DocumentOrigin | None = None
    """None: written here and imported ones."""
    year: int | None = None
    """Calendar year of the issue date (drafts: of the creation date)."""
    zone: ZoneInfo = DEFAULT_TIMEZONE
    """Time zone of the installation: the creation date of drafts is the local date."""
    search: str = ""
    sort: DocumentSort = DocumentSort.CREATED_AT
    direction: SortDirection = SortDirection.DESC
    page: PageRequest = field(default_factory=PageRequest)


@dataclass(frozen=True, slots=True)
class DocumentSummary:
    id: UUID
    type: DocumentType
    status: DocumentStatus
    display_status: DisplayStatus
    number: str | None
    customer_id: UUID
    customer_name: str
    subject: str
    issue_date: date | None
    due_date: date | None
    currency: Currency
    total: Money
    open_amount: Money
    created_at: datetime
    imported: bool = False
    """Issued by a program used before (see DocumentOrigin)."""
    source_number: str | None = None
    """The number of the invoice or quote a delivery note delivers (ADR 0049)."""
    delivery_notes: int = 0
    """How many delivery notes, drafts included, an invoice or a quote has; cancelled ones
    are not counted."""


@dataclass(frozen=True, slots=True)
class CurrencyTotals:
    """Sums of the issued, not cancelled documents of a selection in one currency."""

    currency: Currency
    count: int
    total: Money
    open: Money


@dataclass(frozen=True, slots=True)
class DocumentFacets:
    """What a list shows around its rows: totals, counts per status and the years."""

    totals: list[CurrencyTotals]
    """Of the whole selection (all pages), including the status filter."""
    status_counts: dict[DisplayStatus, int]
    """Of the selection without the status filter, for the view buttons.

    Cancellation invoices are not counted: the views per status show invoices only.
    """
    years: list[int]
    """Years with documents of the selected types, newest first."""


@dataclass(frozen=True, slots=True)
class CurrencyFigures:
    currency: Currency
    open: Money
    overdue: Money
    paid: Money
    open_count: int
    overdue_count: int


@dataclass(frozen=True, slots=True)
class MonthlyRevenue:
    month: date
    """First day of the month."""
    currency: Currency
    net: Money


@dataclass(frozen=True, slots=True)
class CustomerRevenue:
    customer_id: UUID
    customer_name: str
    """As on the latest document."""
    currency: Currency
    net: Money


@dataclass(frozen=True, slots=True)
class BadDebt:
    """A write-off with what reporting it needs: the invoice's totals and later payments."""

    write_off: WriteOff
    totals: Totals
    recoveries: tuple[tuple[date, Money], ...]
    """Day and amount of the payments that came in after the write-off."""


class DocumentRepository(Protocol):
    def get(self, document_id: UUID, *, for_update: bool = False) -> Document | None: ...
    def add(self, document: Document, index: DocumentIndex) -> None: ...
    def update(self, document: Document, index: DocumentIndex) -> None: ...
    def delete(self, document_id: UUID) -> None: ...
    def number_exists(self, document_type: DocumentType, number: str) -> bool: ...
    def latest_issue_date(self, document_type: DocumentType) -> date | None:
        """Issue date of the most recently dated issued document of the type."""
        ...

    def search(self, query: DocumentQuery) -> Page[DocumentSummary]: ...
    def delivery_notes(self, source_id: UUID) -> list[Document]:
        """Every delivery note of an invoice or a quote, drafts and cancelled ones included.

        Oldest first, so that what they delivered adds up in the order it went out.
        """
        ...

    def issued_between(self, start: date, end: date) -> list[Document]:
        """Issued invoices and cancellations (also imported ones) dated in the days.

        Never drafts or quotes; the order is left to the caller.
        """
        ...

    def facets(self, query: DocumentQuery) -> DocumentFacets: ...
    def get_pdf(self, document_id: UUID) -> bytes | None:
        """Return the archived PDF of an issued document, if there is one."""
        ...

    def archive_pdf(
        self, document: Document, content: bytes, e_invoice: bytes | None = None
    ) -> None:
        """Store the PDF, its embedded e-invoice and the hash; none can be replaced."""
        ...

    def get_e_invoice(self, document_id: UUID) -> bytes | None:
        """Return the e-invoice embedded in the archived PDF, if there is one."""
        ...

    def add_attachment(self, attachment: Attachment, content: bytes) -> None:
        """Store a further file of a draft or an imported invoice; it can never be replaced."""
        ...

    def remove_attachment(self, document_id: UUID, attachment_id: UUID) -> None:
        """Remove a file of a draft; issued documents keep theirs."""
        ...

    def attachments(self, document_id: UUID) -> list[Attachment]: ...
    def attachments_of(self, document_ids: Sequence[UUID]) -> dict[UUID, list[Attachment]]:
        """List the attachments of several documents at once; those without any are left out."""
        ...

    def find_attachment(self, document_id: UUID, attachment_id: UUID) -> Attachment | None:
        """Return an attachment without its content."""
        ...

    def get_attachment(
        self, document_id: UUID, attachment_id: UUID
    ) -> tuple[Attachment, bytes] | None: ...

    def figures(self, today: date) -> list[CurrencyFigures]: ...
    def revenue_by_month(self, since: date) -> list[MonthlyRevenue]: ...
    def revenue_by_customer(self, since: date) -> list[CustomerRevenue]:
        """Net revenue per customer and currency of the invoices and cancellations since."""
        ...

    def revenue_between(self, start: date, end: date) -> dict[Currency, Money]:
        """Net revenue per currency of the invoices and cancellations issued in the days."""
        ...

    def days_to_pay(self, since: date) -> list[tuple[Currency, int]]:
        """Days from issuing to the last payment of the invoices fully paid since.

        Imported invoices are left out: their payment dates are not known. So are
        written-off ones: what comes in after years says nothing about how customers pay.
        """
        ...

    def bad_debts(self) -> list[BadDebt]:
        """All write-offs, in the order they were dated."""
        ...

    def recent_events(self, limit: int, today: date) -> list[tuple[DocumentSummary, str, datetime]]:
        """Latest events across all documents, without imports: (document, event kind, time)."""
        ...
