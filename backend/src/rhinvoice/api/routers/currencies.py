"""The currencies the installation offers (ADR 0048)."""

from typing import Annotated, Self

from fastapi import APIRouter, Path
from pydantic import Field

from rhinvoice.api.dependencies import ContainerDep, CurrentUser
from rhinvoice.api.schemas import ERROR_RESPONSES, ApiModel, Currency
from rhinvoice.application.catalog.units import Removal
from rhinvoice.application.company.currencies import MAX_CURRENCIES, CurrencyView
from rhinvoice.domain.shared.money import CURRENCY_CODES
from rhinvoice.domain.shared.money import Currency as DomainCurrency

router = APIRouter(prefix="/api/currencies", tags=["currencies"], responses=ERROR_RESPONSES)

CodePath = Annotated[str, Path(pattern=r"^[A-Z]{3}$")]


class CurrencyResponse(ApiModel):
    code: Currency
    hidden: bool
    """Not offered for new documents, prices or accounts; those that have it keep it."""
    in_use: bool
    """Something refers to it: removing hides it."""
    company_currency: bool
    """The company's own currency: it cannot be removed."""
    minor_units: int
    """Decimals of its amounts: 2, or 0 for e.g. JPY."""

    @classmethod
    def of(cls, view: CurrencyView) -> Self:
        return cls(
            code=view.currency,
            hidden=view.hidden,
            in_use=view.in_use,
            company_currency=view.company_currency,
            minor_units=view.currency.minor_units,
        )


class CurrencyCodeResponse(ApiModel):
    code: Currency
    name: str
    """The English name of ISO 4217; the app shows names in the user's language."""
    minor_units: int


class AddCurrenciesRequest(ApiModel):
    codes: list[Currency] = Field(min_length=1, max_length=MAX_CURRENCIES)
    """Currencies to offer, at the end of the list; hidden ones come back."""


class CurrencyOrderRequest(ApiModel):
    codes: list[Currency] = Field(max_length=MAX_CURRENCIES)
    """Every currency offered (not hidden), each once, in the new order."""


class RemovalResponse(ApiModel):
    removal: Removal
    """deleted, or hidden when something uses the currency."""


@router.get("")
def list_currencies(_user: CurrentUser, container: ContainerDep) -> list[CurrencyResponse]:
    """Every currency of the installation, hidden ones too, in their order."""
    return [CurrencyResponse.of(view) for view in container.currencies.currencies()]


@router.post("")
def add_currencies(
    body: AddCurrenciesRequest, _user: CurrentUser, container: ContainerDep
) -> list[CurrencyResponse]:
    """Offer currencies at the end of the list; hidden ones are offered again.

    409 too_many_currencies.
    """
    return [CurrencyResponse.of(view) for view in container.currencies.add(body.codes)]


@router.get("/codes")
def list_currency_codes(_user: CurrentUser) -> list[CurrencyCodeResponse]:
    """List the ISO 4217 currencies an invoice may use (at most 2 decimals, EN 16931)."""
    return [
        CurrencyCodeResponse(
            code=DomainCurrency(code),
            name=str(entry["name"]),
            minor_units=int(entry["minor_units"]),
        )
        for code, entry in CURRENCY_CODES.items()
    ]


@router.put("/order")
def order_currencies(
    body: CurrencyOrderRequest, _user: CurrentUser, container: ContainerDep
) -> list[CurrencyResponse]:
    """Sort the currencies offered; the order is that of the currency selects.

    422 currency_order_incomplete.
    """
    return [CurrencyResponse.of(view) for view in container.currencies.reorder(body.codes)]


@router.post("/{code}/remove")
def remove_currency(code: CodePath, _user: CurrentUser, container: ContainerDep) -> RemovalResponse:
    """Delete a currency nothing uses, else hide it.

    404 currency_not_offered; 409 currency_of_company: the company's currency stays.
    """
    return RemovalResponse(removal=container.currencies.remove(DomainCurrency(code)))
