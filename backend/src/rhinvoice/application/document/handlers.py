"""Use cases for quotes, invoices and cancellation invoices."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from rhinvoice.application.backup.ports import BackupReason
from rhinvoice.application.catalog.units import chosen_unit
from rhinvoice.application.company.handlers import check_print_layout
from rhinvoice.application.document.bad_debts import BadDebtYear, bad_debts_by_year
from rhinvoice.application.document.ports import DocumentIndex
from rhinvoice.application.errors import NotFoundError
from rhinvoice.application.numbering.handlers import allocate_number
from rhinvoice.application.tax.handlers import chosen_rate
from rhinvoice.application.text.handlers import effective_notice
from rhinvoice.domain.catalog.unit import LineUnit, known_unit
from rhinvoice.domain.company.bank_account import paying_account
from rhinvoice.domain.company.currency_list import ListedCurrency, chosen_currency
from rhinvoice.domain.company.print_layout import layout_for
from rhinvoice.domain.country.registry import profile_of
from rhinvoice.domain.document.attachment import (
    Attachment,
    check_room,
    unique_name,
    upload_name,
)
from rhinvoice.domain.document.document import (
    DELIVERY_SOURCES,
    ConvertedVat,
    DisplayStatus,
    Document,
    DocumentType,
    DraftContent,
    FieldValue,
    IssuedLogo,
    IssueSnapshot,
    OutstandingItem,
    Payment,
    converted_vat,
    default_due_date,
    known_rate,
)
from rhinvoice.domain.document.lines import (
    Discount,
    DiscountKind,
    DocumentLine,
    InTotal,
    LineKind,
    PriceMode,
)
from rhinvoice.domain.shared.errors import InvalidStateError, ValidationError
from rhinvoice.domain.shared.identifier import new_id
from rhinvoice.domain.shared.money import Currency, Money, parse_decimal
from rhinvoice.domain.tax.category import TaxCategory
from rhinvoice.domain.tax.conversion import RateSource, VatConversion
from rhinvoice.domain.tax.supply import Supply
from rhinvoice.domain.tax.treatment import (
    TaxContext,
    TaxTreatment,
    determine_treatment,
    goods_treatment,
    vat_number_would_reverse_charge,
)
from rhinvoice.domain.text.template import TextKind

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from datetime import date

    from rhinvoice.application.common import Page
    from rhinvoice.application.document.ports import (
        DocumentFacets,
        DocumentQuery,
        DocumentSummary,
    )
    from rhinvoice.application.uow import UnitOfWork, UnitOfWorkFactory
    from rhinvoice.domain.catalog.unit import Unit
    from rhinvoice.domain.company.bank_account import BankAccount
    from rhinvoice.domain.company.company import Company
    from rhinvoice.domain.customer.customer import Customer
    from rhinvoice.domain.document.calculation import Totals
    from rhinvoice.domain.document.write_off import WriteOffReason
    from rhinvoice.domain.shared.clock import Clock
    from rhinvoice.domain.shared.language import Language
    from rhinvoice.domain.tax.tax_rate import FrozenRate, TaxRate
    from rhinvoice.domain.text.template import TextTemplate


MAX_ADDED_FILE_BYTES = 20 * 1024 * 1024
"""A PDF added to an imported invoice or a draft; scans of many pages stay below."""


@dataclass(frozen=True, slots=True)
class LineInput:
    kind: LineKind
    description: str
    details: str = ""
    quantity: str = "1"
    unit_id: UUID | None = None
    """The company's unit of a position (ADR 0046); None: none."""
    unit_price: str = "0"
    discount_percent: str = "0"
    tax_rate_id: UUID | None = None
    """The company's rate of a position; None: the default rate (ADR 0044)."""
    pass_through: bool = False
    """Paid in the customer's name: no rate, no VAT (ADR 0039)."""
    supply: Supply = Supply.SERVICE
    article_id: UUID | None = None
    in_total: InTotal = InTotal.YES
    """Optional and alternative positions are for quotes (ADR 0045)."""
    alternative_to: int | None = None
    """The index of the position an alternative replaces, among the draft's lines."""
    delivers: UUID | None = None
    """The position of the source a delivery note's position delivers (ADR 0049)."""
    ordered: str | None = None
    """Its quantity in the source, given back as the draft had it."""

    def to_domain(  # noqa: PLR0913 - the line and what it is built against
        self,
        index: int,
        rates: Sequence[TaxRate],
        units: Sequence[Unit],
        *,
        kept: Collection[UUID] = (),
        line_ids: Sequence[UUID] = (),
        kept_units: Collection[UUID] = (),
    ) -> DocumentLine:
        """Build the line; ``kept`` and ``kept_units``: the stored lines' hidden rates and units.

        They stay; hidden ones are not chosen anew.

        ``line_ids`` are the new ids of the draft's lines in their order; an alternative
        refers to its position by one of them.
        """
        prefix = f"lines.{index}"
        try:
            if self.kind is LineKind.TEXT:
                category, rate_id, unit_id = TaxCategory.STANDARD, None, None
            else:
                category, rate_id = chosen_rate(
                    rates, self.tax_rate_id, pass_through=self.pass_through, kept=kept
                )
                unit_id = chosen_unit(units, self.unit_id, kept=kept_units)
            return DocumentLine(
                id=line_ids[index] if line_ids else new_id(),
                kind=self.kind,
                description=self.description,
                details=self.details,
                quantity=parse_decimal(self.quantity, "quantity"),
                unit_id=unit_id,
                unit_price=parse_decimal(self.unit_price, "unit_price"),
                discount_percent=parse_decimal(self.discount_percent, "discount_percent"),
                tax_category=category,
                supply=self.supply,
                article_id=self.article_id,
                tax_rate_id=rate_id,
                in_total=self.in_total,
                alternative_to=self._target(line_ids),
                delivers=self.delivers,
                ordered=None if self.ordered is None else parse_decimal(self.ordered, "ordered"),
            )
        except ValidationError as error:
            raise ValidationError(
                f"{prefix}.{error.field}", error.message, code=error.code
            ) from None

    def _target(self, line_ids: Sequence[UUID]) -> UUID | None:
        """Return the id of the position an alternative replaces."""
        if self.alternative_to is None:
            return None
        if not 0 <= self.alternative_to < len(line_ids):
            raise ValidationError(
                "alternative_to",
                "an alternative replaces a position in the total of the same document",
                code="alternative_target_invalid",
            )
        return line_ids[self.alternative_to]


@dataclass(frozen=True, slots=True)
class ConversionInput:
    rate: str
    source: RateSource
    rate_date: date

    def to_domain(self, company: Company) -> VatConversion:
        conversion = VatConversion(
            rate=parse_decimal(self.rate, "vat_conversion.rate"),
            source=self.source,
            rate_date=self.rate_date,
        )
        conversion.check(profile_of(company.country).vat_conversion)
        return conversion


@dataclass(frozen=True, slots=True)
class DraftInput:
    customer_id: UUID
    currency: Currency | None = None
    """None: the customer's or the company's default currency."""
    language: Language | None = None
    price_mode: PriceMode = PriceMode.NET
    lines: tuple[LineInput, ...] = ()
    discount_kind: DiscountKind = DiscountKind.PERCENT
    discount_value: str | None = None
    """None: the customer's default discount."""
    treatment_override: TaxTreatment | None = None
    override_reason: str = ""
    issue_date: date | None = None
    due_date: date | None = None
    service_from: date | None = None
    service_to: date | None = None
    subject: str = ""
    reference: str = ""
    intro_text: str = ""
    payment_text: str = ""
    closing_text: str = ""
    bank_account_id: UUID | None = None
    """The account to pay to; None: the default account of the currency."""
    fields: tuple[tuple[str, str], ...] = ()
    """Values of the print layout's fields as key and value."""
    print_layout_id: UUID | None = None
    """The layout for this document; None: the customer's or the default."""
    vat_conversion: ConversionInput | None = None
    """The rate converting the VAT to the currency of the VAT return (ADR 0048); kept only
    for a currency other than the country's."""

    def field_values(self) -> tuple[FieldValue, ...]:
        return tuple(FieldValue(key, value) for key, value in self.fields)


@dataclass(frozen=True, slots=True)
class PaymentInput:
    paid_on: date
    amount: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class WriteOffInput:
    written_off_on: date
    reason: WriteOffReason
    note: str = ""


@dataclass(frozen=True, slots=True)
class DocumentView:
    document: Document
    totals: Totals
    customer: Customer | None
    """Current customer data (drafts); issued documents use their snapshot."""
    display_status: DisplayStatus
    notices: tuple[tuple[TaxTreatment, str], ...]
    """Legal notice per treatment of the positions (services first, then goods).

    Frozen once issued, the current wording for drafts; "" where none is needed.
    """
    company: Company
    """The current company (issued documents print their snapshot)."""
    rates: tuple[FrozenRate, ...] = ()
    """The rates of the positions taxed in the company's country, for their notices and
    exemption reasons: as issued, the current ones for drafts (ADR 0044)."""
    units: Mapping[UUID, LineUnit] = field(default_factory=dict[UUID, LineUnit])
    """The current units of a draft's positions in its language (ADR 0046)."""
    source: Document | None = None
    """The invoice or quote a delivery note delivers (ADR 0049)."""
    source_notes: tuple[Document, ...] = ()
    """The other delivery notes of that source, oldest first."""
    delivery_notes: tuple[Document, ...] = ()
    """The delivery notes of an invoice or a quote, oldest first."""

    def unit_of(self, line: DocumentLine) -> LineUnit | None:
        """Return the unit a line prints: frozen when issued, the current one in a draft."""
        if line.unit is not None or line.unit_id is None:
            return line.unit
        return self.units[line.unit_id]

    @property
    def rate_notices(self) -> tuple[str, ...]:
        """The notices of the rates, each once, printed after the treatments' notices."""
        return tuple(dict.fromkeys(rate.notice for rate in self.rates if rate.notice))

    @property
    def printed_notices(self) -> tuple[str, ...]:
        """Every notice the document prints: the treatments', then the rates'.

        None on a delivery note: it states no tax (ADR 0049).
        """
        if self.document.type is DocumentType.DELIVERY_NOTE:
            return ()
        return (*(text for _, text in self.notices if text), *self.rate_notices)

    @property
    def converted_vat(self) -> ConvertedVat | None:
        """The VAT in the currency of the VAT return, for foreign-currency documents with a rate.

        In the country the document was issued in; quotes and delivery notes state none.
        """
        document = self.document
        if document.type in {DocumentType.QUOTE, DocumentType.DELIVERY_NOTE}:
            return None
        snapshot = document.snapshot
        company = self.company if snapshot is None else snapshot.company
        return converted_vat(company.country, document.content, self.totals)

    @property
    def outstanding(self) -> tuple[OutstandingItem, ...]:
        """What is left to deliver of the source after a delivery note (ADR 0049).

        Frozen when the note was issued; for a draft, as if it were issued now.
        """
        document, source = self.document, self.source
        if document.type is not DocumentType.DELIVERY_NOTE or source is None:
            return ()
        if not document.is_draft:
            return document.issued_snapshot.outstanding
        try:
            return source.outstanding_after(document, self.source_notes)
        except ValidationError:
            return ()  # issuing says what is wrong; the preview shows what it can

    @property
    def to_deliver(self) -> dict[UUID, Decimal]:
        """What is left of each position of an invoice or a quote that can be delivered.

        Empty for every other document, so the client offers delivery notes only where
        there can be some (ADR 0049).
        """
        try:
            self.document.delivery_check()
        except InvalidStateError:
            return {}
        return self.document.still_to_deliver(self.delivery_notes)

    @property
    def to_follow(self) -> frozenset[UUID]:
        """The positions of ``to_deliver`` a new delivery note takes by default (ADR 0049)."""
        if not self.to_deliver:
            return frozenset()
        return self.document.to_follow(self.delivery_notes)

    @property
    def notice(self) -> str:
        """All notices of the document, one per line."""
        return "\n".join(self.printed_notices)

    def notice_of(self, treatment: TaxTreatment) -> str:
        return next((text for found, text in self.notices if found is treatment), "")


@dataclass(frozen=True, slots=True)
class DocumentPreview:
    view: DocumentView
    rates: dict[UUID, Decimal]
    """The percentage of each rate on the draft's date of supply, for the line selects.

    Zero when the document's treatment charges no VAT; rates not valid yet are left out."""
    customer_vat_missing: bool = False
    """The customer is an EU business without a VAT number: with one, reverse charge."""
    issue_blockers: tuple[str, ...] = ()
    """Codes of the details issuing would still ask for (bank account, tax IDs)."""


def _customer_name(document: Document, customer: Customer | None) -> str:
    if document.snapshot is not None:
        return document.snapshot.customer.display_name
    return "" if customer is None else customer.display_name


def build_index(document: Document, totals: Totals, customer: Customer | None) -> DocumentIndex:
    name = _customer_name(document, customer)
    content = document.content
    texts = [
        document.number or "",
        name,
        content.subject,
        content.reference,
        *(field.value for field in content.fields),
        *(line.description for line in content.lines),
        *(line.details for line in content.lines),
    ]
    open_amount = document.open_amount() if document.issued_totals is not None else totals.total
    return DocumentIndex(
        customer_name=name,
        net=totals.net,
        total=totals.total,
        open_amount=open_amount,
        written_off=document.written_off_amount,
        search_text=" ".join(text for text in texts if text),
    )


@dataclass(frozen=True, slots=True)
class RecordedPayment:
    """A payment recorded by a bulk action, kept to undo it."""

    document_id: UUID
    payment_id: UUID


@dataclass(frozen=True, slots=True)
class DocumentHandlers:
    uow: UnitOfWorkFactory
    clock: Clock

    # --- Reading ---------------------------------------------------------------

    def search(self, query: DocumentQuery) -> Page[DocumentSummary]:
        with self.uow() as uow:
            return uow.documents.search(query)

    def facets(self, query: DocumentQuery) -> DocumentFacets:
        with self.uow() as uow:
            return uow.documents.facets(query)

    def get(self, document_id: UUID) -> DocumentView:
        with self.uow() as uow:
            document = self._require(uow, document_id)
            return self._view(uow, document)

    # --- Drafts ------------------------------------------------------------------

    def create(
        self,
        document_type: DocumentType,
        draft: DraftInput,
        *,
        kept_rates: Collection[UUID] = (),
        kept_units: Collection[UUID] = (),
        kept_currency: Currency | None = None,
    ) -> DocumentView:
        """Create a draft that may use hidden rates, units and a hidden currency.

        ``kept_rates``, ``kept_units`` and ``kept_currency`` are those of a recurring plan.
        """
        with self.uow() as uow:
            company = self._company(uow)
            customer = self._customer(uow, draft.customer_id)
            content = self._content(
                uow,
                company,
                customer,
                draft,
                previous=None,
                kept_rates=kept_rates,
                kept_units=kept_units,
                kept_currency=kept_currency,
            )
            document = Document.new_draft(
                new_id(),
                document_type,
                content,
                self.clock.now(),
                override_reason=draft.override_reason,
            )
            view = self._save(uow, document, new=True)
            uow.commit()
        return view

    def preview(
        self,
        document_type: DocumentType,
        draft: DraftInput,
        *,
        customer: Customer | None = None,
        source_id: UUID | None = None,
    ) -> DocumentPreview:
        """Calculate a draft without saving it, for live totals in the editor.

        ``customer`` stands in for one that is not saved (the layout preview's sample);
        ``source_id`` names the invoice or quote of a delivery note (ADR 0049).
        Hidden rates, units and currencies are allowed: the draft being edited may have them
        from before.
        """
        with self.uow() as uow:
            company = self._company(uow)
            if customer is None:
                customer = self._customer(uow, draft.customer_id)
            rates = uow.tax_rates.list()
            content = self._content(
                uow,
                company,
                customer,
                draft,
                previous=None,
                kept_rates=[rate.id for rate in rates],
                kept_units=[unit.id for unit in uow.units.list()],
                kept_currency=draft.currency,
            )
            if source_id is not None:
                self._require(uow, source_id)
            document = Document.new_draft(
                new_id(), document_type, content, self.clock.now(), source_id=source_id
            )
            on = content.tax_date or self.clock.today()
            available: dict[UUID, Decimal] = {}
            for rate in rates:
                try:
                    percent = rate.percent_on(on)
                except ValidationError:
                    continue  # the rate applies from a later date
                available[rate.id] = percent if content.treatment.charges_vat else Decimal(0)
            view = replace(self._view(uow, document), customer=customer)
            blockers = document.issue_blockers(company, customer, view.totals)
            if document_type is DocumentType.INVOICE and self._account(uow, content) is None:
                blockers = ("bank_account_missing", *blockers)
            return DocumentPreview(
                view=view,
                rates=available,
                issue_blockers=blockers,
                # A delivery note states no tax, and a treatment chosen by hand needs no
                # hint about the automatic one.
                customer_vat_missing=document_type is not DocumentType.DELIVERY_NOTE
                and draft.treatment_override is None
                and vat_number_would_reverse_charge(_tax_context(company, customer)),
            )

    def update(self, document_id: UUID, draft: DraftInput) -> DocumentView:
        with self.uow() as uow:
            document = self._require(uow, document_id, for_update=True)
            company = self._company(uow)
            customer = self._customer(uow, draft.customer_id)
            content = self._content(
                uow,
                company,
                customer,
                draft,
                previous=document.content,
                kept_rates=document.content.rate_ids,
                kept_units=document.content.unit_ids,
                kept_currency=document.content.currency,
            )
            document = document.edit(
                content, self.clock.now(), override_reason=draft.override_reason
            )
            view = self._save(uow, document, new=False)
            uow.commit()
        return view

    def delete(self, document_id: UUID) -> None:
        with self.uow() as uow:
            self._require(uow, document_id, for_update=True).delete_check()
            uow.documents.delete(document_id)
            uow.commit()

    def duplicate(self, document_id: UUID) -> DocumentView:
        with self.uow() as uow:
            source = self._require(uow, document_id)
            if source.type is DocumentType.CANCELLATION:
                raise InvalidStateError("cancellation invoices cannot be duplicated")
            copy = source.copy_as_draft(
                new_id(), source.type, self.clock.now(), today=self.clock.today()
            )
            view = self._save(uow, copy, new=True)
            uow.commit()
        return view

    def convert_to_invoice(
        self, quote_id: UUID, line_ids: Collection[UUID] | None = None
    ) -> DocumentView:
        """Write the invoice of a quote with the ``line_ids`` positions the customer took.

        None: the positions in the quote's total. Text lines always come along (ADR 0045).
        """
        with self.uow() as uow:
            quote = self._require(uow, quote_id, for_update=True)
            quote.convert_check()
            invoice = quote.copy_as_draft(
                new_id(),
                DocumentType.INVOICE,
                self.clock.now(),
                today=self.clock.today(),
                chosen=line_ids,
            )
            invoice = replace(
                invoice,
                content=_invoice_texts(
                    invoice.content, uow.text_templates.list(), invoice.content.language
                ),
            )
            quote = quote.mark_converted(invoice.id, self.clock.now())
            # The invoice first: the quote refers to it.
            view = self._save(uow, invoice, new=True)
            self._save(uow, quote, new=False)
            uow.commit()
        return view

    def create_delivery_note(
        self, source_id: UUID, line_ids: Collection[UUID] | None = None
    ) -> DocumentView:
        """Draft a delivery note of an invoice or a quote with the ``line_ids`` positions.

        Each comes with what is left of it; None: the positions with something left
        (ADR 0049).
        """
        with self.uow() as uow:
            source = self._require(uow, source_id)
            note = source.delivery_note_draft(
                new_id(),
                uow.documents.delivery_notes(source_id),
                self.clock.now(),
                today=self.clock.today(),
                chosen=line_ids,
            )
            view = self._save(uow, note, new=True)
            uow.commit()
        return view

    # --- Lifecycle ------------------------------------------------------------------

    def issue(self, document_id: UUID) -> DocumentView:
        with self.uow() as uow:
            document = self._require(uow, document_id, for_update=True)
            document = self._issue(uow, document)
            view = self._save(uow, document, new=False)
            uow.commit()
        return view

    def accept(self, quote_id: UUID) -> DocumentView:
        return self._change(quote_id, lambda document: document.accept(self.clock.now()))

    def decline(self, quote_id: UUID) -> DocumentView:
        return self._change(quote_id, lambda document: document.decline(self.clock.now()))

    def cancel(self, invoice_id: UUID) -> DocumentView:
        """Issue a cancellation invoice for an invoice and mark the invoice cancelled."""
        with self.uow() as uow:
            invoice = self._require(uow, invoice_id, for_update=True)
            if invoice.type is DocumentType.DELIVERY_NOTE:
                # A wrong delivery note needs no document of its own (ADR 0049). The source
                # is locked as when issuing one: a note issued meanwhile counts without it.
                self._require(uow, invoice.delivered_source_id, for_update=True)
                view = self._save(uow, invoice.cancel_delivery_note(self.clock.now()), new=False)
                uow.commit()
                return view
            # Validates first, so no cancellation number is used up for a refused cancel.
            draft = invoice.cancellation_draft(new_id(), self.clock.now())
            # Saved as a draft first like every document: lines may only be written
            # while a document is a draft (enforced by a database trigger).
            self._save(uow, draft, new=True)
            # Same issuer, recipient and rounding as the invoice it reverses.
            original = replace(invoice.issued_snapshot, bank_account=None)
            cancellation = self._issue(uow, draft, snapshot=original)
            self._save(uow, cancellation, new=False)
            invoice = invoice.cancel(cancellation, self.clock.now())
            view = self._save(uow, invoice, new=False)
            uow.commit()
        return view

    def add_payment(self, document_id: UUID, payment: PaymentInput) -> DocumentView:
        self._check_payment_date(payment.paid_on)

        def apply(document: Document) -> Document:
            amount = Money(parse_decimal(payment.amount, "amount"), document.content.currency)
            return document.add_payment(
                Payment(
                    id=new_id(),
                    paid_on=payment.paid_on,
                    amount=amount,
                    recorded_at=self.clock.now(),
                    note=payment.note,
                ),
                self.clock.now(),
            )

        return self._change(document_id, apply)

    def mark_paid(self, document_id: UUID, paid_on: date) -> DocumentView:
        """Record a payment of the whole open amount."""
        self._check_payment_date(paid_on)
        return self._change(
            document_id,
            lambda document: document.pay_in_full(new_id(), paid_on, self.clock.now()),
        )

    def mark_paid_many(
        self, document_ids: Sequence[UUID], paid_on: date | None = None
    ) -> list[RecordedPayment]:
        """Record full payments of several invoices at once: all of them or none.

        Without a date the payments are dated today (in the installation's time zone).
        """
        paid_on = paid_on or self.clock.today()
        self._check_payment_date(paid_on)
        recorded: list[RecordedPayment] = []
        with self.uow() as uow:
            # Locking in a fixed order keeps two concurrent bulk actions from deadlocking.
            for document_id in sorted(set(document_ids)):
                payment_id = new_id()
                document = self._require(uow, document_id, for_update=True)
                try:
                    paid = document.pay_in_full(payment_id, paid_on, self.clock.now())
                except InvalidStateError as error:
                    # Name the invoice that stops the batch.
                    number = document.number or str(document.id)
                    raise InvalidStateError(
                        f"{number}: {error.message}",
                        details={"document": number},
                        code="cannot_mark_paid",
                    ) from error
                self._save(uow, paid, new=False)
                recorded.append(RecordedPayment(document_id=document_id, payment_id=payment_id))
            uow.commit()
        return recorded

    def remove_payments(self, payments: Sequence[RecordedPayment]) -> None:
        """Undo several payments at once (e.g. a bulk "paid"): all of them or none."""
        with self.uow() as uow:
            for item in sorted(set(payments), key=lambda payment: payment.document_id):
                document = self._require(uow, item.document_id, for_update=True)
                if all(payment.id != item.payment_id for payment in document.payments):
                    raise NotFoundError("payment not found")
                self._save(
                    uow, document.remove_payment(item.payment_id, self.clock.now()), new=False
                )
            uow.commit()

    def remove_payment(self, document_id: UUID, payment_id: UUID) -> DocumentView:
        def apply(document: Document) -> Document:
            if all(payment.id != payment_id for payment in document.payments):
                raise NotFoundError("payment not found")
            return document.remove_payment(payment_id, self.clock.now())

        return self._change(document_id, apply)

    # --- Invoices that will not be paid -------------------------------------------------

    def write_off(self, document_id: UUID, write_off: WriteOffInput) -> DocumentView:
        """Give up collecting the open rest of an invoice."""
        if write_off.written_off_on > self.clock.today():
            raise ValidationError(
                "written_off_on",
                "the date of the write-off is in the future",
                code="write_off_date_in_future",
            )
        return self._change(
            document_id,
            lambda document: document.record_write_off(
                new_id(),
                write_off.written_off_on,
                write_off.reason,
                self.clock.now(),
                note=write_off.note,
            ),
        )

    def remove_write_off(self, document_id: UUID) -> DocumentView:
        """Take a write-off back: the rest of the invoice is open again."""
        return self._change(
            document_id, lambda document: document.remove_write_off(self.clock.now())
        )

    def bad_debts(self) -> list[BadDebtYear]:
        with self.uow() as uow:
            return bad_debts_by_year(uow.documents.bad_debts())

    # --- Files of imported invoices and drafts --------------------------------------------

    def attachments(self, document_id: UUID) -> list[Attachment]:
        with self.uow() as uow:
            self._require(uow, document_id)
            return uow.documents.attachments(document_id)

    def attachment(self, document_id: UUID, attachment_id: UUID) -> tuple[Attachment, bytes]:
        with self.uow() as uow:
            found = uow.documents.get_attachment(document_id, attachment_id)
        if found is None:
            raise NotFoundError("attachment not found")
        return found

    def add_file(self, document_id: UUID, file_name: str, content: bytes) -> DocumentView:
        """Add a PDF: to an imported invoice its original if it has none, else an attachment.

        Drafts take attachments, such as the third-party invoices of pass-through items
        (ADR 0040); they are removed again while the document is a draft. From issuing on
        no file can be replaced or removed (GoBD, OR 958f). A name the document's files carry
        already gets " (2)", " (3)" and so on.
        """
        if not content.startswith(b"%PDF-"):
            raise ValidationError("file", "the file is no PDF", code="not_a_pdf")
        if len(content) > MAX_ADDED_FILE_BYTES:
            raise ValidationError("file", "the file is larger than 20 MB", code="file_too_large")
        name = upload_name(file_name)
        sha256 = hashlib.sha256(content).hexdigest()
        now = self.clock.now()
        with self.uow() as uow:
            document = self._require(uow, document_id, for_update=True)
            if document.is_imported and document.pdf_sha256 is None:
                document = document.record_file(name, now).archive_pdf(sha256)
                view = self._save(uow, document, new=False)
                uow.documents.archive_pdf(document, content)
            else:
                attached = uow.documents.attachments(document_id)
                if document.is_draft:
                    check_room(attached, len(content))
                name = unique_name(name, (attachment.file_name for attachment in attached))
                document = document.record_file(name, now)
                view = self._save(uow, document, new=False)
                attachment = Attachment(
                    id=new_id(),
                    document_id=document_id,
                    file_name=name,
                    sha256=sha256,
                    size=len(content),
                    added_at=now,
                )
                uow.documents.add_attachment(attachment, content)
            uow.commit()
        return view

    def remove_file(self, document_id: UUID, attachment_id: UUID) -> DocumentView:
        """Take an attachment off a draft; issued documents keep theirs."""
        with self.uow() as uow:
            document = self._require(uow, document_id, for_update=True)
            found = uow.documents.find_attachment(document_id, attachment_id)
            if found is None:
                raise NotFoundError("attachment not found")
            document = document.remove_file(found.file_name, self.clock.now())
            view = self._save(uow, document, new=False)
            uow.documents.remove_attachment(document_id, attachment_id)
            uow.commit()
        return view

    # --- Helpers ------------------------------------------------------------------------

    def _check_payment_date(self, paid_on: date) -> None:
        if paid_on > self.clock.today():
            raise ValidationError(
                "paid_on", "the payment date is in the future", code="payment_date_in_future"
            )

    def _change(self, document_id: UUID, change: Callable[[Document], Document]) -> DocumentView:
        with self.uow() as uow:
            document = change(self._require(uow, document_id, for_update=True))
            view = self._save(uow, document, new=False)
            uow.commit()
        return view

    def _issue(
        self, uow: UnitOfWork, document: Document, *, snapshot: IssueSnapshot | None = None
    ) -> Document:
        """Issue under the sequence lock; ``snapshot`` overrides the current parties."""
        company = self._company(uow)
        customer = self._customer(uow, document.content.customer_id)
        currency = document.content.currency
        delivery = document.type is DocumentType.DELIVERY_NOTE
        # A delivery note is paid to no account (ADR 0049).
        account = None if delivery else self._account(uow, document.content)
        if account is None and document.type is DocumentType.INVOICE:
            raise ValidationError(
                "currency",
                f"please add a bank account for {currency} before issuing invoices in {currency}",
                code="bank_account_missing",
            )
        today = self.clock.today()
        issue_date = document.content.issue_date or today
        if issue_date > today:
            raise ValidationError(
                "issue_date", "the document date is in the future", code="issue_date_in_future"
            )
        # Numbers must follow the dates: no document before the last issued one.
        latest = uow.documents.latest_issue_date(document.type)
        if latest is not None and issue_date < latest:
            raise ValidationError(
                "issue_date",
                f"the document date is before the last issued document ({latest.isoformat()})",
                code="issue_date_before_last",
            )
        if document.type is not DocumentType.CANCELLATION:
            # The customer may have changed since the draft was saved.
            document = replace(
                document,
                content=_with_treatments(document.content, company, customer),
            )
        terms = customer.payment_terms_days
        due_date = document.content.due_date or default_due_date(
            document.type,
            issue_date,
            company.payment_terms_days if terms is None else terms,
        )
        outstanding = self._outstanding(uow, document) if delivery else ()
        number = allocate_number(uow, document.type.sequence, issue_date)
        rates = {rate.id: rate for rate in uow.tax_rates.list()}
        if snapshot is None:
            logo = uow.company.get_logo()
            if logo is not None:
                uow.company.keep_issued_logo(logo)
            snapshot = IssueSnapshot(
                company=company,
                customer=customer,
                bank_account=account,
                notice=effective_notice(
                    uow, document.content.treatment, company.country, document.content.language
                ),
                layout=layout_for(
                    uow.print_layouts.list(),
                    document.content.print_layout_id,
                    customer.print_layout_id,
                ).layout,
                accounts=tuple(uow.bank_accounts.list()),
                goods_notice=_goods_notice(uow, document.content, company),
                logo=IssuedLogo(None if logo is None else logo.sha256),
                rates=tuple(
                    known_rate(rate_id, rates).frozen() for rate_id in document.content.rate_ids
                ),
                outstanding=outstanding,
            )
        issued = document.issue(
            number=number,
            issue_date=issue_date,
            due_date=due_date,
            snapshot=snapshot,
            rates=rates,
            units={unit.id: unit for unit in uow.units.list()},
            now=self.clock.now(),
        )
        # Committed together with the document: a refused issue requests nothing.
        uow.backups.request(BackupReason.DOCUMENT, self.clock.now())
        return issued

    def _outstanding(self, uow: UnitOfWork, note: Document) -> tuple[OutstandingItem, ...]:
        """Return what is left of the note's source once it goes out, under the source's lock.

        The lock keeps two delivery notes of one source from counting the same quantity.
        """
        source = self._require(uow, note.delivered_source_id, for_update=True)
        source.delivery_check()
        return source.outstanding_after(note, uow.documents.delivery_notes(source.id))

    def _content(  # noqa: PLR0913 - the parties, the input and what it may keep
        self,
        uow: UnitOfWork,
        company: Company,
        customer: Customer,
        draft: DraftInput,
        *,
        previous: DraftContent | None,
        kept_rates: Collection[UUID],
        kept_units: Collection[UUID],
        kept_currency: Currency | None = None,
    ) -> DraftContent:
        listed = uow.currencies.list()
        currency = chosen_currency(
            listed,
            draft.currency or _default_currency(listed, company, customer),
            kept=kept_currency,
        )
        check_print_layout(uow, draft.print_layout_id)
        if previous is not None and draft.discount_value is None:
            discount = previous.discount
        else:
            value = draft.discount_value
            discount = Discount(
                draft.discount_kind,
                customer.default_discount if value is None else parse_decimal(value, "discount"),
            )
        treatment = draft.treatment_override or _treatment(company, customer)
        overridden = draft.treatment_override is not None
        return DraftContent(
            customer_id=customer.id,
            currency=currency,
            language=draft.language or customer.default_language or company.default_language,
            price_mode=draft.price_mode,
            lines=draft_lines(
                draft, uow.tax_rates.list(), uow.units.list(), kept_rates, kept_units
            ),
            treatment=treatment,
            treatment_overridden=overridden,
            goods_treatment=_goods_treatment(treatment, company, customer, overridden=overridden),
            discount=discount,
            issue_date=draft.issue_date,
            due_date=draft.due_date,
            service_from=draft.service_from,
            service_to=draft.service_to,
            subject=draft.subject,
            reference=draft.reference,
            intro_text=draft.intro_text,
            payment_text=draft.payment_text,
            closing_text=draft.closing_text,
            bank_account_id=chosen_account(uow, draft.bank_account_id, currency),
            fields=draft.field_values(),
            print_layout_id=draft.print_layout_id,
            vat_conversion=(
                None
                if draft.vat_conversion is None
                or currency == profile_of(company.country).default_currency
                else draft.vat_conversion.to_domain(company)
            ),
        )

    def _view(self, uow: UnitOfWork, document: Document) -> DocumentView:
        company = self._company(uow)
        customer = uow.customers.get(document.content.customer_id)
        rates = {rate.id: rate for rate in uow.tax_rates.list()}
        totals = document.totals(
            rates, cash_rounding=company.cash_rounding, today=self.clock.today()
        )
        content = document.content
        snapshot = None if document.is_draft else document.issued_snapshot
        if snapshot is None:
            used = tuple(known_rate(rate_id, rates).frozen() for rate_id in content.taxed_rate_ids)
        else:
            # Documents issued before 0.13 kept no rates: they print no rate notices.
            issued = {rate.id: rate for rate in snapshot.rates}
            used = tuple(issued[rate_id] for rate_id in content.taxed_rate_ids if rate_id in issued)
        notices: list[tuple[TaxTreatment, str]] = []
        for treatment in content.treatments:
            frozen = None
            if snapshot is not None:
                frozen = (
                    snapshot.notice if treatment is content.treatment else snapshot.goods_notice
                )
            # Drafts, and documents issued before notices were stored, use today's wording.
            text = (
                effective_notice(uow, treatment, company.country, content.language)
                if frozen is None
                else frozen
            )
            notices.append((treatment, text))
        units = {unit.id: unit for unit in uow.units.list()}
        source: Document | None = None
        source_notes: tuple[Document, ...] = ()
        delivery_notes: tuple[Document, ...] = ()
        if document.type is DocumentType.DELIVERY_NOTE and document.source_id is not None:
            source = uow.documents.get(document.source_id)
            source_notes = tuple(
                note
                for note in uow.documents.delivery_notes(document.source_id)
                if note.id != document.id
            )
        elif document.type in DELIVERY_SOURCES:
            delivery_notes = tuple(uow.documents.delivery_notes(document.id))
        return DocumentView(
            document=document,
            totals=totals,
            customer=customer,
            display_status=document.display_status(self.clock.today()),
            notices=tuple(notices),
            company=company,
            rates=used,
            units={
                line.unit_id: known_unit(line.unit_id, units).frozen(content.language)
                for line in content.lines
                if line.unit is None and line.unit_id is not None
            },
            source=source,
            source_notes=source_notes,
            delivery_notes=delivery_notes,
        )

    def save_in(self, uow: UnitOfWork, document: Document) -> DocumentView:
        """Save a changed document within another use case's unit of work."""
        return self._save(uow, document, new=False)

    def _save(self, uow: UnitOfWork, document: Document, *, new: bool) -> DocumentView:
        view = self._view(uow, document)
        index = build_index(document, view.totals, view.customer)
        if new:
            uow.documents.add(document, index)
        else:
            uow.documents.update(document, index)
        return view

    @staticmethod
    def _company(uow: UnitOfWork) -> Company:
        company = uow.company.get()
        if company is None:
            raise ValidationError("company", "please set up the company before creating documents")
        return company

    @staticmethod
    def _customer(uow: UnitOfWork, customer_id: UUID) -> Customer:
        customer = uow.customers.get(customer_id)
        if customer is None:
            raise ValidationError("customer_id", "the customer does not exist")
        return customer

    @staticmethod
    def _account(uow: UnitOfWork, content: DraftContent) -> BankAccount | None:
        """Find the account the document is paid to: the chosen one, else the default."""
        return paying_account(uow.bank_accounts.list(), content.currency, content.bank_account_id)

    @staticmethod
    def _require(uow: UnitOfWork, document_id: UUID, *, for_update: bool = False) -> Document:
        document = uow.documents.get(document_id, for_update=for_update)
        if document is None:
            raise NotFoundError("document not found")
        return document


def _default_currency(
    listed: Sequence[ListedCurrency], company: Company, customer: Customer
) -> Currency:
    """Return the customer's currency while it is offered, else the company's (ADR 0048)."""
    preferred = customer.default_currency
    if preferred is not None and ListedCurrency(preferred) in listed:
        return preferred
    return company.default_currency


def chosen_account(uow: UnitOfWork, account_id: UUID | None, currency: Currency) -> UUID | None:
    """Check the account chosen for a document: it exists and is in the document's currency."""
    if account_id is None:
        return None
    account = uow.bank_accounts.get(account_id)
    if account is None:
        raise ValidationError(
            "bank_account_id", "the bank account does not exist", code="bank_account_unknown"
        )
    if account.currency != currency:
        raise ValidationError(
            "bank_account_id",
            f"the bank account is not in {currency}",
            code="bank_account_currency",
        )
    return account_id


def draft_lines(
    draft: DraftInput,
    rates: Sequence[TaxRate],
    units: Sequence[Unit],
    kept: Collection[UUID],
    kept_units: Collection[UUID],
) -> tuple[DocumentLine, ...]:
    """Build the lines of the editor's content with the company's rates and units.

    ``kept`` and ``kept_units``: the hidden rates and units the stored lines had (ADR 0044,
    0046).
    """
    line_ids = tuple(new_id() for _ in draft.lines)
    return tuple(
        line.to_domain(index, rates, units, kept=kept, line_ids=line_ids, kept_units=kept_units)
        for index, line in enumerate(draft.lines)
    )


def _tax_context(company: Company, customer: Customer) -> TaxContext:
    return TaxContext(
        company_rules=profile_of(company.country).vat,
        company_small_business=company.small_business,
        customer_country=customer.address.country,
        customer_is_business=customer.is_business,
        customer_has_vat_number=customer.vat_number is not None,
        customer_tax_exempt=customer.tax_exempt,
        delivery_country=(
            None if customer.delivery_address is None else customer.delivery_address.country
        ),
    )


def _treatment(company: Company, customer: Customer) -> TaxTreatment:
    return determine_treatment(_tax_context(company, customer))


def _goods_treatment(
    treatment: TaxTreatment, company: Company, customer: Customer, *, overridden: bool
) -> TaxTreatment:
    return goods_treatment(treatment, _tax_context(company, customer), overridden=overridden)


def _with_treatments(content: DraftContent, company: Company, customer: Customer) -> DraftContent:
    """Determine the treatments again when issuing; a treatment chosen by hand stays."""
    overridden = content.treatment_overridden
    chosen = content.treatment if overridden else _treatment(company, customer)
    return replace(
        content,
        treatment=chosen,
        goods_treatment=_goods_treatment(chosen, company, customer, overridden=overridden),
    )


def _goods_notice(uow: UnitOfWork, content: DraftContent, company: Company) -> str | None:
    """Freeze the goods lines' notice only when they have a treatment of their own."""
    goods = content.goods_treatment
    if goods is None or goods not in content.treatments:
        return None
    return effective_notice(uow, goods, company.country, content.language)


def _without_blank_lines(text: str) -> str:
    return "\n".join(line for line in text.split("\n") if line.strip())


def _invoice_texts(
    content: DraftContent, templates: list[TextTemplate], language: Language
) -> DraftContent:
    """Replace the quote's default texts with the invoice's; texts the user wrote stay."""

    def joined(document_type: DocumentType, kind: TextKind) -> str:
        # A blank line between templates, as the editor joins them: they print as paragraphs.
        return "\n\n".join(
            template.text
            for template in sorted(templates, key=lambda template: template.position)
            if (template.document_type, template.kind, template.language, template.is_default)
            == (document_type, kind, language, True)
        )

    def pick(current: str, kind: TextKind) -> str:
        # Quotes written before the blank line joined their templates line by line.
        if _without_blank_lines(current) == _without_blank_lines(joined(DocumentType.QUOTE, kind)):
            return joined(DocumentType.INVOICE, kind)
        return current

    return replace(
        content,
        intro_text=pick(content.intro_text, TextKind.INTRO),
        payment_text=pick(content.payment_text, TextKind.PAYMENT),
        closing_text=pick(content.closing_text, TextKind.CLOSING),
    )
