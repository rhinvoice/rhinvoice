"""The print template: one HTML page per document, for the preview, the view and the PDF.

All decisions (what to print, labels, number formats) are made here in
Python; the Jinja2 template only lays the prepared strings out. Templates can
be overridden by placing files of the same name in a theme directory.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import TYPE_CHECKING

from jinja2 import (
    BaseLoader,
    ChoiceLoader,
    Environment,
    FileSystemLoader,
    PackageLoader,
    select_autoescape,
)
from markupsafe import Markup

from rhinvoice.domain.company.print_layout import (
    InfoEntry,
    InfoRow,
    PrintFont,
    PrintTemplate,
    accounts_in_footer,
)
from rhinvoice.domain.country.registry import profile_of
from rhinvoice.domain.document.document import DocumentType
from rhinvoice.domain.document.lines import DiscountKind, LineKind, PriceMode
from rhinvoice.domain.shared.language import Language
from rhinvoice.domain.tax.conversion import RateQuote, RateSource
from rhinvoice.domain.tax.treatment import TaxTreatment
from rhinvoice.domain.text.template import Placeholder, fill_placeholders
from rhinvoice.infrastructure.payment.epc import epc_account, epc_qr
from rhinvoice.infrastructure.payment.qr_bill import qr_bill_account, swiss_qr_bill
from rhinvoice.infrastructure.rendering.country_names import country_name
from rhinvoice.infrastructure.rendering.formatting import (
    NO_BREAK_SPACE,
    PrintLocale,
    day,
    money,
    number,
    percent,
    unit_price,
)
from rhinvoice.infrastructure.rendering.labels import (
    LABELS,
    REMINDER_TITLES,
    TITLES,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from datetime import date
    from decimal import Decimal
    from pathlib import Path
    from uuid import UUID

    from rhinvoice.application.document.printing import PrintModel, ReminderPrint
    from rhinvoice.domain.catalog.unit import LineUnit
    from rhinvoice.domain.company.bank_account import BankAccount
    from rhinvoice.domain.company.company import Company
    from rhinvoice.domain.country.profile import CountryTerms
    from rhinvoice.domain.customer.customer import Customer
    from rhinvoice.domain.document.document import DraftContent
    from rhinvoice.domain.document.lines import DocumentLine
    from rhinvoice.domain.shared.address import Address

# Static weights, not the variable font: Chromium embeds variable fonts as Type 3
# fonts, which do not survive the conversion to PDF/A.
FONT_WEIGHTS = (400, 500, 600, 700)
FONT_SUBSETS = {
    "latin": (
        "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,"
        "U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"
    ),
    "latin-ext": (
        "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,"
        "U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,"
        "U+2C60-2C7F,U+A720-A7FF"
    ),
}
SEPARATOR = " " + chr(0x00B7) + " "
EN_DASH = " " + chr(0x2013) + " "
TIMES = chr(0x00D7)


@dataclass(frozen=True, slots=True)
class FontFace:
    family: str
    weight: int
    unicode_range: str
    source: str
    """The woff2 file as a data URI, so the page needs no other request."""


SERIF_WEIGHTS = (400, 600)
SANS_STACK = '"Inter", "Helvetica Neue", Arial, sans-serif'
SERIF_STACK = '"Source Serif 4", Georgia, "Times New Roman", serif'


@cache
def _font_faces(family: str, file_prefix: str, weights: tuple[int, ...]) -> tuple[FontFace, ...]:
    """Read the faces of one family once, as data URIs."""
    folder = files("rhinvoice.infrastructure.rendering") / "fonts"
    return tuple(
        FontFace(
            family=family,
            weight=weight,
            unicode_range=unicode_range,
            source="data:font/woff2;base64,"
            + base64.b64encode(
                (folder / f"{file_prefix}-{subset}-{weight}-normal.woff2").read_bytes()
            ).decode(),
        )
        for weight in weights
        for subset, unicode_range in FONT_SUBSETS.items()
    )


def _fonts(font: PrintFont) -> tuple[FontFace, ...]:
    """Return the faces of the template: Inter always (numbers), the serif on demand."""
    inter = _font_faces("Inter", "inter", FONT_WEIGHTS)
    if font is PrintFont.SERIF:
        return inter + _font_faces("Source Serif 4", "source-serif-4", SERIF_WEIGHTS)
    return inter


def sans_fonts() -> tuple[FontFace, ...]:
    """Return the faces of Inter, for other pages printed like the documents (lists)."""
    return _fonts(PrintFont.SANS)


@dataclass(frozen=True, slots=True)
class PrintLine:
    kind: str
    """"item" or "text"."""
    position: str
    description: str
    details: str
    quantity: str
    price: str
    rate: str
    amount: str
    line_id: str
    index: int
    """Of the line in the document; the editor's preview selects the line by it."""
    in_total: bool = True
    """False for optional and alternative positions of quotes; their amount is in brackets."""
    tag: str = ""
    """What such a position is: "Optional" or "Alternative zu Pos. 2" (ADR 0045)."""


@dataclass(frozen=True, slots=True)
class DeliveryLine:
    """A line of a delivery note: what goes out, and what of it was ordered (ADR 0049)."""

    kind: str
    """"item" or "text"."""
    position: str
    description: str
    details: str
    quantity: str
    ordered: str
    """The quantity in the source; "" for text lines and positions added to the note."""
    line_id: str
    index: int


@dataclass(frozen=True, slots=True)
class TotalRow:
    label: str
    value: str
    emphasis: bool = False
    kind: str = ""
    """"" for amounts, "pass_through_title" and "pass_through" for the block (ADR 0039)."""
    index: int | None = None
    """Of a pass-through line in the document (the editor's preview selects it)."""


_BLANK_LINES = re.compile(r"\n[ \t]*\n\s*")


def paragraphs(text: str) -> list[str]:
    """Split a text at its blank lines: text blocks print with a small gap between them."""
    return [part for part in _BLANK_LINES.split(text.strip()) if part]


class JinjaDocumentRenderer:
    def __init__(self, theme_dir: Path | None = None) -> None:
        loaders: list[BaseLoader] = [] if theme_dir is None else [FileSystemLoader(theme_dir)]
        loaders.append(PackageLoader("rhinvoice.infrastructure.rendering", "templates"))
        self._environment = Environment(
            loader=ChoiceLoader(loaders),
            autoescape=select_autoescape(default=True, default_for_string=True),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def html(self, model: PrintModel) -> str:
        # A delivery note has a template of its own: themes that copied the document's
        # template before there were delivery notes keep printing them right (ADR 0049).
        delivery = model.view.document.type is DocumentType.DELIVERY_NOTE
        name = "delivery_note.html.j2" if delivery else "document.html.j2"
        template = self._environment.get_template(name)
        return template.render(**_context(model), fonts=_fonts(model.layout.font))

    def reminder_html(self, reminder: ReminderPrint) -> str:
        template = self._environment.get_template("reminder.html.j2")
        return template.render(
            **_reminder_context(reminder), fonts=_fonts(reminder.model.layout.font)
        )


@dataclass(frozen=True, slots=True)
class _Setting:
    """What every part of the page needs: language, number format and labels."""

    language: Language
    locale: PrintLocale
    labels: dict[str, str]
    terms: CountryTerms
    places: int
    """Decimals of the document's currency."""

    @property
    def tax(self) -> str:
        return self.terms.tax_name

    def amount(self, value: Decimal) -> str:
        return money(value, self.locale, self.places)


def _setting(model: PrintModel) -> _Setting:
    language = model.view.document.content.language
    profile = profile_of(model.company.country)
    return _Setting(
        language=language,
        locale=PrintLocale.of(language, profile.number_style),
        labels=LABELS[language],
        terms=profile.terms[language],
        places=model.view.document.content.currency.minor_units,
    )


def _context(model: PrintModel) -> dict[str, object]:
    document = model.view.document
    content = document.content
    company = model.company
    language = content.language
    setting = _setting(model)
    labels = setting.labels
    recipient = model.recipient
    values = _placeholder_values(model, setting)
    intro = fill_placeholders(content.intro_text, values)
    payment = fill_placeholders(content.payment_text, values)
    closing = fill_placeholders(content.closing_text, values)
    gross = content.price_mode is PriceMode.GROSS and content.charges_vat
    title = TITLES[language][document.type]
    layout = model.layout
    footer = _footer(model, language)
    return {
        "language": language.value,
        "page_class": " ".join(
            (
                f"template-{layout.template.value}",
                f"logo-{layout.logo_position.value}",
                f"logo-{layout.logo_size.value}",
                f"font-{layout.font.value}",
            )
        ),
        # Constants and a number: safe inside the style element.
        "accent": Markup(_accent(model)),  # noqa: S704 - built from constants and an int
        "font_stack": Markup(SERIF_STACK if layout.font is PrintFont.SERIF else SANS_STACK),  # noqa: S704 - constants
        "show_sender_line": layout.sender_line,
        "head_contact": _contact_lines(company) if layout.contact else [],
        "position_numbers": layout.position_numbers,
        "delivery_signature": layout.delivery_signature,
        "title": title,
        "number": document.number or "",
        "draft": model.is_draft or model.sample,
        "draft_label": labels["sample"] if model.sample else labels["draft"],
        "void": model.is_void,
        "logo": _logo(model),
        "company": company.name,
        "sender_line": SEPARATOR.join([company.name, *_company_lines(company.address)]),
        "company_lines": _company_lines(company.address),
        "recipient": (
            []
            if recipient is None
            else _recipient_lines(
                recipient,
                company,
                language,
                delivery=document.type is DocumentType.DELIVERY_NOTE,
            )
        ),
        **_meta(model, setting),
        "subject": content.subject,
        "cancels": (
            ""
            if model.cancelled_number is None
            else labels["cancels"].format(number=model.cancelled_number)
        ),
        "intro": intro,
        "intro_paragraphs": paragraphs(intro),
        "labels": labels,
        "show_rate": content.charges_vat,
        "lines": _lines(model, setting),
        "pass_through": any(line.is_pass_through for line in content.lines),
        "not_in_total": (
            "" if all(line.counts for line in content.lines) else labels["not_in_total"]
        ),
        "prices_gross": labels["prices_gross"].format(tax=setting.tax) if gross else "",
        "totals": _totals(model, setting),
        "converted_vat": _converted_vat(model, setting),
        "notices": list(model.view.printed_notices),
        # Themes written before 0.4 print one notice: all of them, one per line.
        "notice": model.view.notice,
        "payment": payment,
        "payment_paragraphs": paragraphs(payment),
        "payee": _payee(model, labels),
        "payee_rows": _payee_rows(model, labels),
        "closing": closing,
        "closing_paragraphs": paragraphs(closing),
        # Own themes may lay out the footer's columns themselves.
        "footer": footer,
        "footer_columns": _footer_columns(footer),
        "footer_boxes": _footer_boxes(footer),
        **_payment_codes(model, title),
        **_delivery(model, setting),
    }


def _delivery(model: PrintModel, setting: _Setting) -> dict[str, object]:
    """Collect what a delivery note prints in place of prices and totals (ADR 0049).

    Its source, its lines with the ordered quantities while anything is still to deliver, and
    what is to follow. Empty for every other document.
    """
    view = model.view
    document = view.document
    if document.type is not DocumentType.DELIVERY_NOTE:
        return {"delivers": "", "delivery_lines": [], "show_ordered": False, "outstanding": []}
    labels = setting.labels
    source = view.source
    delivers = ""
    if source is not None and source.number is not None:
        label = labels[
            "delivers_quote" if source.type is DocumentType.QUOTE else "delivers_invoice"
        ]
        issued = source.content.issue_date
        delivers = label.format(
            number=source.number, date="" if issued is None else day(issued, setting.locale)
        )
    outstanding = view.outstanding
    content = document.content
    printed = [line for line in content.lines if line.is_item]
    positions = {line.id: number for number, line in enumerate(printed, start=1)}
    lines = [
        DeliveryLine(
            kind=line.kind.value,
            position=str(positions[line.id]) if line.is_item else "",
            description=line.description,
            details=line.details,
            quantity=_quantity(line, view.unit_of(line), setting) if line.is_item else "",
            ordered=(
                ""
                if line.ordered is None
                else _amount_of(line.ordered, view.unit_of(line), setting)
            ),
            line_id=str(line.id),
            index=index,
        )
        for index, line in enumerate(content.lines)
    ]
    return {
        "delivers": delivers,
        "delivery_lines": lines,
        "show_ordered": bool(outstanding),
        "outstanding": [
            f"{_amount_of(item.quantity, item.unit, setting)} {item.description}"
            for item in outstanding
        ],
    }


def _reminder_context(printed: ReminderPrint) -> dict[str, object]:
    """Build the invoice's page (head, address, footer, payment codes) with the reminder."""
    model = printed.model
    reminder = printed.reminder
    setting = _setting(model)
    labels = setting.labels
    invoice = model.view.document
    number = invoice.number or ""
    total = reminder.total
    values = reminder_placeholder_values(printed)
    meta = [(labels["reminder_date"], day(reminder.issued_on, setting.locale))]
    if model.recipient is not None:
        meta.append((labels["customer_number"], model.recipient.number))
    meta += [
        (labels["number_invoice"], number),
        (labels["pay_by"], day(reminder.due_date, setting.locale)),
    ]
    rows = [TotalRow(labels["open_amount"], setting.amount(reminder.open_amount.amount))]
    if reminder.fee.amount:
        rows.append(TotalRow(labels["fee"], setting.amount(reminder.fee.amount)))
    rows.append(
        TotalRow(
            f"{labels['total']} {total.currency.value}", setting.amount(total.amount), emphasis=True
        )
    )
    issued_total = model.view.totals.total
    intro = fill_placeholders(printed.text, values)
    return {
        **_context(model),
        "title": REMINDER_TITLES[setting.language][reminder.level],
        "number": "",
        "pending_row": -1,
        "draft": False,
        "meta": meta,
        "intro": intro,
        "intro_paragraphs": paragraphs(intro),
        "reminder_invoice": {
            "number": number,
            "date": day(model.issue_date, setting.locale),
            "due": "" if model.due_date is None else day(model.due_date, setting.locale),
            "total": setting.amount(issued_total.amount),
            "paid": setting.amount(issued_total.amount - reminder.open_amount.amount),
            "open": setting.amount(reminder.open_amount.amount),
        },
        "totals": rows,
    }


PLACEHOLDER = "…"
"""The value of an empty field in the layout preview."""


def _meta(model: PrintModel, setting: _Setting) -> dict[str, object]:
    """List the facts next to the address in the layout's order, then the customer's VAT ID.

    ``pending_row`` is the row of a number not yet given (drafts), -1 when there is none.
    """
    document = model.view.document
    content = document.content
    recipient = model.recipient
    meta: list[tuple[str, str]] = []
    pending_row = -1
    for entry in model.layout.info_block:
        if not entry.shown:
            continue
        if entry.key == InfoRow.NUMBER.value and document.number is None:
            pending_row = len(meta)
        meta.extend(_info_rows(entry, model, setting))
    if (
        {TaxTreatment.REVERSE_CHARGE, TaxTreatment.INTRA_COMMUNITY} & set(content.treatments)
        and recipient is not None
        and recipient.vat_number is not None
    ):
        meta.append((setting.terms.customer_vat_label, str(recipient.vat_number)))
    return {"meta": meta, "pending_row": pending_row}


def _info_rows(entry: InfoEntry, model: PrintModel, setting: _Setting) -> list[tuple[str, str]]:
    """Print one entry of the layout's facts; a field without a value prints nothing."""
    if entry.is_field:
        value = model.view.document.content.field(entry.key)
        label = entry.label or setting.labels[f"field_{entry.key}"]
        if not value and model.placeholders:
            value = PLACEHOLDER
        return [(label, value)] if value else []
    return _ROWS[InfoRow(entry.key)](model, setting)


def _number_row(model: PrintModel, setting: _Setting) -> list[tuple[str, str]]:
    document = model.view.document
    labels = setting.labels
    number_label = {
        DocumentType.INVOICE: labels["number_invoice"],
        DocumentType.QUOTE: labels["number_quote"],
        DocumentType.CANCELLATION: labels["number_cancellation"],
        DocumentType.DELIVERY_NOTE: labels["number_delivery_note"],
    }[document.type]
    return [(number_label, document.number or labels["number_pending"])]


def _customer_number_row(model: PrintModel, setting: _Setting) -> list[tuple[str, str]]:
    recipient = model.recipient
    return [] if recipient is None else [(setting.labels["customer_number"], recipient.number)]


def _date_row(model: PrintModel, setting: _Setting) -> list[tuple[str, str]]:
    return [(setting.labels["date"], day(model.issue_date, setting.locale))]


def _due_row(model: PrintModel, setting: _Setting) -> list[tuple[str, str]]:
    kind = model.view.document.type
    if model.due_date is None or kind in {DocumentType.CANCELLATION, DocumentType.DELIVERY_NOTE}:
        return []
    labels = setting.labels
    due = labels["due_quote"] if kind is DocumentType.QUOTE else labels["due_invoice"]
    return [(due, day(model.due_date, setting.locale))]


def _service_row(model: PrintModel, setting: _Setting) -> list[tuple[str, str]]:
    document = model.view.document
    content = document.content
    service = _service(content.service_from, content.service_to, setting)
    if not service and document.type in {DocumentType.INVOICE, DocumentType.CANCELLATION}:
        # The date of supply is mandatory in DE and AT (§ 14 Abs. 4 Nr. 6 UStG,
        # § 11 Abs. 1 Z 3 lit. d UStG AT); without a period the supply took place on
        # the date of the invoice, which a cancellation repeats.
        supplied = model.cancelled_issue_date or model.issue_date
        service = [(setting.labels["service_date"], day(supplied, setting.locale))]
    return service


def _reference_row(model: PrintModel, setting: _Setting) -> list[tuple[str, str]]:
    reference = model.view.document.content.reference
    return [(setting.labels["reference"], reference)] if reference else []


_ROWS: dict[InfoRow, Callable[[PrintModel, _Setting], list[tuple[str, str]]]] = {
    InfoRow.NUMBER: _number_row,
    InfoRow.CUSTOMER_NUMBER: _customer_number_row,
    InfoRow.DATE: _date_row,
    InfoRow.DUE_DATE: _due_row,
    InfoRow.SERVICE_DATE: _service_row,
    InfoRow.REFERENCE: _reference_row,
}


def _service(start: date | None, end: date | None, setting: _Setting) -> list[tuple[str, str]]:
    labels = setting.labels
    if start is not None and end is not None:
        period = f"{day(start, setting.locale)}{EN_DASH}{day(end, setting.locale)}"
        return [(labels["service_period"], period)]
    single = start or end
    return [] if single is None else [(labels["service_date"], day(single, setting.locale))]


def _positions(content: DraftContent) -> dict[UUID, int]:
    """Give each printed position its number; pass-through lines have their own block."""
    printed = [line for line in content.lines if line.is_item and not line.is_pass_through]
    return {line.id: number for number, line in enumerate(printed, start=1)}


def _tag(
    line: DocumentLine, positions: Mapping[UUID, int], model: PrintModel, setting: _Setting
) -> str:
    """Name what an optional or alternative position is; the others have no tag."""
    labels = setting.labels
    if line.alternative_to is None:
        return "" if line.counts else labels["optional"]
    replaced = positions.get(line.alternative_to)
    if replaced is None or not model.layout.position_numbers:
        # Without its printed number the reader could not find the position.
        return labels["alternative"]
    return labels["alternative_to"].format(position=replaced)


def _line_amount(line: DocumentLine, amount: Decimal, setting: _Setting) -> str:
    """Format the amount, in brackets when the position stays out of the total (ADR 0045)."""
    printed = setting.amount(amount)
    return printed if line.counts else f"({printed})"


def _lines(model: PrintModel, setting: _Setting) -> list[PrintLine]:
    """List the positions; pass-through lines are printed in their own block (ADR 0039)."""
    content = model.view.document.content
    amounts = {line.line_id: line for line in model.view.totals.lines}
    positions = _positions(content)
    lines: list[PrintLine] = []
    for index, line in enumerate(content.lines):
        if line.kind is LineKind.TEXT:
            lines.append(
                PrintLine(
                    "text", "", line.description, line.details, "", "", "", "", str(line.id), index
                )
            )
            continue
        if line.is_pass_through:
            continue
        calculated = amounts[line.id]
        details = [line.details] if line.details else []
        if line.discount_percent:
            discount = percent(line.discount_percent, setting.locale)
            details.append(setting.labels["discount_line"].format(percent=discount))
        lines.append(
            PrintLine(
                kind="item",
                position=str(positions[line.id]),
                description=line.description,
                details="\n".join(details),
                quantity=_quantity(line, model.view.unit_of(line), setting),
                price=unit_price(line.unit_price, setting.locale),
                rate=(percent(calculated.tax_rate, setting.locale) if content.charges_vat else ""),
                amount=_line_amount(line, calculated.amount.amount, setting),
                line_id=str(line.id),
                index=index,
                in_total=line.counts,
                tag=_tag(line, positions, model, setting),
            ),
        )
    return lines


def _quantity(line: DocumentLine, unit: LineUnit | None, setting: _Setting) -> str:
    return _amount_of(line.quantity, unit, setting)


def _amount_of(quantity: Decimal, unit: LineUnit | None, setting: _Setting) -> str:
    """Write a quantity with its unit."""
    printed = number(quantity, setting.locale)
    return printed if unit is None else f"{printed}{NO_BREAK_SPACE}{unit.label}"


def _pass_through(model: PrintModel, setting: _Setting) -> list[TotalRow]:
    """Build the block of pass-through lines: a title, each with its amount, then their sum.

    The sum appears only for several lines (ADR 0039).

    In CH and LI such amounts stay outside the taxable amount only when shown separately
    (Art. 24 Abs. 6 lit. b MWSTG), so they never mix with the positions.
    """
    content = model.view.document.content
    amounts = {line.line_id: line.amount for line in model.view.totals.lines}
    positions = _positions(content)
    rows: list[TotalRow] = []
    for index, line in enumerate(content.lines):
        if not line.is_pass_through:
            continue
        label = line.description
        if line.quantity != 1 or line.discount_percent:
            price = unit_price(line.unit_price, setting.locale)
            quantity = _quantity(line, model.view.unit_of(line), setting)
            label += f" ({quantity}{NO_BREAK_SPACE}{TIMES} {price}"
            if line.discount_percent:
                discount = percent(line.discount_percent, setting.locale)
                label += ", " + setting.labels["discount_line"].format(percent=discount)
            label += ")"
        tag = _tag(line, positions, model, setting)
        if tag:
            label += f"{EN_DASH}{tag}"
        rows.append(
            TotalRow(
                label,
                _line_amount(line, amounts[line.id].amount, setting),
                kind="pass_through",
                index=index,
            )
        )
    if sum(line.is_pass_through and line.counts for line in content.lines) > 1:
        total = model.view.totals.pass_through.amount
        rows.append(TotalRow(setting.labels["pass_through_total"], setting.amount(total)))
    if rows:
        rows.insert(0, TotalRow(setting.labels["pass_through"], "", kind="pass_through_title"))
    return rows


def _totals(model: PrintModel, setting: _Setting) -> list[TotalRow]:
    content = model.view.document.content
    totals = model.view.totals
    labels = setting.labels
    rows: list[TotalRow] = []
    if totals.discount.amount:
        rows.append(TotalRow(labels["subtotal"], setting.amount(totals.subtotal.amount)))
        label = labels["discount"]
        if content.discount.kind is DiscountKind.PERCENT:
            label += " " + percent(content.discount.value, setting.locale)
        rows.append(TotalRow(label, setting.amount(-totals.discount.amount)))
    if content.charges_vat:
        gross = content.price_mode is PriceMode.GROSS
        if not gross:
            rows.append(TotalRow(labels["net"], setting.amount(totals.net.amount)))
        key = "tax_included" if gross else "tax_on"
        rows.extend(
            TotalRow(
                labels[key].format(
                    tax=setting.tax,
                    rate=percent(group.rate, setting.locale),
                    base=setting.amount(group.net.amount),
                ),
                setting.amount(group.tax.amount),
            )
            for group in totals.groups
            if group.rate
        )
    rows.extend(_pass_through(model, setting))
    if totals.rounding.amount:
        rows.append(TotalRow(labels["rounding"], setting.amount(totals.rounding.amount)))
    total_label = f"{labels['total']} {totals.currency.value}"
    rows.append(TotalRow(total_label, setting.amount(totals.total.amount), emphasis=True))
    return rows


_SOURCE_LABELS = {
    RateSource.MONTHLY: "rate_monthly",
    RateSource.DAILY: "rate_daily",
    RateSource.ECB: "rate_ecb",
    RateSource.GROUP: "rate_group",
}


def _converted_vat(model: PrintModel, setting: _Setting) -> str:
    """Word the VAT in the currency of the VAT return and its rate (ADR 0048)."""
    converted = model.view.converted_vat
    if converted is None:
        return ""
    labels = setting.labels
    home = converted.total.currency
    foreign = model.view.document.content.currency
    conversion = converted.conversion
    amounts = [
        labels["converted_tax"].format(
            tax=setting.tax,
            rate=percent(group.rate, setting.locale),
            currency=home.value,
            amount=money(tax.amount, setting.locale, home.minor_units),
        )
        for group, tax in converted.groups
    ]
    rate = number(conversion.rate, setting.locale)
    one, other = (
        (foreign, home) if converted.quote is RateQuote.HOME_PER_FOREIGN else (home, foreign)
    )
    quote = NO_BREAK_SPACE.join(("1", one.value, "=", rate, other.value))
    when = conversion.rate_date
    source = labels[_SOURCE_LABELS[conversion.source]].format(
        month=f"{when.month:02d}/{when.year}", date=day(when, setting.locale)
    )
    return " · ".join([*amounts, labels["conversion"].format(quote=quote, source=source)])


def placeholder_values(model: PrintModel) -> dict[Placeholder, str]:
    """Fill the placeholders of texts and mails as the document prints them."""
    return _placeholder_values(model, _setting(model))


def reminder_placeholder_values(printed: ReminderPrint) -> dict[Placeholder, str]:
    """Like the invoice's, with the new deadline and the amount the reminder asks for."""
    setting = _setting(printed.model)
    return {
        **_placeholder_values(printed.model, setting),
        Placeholder.DUE_DATE: day(printed.reminder.due_date, setting.locale),
        Placeholder.AMOUNT: setting.amount(printed.reminder.total.amount),
    }


def _placeholder_values(model: PrintModel, setting: _Setting) -> dict[Placeholder, str]:
    document = model.view.document
    recipient = model.recipient
    total = model.view.totals.total
    account = model.bank_account
    return {
        Placeholder.NUMBER: document.number or f"({setting.labels['number_pending']})",
        Placeholder.DATE: day(model.issue_date, setting.locale),
        Placeholder.DUE_DATE: "" if model.due_date is None else day(model.due_date, setting.locale),
        Placeholder.CUSTOMER: "" if recipient is None else recipient.display_name,
        Placeholder.AMOUNT: setting.amount(total.amount),
        Placeholder.CURRENCY: total.currency.value,
        Placeholder.COMPANY: model.company.name,
        Placeholder.ACCOUNT_HOLDER: "" if account is None else account.holder,
        Placeholder.ACCOUNT_HOLDER_ADDRESS: _holder_address(model, setting.language),
    }


def _holder_address(model: PrintModel, language: Language) -> str:
    """Put the address of the paid account's holder on one line, as texts quote it."""
    account = model.bank_account
    if account is None:
        return ""
    company = model.company.address
    address = account.creditor_address(company)
    lines = _company_lines(address)
    if address.country.value != company.country.value:
        lines.append(country_name(address.country.value, language))
    return ", ".join(lines)


def _accent(model: PrintModel) -> str:
    """Return the accent: the company colour in the modern template, ink in the others."""
    if model.layout.template is PrintTemplate.MODERN:
        # The app's primary colour (frontend/src/styles, --primary), a little darker for paper.
        return f"oklch(0.46 0.12 {model.company.accent_hue})"
    return "#1d2230"


def _contact_lines(company: Company) -> list[str]:
    email = "" if company.email is None else str(company.email)
    return [line for line in (company.phone, email, company.website) if line]


def _logo(model: PrintModel) -> str:
    if model.logo is None:
        return ""
    encoded = base64.b64encode(model.logo.content).decode()
    return f"data:{model.logo.media_type};base64,{encoded}"


def _street(address: Address) -> str:
    return " ".join(part for part in (address.street, address.house_number) if part)


def _company_lines(address: Address) -> list[str]:
    """List the sender's postal lines; its own country is not printed."""
    lines = [_street(address), address.supplement, f"{address.postal_code} {address.city}"]
    return [line for line in lines if line]


def _recipient_lines(
    customer: Customer, company: Company, language: Language, *, delivery: bool = False
) -> list[str]:
    """Write the address window; a delivery note goes to the delivery address, if any."""
    address = (
        customer.delivery_address
        if delivery and customer.delivery_address is not None
        else customer.address
    )
    attention = (
        f"{LABELS[language]['attention']} {customer.contact_person}"
        if customer.contact_person
        else ""
    )
    lines = [customer.display_name, customer.department, attention]
    lines += [_street(address), address.supplement, f"{address.postal_code} {address.city}"]
    if address.country.value != company.address.country.value:
        lines.append(country_name(address.country.value, language))
    return [line for line in lines if line]


def _footer(model: PrintModel, language: Language) -> list[tuple[str, list[str]]]:
    """Columns of the footer as (kind, lines); empty columns are left out."""
    company = model.company
    labels = LABELS[language]
    columns: list[tuple[str, list[str]]] = [
        ("company", [company.name, *_company_lines(company.address)]),
    ]
    columns.append(("contact", _contact_lines(company)))
    columns.extend(("bank", lines) for lines in _bank_columns(model, labels))
    legal: list[str] = []
    if company.vat_number is not None:
        label = profile_of(company.country).terms[language].vat_number_label
        legal.append(f"{label} {company.vat_number}")
    if company.tax_number:
        legal.append(f"{labels['tax_number']} {company.tax_number}")
    legal += _register_lines(company.commercial_register, labels["register"])
    columns.append(("legal", legal))
    return [(kind, lines) for kind, lines in columns if lines]


def _register_lines(register: str, label: str) -> list[str]:
    """Split the register entry into footer lines, one per comma-separated part.

    Footer lines do not wrap, and entries such as "Handelsregister des Kantons
    Zürich, CHE-123.456.789" are long. The label goes in front unless the entry
    already names its register.
    """
    parts = [part.strip() for part in register.split(",") if part.strip()]
    if not parts:
        return []
    named = any(
        register_label.casefold() in register.casefold()
        for register_label in {LABELS[language]["register"] for language in Language}
    )
    return parts if named else [f"{label} {parts[0]}", *parts[1:]]


def _payee_rows(model: PrintModel, labels: dict[str, str]) -> list[tuple[str, str]]:
    """List the third party that collects the payment, its IBAN and BIC; [] for own accounts."""
    account = model.bank_account
    if account is None or not account.third_party:
        return []
    rows = [(labels["payee"], account.holder), ("IBAN", account.iban.formatted())]
    if account.bic is not None:
        rows.append(("BIC", account.bic.value))
    return rows


def _payee(model: PrintModel, labels: dict[str, str]) -> str:
    """Put the payee on one line, for themes written before the table (ADR 0037)."""
    rows = _payee_rows(model, labels)
    if not rows:
        return ""
    (_, holder), *details = rows
    return SEPARATOR.join([f"{labels['pay_to']} {holder}", *(f"{k} {v}" for k, v in details)])


def _bank_columns(model: PrintModel, labels: dict[str, str]) -> list[list[str]]:
    """List the bank details as one footer column, short enough for the bottom margin.

    Accounts of one bank share the bank's name, the holder and the BIC; several
    banks are listed one after the other, each in two to four lines.
    """
    company = model.company
    accounts = list(
        accounts_in_footer(model.layout.footer_accounts, model.bank_account, model.accounts)
    )
    if not accounts:
        return []
    banks: dict[tuple[str, str], list[BankAccount]] = {}
    for account in accounts:
        banks.setdefault((_name_key(account.bank_name), _name_key(account.holder)), []).append(
            account
        )
    holders = {key[1] for key in banks}
    # A sole proprietor's account is in their own name, not the trade name.
    holder = accounts[0].holder
    holder_line = (
        []
        if len(holders) > 1 or _same_name(holder, company.name)
        else [f"{labels['holder']} {holder}"]
    )
    if len(accounts) == 1:
        [account] = accounts
        return [
            [
                f"{labels['bank']} {account.currency.value}",
                account.bank_name,
                *holder_line,
                f"IBAN {account.iban.formatted()}",
                *([] if account.bic is None else [f"BIC {account.bic.value}"]),
            ]
        ]
    lines = [labels["bank"], *holder_line]
    for group in banks.values():
        bics = {None if account.bic is None else account.bic.value for account in group}
        shared_bic = bics.pop() if len(bics) == 1 else None
        first = group[0]
        names = [first.bank_name]
        if len(holders) > 1 and not _same_name(first.holder, company.name):
            names.append(first.holder)
        if shared_bic is not None:
            names.append(f"BIC {shared_bic}")
        lines.append(SEPARATOR.join(names))
        lines += [
            f"{account.currency.value} {account.iban.formatted()}"
            + ("" if shared_bic is not None or account.bic is None else f" · {account.bic.value}")
            for account in group
        ]
    return [lines]


def _name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def _same_name(first: str, second: str) -> bool:
    """Compare names regardless of case and spacing ("MUSTER  GmbH" is "Muster GmbH")."""
    return _name_key(first) == _name_key(second)


FOOTER_BOXES = ("bottom-left", "bottom-center", "bottom-right")


def css_string(text: str) -> str:
    """Escape text for a double-quoted CSS string inside a <style> element."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    # Every CSS line break (LF, CR, FF) as an escape: a raw one would end the string.
    replacements = (("\n", "A"), ("\r", "D"), ("\f", "C"), ("<", "3C"), (">", "3E"), ("&", "26"))
    for character, code in replacements:
        escaped = escaped.replace(character, f"\\{code} ")
    return escaped


def _footer_columns(columns: list[tuple[str, list[str]]]) -> list[list[str]]:
    """Spread the footer columns over the three bottom margin boxes of the page.

    The screen shows the same three columns, so the preview matches the PDF.
    """
    texts = [lines for _kind, lines in columns]
    # More columns than boxes: company and contact share the left box, then the next.
    while len(texts) > len(FOOTER_BOXES):
        texts = [texts[0] + texts[1], *texts[2:]]
    # Empty boxes still carry the separator line across the page.
    return texts + [[] for _ in range(len(FOOTER_BOXES) - len(texts))]


def _footer_boxes(columns: list[tuple[str, list[str]]]) -> list[tuple[str, Markup]]:
    """Write the text of each bottom margin box as a CSS string."""
    return [
        (box, Markup(css_string("\n".join(lines))))  # noqa: S704 - escaped for CSS above
        for box, lines in zip(FOOTER_BOXES, _footer_columns(columns), strict=True)
    ]


def _payment_codes(model: PrintModel, title: str) -> dict[str, object]:
    """QR-bill (CH/LI) and EPC QR code (DE/AT, CH/LI to the EEA); drafts show where they will be."""
    number = model.view.document.number
    remittance = title if number is None else f"{title} {number}"
    return {
        "qr_bill": _markup(swiss_qr_bill(model, remittance)),
        "qr_bill_pending": model.is_draft and qr_bill_account(model) is not None,
        "epc_qr": _markup(epc_qr(model, remittance)),
        "epc_pending": model.is_draft and epc_account(model) is not None,
    }


def _markup(svg: str | None) -> Markup | None:
    """SVG from the payment code libraries, which escape the data they draw."""
    return None if svg is None else Markup(svg)  # noqa: S704 - generated, escaped SVG
