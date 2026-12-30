import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, Engine, inspect, select, text

from rhinvoice.application.catalog.handlers import ArticleHandlers, SaveArticle
from rhinvoice.application.company.handlers import CompanyHandlers, SaveCompany
from rhinvoice.application.document.handlers import DocumentHandlers, DraftInput, LineInput
from rhinvoice.domain.catalog.unit import LineUnit
from rhinvoice.domain.catalog.unit_presets import START, preset_of
from rhinvoice.domain.company.print_layout import (
    DEFAULT_INFO_BLOCK,
    InfoEntry,
    NamedLayout,
    PrintLayout,
    PrintTemplate,
)
from rhinvoice.domain.document.document import DocumentType, FieldValue
from rhinvoice.domain.document.lines import InTotal, LineKind
from rhinvoice.domain.shared.clock import FixedClock
from rhinvoice.domain.shared.identifier import new_id
from rhinvoice.domain.shared.language import Language
from rhinvoice.domain.shared.money import Currency
from rhinvoice.domain.tax.category import TaxCategory
from rhinvoice.domain.tax.presets import REDUCED
from rhinvoice.infrastructure.db.migrate import downgrade, upgrade
from rhinvoice.infrastructure.db.tables import dunning_levels, metadata, text_templates
from rhinvoice.infrastructure.db.uow import SqlUnitOfWork
from tests.helpers import raises_exactly
from tests.integration.test_document_persistence import ZURICH, setup
from tests.integration.test_recurring_persistence import RATES, TEMPLATE, UNITS, plan
from tests.unit.domain import factories

__all__ = ["setup"]  # the fixture of the document tests


def test_schema_matches_metadata(migrated_engine: Engine) -> None:
    """Every change to tables.py must come with a migration."""
    with migrated_engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, metadata) == []


def test_migrations_round_trip(database_url: str, migrated_engine: Engine) -> None:
    downgrade(database_url, "base")
    assert set(inspect(migrated_engine).get_table_names()) == {"alembic_version"}
    upgrade(database_url)
    names = set(inspect(migrated_engine).get_table_names())
    assert {table.name for table in metadata.sorted_tables} <= names
    # Version 0006 brings ready-made text templates in German and English, 0019 in French
    # and Italian.
    with migrated_engine.connect() as connection:
        rows = connection.execute(
            select(
                text_templates.c.document_type,
                text_templates.c.language,
                text_templates.c.kind,
                text_templates.c.position,
                text_templates.c.is_default,
            ),
        ).all()
    assert len(rows) == 27  # 7 per language; English has no "net" payment term
    # 0029 gives every installation the units of before, also one without a company.
    with migrated_engine.connect() as connection:
        units = connection.execute(text("SELECT code FROM units ORDER BY position")).scalars()
        assert list(units) == [preset.key for preset in START]
    assert {(row.document_type, row.language) for row in rows} == {
        (document_type, language)
        for document_type in ("invoice", "quote")
        for language in ("de", "en", "fr", "it")
    }
    for language in ("de", "fr", "it"):
        payments = sorted(
            (row.position, row.is_default)
            for row in rows
            if (row.document_type, row.language, row.kind) == ("invoice", language, "payment")
        )
        assert payments == [(0, True), (1, True), (2, False)]


def test_saved_dunning_levels_get_french_and_italian_texts(
    database_url: str, migrated_engine: Engine
) -> None:
    """Version 0019 fills the new columns of saved levels with its own copy of the texts.

    The check does not compare with the domain's texts, which may be reworded later.
    """
    downgrade(database_url, "0018")
    with migrated_engine.begin() as connection:
        for level in (1, 2, 3):
            connection.execute(
                text(
                    "INSERT INTO dunning_levels (level, days_after_due, payment_days, fee,"
                    " text_de, text_en) VALUES (:level, 10, 10, 0, 'Bitte zahlen', 'Please pay')"
                ).bindparams(level=level)
            )
    upgrade(database_url)
    with migrated_engine.begin() as connection:
        rows = connection.execute(select(dunning_levels).order_by(dunning_levels.c.level)).all()
        connection.execute(dunning_levels.delete())
    assert [(row.level, row.text_de, row.text_en) for row in rows] == [
        (level, "Bitte zahlen", "Please pay") for level in (1, 2, 3)
    ]
    for row in rows:
        # Each level reads in its language and names the new due date.
        assert "{faellig}" in row.text_fr
        assert "{faellig}" in row.text_it
        assert row.text_fr != row.text_it
    assert len({row.text_fr for row in rows}) == len({row.text_it for row in rows}) == 3
    assert "facture" in rows[1].text_fr
    assert "fattura" in rows[1].text_it


def test_pass_through_items_fall_back_to_exempt_on_a_downgrade(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    """Drafts, articles and recurring plans; the plan's other lines and their order stay."""
    documents, customer, clock = setup
    fee = LineInput(
        kind=LineKind.ITEM,
        description="Gebühr",
        unit_price="80",
        pass_through=True,
    )
    draft = documents.create(
        DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(fee,))
    ).document.id
    ArticleHandlers(uow=lambda: SqlUnitOfWork(engine), clock=clock).create(
        SaveArticle(name="Gebühr", pass_through=True)
    )
    template = replace(TEMPLATE, lines=(*TEMPLATE.lines, fee.to_domain(2, RATES, UNITS)))
    with SqlUnitOfWork(engine) as uow:
        uow.recurring.add(replace(plan(customer, "Wartung", clock.today()), template=template))
        uow.recurring.add(plan(customer, "Hosting", clock.today()))
        uow.commit()
    downgrade(database_url, "0022")
    try:
        with engine.connect() as connection:
            lines = connection.execute(
                text("SELECT tax_category FROM document_lines WHERE document_id = :id"),
                {"id": draft},
            ).scalars()
            assert list(lines) == ["exempt"]
            articles = connection.execute(text("SELECT tax_category FROM articles")).scalars()
            assert list(articles) == ["exempt"]
            plans = {
                row.name: row.categories
                for row in connection.execute(
                    text(
                        "SELECT name, jsonb_path_query_array(template, '$.lines[*].tax_category')"
                        " AS categories FROM recurring_plans"
                    )
                )
            }
    finally:
        upgrade(database_url)
    assert plans == {
        "Wartung": ["standard", "reduced", "exempt"],
        "Hosting": ["standard", "reduced"],
    }


def test_removed_files_are_forgotten_on_a_downgrade_of_drafts_only(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    """Older versions cannot read the event: issued documents keep it, so the downgrade stops."""
    documents, customer, _ = setup
    line = LineInput(kind=LineKind.ITEM, description="Beratung", unit_price="80")

    def with_removed_file() -> UUID:
        draft = documents.create(
            DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(line,))
        ).document.id
        documents.add_file(draft, "Notar.pdf", b"%PDF-1.4 notary")
        [attachment] = documents.attachments(draft)
        documents.remove_file(draft, attachment.id)
        return draft

    def removed_events(connection: Connection) -> int:
        count = connection.execute(
            text("SELECT count(*) FROM document_events WHERE kind = 'file_removed'")
        ).scalar_one()
        return int(count)

    with_removed_file()
    downgrade(database_url, "0022")
    try:
        with engine.connect() as connection:
            assert removed_events(connection) == 0
    finally:
        upgrade(database_url)
    documents.issue(with_removed_file())
    with raises_exactly(
        RuntimeError, "issued documents record removed files: they need version 0.10 or later"
    ):
        downgrade(database_url, "0022")
    with engine.connect() as connection:
        assert removed_events(connection) == 1


def use_layout(engine: Engine, layout: PrintLayout) -> None:
    """Give the default print layout these settings."""
    with SqlUnitOfWork(engine) as uow:
        [default] = [named for named in uow.print_layouts.list() if named.is_default]
        uow.print_layouts.update(replace(default, layout=layout))
        uow.commit()


def test_the_saved_layout_becomes_the_default_one_and_back(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    """0026 names the layout saved so far "Standard"; a downgrade keeps the default one."""
    documents, customer, _ = setup
    classic = PrintLayout(template=PrintTemplate.CLASSIC, contact=True)
    use_layout(engine, classic)
    with SqlUnitOfWork(engine) as uow:
        uow.print_layouts.add(NamedLayout(new_id(), "Behörden", PrintLayout()))
        uow.commit()
    line = LineInput(kind=LineKind.ITEM, description="Beratung", unit_price="80")
    documents.create(DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(line,)))
    downgrade(database_url, "0025")
    try:
        with engine.connect() as connection:
            rows = connection.execute(text("SELECT template, contact FROM print_layout")).all()
            assert [tuple(row) for row in rows] == [("classic", True)]
            assert "print_layouts" not in inspect(connection).get_table_names()
    finally:
        upgrade(database_url)
    with SqlUnitOfWork(engine) as uow:
        assert [
            (named.name, named.is_default, named.layout) for named in uow.print_layouts.list()
        ] == [("Standard", True, classic)]
    # Without a saved layout the program's defaults, as documents printed before.
    with engine.begin() as connection:
        connection.execute(text("UPDATE customers SET print_layout_id = NULL"))
    downgrade(database_url, "0025")
    try:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM print_layout"))
    finally:
        upgrade(database_url)
    with SqlUnitOfWork(engine) as uow:
        assert [(named.name, named.layout) for named in uow.print_layouts.list()] == [
            ("Standard", PrintLayout())
        ]


def test_field_values_go_on_a_downgrade_of_drafts_only(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    """Drafts and plans lose their values; an issued document that prints one stops it."""
    documents, customer, clock = setup
    line = LineInput(kind=LineKind.ITEM, description="Beratung", unit_price="80")
    values = (("project", "Website"),)
    documents.create(
        DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(line,), fields=values)
    )
    template = replace(TEMPLATE, fields=(FieldValue("contract", "V-7"),))
    with SqlUnitOfWork(engine) as uow:
        uow.recurring.add(replace(plan(customer, "Wartung", clock.today()), template=template))
        uow.commit()
    use_layout(engine, PrintLayout(info_block=(*DEFAULT_INFO_BLOCK, InfoEntry("project"))))
    downgrade(database_url, "0024")
    try:
        with engine.connect() as connection:
            columns = {column["name"] for column in inspect(connection).get_columns("documents")}
            assert "fields" not in columns
            plans = connection.execute(
                text("SELECT template ? 'fields' FROM recurring_plans")
            ).scalars()
            assert list(plans) == [False]
    finally:
        upgrade(database_url)
    # An issued document with the old rows and no values does not stop it.
    documents.issue(
        documents.create(
            DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(line,))
        ).document.id
    )
    use_layout(engine, PrintLayout())
    downgrade(database_url, "0024")
    upgrade(database_url)
    created = documents.create(
        DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(line,), fields=values)
    )
    documents.issue(created.document.id)
    with raises_exactly(
        RuntimeError,
        "issued documents print fields or other rows: they need the version that added them",
    ):
        downgrade(database_url, "0024")


# --- 0027: own tax rates (ADR 0044) ----------------------------------------------------


def rows(connection: Connection, statement: str, **values: object) -> list[tuple[object, ...]]:
    return [tuple(row) for row in connection.execute(text(statement), values)]


def test_lines_articles_and_plans_refer_to_the_rates_of_their_category(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    """Issued lines keep their frozen percentage; reduced and special become "standard"."""
    documents, customer, clock = setup
    hours = LineInput(kind=LineKind.ITEM, description="Beratung", unit_price="80")
    book = replace(hours, description="Buch", tax_rate_id=factories.rate_id(REDUCED))
    fee = replace(hours, description="Gebühr", pass_through=True)
    heading = LineInput(kind=LineKind.TEXT, description="Phase 1")
    issued = documents.issue(
        documents.create(
            DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(heading, hours, book))
        ).document.id
    ).document.id
    draft = documents.create(
        DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(hours, fee))
    ).document.id
    ArticleHandlers(uow=lambda: SqlUnitOfWork(engine), clock=clock).create(
        SaveArticle(name="Buch", tax_rate_id=factories.rate_id(REDUCED))
    )
    with SqlUnitOfWork(engine) as uow:
        uow.recurring.add(plan(customer, "Hosting", clock.today()))
        uow.commit()
    total = documents.get(issued).totals.total
    downgrade(database_url, "0026")
    with engine.begin() as connection:
        assert rows(
            connection,
            "SELECT kind, tax_category, tax_rate FROM document_lines WHERE document_id = :id"
            " ORDER BY position",
            id=issued,
        ) == [
            ("text", "standard", None),
            ("item", "standard", Decimal("8.10")),
            ("item", "reduced", Decimal("2.60")),
        ]
        assert rows(connection, "SELECT tax_category FROM articles") == [("reduced",)]
        assert rows(
            connection,
            "SELECT jsonb_path_query_array(template, '$.lines[*].tax_category'),"
            " template -> 'lines' -> 1 ? 'tax_rate_id' FROM recurring_plans",
        ) == [(["standard", "reduced"], False)]
        # A special rate, as Swiss companies had it; the company moves to Austria.
        connection.execute(
            text(
                "UPDATE document_lines SET tax_category = 'special' WHERE document_id = :id"
                " AND kind = 'item' AND tax_category = 'standard'"
            ),
            {"id": draft},
        )
        connection.execute(text("UPDATE company SET country = 'AT', default_language = 'en'"))
    upgrade(database_url)
    with engine.connect() as connection:
        rates = {
            preset: (rate_id, name, category, values)
            for rate_id, name, category, values, preset in rows(
                connection,
                "SELECT id, name, category, rate_values, preset FROM tax_rates ORDER BY position",
            )
        }
        assert list(rates) == ["standard", "reduced", "special", "zero", "exempt"]
        assert [(name, category) for _, name, category, _ in rates.values()] == [
            ("Standard rate", "S"),
            ("Reduced rate", "S"),
            ("Second reduced rate", "S"),
            ("0 % (taxable)", "Z"),
            ("Exempt", "E"),
        ]
        assert rates["special"][3] == [{"valid_from": "2016-01-01", "percent": "13"}]
        assert rows(
            connection,
            "SELECT exemption_reason FROM tax_rates WHERE preset = 'exempt'",
        ) == [("Exempt supply",)]
        assert rows(
            connection,
            "SELECT kind, tax_category, tax_rate, tax_rate_id FROM document_lines"
            " WHERE document_id = :id ORDER BY position",
            id=issued,
        ) == [
            ("text", "standard", None, None),
            ("item", "standard", Decimal("8.10"), rates["standard"][0]),
            ("item", "standard", Decimal("2.60"), rates["reduced"][0]),
        ]
        assert rows(
            connection,
            "SELECT tax_category, tax_rate_id FROM document_lines WHERE document_id = :id"
            " ORDER BY position",
            id=draft,
        ) == [("standard", rates["special"][0]), ("pass_through", None)]
        assert rows(connection, "SELECT tax_category, tax_rate_id FROM articles") == [
            ("standard", rates["reduced"][0])
        ]
        lines = connection.execute(
            text("SELECT template -> 'lines' FROM recurring_plans")
        ).scalar_one()
        assert [(line["tax_category"], line["tax_rate_id"]) for line in lines] == [
            ("standard", None),
            ("standard", str(rates["reduced"][0])),
        ]
    # The documents read as before.
    view = documents.get(issued)
    assert [line.tax_rate_id for line in view.document.content.lines] == [
        None,
        rates["standard"][0],
        rates["reduced"][0],
    ]
    assert view.totals.total == total


def test_a_special_rate_without_one_in_the_country_takes_the_standard_rate(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    documents, customer, _ = setup
    hours = LineInput(kind=LineKind.ITEM, description="Beratung", unit_price="80")
    draft = documents.create(
        DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(hours,))
    ).document.id
    downgrade(database_url, "0026")
    with engine.begin() as connection:
        connection.execute(text("UPDATE document_lines SET tax_category = 'special'"))
        connection.execute(text("UPDATE company SET country = 'DE'"))
    upgrade(database_url)
    with engine.connect() as connection:
        assert rows(
            connection,
            "SELECT tax_rates.preset FROM document_lines JOIN tax_rates"
            " ON tax_rates.id = tax_rate_id WHERE document_id = :id",
            id=draft,
        ) == [("standard",)]


def test_installations_without_a_company_get_their_rates_with_it(
    database_url: str, engine: Engine
) -> None:
    """Migrations run on start: no country to seed is no reason to stop (#80)."""
    # The customer comes first: its table has grown since 0026 (the department, #118).
    customer = factories.customer()
    with SqlUnitOfWork(engine) as uow:
        uow.customers.add(customer)
        uow.commit()
    downgrade(database_url, "0026")
    with SqlUnitOfWork(engine) as uow:
        uow.recurring.add(plan(customer.id, "Hosting", date(2026, 3, 9)))
        uow.commit()
    with engine.begin() as connection:
        # A plan as version 0.12 wrote it: a reduced line, no rate.
        template = connection.execute(text("SELECT template FROM recurring_plans")).scalar_one()
        lines = [
            {
                **{key: value for key, value in line.items() if key != "tax_rate_id"},
                "tax_category": "reduced" if line["kind"] == "item" else line["tax_category"],
            }
            for line in template["lines"]
        ]
        connection.execute(
            text("UPDATE recurring_plans SET template = CAST(:template AS jsonb)"),
            {"template": json.dumps({**template, "lines": lines})},
        )
        for number, category in (("1", "reduced"), ("2", "special"), ("3", "pass_through")):
            connection.execute(
                text(
                    "INSERT INTO articles (id, number, name, unit, tax_category, created_at)"
                    " VALUES (gen_random_uuid(), :number, 'Kabel', 'C62', :category, now())"
                ),
                {"number": number, "category": category},
            )
    upgrade(database_url)
    with engine.connect() as connection:
        assert rows(connection, "SELECT count(*) FROM tax_rates") == [(0,)]
        assert rows(
            connection, "SELECT tax_category, tax_rate_id FROM articles ORDER BY number"
        ) == [
            ("reduced", None),
            ("special", None),
            ("pass_through", None),
        ]
    # Until the company is saved they read as using the default rate.
    with SqlUnitOfWork(engine) as uow:
        assert [
            (a.tax_category, a.tax_rate_id)
            for a in sorted(uow.articles.all(), key=lambda a: a.number)
        ] == [
            (TaxCategory.STANDARD, None),
            (TaxCategory.STANDARD, None),
            (TaxCategory.PASS_THROUGH, None),
        ]
        [stored] = uow.recurring.all()
        assert [line.tax_rate_id for line in stored.template.lines] == [None, None]
    CompanyHandlers(uow=lambda: SqlUnitOfWork(engine)).save(
        SaveCompany(name="Muster GmbH", address=ZURICH, default_currency=Currency.CHF)
    )
    with SqlUnitOfWork(engine) as uow:
        rates = {rate.preset: rate.id for rate in uow.tax_rates.list()}
        articles = sorted(uow.articles.all(), key=lambda article: article.number)
        assert [(a.tax_category, a.tax_rate_id) for a in articles] == [
            (TaxCategory.STANDARD, rates["reduced"]),
            (TaxCategory.STANDARD, rates["special"]),
            (TaxCategory.PASS_THROUGH, None),
        ]
        [stored] = uow.recurring.all()
        assert [(line.tax_category, line.tax_rate_id) for line in stored.template.lines] == [
            (TaxCategory.STANDARD, None),
            (TaxCategory.STANDARD, rates["reduced"]),
        ]
    with engine.connect() as connection:
        assert rows(connection, "SELECT tax_category FROM articles ORDER BY number") == [
            ("standard",),
            ("standard",),
            ("pass_through",),
        ]


def test_own_rates_stop_the_downgrade(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    documents, customer, clock = setup
    with SqlUnitOfWork(engine) as uow:
        own = replace(RATES[0], id=new_id(), name="Eigener Satz", preset=None)
        uow.tax_rates.add(own)
        uow.commit()
    template = replace(
        TEMPLATE,
        lines=(replace(TEMPLATE.lines[1], tax_rate_id=own.id, tax_category=TaxCategory.STANDARD),),
    )
    with SqlUnitOfWork(engine) as uow:
        uow.recurring.add(replace(plan(customer, "Wartung", clock.today()), template=template))
        uow.commit()
    message = (
        "documents, articles or recurring plans use own tax rates: they need version 0.13 or later"
    )
    with raises_exactly(RuntimeError, message):
        downgrade(database_url, "0026")
    with SqlUnitOfWork(engine) as uow:
        uow.recurring.delete(uow.recurring.all()[0].id)
        uow.commit()
    hours = LineInput(
        kind=LineKind.ITEM, description="Beratung", unit_price="80", tax_rate_id=own.id
    )
    documents.create(DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(hours,)))
    with raises_exactly(RuntimeError, message):
        downgrade(database_url, "0026")


# --- 0028: optional and alternative positions (ADR 0045) -----------------------------


def test_options_stop_the_downgrade(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    documents, customer, _ = setup
    hours = LineInput(kind=LineKind.ITEM, description="Beratung", unit_price="80")
    documents.create(DocumentType.QUOTE, DraftInput(customer_id=customer, lines=(hours,)))
    downgrade(database_url, "0027")
    try:
        with engine.connect() as connection:
            columns = {
                column["name"] for column in inspect(connection).get_columns("document_lines")
            }
        assert {"in_total", "alternative_to"}.isdisjoint(columns)
    finally:
        upgrade(database_url)
    with engine.connect() as connection:
        assert rows(connection, "SELECT in_total, alternative_to FROM document_lines") == [
            ("yes", None)
        ]
    option = replace(hours, in_total=InTotal.OPTIONAL)
    documents.create(DocumentType.QUOTE, DraftInput(customer_id=customer, lines=(hours, option)))
    with raises_exactly(
        RuntimeError,
        "quotes hold optional or alternative positions: they need version 0.13 or later",
    ):
        downgrade(database_url, "0027")


# --- 0029: own units (ADR 0046) ----------------------------------------------------------


def test_the_units_of_before_become_the_units_of_the_installation(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    """Issued lines keep their code and get the label they printed, in their language."""
    documents, customer, clock = setup
    hours = LineInput(
        kind=LineKind.ITEM,
        description="Beratung",
        unit_price="80",
        unit_id=factories.unit_id("HUR"),
    )
    pieces = replace(hours, description="Kabel", unit_id=factories.unit_id("C62"))
    loose = replace(hours, description="Pauschale", unit_id=None)
    heading = LineInput(kind=LineKind.TEXT, description="Phase 1")
    english = DraftInput(customer_id=customer, language=Language.EN, lines=(heading, hours))
    issued = documents.issue(documents.create(DocumentType.INVOICE, english).document.id)
    draft = documents.create(
        DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(pieces, loose))
    ).document.id
    ArticleHandlers(uow=lambda: SqlUnitOfWork(engine), clock=clock).create(
        SaveArticle(name="Beratung", unit_id=factories.unit_id("HUR"))
    )
    with SqlUnitOfWork(engine) as uow:
        uow.recurring.add(plan(customer, "Hosting", clock.today()))
        uow.commit()
    downgrade(database_url, "0028")
    with engine.begin() as connection:
        assert "units" not in inspect(connection).get_table_names()
        assert rows(connection, "SELECT unit FROM articles") == [("HUR",)]
        assert rows(
            connection,
            "SELECT unit FROM document_lines WHERE document_id = :id ORDER BY position",
            id=issued.document.id,
        ) == [(None,), ("HUR",)]
        assert rows(
            connection,
            "SELECT unit FROM document_lines WHERE document_id = :id ORDER BY position",
            id=draft,
        ) == [("C62",), (None,)]
        assert rows(
            connection,
            "SELECT jsonb_path_query_array(template, '$.lines[*].unit'),"
            " template -> 'lines' -> 1 ? 'unit_id' FROM recurring_plans",
        ) == [([None, "MON"], False)]
        # A code the units of before did not have, written by someone else.
        connection.execute(text("UPDATE articles SET unit = 'DTN'"))
    upgrade(database_url)
    with engine.connect() as connection:
        units = {
            code: (unit_id, label, labels, preset)
            for unit_id, code, label, labels, preset in rows(
                connection, "SELECT id, code, label, labels, preset FROM units ORDER BY position"
            )
        }
        assert list(units) == [*(preset.key for preset in START), "DTN"]
        assert units["C62"][1:] == ("Stk.", {"en": "pcs", "fr": "pce", "it": "pz."}, "C62")
        assert units["KGM"][1:] == ("kg", {}, "KGM")
        assert units["DTN"][1:] == ("DTN", {}, None)
        assert rows(connection, "SELECT unit_id FROM articles") == [(units["DTN"][0],)]
        assert rows(
            connection,
            "SELECT unit_id, unit_code, unit_label FROM document_lines WHERE document_id = :id"
            " ORDER BY position",
            id=issued.document.id,
        ) == [(None, None, None), (units["HUR"][0], "HUR", "h")]
        assert rows(
            connection,
            "SELECT unit_id, unit_code, unit_label FROM document_lines WHERE document_id = :id"
            " ORDER BY position",
            id=draft,
        ) == [(units["C62"][0], None, None), (None, None, None)]
        lines = connection.execute(
            text("SELECT template -> 'lines' FROM recurring_plans")
        ).scalar_one()
        assert [(line.get("unit"), line["unit_id"]) for line in lines] == [
            (None, None),
            (None, str(units["MON"][0])),
        ]
    # The documents read as before.
    view = documents.get(issued.document.id)
    assert view.unit_of(view.document.content.lines[1]) == LineUnit("HUR", "h")
    assert view.totals.total == issued.totals.total
    current = documents.get(draft)
    assert current.unit_of(current.document.content.lines[0]) == LineUnit("C62", "Stk.")


def test_own_units_stop_the_downgrade(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    documents, customer, clock = setup
    quintal = preset_of("DTN")
    assert quintal is not None
    message = (
        "documents, articles or recurring plans use own units: they need version 0.14 or later"
    )
    template = replace(
        TEMPLATE, lines=(replace(TEMPLATE.lines[1], unit_id=factories.unit_id("DTN")),)
    )
    with SqlUnitOfWork(engine) as uow:
        uow.units.add(quintal.to_unit(factories.unit_id("DTN")))
        uow.recurring.add(replace(plan(customer, "Wartung", clock.today()), template=template))
        uow.commit()
    with raises_exactly(RuntimeError, message):
        downgrade(database_url, "0028")
    with SqlUnitOfWork(engine) as uow:
        uow.recurring.delete(uow.recurring.all()[0].id)
        uow.commit()
    grain = LineInput(
        kind=LineKind.ITEM,
        description="Weizen",
        unit_price="45",
        unit_id=factories.unit_id("DTN"),
    )
    documents.create(DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(grain,)))
    with raises_exactly(RuntimeError, message):
        downgrade(database_url, "0028")


def test_the_units_of_a_company_speak_its_language(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    """A French company gets French main labels; German ones stay for German documents."""
    documents, customer, _ = setup
    hours = LineInput(
        kind=LineKind.ITEM,
        description="Beratung",
        unit_price="80",
        unit_id=factories.unit_id("HUR"),
    )
    draft = documents.create(
        DocumentType.INVOICE, DraftInput(customer_id=customer, lines=(hours,))
    ).document.id
    downgrade(database_url, "0028")
    with engine.begin() as connection:
        connection.execute(text("UPDATE company SET default_language = 'fr'"))
    upgrade(database_url)
    with engine.connect() as connection:
        assert rows(
            connection,
            "SELECT label, labels FROM units WHERE code IN ('C62', 'DAY') ORDER BY position",
        ) == [
            ("pce", {"de": "Stk.", "en": "pcs", "it": "pz."}),
            ("jour", {"de": "Tag", "en": "day", "it": "giorno"}),
        ]
    # The German draft prints what it did.
    view = documents.get(draft)
    assert view.unit_of(view.document.content.lines[0]) == LineUnit("HUR", "Std.")


# --- 0030: the start of the fiscal year (ADR 0047) ----------------------------------------


@pytest.mark.usefixtures("setup")
def test_another_start_of_the_fiscal_year_stops_the_downgrade(
    database_url: str, engine: Engine
) -> None:
    downgrade(database_url, "0029")
    try:
        with engine.connect() as connection:
            columns = {column["name"] for column in inspect(connection).get_columns("company")}
        assert "fiscal_year_start_month" not in columns
    finally:
        upgrade(database_url)
    with SqlUnitOfWork(engine) as uow:
        company = uow.company.get()
        assert company is not None
        assert company.fiscal_year_start_month == 1
        uow.company.save(replace(company, fiscal_year_start_month=10))
        uow.commit()
    with raises_exactly(
        RuntimeError,
        "the fiscal year does not begin in January: it needs version 0.16 or later",
    ):
        downgrade(database_url, "0029")


# --- 0031: currencies and the VAT rate of foreign-currency invoices (ADR 0048) ----------------


@pytest.mark.usefixtures("setup")
def test_the_company_currency_comes_first_and_fees_apply_to_francs_and_euros(
    database_url: str, engine: Engine
) -> None:
    downgrade(database_url, "0030")
    with engine.begin() as connection:
        connection.execute(text("UPDATE company SET default_currency = 'EUR'"))
        for level, fee in ((1, "0"), (2, "5.50"), (3, "10")):
            connection.execute(
                text(
                    "INSERT INTO dunning_levels (level, days_after_due, payment_days, fee,"
                    " text_de, text_en, text_fr, text_it)"
                    " VALUES (:level, 7, 10, :fee, '', '', '', '')"
                ),
                {"level": level, "fee": fee},
            )
    upgrade(database_url)
    with engine.connect() as connection:
        assert rows(connection, "SELECT code FROM currencies ORDER BY position") == [
            ("EUR",),
            ("CHF",),
        ]
        assert rows(connection, "SELECT fees FROM dunning_levels ORDER BY level") == [
            ({},),
            ({"CHF": "5.50", "EUR": "5.50"},),
            ({"CHF": "10.00", "EUR": "10.00"},),
        ]
    # Back down: the fee of both currencies is the fee again.
    downgrade(database_url, "0030")
    try:
        with engine.connect() as connection:
            assert rows(connection, "SELECT fee FROM dunning_levels ORDER BY level") == [
                (Decimal("0.00"),),
                (Decimal("5.50"),),
                (Decimal("10.00"),),
            ]
    finally:
        upgrade(database_url)


def test_other_currencies_and_fees_stop_the_downgrade(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    documents, customer, _ = setup
    with engine.begin() as connection:
        connection.execute(
            text('UPDATE dunning_levels SET fees = \'{"CHF": "5.00", "EUR": "4.00"}\'')
        )
        connection.execute(
            text(
                "INSERT INTO dunning_levels (level, days_after_due, payment_days, fees,"
                " text_de, text_en, text_fr, text_it)"
                " VALUES (1, 7, 10, '{\"CHF\": \"5.00\", \"EUR\": \"4.00\"}', '', '', '', '')"
            )
        )
    with raises_exactly(
        RuntimeError, "dunning fees differ per currency: they need version 0.17 or later"
    ):
        downgrade(database_url, "0030")
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM dunning_levels"))
        connection.execute(text("INSERT INTO currencies (code, position) VALUES ('USD', 9)"))
    documents.create(
        DocumentType.INVOICE, DraftInput(customer_id=customer, currency=Currency("USD"))
    )
    with raises_exactly(
        RuntimeError,
        "documents use currencies other than CHF and EUR: they need version 0.17 or later",
    ):
        downgrade(database_url, "0030")


# --- 0032: the department of a company customer (#118) ----------------------------------------


@pytest.mark.usefixtures("setup")
def test_a_department_stops_the_downgrade(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    _, customer, _ = setup
    downgrade(database_url, "0031")
    try:
        with engine.connect() as connection:
            columns = {column["name"] for column in inspect(connection).get_columns("customers")}
        assert "department" not in columns
    finally:
        upgrade(database_url)
    with SqlUnitOfWork(engine) as uow:
        stored = uow.customers.get(customer)
        assert stored is not None
        assert stored.department == ""
        uow.customers.update(replace(stored, department="Finanzen"))
        uow.commit()
    with raises_exactly(
        RuntimeError, "a customer has a department: it needs version 0.18 or later"
    ):
        downgrade(database_url, "0031")


# --- 0033: delivery notes (ADR 0049) -----------------------------------------------------------


def test_delivery_notes_stop_the_downgrade(
    database_url: str, engine: Engine, setup: tuple[DocumentHandlers, UUID, FixedClock]
) -> None:
    documents, customer, _ = setup
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO number_sequences"
                " (kind, pattern, start_value, next_value, yearly_reset)"
                " VALUES ('delivery_note', 'L{NNNN}', 1, 1, false)"
            )
        )
    downgrade(database_url, "0032")
    try:
        with engine.connect() as connection:
            columns = {
                column["name"] for column in inspect(connection).get_columns("document_lines")
            }
            kinds = connection.execute(text("SELECT kind FROM number_sequences")).scalars().all()
        assert {"delivers", "ordered"}.isdisjoint(columns)
        assert "delivery_note" not in kinds
    finally:
        upgrade(database_url)
    lines = (LineInput(kind=LineKind.ITEM, description="Stuhl", quantity="2", unit_price="80"),)
    invoice = documents.issue(
        documents.create(
            DocumentType.INVOICE, DraftInput(customer_id=customer, lines=lines)
        ).document.id
    ).document
    note = documents.create_delivery_note(invoice.id).document
    stored = documents.get(note.id).document.content.lines[0]
    assert (stored.delivers, stored.ordered) == (invoice.content.lines[0].id, Decimal(2))
    with raises_exactly(RuntimeError, "delivery notes exist: they need version 0.19 or later"):
        downgrade(database_url, "0032")
