"""Add session branch provenance."""

import sqlalchemy as sa
from alembic import op

revision = "0035_session_branches"
down_revision = "0034_run_token_usage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sessions") as batch:
        batch.add_column(sa.Column("parent_session_id", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("branched_from_run_id", sa.String(length=120), nullable=True))
        batch.create_foreign_key(
            "fk_sessions_parent_session",
            "sessions",
            ["parent_session_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_sessions_branched_from_run",
            "runs",
            ["branched_from_run_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_sessions_parent_session_id", ["parent_session_id"])


def downgrade() -> None:
    with op.batch_alter_table("sessions") as batch:
        batch.drop_index("ix_sessions_parent_session_id")
        batch.drop_constraint("fk_sessions_branched_from_run", type_="foreignkey")
        batch.drop_constraint("fk_sessions_parent_session", type_="foreignkey")
        batch.drop_column("branched_from_run_id")
        batch.drop_column("parent_session_id")
