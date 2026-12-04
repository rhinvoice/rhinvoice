"""The currencies an installation offers for documents, prices and accounts (ADR 0048)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from rhinvoice.domain.shared.errors import ValidationError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from rhinvoice.domain.shared.money import Currency


@dataclass(frozen=True, slots=True)
class ListedCurrency:
    currency: Currency
    hidden: bool = False
    """Not offered for new documents, prices or accounts; records that have it keep it."""


def chosen_currency(
    listed: Sequence[ListedCurrency],
    currency: Currency,
    *,
    field: str = "currency",
    kept: Currency | None = None,
) -> Currency:
    """Check a currency chosen for a record: one the installation offers.

    A hidden currency stays where it was chosen before (``kept``) but is not chosen anew.
    """
    entry = next((entry for entry in listed if entry.currency == currency), None)
    if entry is None:
        raise ValidationError(
            field, f"{currency} is not among the currencies offered", code="currency_not_offered"
        )
    if entry.hidden and currency != kept:
        raise ValidationError(field, f"{currency} is hidden", code="currency_hidden")
    return currency
