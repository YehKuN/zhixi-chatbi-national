"""Persist user-selected evidence for evidence-first follow-ups."""

import sqlalchemy as sa
from alembic import op

revision = "0036_run_context_evidence"
down_revision = "0035_session_branches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("context_evidence_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_column("context_evidence_json")
