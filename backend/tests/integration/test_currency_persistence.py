"""Currencies offered and VAT rates of documents in PostgreSQL (ADR 0048)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from rhinvoice.application.catalog.units import Removal
from rhinvoice.application.company.currencies import CurrencyHandlers
from rhinvoice.application.document.handlers import ConversionInput, DocumentHandlers
from rhinvoice.domain.company.currency_list import ListedCurrency
from rhinvoice.domain.document.document import DocumentType
from rhinvoice.domain.shared.clock import FixedClock
from rhinvoice.domain.shared.money import Currency
from rhinvoice.domain.tax.conversion import RateSource, VatConversion
from rhinvoice.infrastructure.db.uow import SqlUnitOfWork
from tests.integration.test_document_persistence import draft, setup
from tests.integration.test_recurring_persistence import TEMPLATE, plan
from tests.unit.domain import factories

__all__ = ["setup"]  # the fixture of the document tests

USD = Currency("USD")
GBP = Currency("GBP")
FRANCS_AND_EUROS = [ListedCurrency(Currency.CHF), ListedCurrency(Currency.EUR)]


def test_currencies_keep_their_order(engine: Engine) -> None:
    with SqlUnitOfWork(engine) as uow:
        assert uow.currencies.list() == FRANCS_AND_EUROS
        uow.currencies.add(USD)
        uow.commit()
    with SqlUnitOfWork(engine) as uow:
        assert uow.currencies.list(for_update=True) == [*FRANCS_AND_EUROS, ListedCurrency(USD)]
        uow.currencies.update(ListedCurrency(Currency.EUR, hidden=True))
        uow.currencies.reorder([USD, Currency.CHF, Currency.EUR])
        uow.currencies.reorder([])
        uow.commit()
    with SqlUnitOfWork(engine) as uow:
        assert uow.currencies.list() == [
            ListedCurrency(USD),
            ListedCurrency(Currency.CHF),
            ListedCurrency(Currency.EUR, hidden=True),
        ]
        assert uow.currencies.used() == frozenset()
        assert uow.currencies.delete(USD) is True
        uow.commit()
    with SqlUnitOfWork(engine) as uow, pytest.raises(IntegrityError):
        uow.currencies.add(Currency.CHF)


@pytest.mark.usefixtures("setup")
def test_only_offered_currencies_can_be_stored(engine: Engine) -> None:
    with engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(text("UPDATE company SET default_currency = 'USD'"))


def test_currencies_in_use_are_hidden_not_deleted(
    engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    documents, customer, clock = setup
    currencies = CurrencyHandlers(uow=lambda: SqlUnitOfWork(engine))
    currencies.add([USD, GBP])
    with SqlUnitOfWork(engine) as uow:
        assert uow.currencies.used() == {Currency.CHF}
        uow.recurring.add(
            replace(
                plan(customer, "Wartung", clock.today()), template=replace(TEMPLATE, currency=GBP)
            )
        )
        uow.commit()
    documents.create(DocumentType.INVOICE, draft(customer, currency=USD))
    with SqlUnitOfWork(engine) as uow:
        assert uow.currencies.used() == {Currency.CHF, USD, GBP}
        # The foreign key refuses what "used" did not see.
        assert uow.currencies.delete(USD) is False
        assert uow.currencies.list()[2] == ListedCurrency(USD)
    assert currencies.remove(USD) is Removal.HIDDEN
    assert currencies.remove(GBP) is Removal.HIDDEN
    assert currencies.remove(Currency.EUR) is Removal.DELETED
    assert [(view.currency, view.hidden) for view in currencies.currencies()] == [
        (Currency.CHF, False),
        (USD, True),
        (GBP, True),
    ]


def test_drafts_keep_their_rate_and_issuing_freezes_it(
    engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    documents, customer, _ = setup
    CurrencyHandlers(uow=lambda: SqlUnitOfWork(engine)).add([USD])
    with SqlUnitOfWork(engine) as uow:
        uow.bank_accounts.add(factories.bank_account(currency=USD, is_default=True))
        uow.commit()
    rate = ConversionInput("0.88", RateSource.MONTHLY, date(2026, 3, 15))
    created = documents.create(
        DocumentType.INVOICE, draft(customer, currency=USD, vat_conversion=rate)
    )
    expected = VatConversion(Decimal("0.88"), RateSource.MONTHLY, date(2026, 3, 1))
    assert created.document.content.vat_conversion == expected
    document_id = created.document.id
    assert documents.get(document_id).document.content.vat_conversion == expected
    issued = documents.issue(document_id)
    converted = issued.converted_vat
    assert converted is not None
    assert converted.total.currency == Currency.CHF
    with engine.begin() as connection, pytest.raises(IntegrityError):
        connection.execute(
            text("UPDATE documents SET vat_conversion = NULL WHERE id = :id"), {"id": document_id}
        )
