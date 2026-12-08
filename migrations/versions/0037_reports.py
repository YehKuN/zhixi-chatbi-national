"""Create reports for the report workbench and share links."""

import sqlalchemy as sa
from alembic import op

revision = "0037_reports"
down_revision = "0036_run_context_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reports",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "session_id",
            sa.String(length=120),
            sa.ForeignKey("sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "run_id",
            sa.String(length=120),
            sa.ForeignKey("runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "datasource_id",
            sa.String(length=120),
            sa.ForeignKey("data_sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("content_md", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=True),
        sa.Column("share_token", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("share_token", name="uq_reports_share_token"),
    )
    op.create_index(
        "ix_reports_enterprise_created",
        "reports",
        ["enterprise_id", "created_at"],
    )
    op.create_index("ix_reports_session", "reports", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_reports_session", table_name="reports")
    op.drop_index("ix_reports_enterprise_created", table_name="reports")
    op.drop_table("reports")
