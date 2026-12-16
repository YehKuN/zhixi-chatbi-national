"""User favorites, alert monitors and enterprise webhooks."""

import sqlalchemy as sa
from alembic import op

revision = "0040_favorites_monitor"
down_revision = "0039_governance_ecosystem"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_favorites",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=120),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_type", sa.String(length=20), nullable=False),
        sa.Column("target_key", sa.String(length=400), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("subtitle", sa.String(length=300), nullable=True),
        sa.Column("meta_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id", "target_type", "target_key", name="uq_user_favorites_target"
        ),
        sa.CheckConstraint(
            "target_type IN ('alert', 'report', 'session')",
            name="ck_user_favorites_type",
        ),
    )
    op.create_index(
        "ix_user_favorites_scope", "user_favorites", ["enterprise_id", "user_id"]
    )

    op.create_table(
        "monitors",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=120),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "datasource_id",
            sa.String(length=120),
            sa.ForeignKey("data_sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alert_code", sa.String(length=40), nullable=False),
        sa.Column("alert_subject", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("threshold_pct", sa.Float(), nullable=False, server_default=sa.text("10")),
        sa.Column("schedule_spec", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("last_status", sa.String(length=20), nullable=True),
        sa.Column("last_value", sa.Float(), nullable=True),
        sa.Column("last_detail", sa.Text(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id",
            "datasource_id",
            "alert_code",
            "alert_subject",
            name="uq_monitors_target",
        ),
        sa.CheckConstraint("state IN ('active', 'paused')", name="ck_monitors_state"),
        sa.CheckConstraint(
            "last_status IS NULL OR last_status IN ('ok', 'changed', 'resolved', 'failed')",
            name="ck_monitors_last_status",
        ),
    )
    op.create_index("ix_monitors_scope", "monitors", ["enterprise_id", "user_id"])
    op.create_index("ix_monitors_state", "monitors", ["state", "last_checked_at"])

    op.create_table(
        "monitor_runs",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "monitor_id",
            sa.String(length=120),
            sa.ForeignKey("monitors.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_monitor_runs_monitor", "monitor_runs", ["monitor_id", "created_at"])

    op.create_table(
        "webhook_endpoints",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("url_ciphertext", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("last_status", sa.String(length=20), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_webhook_endpoints_enterprise", "webhook_endpoints", ["enterprise_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_webhook_endpoints_enterprise", table_name="webhook_endpoints")
    op.drop_table("webhook_endpoints")

    op.drop_index("ix_monitor_runs_monitor", table_name="monitor_runs")
    op.drop_table("monitor_runs")

    op.drop_index("ix_monitors_state", table_name="monitors")
    op.drop_index("ix_monitors_scope", table_name="monitors")
    op.drop_table("monitors")

    op.drop_index("ix_user_favorites_scope", table_name="user_favorites")
    op.drop_table("user_favorites")
