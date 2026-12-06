"""Use cases for the currencies the installation offers (ADR 0048).

Every installation starts with CHF and EUR (migration 0031); users add more from the ISO 4217
list, sort them and remove them. The company, bank accounts, customers, prices, documents,
reminders and recurring plans refer to a currency: one in use is hidden instead of deleted,
and comes back when it is added again. The company's own currency always stays.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from rhinvoice.application.catalog.units import Removal
from rhinvoice.application.errors import ConflictError, NotFoundError
from rhinvoice.domain.company.currency_list import ListedCurrency, chosen_currency
from rhinvoice.domain.shared.errors import ValidationError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from rhinvoice.application.uow import UnitOfWork, UnitOfWorkFactory
    from rhinvoice.domain.shared.money import Currency

MAX_CURRENCIES = 50


@dataclass(frozen=True, slots=True)
class CurrencyView:
    currency: Currency
    hidden: bool
    in_use: bool
    """Something refers to it: removing hides it."""
    company_currency: bool
    """The company's own currency: it cannot be removed."""


@dataclass(frozen=True, slots=True)
class CurrencyHandlers:
    uow: UnitOfWorkFactory

    def currencies(self) -> list[CurrencyView]:
        """Every currency, hidden ones too, in their order."""
        with self.uow() as uow:
            return _views(uow, uow.currencies.list())

    def add(self, currencies: Sequence[Currency]) -> list[CurrencyView]:
        """Offer ``currencies`` at the end of the list; hidden ones come back, offered ones stay."""
        with self.uow() as uow:
            listed = uow.currencies.list(for_update=True)
            known = {entry.currency: entry for entry in listed}
            adding = [currency for currency in dict.fromkeys(currencies) if currency not in known]
            if len(listed) + len(adding) > MAX_CURRENCIES:
                raise ConflictError(
                    f"at most {MAX_CURRENCIES} currencies", code="too_many_currencies"
                )
            showing = [
                known[currency]
                for currency in dict.fromkeys(currencies)
                if currency in known and known[currency].hidden
            ]
            for entry in showing:
                uow.currencies.update(replace(entry, hidden=False))
            if showing:
                moved = {entry.currency for entry in showing}
                uow.currencies.reorder(
                    [
                        *(entry.currency for entry in listed if not entry.hidden),
                        *(entry.currency for entry in showing),
                        *(
                            entry.currency
                            for entry in listed
                            if entry.hidden and entry.currency not in moved
                        ),
                    ]
                )
            for currency in adding:
                uow.currencies.add(currency)
            views = _views(uow, uow.currencies.list())
            uow.commit()
        return views

    def remove(self, currency: Currency) -> Removal:
        """Delete a currency nothing uses, else hide it; the company's currency stays."""
        with self.uow() as uow:
            listed = uow.currencies.list(for_update=True)
            entry = _require(listed, currency)
            if currency == _company_currency(uow):
                raise ConflictError(
                    "the company's currency cannot be removed", code="currency_of_company"
                )
            # A price or a document saved meanwhile keeps the currency from going, too.
            if currency in uow.currencies.used() or not uow.currencies.delete(currency):
                uow.currencies.update(replace(entry, hidden=True))
                removal = Removal.HIDDEN
            else:
                removal = Removal.DELETED
            uow.commit()
        return removal

    def reorder(self, currencies: Sequence[Currency]) -> list[CurrencyView]:
        """Sort the currencies offered; ``currencies`` names each once, hidden ones stay last."""
        with self.uow() as uow:
            listed = uow.currencies.list(for_update=True)
            visible = [entry.currency for entry in listed if not entry.hidden]
            if len(currencies) != len(visible) or set(currencies) != set(visible):
                raise ValidationError(
                    "currencies",
                    "the order names every currency offered once",
                    code="currency_order_incomplete",
                )
            uow.currencies.reorder(
                [*currencies, *(entry.currency for entry in listed if entry.hidden)]
            )
            views = _views(uow, uow.currencies.list())
            uow.commit()
        return views


def offered_currency(
    uow: UnitOfWork,
    currency: Currency,
    *,
    field: str = "currency",
    kept: Currency | None = None,
    lock: bool = False,
) -> Currency:
    """Check a currency chosen for a record against the installation's list (ADR 0048).

    ``lock`` keeps the currency from being deleted until the commit, for records the
    database cannot tie to it (recurring plans keep theirs in JSON).
    """
    return chosen_currency(uow.currencies.list(for_update=lock), currency, field=field, kept=kept)


def _views(uow: UnitOfWork, listed: Sequence[ListedCurrency]) -> list[CurrencyView]:
    used = uow.currencies.used()
    own = _company_currency(uow)
    return [
        CurrencyView(
            currency=entry.currency,
            hidden=entry.hidden,
            in_use=entry.currency in used,
            company_currency=entry.currency == own,
        )
        for entry in listed
    ]


def _company_currency(uow: UnitOfWork) -> Currency | None:
    company = uow.company.get()
    return None if company is None else company.default_currency


def _require(listed: Sequence[ListedCurrency], currency: Currency) -> ListedCurrency:
    for entry in listed:
        if entry.currency == currency:
            return entry
    raise NotFoundError("currency not offered", code="currency_not_offered")
