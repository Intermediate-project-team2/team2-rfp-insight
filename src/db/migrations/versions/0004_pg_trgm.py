"""비슷한 이름 찾기에 쓰는 pg_trgm 확장 (BACKLOG 5단계)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20 10:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # crud.search_documents의 word_similarity가 이 확장에 들어 있다.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
