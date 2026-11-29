"""The month in which the company's fiscal year begins (ADR 0047).

Every company starts in January, so every number and every yearly reset stays as before.
The years stored with the number sequences are calendar years, which are the fiscal years
of a start in January: they need no change.

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-29 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECK = "ck_company_fiscal_year_start_month"


def upgrade() -> None:
    op.add_column(
        "company",
        sa.Column("fiscal_year_start_month", sa.SmallInteger(), server_default="1", nullable=False),
    )
    op.create_check_constraint(op.f(CHECK), "company", "fiscal_year_start_month BETWEEN 1 AND 12")


def downgrade() -> None:
    """Drop the column; years of another start would count as calendar years, so it stops."""
    moved = op.get_bind().execute(
        sa.text("SELECT count(*) FROM company WHERE fiscal_year_start_month <> 1")
    )
    if moved.scalar_one():
        msg = "the fiscal year does not begin in January: it needs version 0.16 or later"
        raise RuntimeError(msg)
    op.drop_constraint(op.f(CHECK), "company", type_="check")
    op.drop_column("company", "fiscal_year_start_month")
