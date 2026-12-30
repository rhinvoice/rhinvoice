"""The document aggregate: quotes, invoices, cancellation invoices and delivery notes.

Content can only change while a document is a draft. From the moment it is
issued (invoices, cancellations) or sent (quotes), lines, tax rates, totals
and the company/customer/bank data are frozen (GoBD, OR 958f, BAO 131);
corrections are made with a cancellation invoice (Storno).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from rhinvoice.domain.catalog.unit import known_unit
from rhinvoice.domain.company.print_layout import MAX_INFO_ENTRIES, is_field_key
from rhinvoice.domain.country.registry import profile_of
from rhinvoice.domain.document.calculation import CalculationInput, TaxGroup, Totals, calculate
from rhinvoice.domain.document.lines import (
    Discount,
    DocumentLine,
    InTotal,
    LineKind,
    PriceMode,
    check_alternatives,
    require_counted,
    require_undelivered,
)
from rhinvoice.domain.document.write_off import WriteOff, WriteOffReason
from rhinvoice.domain.numbering.sequence import SequenceKind
from rhinvoice.domain.shared.errors import InvalidStateError, ValidationError
from rhinvoice.domain.shared.identifier import new_id
from rhinvoice.domain.shared.money import Money
from rhinvoice.domain.shared.text import clean_multiline, clean_text
from rhinvoice.domain.tax.supply import line_treatment
from rhinvoice.domain.tax.treatment import TaxTreatment

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Iterator, Mapping
    from datetime import datetime
    from uuid import UUID

    from rhinvoice.domain.catalog.unit import LineUnit, Unit
    from rhinvoice.domain.company.bank_account import BankAccount
    from rhinvoice.domain.company.company import Company
    from rhinvoice.domain.company.print_layout import PrintLayout
    from rhinvoice.domain.customer.customer import Customer
    from rhinvoice.domain.shared.country import Country
    from rhinvoice.domain.shared.language import Language
    from rhinvoice.domain.shared.money import Currency
    from rhinvoice.domain.tax.conversion import RateQuote, VatConversion
    from rhinvoice.domain.tax.tax_rate import FrozenRate, TaxRate

MAX_LINES = 500
_NOT_FOR_GOODS = frozenset({TaxTreatment.EXPORT})
_SHA256 = re.compile(r"[0-9a-f]{64}")
MAX_SUBJECT = 200
MAX_REFERENCE = 100
MAX_FIELD_VALUE = 100
MAX_TEXT = 4000
MAX_NOTE = 500
MAX_EVENT_DETAIL = 500
DEFAULT_QUOTE_VALIDITY = timedelta(days=30)
ZERO = Decimal(0)


class DocumentType(StrEnum):
    QUOTE = "quote"
    INVOICE = "invoice"
    CANCELLATION = "cancellation"
    DELIVERY_NOTE = "delivery_note"
    """What goes out to the customer, without prices (ADR 0049)."""

    @property
    def sequence(self) -> SequenceKind:
        return SequenceKind(self.value)


class DocumentStatus(StrEnum):
    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    ISSUED = "issued"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    CANCELLED = "cancelled"
    WRITTEN_OFF = "written_off"
    """Collecting the rest was given up; the invoice stays as issued (see ``WriteOff``)."""


class DisplayStatus(StrEnum):
    """Stored status plus the derived states "overdue" and "expired"."""

    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"
    ISSUED = "issued"
    PARTIALLY_PAID = "partially_paid"
    OVERDUE = "overdue"
    PAID = "paid"
    CANCELLED = "cancelled"
    WRITTEN_OFF = "written_off"


OPEN_INVOICE_STATUSES = frozenset({DocumentStatus.ISSUED, DocumentStatus.PARTIALLY_PAID})
DELIVERY_SOURCES: dict[DocumentType, frozenset[DocumentStatus]] = {
    DocumentType.INVOICE: OPEN_INVOICE_STATUSES | {DocumentStatus.PAID, DocumentStatus.WRITTEN_OFF},
    DocumentType.QUOTE: frozenset({DocumentStatus.SENT, DocumentStatus.ACCEPTED}),
}
"""What delivery notes are made of: issued invoices, sent or accepted quotes (ADR 0049)."""
MAX_NUMBER = 30


class DocumentOrigin(StrEnum):
    RHINVOICE = "rhinvoice"
    """Written and issued here."""
    IMPORTED = "imported"
    """Issued by a program used before and taken over with its original PDF (ADR 0019)."""


class EventKind(StrEnum):
    CREATED = "created"
    CREATED_FROM = "created_from"
    ISSUED = "issued"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    CONVERTED = "converted"
    PAYMENT_ADDED = "payment_added"
    PAYMENT_REMOVED = "payment_removed"
    CANCELLED = "cancelled"
    TAX_OVERRIDDEN = "tax_overridden"
    REMINDED = "reminded"
    EMAILED = "emailed"
    """Sent by mail; the detail names the recipients."""
    REMINDER_EMAILED = "reminder_emailed"
    """A reminder of the invoice sent by mail; the detail is "<level> <recipients>"."""
    IMPORTED = "imported"
    """Taken over from a program used before; the detail names the original PDF."""
    FILE_ADDED = "file_added"
    """A file added to an imported invoice or to a draft; the detail is its name."""
    FILE_REMOVED = "file_removed"
    """An attachment taken off a draft; the detail is its name (ADR 0040)."""
    WRITTEN_OFF = "written_off"
    """The open rest was written off; the detail is "<amount> <date> <reason>"."""
    WRITE_OFF_REMOVED = "write_off_removed"
    """The write-off was taken back; the detail is its amount."""


@dataclass(frozen=True, slots=True)
class DocumentEvent:
    at: datetime
    kind: EventKind
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Payment:
    id: UUID
    paid_on: date
    amount: Money
    recorded_at: datetime
    note: str = ""

    def __post_init__(self) -> None:
        if self.amount.amount <= 0:
            raise ValidationError("amount", "a payment must be a positive amount")
        if self.amount != self.amount.round_to_minor():
            raise ValidationError("amount", "a payment has at most two decimal places")
        object.__setattr__(self, "note", clean_text(self.note, "note", max_length=MAX_NOTE))


@dataclass(frozen=True, slots=True)
class IssuedLogo:
    """The company's logo on the day of issuing, kept by its fingerprint."""

    sha256: str | None
    """None: the company had no logo."""


@dataclass(frozen=True, slots=True)
class OutstandingItem:
    """A position of the source still to deliver once a delivery note went out (ADR 0049)."""

    description: str
    quantity: Decimal
    unit: LineUnit | None


@dataclass(frozen=True, slots=True)
class IssueSnapshot:
    """Company, customer and bank account exactly as they were when issuing."""

    company: Company
    customer: Customer
    bank_account: BankAccount | None
    notice: str | None = None
    """Legal notice of the tax treatment (e.g. reverse charge), in the wording of that day.

    None for documents issued before version 0.4, which did not store it.
    """
    layout: PrintLayout | None = None
    """The print layout of that day; None before version 0.5 (the current one is used)."""
    accounts: tuple[BankAccount, ...] | None = None
    """Every bank account of that day, for footers listing all; None before version 0.5."""
    goods_notice: str | None = None
    """Notice of the goods lines' own treatment (e.g. export delivery), when they have one."""
    logo: IssuedLogo | None = None
    """The logo of that day, so a PDF made later looks the same; None before 0.9 (today's)."""
    rates: tuple[FrozenRate, ...] = ()
    """The tax rates of the positions as of that day (ADR 0044); none before 0.13."""
    outstanding: tuple[OutstandingItem, ...] = ()
    """What was still to deliver of the source after a delivery note; empty for the others."""


@dataclass(frozen=True, slots=True)
class FieldValue:
    """The value of a field of the print layout, such as a project or a cost centre."""

    key: str
    """An InfoField or a custom field's key (see PrintLayout.info_block)."""
    value: str

    def __post_init__(self) -> None:
        if not is_field_key(self.key):
            raise ValidationError("fields", f"unknown field {self.key}")
        object.__setattr__(
            self, "value", clean_text(self.value, "fields", max_length=MAX_FIELD_VALUE)
        )


def clean_fields(fields: tuple[FieldValue, ...]) -> tuple[FieldValue, ...]:
    """Drop empty values and check that each field appears once."""
    kept = tuple(field for field in fields if field.value)
    if len({field.key for field in kept}) != len(kept):
        raise ValidationError("fields", "each field appears once")
    if len(kept) > MAX_INFO_ENTRIES:
        raise ValidationError("fields", f"at most {MAX_INFO_ENTRIES} fields")
    return kept


@dataclass(frozen=True, slots=True)
class DraftContent:
    """Everything a user can edit on a draft."""

    customer_id: UUID
    currency: Currency
    language: Language
    price_mode: PriceMode
    lines: tuple[DocumentLine, ...]
    treatment: TaxTreatment
    """Treatment of the document and its services."""
    treatment_overridden: bool = False
    discount: Discount = field(default_factory=Discount.none)
    issue_date: date | None = None
    due_date: date | None = None
    service_from: date | None = None
    service_to: date | None = None
    subject: str = ""
    reference: str = ""
    intro_text: str = ""
    payment_text: str = ""
    """Payment terms, printed after the totals."""
    closing_text: str = ""
    goods_treatment: TaxTreatment | None = None
    """Treatment of the goods lines; None: the document's (documents before 0.4)."""
    bank_account_id: UUID | None = None
    """The account to pay to; None: the default account of the currency (ADR 0037).

    Issuing freezes the account itself in the snapshot.
    """
    fields: tuple[FieldValue, ...] = ()
    """Values of the print layout's fields; a value prints while the layout lists its field."""
    print_layout_id: UUID | None = None
    """The layout chosen for this document; None: the customer's or the default (#48).

    Issuing freezes the layout itself in the snapshot.
    """
    vat_conversion: VatConversion | None = None
    """The rate that converts the VAT to the currency of the VAT return (ADR 0048).

    Only for a currency other than the country's; required where the country asks for it.
    """

    def __post_init__(self) -> None:
        if self.treatment.goods_only:
            raise ValidationError(
                "treatment_override",
                "goods get this treatment from reverse charge or an export",
                code="goods_only_treatment",
            )
        if self.goods_treatment in _NOT_FOR_GOODS:
            raise ValidationError("treatment_override", "this treatment does not apply to goods")
        if len(self.lines) > MAX_LINES:
            raise ValidationError("lines", f"a document has at most {MAX_LINES} lines")
        check_alternatives(self.lines)
        object.__setattr__(
            self, "subject", clean_text(self.subject, "subject", max_length=MAX_SUBJECT)
        )
        object.__setattr__(
            self, "reference", clean_text(self.reference, "reference", max_length=MAX_REFERENCE)
        )
        object.__setattr__(self, "fields", clean_fields(self.fields))
        object.__setattr__(
            self, "intro_text", clean_multiline(self.intro_text, "intro_text", max_length=MAX_TEXT)
        )
        object.__setattr__(
            self,
            "payment_text",
            clean_multiline(self.payment_text, "payment_text", max_length=MAX_TEXT),
        )
        object.__setattr__(
            self,
            "closing_text",
            clean_multiline(self.closing_text, "closing_text", max_length=MAX_TEXT),
        )
        if self.service_from and self.service_to and self.service_from > self.service_to:
            raise ValidationError("service_to", "the service period ends before it starts")
        if self.issue_date and self.due_date and self.due_date < self.issue_date:
            raise ValidationError("due_date", "the due date is before the document date")

    def field(self, key: str) -> str:
        """Return the value of a field, empty when it has none."""
        return next((field.value for field in self.fields if field.key == key), "")

    @property
    def tax_date(self) -> date | None:
        """Date of supply; it decides the VAT rate (falls back to the document date)."""
        return self.service_to or self.service_from or self.issue_date

    def treatment_of(self, line: DocumentLine) -> TaxTreatment:
        return line_treatment(line.supply, self.treatment, self.goods_treatment)

    @property
    def treatments(self) -> tuple[TaxTreatment, ...]:
        """The treatments of the positions, the document's first; each with its notice.

        Pass-through lines have none: they lie outside VAT (ADR 0039), so a document of
        pass-through lines alone has no treatment, no notice and no VAT rows. Without any
        position yet, the document's treatment stands for the ones to come.
        """
        items = [line for line in self.lines if line.is_item]
        if not items:
            return (self.treatment,)
        found = dict.fromkeys(self.treatment_of(line) for line in items if not line.is_pass_through)
        return tuple(sorted(found, key=lambda treatment: treatment is not self.treatment))

    @property
    def rate_ids(self) -> tuple[UUID, ...]:
        """The tax rates of the positions, in the order they first appear."""
        return tuple(
            dict.fromkeys(line.tax_rate_id for line in self.lines if line.tax_rate_id is not None)
        )

    @property
    def unit_ids(self) -> tuple[UUID, ...]:
        """The units of the positions, in the order they first appear."""
        return tuple(dict.fromkeys(line.unit_id for line in self.lines if line.unit_id is not None))

    @property
    def taxed_rate_ids(self) -> tuple[UUID, ...]:
        """The rates of the positions taxed in the company's country; their notices print."""
        return tuple(
            dict.fromkeys(
                line.tax_rate_id
                for line in self.lines
                if line.tax_rate_id is not None and self.treatment_of(line).charges_vat
            )
        )

    @property
    def charges_vat(self) -> bool:
        """Whether any position is taxed (then the rates are printed)."""
        return any(treatment.charges_vat for treatment in self.treatments)


@dataclass(frozen=True, slots=True)
class Document:
    id: UUID
    type: DocumentType
    status: DocumentStatus
    content: DraftContent
    created_at: datetime
    number: str | None = None
    issued_at: datetime | None = None
    snapshot: IssueSnapshot | None = None
    issued_totals: Totals | None = None
    payments: tuple[Payment, ...] = ()
    events: tuple[DocumentEvent, ...] = ()
    source_id: UUID | None = None
    """The quote an invoice was created from, the invoice a cancellation cancels, or the
    invoice or quote a delivery note delivers."""
    cancelled_by_id: UUID | None = None
    converted_to_id: UUID | None = None
    """The invoice a quote was turned into."""
    pdf_sha256: str | None = None
    """SHA-256 of the archived PDF, set once after issuing (GoBD, OR 958f)."""
    origin: DocumentOrigin = DocumentOrigin.RHINVOICE
    write_off: WriteOff | None = None
    """Set once collecting the open rest was given up; it stays when the rest is paid later."""

    # --- Factories -------------------------------------------------------------

    @classmethod
    def new_draft(  # noqa: PLR0913 - the draft and, for a delivery note, its source
        cls,
        document_id: UUID,
        document_type: DocumentType,
        content: DraftContent,
        now: datetime,
        *,
        override_reason: str = "",
        source_id: UUID | None = None,
    ) -> Document:
        """Start a draft; a delivery note's names the invoice or quote it delivers."""
        if document_type is DocumentType.CANCELLATION:
            raise ValidationError("type", "cancellations are created by cancelling an invoice")
        if (document_type is DocumentType.DELIVERY_NOTE) is (source_id is None):
            raise ValidationError("type", "delivery notes, and only they, name their source")
        _check_offer(document_type, content)
        if document_type is DocumentType.DELIVERY_NOTE:
            content = _priceless(content)
        events = [DocumentEvent(now, EventKind.CREATED)]
        if content.treatment_overridden:
            events.append(_override_event(now, content, override_reason))
        return cls(
            id=document_id,
            type=document_type,
            status=DocumentStatus.DRAFT,
            content=content,
            created_at=now,
            events=tuple(events),
            source_id=source_id,
        )

    @classmethod
    def imported(  # noqa: PLR0913 - an invoice of another program is described by all of these
        cls,
        document_id: UUID,
        *,
        number: str,
        content: DraftContent,
        snapshot: IssueSnapshot,
        net: Money,
        total: Money,
        open_amount: Money,
        now: datetime,
        source: str = "",
    ) -> Document:
        """Take over an invoice another program issued, with the amounts it states.

        Its lines are not taken over: the original PDF is the invoice (``archive_pdf``).
        What was paid of it becomes one payment on the due date (at the latest today),
        since the program's payment dates are not known.
        """
        number = clean_text(number, "number", max_length=MAX_NUMBER, required=True)
        issue_date = content.issue_date
        if issue_date is None:
            raise ValidationError("issue_date", "issue_date is required")
        due_date = content.due_date or issue_date
        currency = content.currency
        if {net.currency, total.currency, open_amount.currency} != {currency}:
            raise ValidationError("currency", f"the amounts must be in {currency}")
        for field_name, amount in (("total", total), ("net", net), ("open_amount", open_amount)):
            if amount != amount.round_to_minor():
                raise ValidationError(field_name, "an amount has at most two decimal places")
        if not total.amount > 0:
            raise ValidationError(
                "total", "the total of an invoice must be positive", code="non_positive_total"
            )
        if net.amount < 0 or net > total:
            raise ValidationError(
                "net", "the net amount lies between zero and the total", code="net_above_total"
            )
        if open_amount.amount < 0 or open_amount > total:
            raise ValidationError(
                "open_amount",
                "the open amount lies between zero and the total",
                code="open_above_total",
            )
        # Written as amounts are ("8.00", not "8"), like the totals of invoices written here.
        net, total, open_amount = (
            net.round_to_minor(),
            total.round_to_minor(),
            open_amount.round_to_minor(),
        )
        zero = Money.zero(currency).round_to_minor()
        totals = Totals(
            currency=currency,
            lines=(),
            groups=(),
            subtotal=net,
            discount=zero,
            net=net,
            tax=total - net,
            pass_through=zero,
            gross=total,
            rounding=zero,
            total=total,
        )
        paid = total - open_amount
        # Paid by the due date, but not after the day of the import.
        paid_on = min(due_date, now.date())
        payments = (
            (Payment(id=new_id(), paid_on=paid_on, amount=paid, recorded_at=now),)
            if paid.amount > 0
            else ()
        )
        status = (
            DocumentStatus.PAID
            if not open_amount.amount
            else DocumentStatus.PARTIALLY_PAID
            if payments
            else DocumentStatus.ISSUED
        )
        return cls(
            id=document_id,
            type=DocumentType.INVOICE,
            status=status,
            content=replace(content, lines=(), due_date=due_date),
            created_at=now,
            number=number,
            issued_at=now,
            snapshot=snapshot,
            issued_totals=totals,
            payments=payments,
            events=(DocumentEvent(now, EventKind.IMPORTED, source[:MAX_EVENT_DETAIL]),),
            origin=DocumentOrigin.IMPORTED,
        )

    def copy_as_draft(
        self,
        document_id: UUID,
        document_type: DocumentType,
        now: datetime,
        *,
        today: date,
        chosen: Collection[UUID] | None = None,
    ) -> Document:
        """Duplicate or convert (quote → invoice): same content, a new draft dated ``today``.

        Like a new document it opens with today's date; the due date follows the terms
        when issuing. A copy as a quote keeps its optional and alternative positions; any
        other copy takes the ``chosen`` positions (None: those in the total) as ordinary
        ones, and every text line (ADR 0045).
        """
        self._require_own("copied")
        if DocumentType.DELIVERY_NOTE in (self.type, document_type):
            raise InvalidStateError(
                "delivery notes are made of an invoice or a quote", code="delivery_note_copy"
            )
        ids = {line.id: new_id() for line in self.content.lines}
        if document_type is DocumentType.QUOTE:
            lines = tuple(
                replace(
                    line,
                    id=ids[line.id],
                    tax_rate=None,
                    unit=None,
                    alternative_to=None
                    if line.alternative_to is None
                    else ids[line.alternative_to],
                )
                for line in self.content.lines
            )
        else:
            picked = self._chosen_positions(chosen)
            lines = tuple(
                replace(
                    line,
                    id=ids[line.id],
                    tax_rate=None,
                    unit=None,
                    in_total=InTotal.YES,
                    alternative_to=None,
                )
                for line in self.content.lines
                if not line.is_item or line.id in picked
            )
        # A new document converts its VAT at the rate of its own date, not of this one.
        content = replace(
            self.content, lines=lines, issue_date=today, due_date=None, vat_conversion=None
        )
        return replace(
            Document.new_draft(document_id, document_type, content, now),
            source_id=self.id if document_type is not self.type else None,
            events=(DocumentEvent(now, EventKind.CREATED_FROM, self.number or str(self.id)),),
        )

    def _chosen_positions(self, chosen: Collection[UUID] | None) -> frozenset[UUID]:
        """Check the positions chosen for an invoice; None: the ones in the total."""
        items = frozenset(line.id for line in self.content.lines if line.is_item)
        if chosen is None:
            picked = frozenset(
                line.id for line in self.content.lines if line.is_item and line.counts
            )
        else:
            picked = frozenset(chosen)
            if not picked <= items:
                raise ValidationError(
                    "line_ids", "the document has no such position", code="line_not_in_document"
                )
        if items and not picked:
            raise ValidationError(
                "line_ids", "choose at least one position", code="no_positions_chosen"
            )
        return picked

    # --- Delivery notes (ADR 0049) ----------------------------------------------

    def delivery_check(self) -> None:
        """Delivery notes are made of issued invoices and of sent or accepted quotes."""
        self._require_own("delivered")
        if self.status not in DELIVERY_SOURCES.get(self.type, frozenset()):
            raise InvalidStateError(
                f"a {self.status} {self.type} has no delivery notes", code="delivery_note_source"
            )

    def still_to_deliver(self, delivered: Iterable[Document]) -> dict[UUID, Decimal]:
        """Return what is left of each position of this source after its issued delivery notes.

        Drafts and cancelled delivery notes deliver nothing, and so do those of other sources.
        A position with a quantity of 0 or below, such as a credit, is nothing to deliver.
        """
        left = {
            line.id: line.quantity
            for line in self.content.lines
            if line.is_item and line.quantity > 0
        }
        for note in delivered:
            if note.delivers_from(self.id):
                for line in note.content.lines:
                    if line.delivers is not None and line.delivers in left:
                        left[line.delivers] -= line.quantity
        return left

    def to_follow(self, delivered: Iterable[Document]) -> frozenset[UUID]:
        """Return the positions of this source that still follow after its issued delivery notes.

        Those are the positions in the total with something left, but not one whose
        alternative went out instead, and the optional positions delivered in part.
        """
        delivered = tuple(delivered)
        counted = (note for note in delivered if note.delivers_from(self.id))
        return self._following(self.still_to_deliver(delivered), self._touched(counted))

    def _touched(self, notes: Iterable[Document]) -> frozenset[UUID]:
        """Return the positions that any of ``notes`` delivers."""
        return frozenset(
            line.delivers
            for note in notes
            for line in note.content.lines
            if line.delivers is not None
        )

    def _following(self, left: Mapping[UUID, Decimal], touched: frozenset[UUID]) -> frozenset[UUID]:
        replaced = {
            line.alternative_to
            for line in self.content.lines
            if line.alternative_to is not None and line.id in touched
        }
        return frozenset(
            line.id
            for line in self.content.lines
            if line.id in left
            and left[line.id] > 0
            and ((line.counts and line.id not in replaced) or line.id in touched)
        )

    def delivers_from(self, source_id: UUID) -> bool:
        """Tell whether this is an issued delivery note that counts against ``source_id``."""
        return (
            self.type is DocumentType.DELIVERY_NOTE
            and self.status is DocumentStatus.ISSUED
            and self.source_id == source_id
        )

    def delivery_note_draft(
        self,
        note_id: UUID,
        delivered: Iterable[Document],
        now: datetime,
        *,
        today: date,
        chosen: Collection[UUID] | None = None,
    ) -> Document:
        """Draft a delivery note of the ``chosen`` positions, each with what is left of it.

        None chooses the positions that still follow (``to_follow``). A position delivered in
        full comes with its whole quantity when it is chosen anyway; text lines always come.
        The note has no prices: what it shows is what goes out, not what it costs.
        """
        self.delivery_check()
        delivered = tuple(delivered)
        left = self.still_to_deliver(delivered)
        if chosen is None:
            chosen = self.to_follow(delivered)
        picked = self._chosen_positions(chosen)
        if not picked <= left.keys():
            raise ValidationError(
                "line_ids", "the position has nothing to deliver", code="line_not_in_document"
            )
        lines = tuple(
            replace(
                line,
                id=new_id(),
                quantity=left[line.id] if left[line.id] > 0 else line.quantity,
                tax_rate=None,
                unit=None,
                in_total=InTotal.YES,
                alternative_to=None,
                delivers=line.id,
                ordered=line.quantity,
            )
            if line.is_item
            else replace(line, id=new_id())
            for line in self.content.lines
            if not line.is_item or line.id in picked
        )
        # The intro and the payment terms ask for payment; a delivery note does not.
        content = _priceless(
            replace(
                self.content,
                lines=lines,
                issue_date=today,
                due_date=None,
                intro_text="",
                payment_text="",
                closing_text="",
                bank_account_id=None,
                vat_conversion=None,
            )
        )
        return Document(
            id=note_id,
            type=DocumentType.DELIVERY_NOTE,
            status=DocumentStatus.DRAFT,
            content=content,
            created_at=now,
            source_id=self.id,
            events=(DocumentEvent(now, EventKind.CREATED_FROM, self.issued_number),),
        )

    def outstanding_after(
        self, note: Document, delivered: Iterable[Document]
    ) -> tuple[OutstandingItem, ...]:
        """Return what is left of this source once ``note`` goes out, checking what it delivers.

        Lists what still follows (``to_follow``) once this note counts as well.
        """
        delivered = tuple(delivered)
        left = self.still_to_deliver(delivered)
        ordered = {line.id: line.quantity for line in self.content.lines if line.is_item}
        touched = self._touched(
            (note, *(other for other in delivered if other.delivers_from(self.id)))
        )
        for index, line in enumerate(note.content.lines):
            if line.delivers is None:
                continue
            if line.delivers not in left or line.ordered != ordered[line.delivers]:
                raise ValidationError(
                    f"lines.{index}.delivers",
                    "the source has no such position",
                    code="line_not_in_document",
                )
            left[line.delivers] -= line.quantity
        following = self._following(left, touched)
        return tuple(
            OutstandingItem(line.description, left[line.id], line.unit)
            for line in self.content.lines
            if line.id in following
        )

    # --- Queries -----------------------------------------------------------------

    @property
    def is_draft(self) -> bool:
        return self.status is DocumentStatus.DRAFT

    @property
    def is_imported(self) -> bool:
        return self.origin is DocumentOrigin.IMPORTED

    @property
    def is_void(self) -> bool:
        """Whether its paper no longer holds: a cancelled delivery note (ADR 0049).

        It has no document of its own that says so, so every copy handed out is stamped.
        """
        return self.type is DocumentType.DELIVERY_NOTE and self.status is DocumentStatus.CANCELLED

    @property
    def cancellation_id(self) -> UUID:
        """The cancellation invoice of a cancelled invoice."""
        if self.cancelled_by_id is None:
            raise InvalidStateError("the document has not been cancelled")
        return self.cancelled_by_id

    @property
    def delivered_source_id(self) -> UUID:
        """The invoice or quote a delivery note delivers."""
        if self.type is not DocumentType.DELIVERY_NOTE or self.source_id is None:
            raise InvalidStateError("the document is no delivery note")
        return self.source_id

    @property
    def issued_number(self) -> str:
        if self.number is None:
            raise InvalidStateError("the document has no number yet")
        return self.number

    @property
    def issued_snapshot(self) -> IssueSnapshot:
        if self.snapshot is None:
            raise InvalidStateError("the document has not been issued yet")
        return self.snapshot

    @property
    def frozen_totals(self) -> Totals:
        """The totals fixed when issuing (or taken over with an imported invoice)."""
        if self.issued_totals is None:
            raise InvalidStateError("the document has not been issued yet")
        return self.issued_totals

    @property
    def paid_amount(self) -> Money:
        return sum((payment.amount for payment in self.payments), Money.zero(self.content.currency))

    def display_status(self, today: date) -> DisplayStatus:
        """Status for display; a cancellation invoice settles its invoice and is never late."""
        due = self.content.due_date
        late = due is not None and due < today and self.type is not DocumentType.CANCELLATION
        if self.status in OPEN_INVOICE_STATUSES and late:
            return DisplayStatus.OVERDUE
        if self.status is DocumentStatus.SENT and late:
            return DisplayStatus.EXPIRED
        return DisplayStatus(self.status.value)

    def totals(self, rates: Mapping[UUID, TaxRate], *, cash_rounding: bool, today: date) -> Totals:
        """Frozen totals of issued documents, current ones of drafts.

        Drafts take the percentages of the company's ``rates`` on their date of supply;
        without service period or date the ones valid ``today``, the date they would be
        issued on.
        """
        if self.issued_totals is not None:
            return self.issued_totals
        tax_date = self.content.tax_date or today

        def rate_for(line: DocumentLine) -> Decimal:
            if line.tax_rate is not None:
                return line.tax_rate
            return rate_of(line, rates).percent_on(tax_date)

        return calculate(
            CalculationInput(
                currency=self.content.currency,
                price_mode=self.content.price_mode,
                lines=self.content.lines,
                discount=self.content.discount,
                treatment=self.content.treatment,
                rate_for=rate_for,
                cash_rounding=cash_rounding,
                goods_treatment=self.content.goods_treatment,
            ),
        )

    @property
    def recoveries(self) -> tuple[Payment, ...]:
        """Payments that came in after the invoice was written off."""
        write_off = self.write_off
        if write_off is None:
            return ()
        return tuple(
            payment for payment in self.payments if payment.recorded_at > write_off.recorded_at
        )

    @property
    def recovered_amount(self) -> Money:
        return sum(
            (payment.amount for payment in self.recoveries), Money.zero(self.content.currency)
        )

    @property
    def written_off_amount(self) -> Money:
        """What is lost of the invoice: the write-off less what was paid after it."""
        if self.write_off is None:
            return Money.zero(self.content.currency)
        return self.write_off.amount - self.recovered_amount

    def open_amount(self) -> Money:
        """Return what the customer is still expected to pay."""
        if self.issued_totals is None or self.status is DocumentStatus.CANCELLED:
            return Money.zero(self.content.currency)
        return self.issued_totals.total - self.paid_amount - self.written_off_amount

    # --- Commands ------------------------------------------------------------------

    def _require(self, *statuses: DocumentStatus, action: str) -> None:
        if self.status not in statuses:
            raise InvalidStateError(f"a {self.status} {self.type} cannot be {action}")

    def _require_invoice(self) -> None:
        """Refuse payments on anything but an invoice: a cancellation reverses its invoice."""
        if self.type is not DocumentType.INVOICE:
            raise InvalidStateError("only invoices are paid")

    def _require_own(self, action: str) -> None:
        """Refuse what needs lines: an imported invoice consists of its PDF."""
        if self.is_imported:
            raise InvalidStateError(
                f"an imported invoice cannot be {action}", code="imported_document"
            )

    def _with_event(
        self, now: datetime, kind: EventKind, detail: str = ""
    ) -> tuple[DocumentEvent, ...]:
        return (*self.events, DocumentEvent(now, kind, detail))

    def archive_pdf(self, sha256: str) -> Document:
        """Record the hash of the PDF that is kept as the issued document; only once."""
        if self.is_draft:
            raise InvalidStateError("drafts have no archived PDF")
        if self.pdf_sha256 is not None:
            raise InvalidStateError("the PDF of this document is already archived")
        if not _SHA256.fullmatch(sha256):
            raise ValidationError("pdf_sha256", "a SHA-256 hash has 64 lowercase hex digits")
        return replace(self, pdf_sha256=sha256)

    def record_file(self, file_name: str, now: datetime) -> Document:
        """Note a file added: to an imported invoice (its PDF or an attachment) or to a draft.

        A draft's attachments (e.g. third-party invoices, ADR 0040) are frozen with it when
        it is issued; issued documents of this program take no further files.
        """
        if not (self.is_imported or self.is_draft):
            raise InvalidStateError(
                "files are added to drafts and imported invoices only", code="attachments_frozen"
            )
        return replace(
            self, events=self._with_event(now, EventKind.FILE_ADDED, file_name[:MAX_EVENT_DETAIL])
        )

    def remove_file(self, file_name: str, now: datetime) -> Document:
        """Note an attachment taken off a draft; files of issued documents stay (GoBD, OR 958f)."""
        if not self.is_draft:
            raise InvalidStateError(
                "attachments are removed from drafts only", code="attachments_frozen"
            )
        return replace(
            self,
            events=self._with_event(now, EventKind.FILE_REMOVED, file_name[:MAX_EVENT_DETAIL]),
        )

    def edit(self, content: DraftContent, now: datetime, *, override_reason: str = "") -> Document:
        self._require(DocumentStatus.DRAFT, action="changed")
        _check_offer(self.type, content)
        if self.type is DocumentType.DELIVERY_NOTE:
            if content.customer_id != self.content.customer_id:
                raise ValidationError(
                    "customer_id",
                    "a delivery note goes to the customer of its source",
                    code="delivery_note_customer",
                )
            content = _priceless(content)
        events = self.events
        newly_overridden = content.treatment_overridden and (
            not self.content.treatment_overridden or content.treatment is not self.content.treatment
        )
        if newly_overridden:
            events = (*events, _override_event(now, content, override_reason))
        return replace(self, content=content, events=events)

    def issue(  # noqa: PLR0913 - what issuing freezes, each given by the caller
        self,
        *,
        number: str,
        issue_date: date,
        due_date: date | None,
        snapshot: IssueSnapshot,
        rates: Mapping[UUID, TaxRate],
        units: Mapping[UUID, Unit],
        now: datetime,
    ) -> Document:
        """Assign the number and freeze content, tax rates, units, totals and parties.

        ``rates`` and ``units`` are the company's; each line keeps the percentage of its rate
        on the date of supply and its unit in the document's language. A delivery note has no
        due date and none of the checks of tax and payment (ADR 0049).
        """
        self._require(DocumentStatus.DRAFT, action="issued")
        if not any(line.kind is LineKind.ITEM for line in self.content.lines):
            raise ValidationError(
                "lines",
                "the document needs at least one position with an amount",
                code="no_positions",
            )
        if self.type is DocumentType.DELIVERY_NOTE:
            return self._issue_delivery_note(
                number=number,
                issue_date=issue_date,
                due_date=due_date,
                snapshot=snapshot,
                rates=rates,
                units=units,
                now=now,
            )
        due_date = _checked_due_date(due_date, issue_date)
        for problem in _reverse_charge_problems(self.content, snapshot.customer):
            raise problem
        company = snapshot.company
        tax_date = self.content.service_to or self.content.service_from or issue_date
        frozen_lines = tuple(
            _issued_line(line, rates, units, tax_date, self.content.language)
            for line in self.content.lines
        )
        content = replace(
            self.content, lines=frozen_lines, issue_date=issue_date, due_date=due_date
        )
        issuing = replace(self, content=content)
        # Every position has its percentage now: the rates are not asked again.
        totals = issuing.totals({}, cash_rounding=company.cash_rounding, today=issue_date)
        if self.type is DocumentType.INVOICE and not totals.total.amount > 0:
            # Credits are cancellations; an invoice of zero or less could never be paid.
            raise ValidationError(
                "lines", "the total of an invoice must be positive", code="non_positive_total"
            )
        quote = self.type is DocumentType.QUOTE
        if self.type is DocumentType.INVOICE:
            profile_of(company.country).check_invoice(company, snapshot.customer, totals.total)
            for problem in _conversion_problems(company, content, totals):
                raise problem
            if TaxTreatment.INTRA_COMMUNITY in content.treatments:
                for problem in _intra_community_problems(company, snapshot.customer):
                    raise problem
        return replace(
            issuing,
            status=DocumentStatus.SENT if quote else DocumentStatus.ISSUED,
            number=number,
            issued_at=now,
            snapshot=snapshot,
            issued_totals=totals,
            events=self._with_event(now, EventKind.SENT if quote else EventKind.ISSUED, number),
        )

    def _issue_delivery_note(  # noqa: PLR0913 - the parts of issue() a delivery note uses
        self,
        *,
        number: str,
        issue_date: date,
        due_date: date | None,
        snapshot: IssueSnapshot,
        rates: Mapping[UUID, TaxRate],
        units: Mapping[UUID, Unit],
        now: datetime,
    ) -> Document:
        """Freeze what goes out: the quantities, the units and the parties; nothing is paid."""
        if due_date is not None:
            raise ValidationError("due_date", "a delivery note has no due date")
        items = [line for line in self.content.lines if line.is_item]
        if any(line.quantity < 0 for line in items) or not any(line.quantity > 0 for line in items):
            raise ValidationError(
                "lines",
                "a delivery note delivers something and takes nothing back",
                code="delivery_quantities",
            )
        # The rates are frozen too, so the (zero) totals are those of any issued document.
        frozen_lines = tuple(
            _issued_line(line, rates, units, issue_date, self.content.language)
            for line in self.content.lines
        )
        content = replace(self.content, lines=frozen_lines, issue_date=issue_date, due_date=None)
        issuing = replace(self, content=content)
        return replace(
            issuing,
            status=DocumentStatus.ISSUED,
            number=number,
            issued_at=now,
            snapshot=snapshot,
            issued_totals=issuing.totals({}, cash_rounding=False, today=issue_date),
            events=self._with_event(now, EventKind.ISSUED, number),
        )

    def issue_blockers(
        self, company: Company, customer: Customer, totals: Totals
    ) -> tuple[str, ...]:
        """Codes of the details that issuing would still ask for.

        Issuing stops at the first; the editor lists them all, to be filled in before.
        """
        problems = list(_reverse_charge_problems(self.content, customer))
        if self.type is DocumentType.INVOICE:
            try:
                profile_of(company.country).check_invoice(company, customer, totals.total)
            except ValidationError as error:
                problems.append(error)
            problems.extend(_conversion_problems(company, self.content, totals))
            if TaxTreatment.INTRA_COMMUNITY in self.content.treatments:
                problems.extend(_intra_community_problems(company, customer))
        return tuple(problem.code for problem in problems)

    def accept(self, now: datetime) -> Document:
        self._require(DocumentStatus.SENT, action="accepted")
        return replace(
            self, status=DocumentStatus.ACCEPTED, events=self._with_event(now, EventKind.ACCEPTED)
        )

    def decline(self, now: datetime) -> Document:
        self._require(DocumentStatus.SENT, action="declined")
        return replace(
            self, status=DocumentStatus.DECLINED, events=self._with_event(now, EventKind.DECLINED)
        )

    def convert_check(self) -> None:
        """Only sent or accepted quotes become an invoice, and only once."""
        if self.type is not DocumentType.QUOTE:
            raise InvalidStateError("only quotes can be turned into invoices")
        self._require(DocumentStatus.SENT, DocumentStatus.ACCEPTED, action="turned into an invoice")
        if self.converted_to_id is not None:
            raise InvalidStateError(
                "this quote has already been turned into an invoice", code="already_converted"
            )

    def mark_converted(self, invoice_id: UUID, now: datetime) -> Document:
        """Record that a quote became an invoice; a sent quote counts as accepted."""
        self.convert_check()
        return replace(
            self,
            status=DocumentStatus.ACCEPTED,
            converted_to_id=invoice_id,
            events=self._with_event(now, EventKind.CONVERTED, str(invoice_id)),
        )

    def add_payment(self, payment: Payment, now: datetime) -> Document:
        """Record a payment; on a written-off invoice it takes back that much of the loss."""
        self._require(*OPEN_INVOICE_STATUSES, DocumentStatus.WRITTEN_OFF, action="paid")
        self._require_invoice()
        if payment.amount.currency != self.content.currency:
            raise ValidationError("amount", f"the payment must be in {self.content.currency}")
        write_off = self.write_off
        if write_off is not None:
            # Payments recorded after the write-off take back the loss: both must be certain.
            if payment.recorded_at <= write_off.recorded_at:
                raise InvalidStateError(
                    "a payment of a written-off invoice is recorded after the write-off",
                    code="clock_went_back",
                )
            if payment.paid_on < write_off.written_off_on:
                raise ValidationError(
                    "paid_on",
                    "the payment is dated before the write-off; take the write-off back instead",
                    code="payment_dated_before_write_off",
                )
        unpaid = self.open_amount() + self.written_off_amount
        if payment.amount > unpaid:
            raise ValidationError(
                "amount",
                f"the payment exceeds the open amount of {unpaid}",
                code="payment_exceeds_open_amount",
            )
        if payment.amount == unpaid:
            status = DocumentStatus.PAID
        elif write_off is None:
            status = DocumentStatus.PARTIALLY_PAID
        else:
            status = DocumentStatus.WRITTEN_OFF
        return replace(
            self,
            payments=(*self.payments, payment),
            status=status,
            events=self._with_event(now, EventKind.PAYMENT_ADDED, _amount_detail(payment)),
        )

    def pay_in_full(self, payment_id: UUID, paid_on: date, now: datetime) -> Document:
        """Record a payment of the whole open amount."""
        self._require(*OPEN_INVOICE_STATUSES, action="paid")
        self._require_invoice()
        payment = Payment(
            id=payment_id, paid_on=paid_on, amount=self.open_amount(), recorded_at=now
        )
        return self.add_payment(payment, now)

    def remove_payment(self, payment_id: UUID, now: datetime) -> Document:
        self._require(
            DocumentStatus.PARTIALLY_PAID,
            DocumentStatus.PAID,
            DocumentStatus.WRITTEN_OFF,
            action="changed",
        )
        removed = next((payment for payment in self.payments if payment.id == payment_id), None)
        if removed is None:
            raise ValidationError("payment", "this payment does not belong to the document")
        payments = tuple(payment for payment in self.payments if payment.id != payment_id)
        if self.write_off is None:
            status = DocumentStatus.PARTIALLY_PAID if payments else DocumentStatus.ISSUED
        elif removed in self.recoveries:
            status = DocumentStatus.WRITTEN_OFF
        else:
            # The write-off names the rest after this payment; without it, it would be wrong.
            raise InvalidStateError(
                "remove the write-off before a payment made before it",
                code="payment_before_write_off",
            )
        return replace(
            self,
            payments=payments,
            status=status,
            events=self._with_event(now, EventKind.PAYMENT_REMOVED, _amount_detail(removed)),
        )

    def record_write_off(
        self,
        write_off_id: UUID,
        written_off_on: date,
        reason: WriteOffReason,
        now: datetime,
        *,
        note: str = "",
    ) -> Document:
        """Give up collecting the open rest; the invoice itself stays as issued."""
        self._require(*OPEN_INVOICE_STATUSES, action="written off")
        if self.type is not DocumentType.INVOICE:
            raise InvalidStateError("only invoices are written off")
        issue_date = self.content.issue_date
        if issue_date is not None and written_off_on < issue_date:
            raise ValidationError(
                "written_off_on",
                "an invoice is not written off before its date",
                code="write_off_before_invoice",
            )
        if any(payment.recorded_at > now for payment in self.payments):
            # Payments recorded later count as recovered: none may lie ahead of the clock.
            raise InvalidStateError(
                "a payment of the invoice was recorded after now", code="clock_went_back"
            )
        write_off = WriteOff(
            id=write_off_id,
            written_off_on=written_off_on,
            amount=self.open_amount(),
            reason=reason,
            recorded_at=now,
            note=note,
        )
        detail = f"{_amount_text(write_off.amount)} {written_off_on.isoformat()} {reason.value}"
        return replace(
            self,
            write_off=write_off,
            status=DocumentStatus.WRITTEN_OFF,
            events=self._with_event(now, EventKind.WRITTEN_OFF, detail),
        )

    def remove_write_off(self, now: datetime) -> Document:
        """Take a write-off back (it was a mistake): the rest is open again.

        Also for an invoice that was paid in full afterwards: it stays paid, and what
        came in counts as ordinary payments.
        """
        write_off = self.write_off
        if write_off is None or self.status not in {
            DocumentStatus.WRITTEN_OFF,
            DocumentStatus.PAID,
        }:
            raise InvalidStateError(f"a {self.status} {self.type} cannot be reopened")
        if self.status is DocumentStatus.PAID:
            status = DocumentStatus.PAID
        elif self.payments:
            status = DocumentStatus.PARTIALLY_PAID
        else:
            status = DocumentStatus.ISSUED
        return replace(
            self,
            write_off=None,
            status=status,
            events=self._with_event(
                now, EventKind.WRITE_OFF_REMOVED, _amount_text(write_off.amount)
            ),
        )

    def record_reminder(self, level: int, now: datetime) -> Document:
        """Note a payment reminder of the given level in the history."""
        self._require(*OPEN_INVOICE_STATUSES, action="reminded")
        return replace(self, events=self._with_event(now, EventKind.REMINDED, str(level)))

    def record_mail(self, kind: EventKind, detail: str, now: datetime) -> Document:
        """Note in the history that the document (or a reminder of it) went out by mail."""
        if kind not in {EventKind.EMAILED, EventKind.REMINDER_EMAILED}:
            raise ValidationError("kind", "only mails are recorded this way")
        if self.is_draft:
            raise InvalidStateError("drafts are not sent; issue the document first")
        return replace(self, events=self._with_event(now, kind, detail[:MAX_EVENT_DETAIL]))

    def cancel_check(self) -> None:
        if self.type is not DocumentType.INVOICE:
            raise InvalidStateError("only invoices can be cancelled")
        self._require_own("cancelled")
        self._require(*OPEN_INVOICE_STATUSES, DocumentStatus.PAID, action="cancelled")
        if self.write_off is not None:
            # Paid after all, but the write-off still counts in its year: it goes first.
            raise InvalidStateError(
                "take the write-off back before cancelling the invoice", code="written_off"
            )

    def cancel(self, cancellation: Document, now: datetime) -> Document:
        """Mark this invoice as cancelled by an issued cancellation invoice."""
        self.cancel_check()
        if cancellation.source_id != self.id:
            raise InvalidStateError("the cancellation does not belong to this invoice")
        if (
            cancellation.issued_totals is None
            or self.issued_totals is None
            or cancellation.issued_totals.total != -self.issued_totals.total
        ):
            raise InvalidStateError("the cancellation must reverse the invoice exactly")
        return replace(
            self,
            status=DocumentStatus.CANCELLED,
            cancelled_by_id=cancellation.id,
            events=self._with_event(now, EventKind.CANCELLED, cancellation.issued_number),
        )

    def cancel_delivery_note(self, now: datetime) -> Document:
        """Take back a wrong delivery note: it keeps number and PDF and delivers nothing more.

        It needs no document of its own, since it never asked for money (ADR 0049).
        """
        if self.type is not DocumentType.DELIVERY_NOTE:
            raise InvalidStateError("only delivery notes are cancelled without a document")
        self._require(DocumentStatus.ISSUED, action="cancelled")
        return replace(
            self,
            status=DocumentStatus.CANCELLED,
            events=self._with_event(now, EventKind.CANCELLED),
        )

    def cancellation_draft(self, cancellation_id: UUID, now: datetime) -> Document:
        """Build a cancellation invoice with negated quantities, referring to this invoice."""
        self.cancel_check()
        negated = tuple(
            replace(line, id=new_id(), quantity=-line.quantity)
            if line.kind is LineKind.ITEM
            else replace(line, id=new_id())
            for line in self.content.lines
        )
        # The invoice's intro and payment terms ask for payment; a cancellation does not.
        content = replace(
            self.content,
            lines=negated,
            issue_date=None,
            due_date=None,
            intro_text="",
            payment_text="",
        )
        return Document(
            id=cancellation_id,
            type=DocumentType.CANCELLATION,
            status=DocumentStatus.DRAFT,
            content=content,
            created_at=now,
            source_id=self.id,
            events=(DocumentEvent(now, EventKind.CREATED_FROM, self.issued_number),),
        )

    def delete_check(self) -> None:
        """Only drafts may be deleted; issued documents are kept forever."""
        self._require(DocumentStatus.DRAFT, action="deleted")


def known_rate(rate_id: UUID | None, rates: Mapping[UUID, TaxRate]) -> TaxRate:
    """Return one of the company's rates; a line cannot refer to an unknown one."""
    rate = None if rate_id is None else rates.get(rate_id)
    if rate is None:
        raise ValidationError("tax_rate_id", "unknown tax rate", code="tax_rate_unknown")
    return rate


def rate_of(line: DocumentLine, rates: Mapping[UUID, TaxRate]) -> TaxRate:
    """Return the company's rate of a position; it must be known and of the line's kind."""
    rate = known_rate(line.tax_rate_id, rates)
    if rate.kind is not line.tax_category:
        raise ValidationError(
            "tax_rate_id", f"the line is {line.tax_category}, its rate {rate.kind}"
        )
    return rate


def _issued_line(
    line: DocumentLine,
    rates: Mapping[UUID, TaxRate],
    units: Mapping[UUID, Unit],
    on: date,
    language: Language,
) -> DocumentLine:
    """Freeze on a position the percentage of its rate on ``on`` and its unit (ADR 0046).

    What a line has frozen already it keeps: a cancellation reverses its invoice at the
    invoice's rates and units, even when they changed in between.
    """
    if line.kind is not LineKind.ITEM:
        return line
    if line.tax_rate is None:
        line = replace(line, tax_rate=_frozen_percent(line, rates, on))
    if line.unit is None and line.unit_id is not None:
        line = replace(line, unit=known_unit(line.unit_id, units).frozen(language))
    return line


def _frozen_percent(line: DocumentLine, rates: Mapping[UUID, TaxRate], on: date) -> Decimal:
    """Return the percentage an issued line keeps: its rate's on the date of supply."""
    if line.is_pass_through:
        return ZERO
    return rate_of(line, rates).percent_on(on)


def _checked_due_date(due_date: date | None, issue_date: date) -> date:
    """Check the due date of a document that asks for payment or is valid until a day."""
    if due_date is None:
        raise ValidationError("due_date", "the document needs a due date")
    if due_date < issue_date:
        raise ValidationError(
            "due_date", "the due date is before the document date", code="due_before_issue"
        )
    return due_date


def _priceless(content: DraftContent) -> DraftContent:
    """Take the prices off a delivery note's content: it shows what goes out (ADR 0049)."""
    return replace(
        content,
        lines=tuple(
            replace(line, unit_price=ZERO, discount_percent=ZERO) if line.is_item else line
            for line in content.lines
        ),
        discount=Discount.none(),
    )


def _check_offer(document_type: DocumentType, content: DraftContent) -> None:
    """Check what the positions of a document of this type may be.

    Only quotes offer optional and alternative positions (ADR 0045), and only delivery notes
    deliver the positions of another document (ADR 0049).
    """
    if document_type is not DocumentType.QUOTE:
        require_counted(content.lines)
    if document_type is not DocumentType.DELIVERY_NOTE:
        require_undelivered(content.lines)


def _reverse_charge_problems(
    content: DraftContent, customer: Customer
) -> Iterator[ValidationError]:
    # Pass-through lines alone are no reverse-charge supply (ADR 0039).
    if (
        content.treatment is TaxTreatment.REVERSE_CHARGE
        and content.treatments
        and customer.vat_number is None
    ):
        yield ValidationError(
            "treatment",
            "reverse charge needs the customer's VAT number",
            code="reverse_charge_needs_vat_number",
        )


@dataclass(frozen=True, slots=True)
class ConvertedVat:
    """The VAT of an invoice in a foreign currency, in the currency of the VAT return."""

    conversion: VatConversion
    quote: RateQuote
    groups: tuple[tuple[TaxGroup, Money], ...]
    """Each VAT group with its VAT converted, groups without VAT left out."""
    total: Money
    """The sum of the converted groups."""


def converted_vat(country: Country, content: DraftContent, totals: Totals) -> ConvertedVat | None:
    """Convert the VAT of a foreign-currency document with its rate (ADR 0048).

    None when the document is in the country's currency, has no VAT or no rate.
    """
    profile = profile_of(country)
    home = profile.default_currency
    conversion = content.vat_conversion
    if conversion is None or content.currency == home or totals.tax.is_zero:
        return None
    quote = profile.vat_conversion.quote
    groups = tuple(
        (group, conversion.convert(group.tax, home, quote))
        for group in totals.groups
        if not group.tax.is_zero
    )
    total = sum((amount for _, amount in groups), Money.zero(home))
    return ConvertedVat(conversion=conversion, quote=quote, groups=groups, total=total)


def _conversion_problems(
    company: Company, content: DraftContent, totals: Totals
) -> list[ValidationError]:
    """Ask for the rate of VAT in a foreign currency where the country requires it."""
    profile = profile_of(company.country)
    if (
        profile.vat_conversion.required
        and content.currency != profile.default_currency
        and not totals.tax.is_zero
        and content.vat_conversion is None
    ):
        return [
            ValidationError(
                "vat_conversion",
                f"the VAT needs a rate to {profile.default_currency}",
                code="vat_conversion_missing",
            )
        ]
    return []


def _intra_community_problems(company: Company, customer: Customer) -> Iterator[ValidationError]:
    """§ 14a Abs. 3 UStG (DE), Art. 11 Abs. 2 UStG (AT): both VAT IDs on the invoice."""
    if company.vat_number is None:
        yield ValidationError(
            "company",
            "an intra-Community supply states the VAT ID of the company",
            code="company_vat_id_missing",
        )
    if customer.vat_number is None:
        yield ValidationError(
            "customer_id",
            "an intra-Community supply states the VAT ID of the customer",
            code="customer_vat_id_missing",
        )


def _amount_detail(payment: Payment) -> str:
    """Plain decimal ("97.80"), formatted by the client in the document's currency."""
    return _amount_text(payment.amount)


def _override_event(now: datetime, content: DraftContent, reason: str) -> DocumentEvent:
    """Log entry for a manually chosen tax treatment (CLAUDE.md §4)."""
    detail = f"{content.treatment}: {reason.strip()}" if reason.strip() else str(content.treatment)
    return DocumentEvent(now, EventKind.TAX_OVERRIDDEN, detail)


def default_due_date(
    document_type: DocumentType, issue_date: date, payment_terms_days: int
) -> date | None:
    """Valid-until of a quote, due date of an invoice; a delivery note has neither."""
    if document_type is DocumentType.DELIVERY_NOTE:
        return None
    if document_type is DocumentType.QUOTE:
        return issue_date + DEFAULT_QUOTE_VALIDITY
    if document_type is DocumentType.CANCELLATION:
        return issue_date
    return issue_date + timedelta(days=payment_terms_days)


def _amount_text(amount: Money) -> str:
    """Write an amount for the history, with the decimals of its currency (JPY none)."""
    return f"{amount.round_to_minor().amount:.{amount.currency.minor_units}f}"
