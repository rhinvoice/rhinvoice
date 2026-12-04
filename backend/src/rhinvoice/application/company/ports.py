from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from rhinvoice.domain.company.bank_account import BankAccount
    from rhinvoice.domain.company.company import Company
    from rhinvoice.domain.company.currency_list import ListedCurrency
    from rhinvoice.domain.company.logo import Logo
    from rhinvoice.domain.company.print_layout import NamedLayout
    from rhinvoice.domain.shared.money import Currency


class CompanyRepository(Protocol):
    def get(self, *, for_update: bool = False) -> Company | None:
        """Return the company; ``for_update`` locks it until the transaction ends."""
        ...

    def save(self, company: Company) -> None:
        """Insert or update the single company of the installation."""
        ...

    def get_logo(self) -> Logo | None: ...
    def save_logo(self, logo: Logo) -> None: ...
    def delete_logo(self) -> None: ...
    def keep_issued_logo(self, logo: Logo) -> None:
        """Keep the logo for issued documents under its fingerprint, once and for good."""
        ...

    def issued_logo(self, sha256: str) -> Logo | None: ...


class PrintLayoutRepository(Protocol):
    def list(self, *, for_update: bool = False) -> list[NamedLayout]:
        """Return every layout, the default first, then by name.

        ``for_update`` locks them until the commit, so that changes run one after the other
        and the installation keeps exactly one default.
        """
        ...

    def add(self, named: NamedLayout) -> None: ...
    def update(self, named: NamedLayout) -> None: ...
    def delete(self, layout_id: UUID) -> None: ...


class BankAccountRepository(Protocol):
    def list(self) -> list[BankAccount]: ...
    def get(self, account_id: UUID) -> BankAccount | None: ...
    def add(self, account: BankAccount) -> None: ...
    def update(self, account: BankAccount) -> None: ...
    def delete(self, account_id: UUID) -> None: ...


class CurrencyRepository(Protocol):
    def list(self, *, for_update: bool = False) -> list[ListedCurrency]:
        """Return every currency of the installation in its order, hidden ones too.

        ``for_update`` locks them until the commit, so that changes run one after the other.
        """
        ...

    def add(self, currency: Currency) -> None:
        """Add a currency after the others."""
        ...

    def update(self, listed: ListedCurrency) -> None: ...
    def delete(self, currency: Currency) -> bool:
        """Delete the currency unless something refers to it; say whether it went.

        A reference saved meanwhile, after ``used``, keeps the currency as well.
        """
        ...

    def reorder(self, currencies: Sequence[Currency]) -> None:
        """Put the currencies in this order; ``currencies`` names every one once."""
        ...

    def used(self) -> frozenset[Currency]:
        """Return the currencies that something refers to.

        The company, bank accounts, customers, prices, documents, reminders and recurring plans.
        """
        ...
