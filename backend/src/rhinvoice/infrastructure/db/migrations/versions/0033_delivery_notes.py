"""Delivery notes (ADR 0049).

A delivery note is a document of its own type, made of an invoice or a quote. Its positions
name the position of the source they deliver and its quantity there. Documents have no
check on their type and number sequences are created when first used, so only the lines
change. Existing lines deliver nothing. Print layouts get the switch for the line to sign
for the goods, on by default.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-29 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECK = "delivers_with_ordered"


def upgrade() -> None:
    op.add_column("document_lines", sa.Column("delivers", sa.Uuid(), nullable=True))
    op.add_column("document_lines", sa.Column("ordered", sa.Numeric(14, 4), nullable=True))
    op.create_check_constraint(
        op.f(f"ck_document_lines_{CHECK}"),
        "document_lines",
        "(delivers IS NULL) = (ordered IS NULL)",
    )
    op.add_column(
        "print_layouts",
        sa.Column("delivery_signature", sa.Boolean(), server_default="true", nullable=False),
    )


def downgrade() -> None:
    """Drop the columns; an older version knows no delivery notes, so it stops while one exists."""
    notes = op.get_bind().execute(
        sa.text("SELECT count(*) FROM documents WHERE type = 'delivery_note'")
    )
    if notes.scalar_one():
        msg = "delivery notes exist: they need version 0.19 or later"
        raise RuntimeError(msg)
    # An older version reads every sequence and mail template as one of its own kinds.
    op.execute("DELETE FROM number_sequences WHERE kind = 'delivery_note'")
    op.execute("DELETE FROM mail_templates WHERE kind = 'delivery_note'")
    op.drop_column("print_layouts", "delivery_signature")
    op.drop_constraint(op.f(f"ck_document_lines_{CHECK}"), "document_lines", type_="check")
    op.drop_column("document_lines", "ordered")
    op.drop_column("document_lines", "delivers")
