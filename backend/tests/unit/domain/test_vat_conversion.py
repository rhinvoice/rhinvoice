"""VAT of a foreign-currency invoice in the currency of the VAT return (ADR 0048)."""

from datetime import date
from decimal import Decimal

import pytest

from rhinvoice.domain.country.registry import profile_of
from rhinvoice.domain.shared.country import Country
from rhinvoice.domain.shared.errors import ValidationError
from rhinvoice.domain.shared.money import Currency, Money
from rhinvoice.domain.tax.conversion import RateQuote, RateSource, VatConversion
from tests.helpers import raises_exactly

USD = Currency("USD")
JULY = date(2026, 7, 15)


def test_a_monthly_rate_is_the_months() -> None:
    monthly = VatConversion(Decimal("1.083"), RateSource.MONTHLY, JULY)
    assert monthly.rate_date == date(2026, 7, 1)
    second = VatConversion(Decimal("1.083"), RateSource.MONTHLY, date(2026, 7, 2))
    assert second.rate_date == date(2026, 7, 1)
    # The limits are inclusive.
    assert VatConversion(Decimal(1_000_000), RateSource.DAILY, JULY).rate == Decimal(1_000_000)
    assert VatConversion(Decimal("0.000001"), RateSource.DAILY, JULY).rate == Decimal("0.000001")
    assert VatConversion(Decimal("1.083"), RateSource.DAILY, JULY).rate_date == JULY


@pytest.mark.parametrize(
    ("rate", "message"),
    [
        ("0", "the rate must be positive"),
        ("-1.2", "the rate must be positive"),
        ("1000000.1", "the rate must be positive"),
        ("Infinity", "the rate must be positive"),
        ("1.0000001", "the rate has at most 6 decimals"),
    ],
)
def test_rates_are_checked(rate: str, message: str) -> None:
    with raises_exactly(ValidationError, message) as caught:
        VatConversion(Decimal(rate), RateSource.DAILY, JULY)
    assert (caught.value.field, caught.value.code) == ("vat_conversion.rate", "vat_rate_invalid")


def test_rates_convert_in_the_direction_the_country_publishes() -> None:
    # 1 EUR = 1.083 USD (BMF); 1 USD = 0.88 CHF (ESTV).
    tax = Money(Decimal("190.00"), USD)
    to_euro = VatConversion(Decimal("1.083"), RateSource.MONTHLY, JULY)
    assert to_euro.convert(tax, Currency.EUR, RateQuote.FOREIGN_PER_HOME) == Money(
        Decimal("175.44"), Currency.EUR
    )
    to_francs = VatConversion(Decimal("0.88"), RateSource.MONTHLY, JULY)
    assert to_francs.convert(tax, Currency.CHF, RateQuote.HOME_PER_FOREIGN) == Money(
        Decimal("167.20"), Currency.CHF
    )


@pytest.mark.parametrize(
    ("country", "required", "allowed", "refused"),
    [
        (Country.DE, True, RateSource.DAILY, RateSource.ECB),
        (Country.AT, True, RateSource.ECB, RateSource.GROUP),
        (Country.CH, False, RateSource.GROUP, RateSource.ECB),
        (Country.LI, False, RateSource.GROUP, RateSource.ECB),
    ],
)
def test_each_country_allows_its_sources(
    country: Country, required: bool, allowed: RateSource, refused: RateSource
) -> None:
    rules = profile_of(country).vat_conversion
    assert rules.required is required
    assert rules.sources[0] is RateSource.MONTHLY
    VatConversion(Decimal(1), allowed, JULY).check(rules)
    with raises_exactly(
        ValidationError, f"the source {refused} is not allowed in this country"
    ) as caught:
        VatConversion(Decimal(1), refused, JULY).check(rules)
    assert (caught.value.field, caught.value.code) == ("vat_conversion.source", "vat_rate_source")
