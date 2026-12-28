"""고객사 프로필 테이블 4개 (BACKLOG 14단계)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-27 22:15:50.249547

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("business", sa.Text(), nullable=False),
        sa.Column("company_size", sa.Text(), nullable=False),
        sa.Column("region", sa.Text(), nullable=False),
        sa.Column("is_large_group", sa.Boolean(), nullable=False),
        sa.Column("sanctioned_until", sa.Date(), nullable=True),
        sa.Column("capabilities", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("preferred_fields", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("preferred_regions", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("min_budget_krw", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint("client_id", name=op.f("pk_clients")),
        sa.UniqueConstraint("name", name=op.f("uq_clients_name")),
    )
    op.create_table(
        "client_projects",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("tags", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("amount_krw", sa.BigInteger(), nullable=False),
        sa.Column("share_pct", sa.Integer(), nullable=True),
        sa.Column("contracted_on", sa.Date(), nullable=True),
        sa.Column("completed_on", sa.Date(), nullable=True),
        sa.Column("is_subcontract", sa.Boolean(), nullable=True),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.client_id"], name=op.f("fk_client_projects_client_id_clients"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_client_projects")),
    )
    op.create_index(op.f("ix_client_projects_client_id"), "client_projects", ["client_id"], unique=False)
    op.create_table(
        "client_qualifications",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.client_id"], name=op.f("fk_client_qualifications_client_id_clients"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_client_qualifications")),
    )
    op.create_index(op.f("ix_client_qualifications_client_id"), "client_qualifications", ["client_id"], unique=False)
    op.create_table(
        "client_staff",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("grade", sa.Text(), nullable=False),
        sa.Column("joined_on", sa.Date(), nullable=True),
        sa.Column("is_regular", sa.Boolean(), nullable=True),
        sa.Column("experience", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("available_from", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.client_id"], name=op.f("fk_client_staff_client_id_clients"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_client_staff")),
    )
    op.create_index(op.f("ix_client_staff_client_id"), "client_staff", ["client_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_client_staff_client_id"), table_name="client_staff")
    op.drop_table("client_staff")
    op.drop_index(op.f("ix_client_qualifications_client_id"), table_name="client_qualifications")
    op.drop_table("client_qualifications")
    op.drop_index(op.f("ix_client_projects_client_id"), table_name="client_projects")
    op.drop_table("client_projects")
    op.drop_table("clients")
