"""The currencies the installation offers (ADR 0048)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import bindparam, delete, func, insert, select, text, union, update
from sqlalchemy.exc import IntegrityError

from rhinvoice.domain.company.currency_list import ListedCurrency
from rhinvoice.domain.shared.money import Currency
from rhinvoice.infrastructure.db.tables import (
    article_prices,
    bank_accounts,
    company,
    customers,
    documents,
    reminders,
)
from rhinvoice.infrastructure.db.tables import currencies as offered

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import Connection

# Recurring plans keep their currency in the JSON of their template.
_PLAN_CURRENCIES = text(
    "SELECT DISTINCT template ->> 'currency' FROM recurring_plans "
    "WHERE template ->> 'currency' IS NOT NULL"
)
_REFERENCES = (
    company.c.default_currency,
    bank_accounts.c.currency,
    customers.c.default_currency,
    article_prices.c.currency,
    documents.c.currency,
    reminders.c.currency,
)


class SqlCurrencyRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def list(self, *, for_update: bool = False) -> list[ListedCurrency]:
        statement = select(offered).order_by(offered.c.position)
        if for_update:
            # The table, not only its rows: an add that waited must see the rows added before
            # it (the limit, the primary key). References to a currency take a weaker lock.
            self._connection.execute(text("LOCK TABLE currencies IN SHARE ROW EXCLUSIVE MODE"))
            statement = statement.with_for_update()
        return [
            ListedCurrency(Currency(row["code"]), hidden=row["hidden"])
            for row in self._connection.execute(statement).mappings()
        ]

    def add(self, currency: Currency) -> None:
        after = select(func.coalesce(func.max(offered.c.position) + 1, 0)).scalar_subquery()
        self._connection.execute(
            insert(offered).values(code=currency.value, hidden=False, position=after)
        )

    def update(self, listed: ListedCurrency) -> None:
        self._connection.execute(
            update(offered)
            .where(offered.c.code == listed.currency.value)
            .values(hidden=listed.hidden)
        )

    def delete(self, currency: Currency) -> bool:
        # In a savepoint: a refused delete leaves the transaction usable, e.g. to hide it.
        # Deleting a currency can only break a foreign key (every reference RESTRICTs it).
        try:
            with self._connection.begin_nested():
                self._connection.execute(delete(offered).where(offered.c.code == currency.value))
        except IntegrityError:
            return False
        return True

    def reorder(self, currencies: Sequence[Currency]) -> None:
        if currencies:
            self._connection.execute(
                update(offered)
                .where(offered.c.code == bindparam("listed_code"))
                .values(position=bindparam("new_position")),
                [
                    {"listed_code": currency.value, "new_position": position}
                    for position, currency in enumerate(currencies)
                ],
            )

    def used(self) -> frozenset[Currency]:
        statement = union(*(select(column).where(column.is_not(None)) for column in _REFERENCES))
        codes = set(self._connection.execute(statement).scalars())
        codes.update(self._connection.execute(_PLAN_CURRENCIES).scalars())
        return frozenset(Currency(code) for code in codes)
