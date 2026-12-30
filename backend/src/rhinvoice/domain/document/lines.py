"""Document lines and discounts."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from rhinvoice.domain.shared.errors import ValidationError
from rhinvoice.domain.shared.text import clean_multiline, clean_text
from rhinvoice.domain.tax.category import TaxCategory
from rhinvoice.domain.tax.supply import Supply
from rhinvoice.domain.tax.tax_rate import check_rate_choice

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from uuid import UUID

    from rhinvoice.domain.catalog.unit import LineUnit

MAX_DESCRIPTION = 500
MAX_DETAILS = 4000
MAX_QUANTITY = Decimal(999999999)
MAX_UNIT_PRICE = Decimal("99999999.9999")
QUANTITY_STEP = Decimal("0.0001")
PRICE_STEP = Decimal("0.0001")
PERCENT_STEP = Decimal("0.01")
HUNDRED = Decimal(100)


class LineKind(StrEnum):
    ITEM = "item"
    TEXT = "text"
    """A heading or free text without amount."""


class InTotal(StrEnum):
    """Whether a position of a quote counts into its total (ADR 0045)."""

    YES = "yes"
    OPTIONAL = "optional"
    """Offered on top; the customer may order it."""
    ALTERNATIVE = "alternative"
    """Offered instead of another position (``alternative_to``)."""


class PriceMode(StrEnum):
    NET = "net"
    """Unit prices exclude VAT (B2B)."""
    GROSS = "gross"
    """Unit prices include VAT (B2C)."""


def _precise(value: Decimal, step: Decimal, field_name: str, label: str) -> None:
    if value != value.quantize(step):
        raise ValidationError(field_name, f"{label} has too many decimal places")


@dataclass(frozen=True, slots=True)
class DocumentLine:
    id: UUID
    kind: LineKind
    description: str
    details: str = ""
    quantity: Decimal = Decimal(1)
    unit_id: UUID | None = None
    """The company's unit of a position (ADR 0046); None for text lines and positions without."""
    unit: LineUnit | None = None
    """The unit frozen when the document is issued (None while it is a draft: the current one)."""
    unit_price: Decimal = Decimal(0)
    discount_percent: Decimal = Decimal(0)
    tax_category: TaxCategory = TaxCategory.STANDARD
    """The kind of the line's tax: the category of its rate, or pass-through (ADR 0044)."""
    supply: Supply = Supply.SERVICE
    article_id: UUID | None = None
    tax_rate: Decimal | None = field(default=None)
    """VAT rate frozen when the document is issued (None while it is a draft)."""
    tax_rate_id: UUID | None = None
    """The company's rate of a position; None for text lines and pass-through items (and
    lines of recurring plans saved before the company had its rates, see check_rate_choice)."""
    in_total: InTotal = InTotal.YES
    """Optional and alternative positions of quotes stay out of every total (ADR 0045)."""
    alternative_to: UUID | None = None
    """The position of the same quote an alternative replaces; None for all other lines."""
    delivers: UUID | None = None
    """The position of the source a position of a delivery note delivers (ADR 0049).

    The source is issued, so its positions keep their ids. None for every other line, and for
    positions added to a delivery note in the editor.
    """
    ordered: Decimal | None = None
    """The quantity of that position in the source; set exactly with ``delivers``."""

    def __post_init__(self) -> None:
        required = self.kind is LineKind.ITEM
        object.__setattr__(
            self,
            "description",
            clean_text(
                self.description, "description", max_length=MAX_DESCRIPTION, required=required
            ),
        )
        object.__setattr__(
            self, "details", clean_multiline(self.details, "details", max_length=MAX_DETAILS)
        )
        if (self.in_total is InTotal.ALTERNATIVE) is not (self.alternative_to is not None):
            raise ValidationError(
                "alternative_to",
                "an alternative names the position it replaces, no other line does",
                code="alternative_target_missing",
            )
        self._check_delivery()
        if self.kind is LineKind.TEXT:
            if not (self.description or self.details):
                raise ValidationError("description", "a text line needs a text")
            if self.tax_rate_id is not None:
                raise ValidationError("tax_rate_id", "a text line has no tax rate")
            if self.unit_id is not None:
                raise ValidationError("unit_id", "a text line has no unit")
            if self.in_total is not InTotal.YES:
                raise ValidationError(
                    "in_total", "a text line has no amount to leave out", code="text_line_in_total"
                )
            return
        if abs(self.quantity) > MAX_QUANTITY:
            raise ValidationError("quantity", "quantity is too large")
        _precise(self.quantity, QUANTITY_STEP, "quantity", "quantity")
        if self.unit_price < 0 or self.unit_price > MAX_UNIT_PRICE:
            raise ValidationError(
                "unit_price", f"unit price must be between 0 and {MAX_UNIT_PRICE}"
            )
        _precise(self.unit_price, PRICE_STEP, "unit_price", "unit price")
        if not Decimal(0) <= self.discount_percent <= HUNDRED:
            raise ValidationError("discount_percent", "discount must be between 0 and 100 percent")
        _precise(self.discount_percent, PERCENT_STEP, "discount_percent", "discount")
        check_rate_choice(self.tax_category, self.tax_rate_id)

    def _check_delivery(self) -> None:
        """Check that a delivered position names its source position and quantity, or neither."""
        if (self.delivers is None) is not (self.ordered is None):
            raise ValidationError(
                "delivers", "a delivered position names its source position and its quantity"
            )
        if self.kind is LineKind.TEXT and self.delivers is not None:
            raise ValidationError("delivers", "a text line delivers nothing")

    @property
    def is_item(self) -> bool:
        return self.kind is LineKind.ITEM

    @property
    def is_pass_through(self) -> bool:
        """A position paid in the customer's name and for the customer's account (ADR 0039)."""
        return self.is_item and self.tax_category is TaxCategory.PASS_THROUGH

    @property
    def counts(self) -> bool:
        """Whether the line belongs to the total: all but optional and alternative positions."""
        return self.in_total is InTotal.YES

    def raw_amount(self) -> Decimal:
        """Quantity x unit price minus line discount, unrounded."""
        return self.quantity * self.unit_price * (HUNDRED - self.discount_percent) / HUNDRED


def check_alternatives(lines: Sequence[DocumentLine]) -> None:
    """Every alternative replaces a position in the total of the same document."""
    counted = {line.id for line in lines if line.is_item and line.counts}
    for index, line in enumerate(lines):
        if line.alternative_to is not None and line.alternative_to not in counted:
            raise ValidationError(
                f"lines.{index}.alternative_to",
                "an alternative replaces a position in the total of the same document",
                code="alternative_target_invalid",
            )


def require_counted(lines: Iterable[DocumentLine]) -> None:
    """Refuse optional and alternative positions: only quotes offer them (ADR 0045)."""
    for index, line in enumerate(lines):
        if not line.counts:
            raise ValidationError(
                f"lines.{index}.in_total",
                "only quotes have optional and alternative positions",
                code="in_total_quotes_only",
            )


def require_undelivered(lines: Iterable[DocumentLine]) -> None:
    """Refuse positions that deliver one of a source: only delivery notes have them (ADR 0049)."""
    for index, line in enumerate(lines):
        if line.delivers is not None:
            raise ValidationError(
                f"lines.{index}.delivers",
                "only delivery notes deliver the positions of a document",
                code="delivers_delivery_notes_only",
            )


class DiscountKind(StrEnum):
    PERCENT = "percent"
    AMOUNT = "amount"


@dataclass(frozen=True, slots=True)
class Discount:
    kind: DiscountKind
    value: Decimal

    def __post_init__(self) -> None:
        if self.value < 0:
            raise ValidationError("discount", "discount must not be negative")
        if self.kind is DiscountKind.PERCENT:
            if self.value > HUNDRED:
                raise ValidationError("discount", "discount must be between 0 and 100 percent")
            _precise(self.value, PERCENT_STEP, "discount", "discount")
        else:
            _precise(self.value, PERCENT_STEP, "discount", "discount")

    @classmethod
    def none(cls) -> Discount:
        return cls(DiscountKind.PERCENT, Decimal(0))

    @property
    def is_zero(self) -> bool:
        return self.value == 0
