"""VAT of an invoice in a foreign currency, converted to the currency of the VAT return (ADR 0048).

An invoice may be written in any currency, the VAT return is in the country's own. Austria
asks the invoice to state its VAT in euros as well (§ 11 Abs. 1 Z 3 lit. f UStG 1994); the
EU directive asks it of every member state (Art. 230 MwStSystRL), so German invoices state it
too. Switzerland and Liechtenstein convert for the return only (Art. 45 MWSTV, Art. 46 MWSTV
FL): their invoices may state it. Rhinvoice fetches no rates: the user enters the one of the
books, with its source and date.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from rhinvoice.domain.shared.errors import ValidationError
from rhinvoice.domain.shared.money import Money

if TYPE_CHECKING:
    from datetime import date

    from rhinvoice.domain.shared.money import Currency

MAX_RATE = Decimal(1_000_000)
RATE_PLACES = 6
"""Official rates have 4 (BMF, ECB) or 5 (ESTV) decimals; 6 leave room for any bank's."""


class RateSource(StrEnum):
    """Where the rate comes from; each country allows some (see :class:`ConversionRules`)."""

    MONTHLY = "monthly"
    """The official monthly average: BMF (DE, AT), ESTV (CH), Steuerverwaltung (LI)."""
    DAILY = "daily"
    """A daily selling rate: of a bank (DE with the tax office's consent, AT), or the
    ESTV's or the Steuerverwaltung's daily rate (CH, LI)."""
    ECB = "ecb"
    """The latest rate of the European Central Bank (AT, § 20 Abs. 6 UStG 1994)."""
    GROUP = "group"
    """The rate of a group of companies (CH, LI, Art. 45 Abs. 4 MWSTV)."""


class RateQuote(StrEnum):
    """How the rates of a country are written, so that the user types them as published."""

    HOME_PER_FOREIGN = "home_per_foreign"
    """1 USD = 0.88 CHF, as the ESTV publishes them."""
    FOREIGN_PER_HOME = "foreign_per_home"
    """1 EUR = 1.0830 USD, as the BMF and the ECB publish them."""


@dataclass(frozen=True, slots=True)
class ConversionRules:
    """A country's rules for converting the VAT of a foreign-currency invoice."""

    required: bool
    """Whether an invoice with VAT in a foreign currency must state it in the home currency."""
    sources: tuple[RateSource, ...]
    """The rate sources the law allows, the usual one first."""
    quote: RateQuote


@dataclass(frozen=True, slots=True)
class VatConversion:
    """The rate an invoice converts its VAT with, as the user entered it."""

    rate: Decimal
    """In the country's :class:`RateQuote`."""
    source: RateSource
    rate_date: date
    """The day of the rate; the first of the month for a monthly average."""

    def __post_init__(self) -> None:
        if not self.rate.is_finite() or not Decimal(0) < self.rate <= MAX_RATE:
            raise ValidationError(
                "vat_conversion.rate", "the rate must be positive", code="vat_rate_invalid"
            )
        if self.rate != self.rate.quantize(Decimal(1).scaleb(-RATE_PLACES)):
            raise ValidationError(
                "vat_conversion.rate",
                f"the rate has at most {RATE_PLACES} decimals",
                code="vat_rate_invalid",
            )
        if self.source is RateSource.MONTHLY and self.rate_date.day != 1:
            object.__setattr__(self, "rate_date", self.rate_date.replace(day=1))

    def check(self, rules: ConversionRules) -> None:
        """Refuse a source the country does not allow."""
        if self.source not in rules.sources:
            raise ValidationError(
                "vat_conversion.source",
                f"the source {self.source} is not allowed in this country",
                code="vat_rate_source",
            )

    def convert(self, amount: Money, home: Currency, quote: RateQuote) -> Money:
        """Return ``amount`` in ``home``, rounded to its minor unit."""
        if quote is RateQuote.HOME_PER_FOREIGN:
            converted = amount.amount * self.rate
        else:
            converted = amount.amount / self.rate
        return Money(converted, home).round_to_minor()
