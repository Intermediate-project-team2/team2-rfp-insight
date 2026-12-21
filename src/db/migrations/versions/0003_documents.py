"""documents 테이블 (BACKLOG 4단계)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-19 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("doc_id", sa.Text(), nullable=False),
        sa.Column("duplicate_of", sa.Text(), nullable=True),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("agency", sa.Text(), nullable=False),
        sa.Column("project_name", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("domain", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("tech_tags", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("keywords", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("budget_krw", sa.BigInteger(), nullable=True),
        sa.Column("budget_type", sa.Text(), nullable=True),
        sa.Column("vat_included", sa.Boolean(), nullable=True),
        sa.Column("budget_page", sa.Integer(), nullable=True),
        sa.Column("budget_quote", sa.Text(), nullable=True),
        sa.Column("duration_days", sa.Integer(), nullable=True),
        sa.Column("duration_basis", sa.Text(), nullable=True),
        sa.Column("duration_text", sa.Text(), nullable=True),
        sa.Column("duration_page", sa.Integer(), nullable=True),
        sa.Column("bid_deadline_date", sa.Date(), nullable=True),
        sa.Column("bid_deadline_time", sa.Time(), nullable=True),
        sa.Column("bid_deadline_raw", sa.Text(), nullable=True),
        sa.Column("deadline_page", sa.Integer(), nullable=True),
        sa.Column("deadline_quote", sa.Text(), nullable=True),
        sa.Column("deadline_source", sa.Text(), nullable=True),
        sa.Column("notice_no", sa.Text(), nullable=True),
        sa.Column("notice_date", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["duplicate_of"], ["documents.doc_id"], name=op.f("fk_documents_duplicate_of_documents")
        ),
        sa.PrimaryKeyConstraint("doc_id", name=op.f("pk_documents")),
        sa.UniqueConstraint("file_name", name=op.f("uq_documents_file_name")),
    )


def downgrade() -> None:
    op.drop_table("documents")
