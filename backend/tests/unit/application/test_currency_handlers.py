"""The currencies an installation offers (ADR 0048)."""

from decimal import Decimal

import pytest

from rhinvoice.application.catalog.units import Removal
from rhinvoice.application.company.currencies import (
    MAX_CURRENCIES,
    CurrencyHandlers,
    CurrencyView,
    offered_currency,
)
from rhinvoice.application.document.handlers import DocumentHandlers, DraftInput
from rhinvoice.application.errors import ConflictError, NotFoundError
from rhinvoice.domain.company.currency_list import ListedCurrency, chosen_currency
from rhinvoice.domain.document.document import DocumentType
from rhinvoice.domain.shared.clock import FixedClock
from rhinvoice.domain.shared.errors import ValidationError
from rhinvoice.domain.shared.identifier import new_id
from rhinvoice.domain.shared.money import CURRENCY_CODES, Currency
from tests.helpers import raises_exactly
from tests.unit.application.conftest import NOW
from tests.unit.application.fakes import InMemoryUnitOfWork, Store
from tests.unit.domain import factories

USD = Currency("USD")
GBP = Currency("GBP")


@pytest.fixture
def handlers(store: Store) -> CurrencyHandlers:
    return CurrencyHandlers(uow=lambda: InMemoryUnitOfWork(store))


def listed(store: Store) -> list[tuple[str, bool]]:
    return [(entry.currency.value, entry.hidden) for entry in store.currencies]


def test_every_installation_offers_francs_and_euros(
    handlers: CurrencyHandlers, store: Store
) -> None:
    assert handlers.currencies() == [
        CurrencyView(Currency.CHF, hidden=False, in_use=False, company_currency=False),
        CurrencyView(Currency.EUR, hidden=False, in_use=False, company_currency=False),
    ]
    store.company = factories.company()
    store.articles[new_id()] = factories.article(prices={Currency.EUR: Decimal(10)})
    assert [(view.in_use, view.company_currency) for view in handlers.currencies()] == [
        (True, True),
        (True, False),
    ]


def test_currencies_are_added_at_the_end(handlers: CurrencyHandlers, store: Store) -> None:
    views = handlers.add([USD, GBP, USD, Currency.EUR])
    assert [view.currency for view in views] == [Currency.CHF, Currency.EUR, USD, GBP]
    assert store.currency_locks == 1
    assert listed(store)[2:] == [("USD", False), ("GBP", False)]


def test_hidden_currencies_come_back_after_the_offered_ones(
    handlers: CurrencyHandlers, store: Store
) -> None:
    store.currencies = [
        ListedCurrency(Currency.CHF),
        ListedCurrency(GBP, hidden=True),
        ListedCurrency(USD, hidden=True),
        ListedCurrency(Currency.EUR),
    ]
    handlers.add([USD])
    assert listed(store) == [("CHF", False), ("EUR", False), ("USD", False), ("GBP", True)]


def test_at_most_fifty_currencies(handlers: CurrencyHandlers, store: Store) -> None:
    codes = [Currency(code) for code in CURRENCY_CODES if code not in {"CHF", "EUR"}]
    handlers.add(codes[: MAX_CURRENCIES - 2])
    with raises_exactly(ConflictError, "at most 50 currencies") as caught:
        handlers.add([codes[-1]])
    assert caught.value.code == "too_many_currencies"
    assert len(store.currencies) == MAX_CURRENCIES


def test_removing_deletes_unused_and_hides_used_currencies(
    handlers: CurrencyHandlers, store: Store
) -> None:
    handlers.add([USD, GBP])
    assert handlers.remove(USD) is Removal.DELETED
    store.customers[new_id()] = factories.customer(default_currency=GBP)
    assert handlers.remove(GBP) is Removal.HIDDEN
    assert listed(store) == [("CHF", False), ("EUR", False), ("GBP", True)]
    # A price saved meanwhile, unknown to "used", keeps the currency in the database.
    store.currencies_referenced_meanwhile.add(Currency.EUR)
    assert handlers.remove(Currency.EUR) is Removal.HIDDEN
    with raises_exactly(NotFoundError, "currency not offered") as missing:
        handlers.remove(USD)
    assert missing.value.code == "currency_not_offered"
    # Each change read the currencies locked first.
    assert store.currency_locks == 5


def test_the_company_currency_stays(handlers: CurrencyHandlers, store: Store) -> None:
    store.company = factories.company(default_currency=Currency.EUR)
    with raises_exactly(ConflictError, "the company's currency cannot be removed") as caught:
        handlers.remove(Currency.EUR)
    assert caught.value.code == "currency_of_company"


def test_reorder(handlers: CurrencyHandlers, store: Store) -> None:
    handlers.add([USD])
    store.currencies[1] = ListedCurrency(Currency.EUR, hidden=True)
    views = handlers.reorder([USD, Currency.CHF])
    assert [view.currency for view in views] == [USD, Currency.CHF, Currency.EUR]
    with raises_exactly(ValidationError, "the order names every currency offered once") as caught:
        handlers.reorder([USD])
    assert (caught.value.field, caught.value.code) == ("currencies", "currency_order_incomplete")
    assert store.currency_locks == 3
    with raises_exactly(ValidationError, "the order names every currency offered once"):
        handlers.reorder([USD, Currency.EUR])


def test_a_chosen_currency_is_offered_or_kept() -> None:
    offered = [ListedCurrency(Currency.CHF), ListedCurrency(GBP, hidden=True)]
    assert chosen_currency(offered, Currency.CHF) == Currency.CHF
    assert chosen_currency(offered, GBP, kept=GBP) == GBP
    with raises_exactly(ValidationError, "GBP is hidden") as caught:
        chosen_currency(offered, GBP, field="default_currency")
    assert (caught.value.field, caught.value.code) == ("default_currency", "currency_hidden")
    with raises_exactly(ValidationError, "USD is not among the currencies offered") as caught:
        chosen_currency(offered, USD, kept=USD)
    assert caught.value.code == "currency_not_offered"


def test_plans_lock_the_currencies_they_check(store: Store) -> None:
    store.currencies.append(ListedCurrency(GBP, hidden=True))
    with InMemoryUnitOfWork(store) as uow:
        assert offered_currency(uow, Currency.EUR, lock=True) == Currency.EUR
        assert store.currency_locks == 1
        assert offered_currency(uow, GBP, kept=GBP) == GBP
        assert store.currency_locks == 1
        with raises_exactly(ValidationError, "GBP is hidden") as caught:
            offered_currency(uow, GBP)
        assert caught.value.field == "currency"
        with raises_exactly(ValidationError, "USD is not among the currencies offered") as caught:
            offered_currency(uow, USD, field="prices.USD")
        assert caught.value.field == "prices.USD"


def test_drafts_fall_back_to_the_company_currency(store: Store) -> None:
    """A customer's hidden currency is not chosen for a new draft; a draft keeps its own."""
    store.company = factories.company()
    customer = factories.customer(default_currency=GBP)
    store.customers[customer.id] = customer
    store.currencies.append(ListedCurrency(GBP, hidden=True))
    account = factories.bank_account(is_default=True)
    store.bank_accounts[account.id] = account
    documents = DocumentHandlers(uow=lambda: InMemoryUnitOfWork(store), clock=FixedClock(NOW))
    draft = documents.create(DocumentType.INVOICE, DraftInput(customer_id=customer.id))
    assert draft.document.content.currency == Currency.CHF
    store.currencies[-1] = ListedCurrency(GBP)
    pounds = documents.create(DocumentType.INVOICE, DraftInput(customer_id=customer.id))
    assert pounds.document.content.currency == GBP
    store.currencies[-1] = ListedCurrency(GBP, hidden=True)
    kept = documents.update(pounds.document.id, DraftInput(customer_id=customer.id, currency=GBP))
    assert kept.document.content.currency == GBP
    with raises_exactly(ValidationError, "GBP is hidden"):
        documents.create(DocumentType.INVOICE, DraftInput(customer_id=customer.id, currency=GBP))
