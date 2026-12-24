"""let staff choose which job description version candidates see

Every existing version starts private: they were written before candidates could read them.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-24
"""
from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE rrf_jd_versions ADD COLUMN IF NOT EXISTS is_public BOOLEAN NOT NULL DEFAULT false")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_jd_public ON rrf_jd_versions (rrf_id) WHERE is_public")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_jd_public")
    op.execute("ALTER TABLE rrf_jd_versions DROP COLUMN IF EXISTS is_public")
