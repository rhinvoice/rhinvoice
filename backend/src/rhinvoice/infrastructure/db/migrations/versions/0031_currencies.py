"""The currencies an installation offers, and the VAT rate of foreign-currency invoices (ADR 0048).

Every installation offers CHF and EUR as before, the company's currency first. The company,
bank accounts, customers, article prices, documents and reminders refer to one of them, so
a currency in use cannot be deleted. Documents keep the rate that converts their VAT to the
currency of the VAT return; issuing freezes it like the rest of the content. Dunning fees
are set per currency: a fee of before applies to CHF and EUR as it did.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-04 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Every column that names a currency; all of them held CHF or EUR before.
REFERENCES = (
    ("company", "default_currency"),
    ("bank_accounts", "currency"),
    ("customers", "default_currency"),
    ("article_prices", "currency"),
    ("documents", "currency"),
    ("reminders", "currency"),
)


def _protect_document(frozen_columns: str) -> str:
    """Build the document trigger function; ``frozen_columns`` are fixed once issued (0017)."""
    old = ", ".join(f"OLD.{column}" for column in frozen_columns.split())
    new = ", ".join(f"NEW.{column}" for column in frozen_columns.split())
    return f"""
CREATE OR REPLACE FUNCTION rhinvoice_protect_document() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'draft' THEN
        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'issued documents cannot be deleted'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF ({old}) IS DISTINCT FROM ({new})
       OR NEW.status = 'draft'
       OR (OLD.pdf_sha256 IS NOT NULL AND NEW.pdf_sha256 IS DISTINCT FROM OLD.pdf_sha256)
    THEN
        RAISE EXCEPTION 'issued documents are immutable'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
"""


FROZEN_0025 = """
    type number customer_id currency language price_mode treatment discount_kind discount_value
    issue_date due_date service_from service_to subject reference intro_text closing_text
    issued_at snapshot issued_totals treatment_overridden created_at source_id payment_text
    goods_treatment origin fields
"""
FROZEN = FROZEN_0025 + " vat_conversion"


def _foreign_key(table: str, column: str) -> str:
    return f"fk_{table}_{column}_currencies"


def upgrade() -> None:
    op.create_table(
        "currencies",
        sa.Column("code", sa.String(3), nullable=False),
        sa.Column("hidden", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_currencies")),
    )
    # The company's currency first, as the selects showed it before.
    op.execute(
        "INSERT INTO currencies (code, position) "
        "SELECT code, CASE WHEN code = (SELECT default_currency FROM company LIMIT 1) "
        "THEN 0 ELSE ordinality END "
        "FROM unnest(ARRAY['CHF', 'EUR']) WITH ORDINALITY AS listed(code, ordinality)"
    )
    op.add_column("documents", sa.Column("vat_conversion", postgresql.JSONB(), nullable=True))
    op.add_column(
        "dunning_levels",
        sa.Column(
            "fees", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
    )
    op.execute(
        "UPDATE dunning_levels SET fees = jsonb_build_object('CHF', fee::text, 'EUR', fee::text) "
        "WHERE fee > 0"
    )
    op.drop_column("dunning_levels", "fee")
    op.execute(_protect_document(FROZEN))
    for table, column in REFERENCES:
        op.create_foreign_key(
            op.f(_foreign_key(table, column)),
            table,
            "currencies",
            [column],
            ["code"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    """Drop the list and the rates.

    Anything in a currency other than CHF or EUR stops the downgrade; documents in CHF or EUR
    never had a rate.
    """
    bind = op.get_bind()
    for table, column in REFERENCES:
        other = bind.execute(
            sa.text(f"SELECT count(*) FROM {table} WHERE {column} NOT IN ('CHF', 'EUR')")  # noqa: S608 - fixed names
        )
        if other.scalar_one():
            msg = f"{table} use currencies other than CHF and EUR: they need version 0.17 or later"
            raise RuntimeError(msg)
    fees = bind.execute(
        sa.text(
            "SELECT count(*) FROM dunning_levels WHERE fees - 'CHF' - 'EUR' <> '{}'::jsonb "
            "OR coalesce(fees ->> 'CHF', '0')::numeric <> coalesce(fees ->> 'EUR', '0')::numeric"
        )
    )
    if fees.scalar_one():
        msg = "dunning fees differ per currency: they need version 0.17 or later"
        raise RuntimeError(msg)
    op.add_column(
        "dunning_levels",
        sa.Column("fee", sa.Numeric(10, 2), server_default="0", nullable=False),
    )
    op.execute("UPDATE dunning_levels SET fee = coalesce((fees ->> 'CHF')::numeric, 0)")
    op.alter_column("dunning_levels", "fee", server_default=None)
    op.drop_column("dunning_levels", "fees")
    op.execute(_protect_document(FROZEN_0025))
    op.drop_column("documents", "vat_conversion")
    for table, column in REFERENCES:
        op.drop_constraint(op.f(_foreign_key(table, column)), table, type_="foreignkey")
    op.drop_table("currencies")
