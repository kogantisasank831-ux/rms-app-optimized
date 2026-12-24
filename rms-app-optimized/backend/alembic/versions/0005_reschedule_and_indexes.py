"""allow repeated reschedules + indexes for the busiest lookups

interviews had UNIQUE (application_id, round, status). That was meant to stop two *active*
interviews for one round, but it also limited each round to a single RESCHEDULED, CANCELLED or
NO_SHOW row, so moving or cancelling the same round twice failed. Only SCHEDULED is unique now.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-23
"""
from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE interviews DROP CONSTRAINT IF EXISTS uq_interview_app_round_status")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_interview_active_round "
        "ON interviews (application_id, round) WHERE status = 'SCHEDULED'"
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_app_candidate ON applications (candidate_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_candidates_created ON candidates (created_at DESC)")
    op.execute(
        r"CREATE INDEX IF NOT EXISTS idx_candidates_phone_digits "
        r"ON candidates (regexp_replace(phone, '\D', '', 'g'))"
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs (created_at DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_agent_runs_created ON ai_agent_runs (created_at DESC)")


def downgrade() -> None:
    # The old constraint is not restored: rows created since then may legitimately violate it.
    for name in (
        "idx_agent_runs_created", "idx_audit_created", "idx_candidates_phone_digits",
        "idx_candidates_created", "idx_app_candidate",
    ):
        op.execute(f"DROP INDEX IF EXISTS {name}")
