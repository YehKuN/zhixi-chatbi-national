"""Access policies, metric grants, MCP servers and scheduled jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0039_governance_ecosystem"
down_revision = "0038_enterprise_ecosystem"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("actor_role", sa.String(length=32), nullable=True))

    op.create_table(
        "data_access_policies",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "datasource_id",
            sa.String(length=120),
            sa.ForeignKey("data_sources.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("table_name", sa.String(length=200), nullable=True),
        sa.Column("row_filter", sa.Text(), nullable=True),
        sa.Column("mask_columns_json", sa.JSON(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('enterprise_admin', 'analyst', 'viewer')",
            name="ck_data_access_policies_role",
        ),
    )
    op.create_index(
        "ix_data_access_policies_scope",
        "data_access_policies",
        ["enterprise_id", "role"],
    )
    op.create_index(
        "ix_data_access_policies_datasource",
        "data_access_policies",
        ["datasource_id"],
    )

    op.create_table(
        "metric_grants",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "datasource_id",
            sa.String(length=120),
            sa.ForeignKey("data_sources.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("metric_name", sa.String(length=120), nullable=False),
        sa.Column("allowed", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('enterprise_admin', 'analyst', 'viewer')",
            name="ck_metric_grants_role",
        ),
    )
    op.create_index(
        "ix_metric_grants_scope",
        "metric_grants",
        ["enterprise_id", "role", "datasource_id"],
    )

    op.create_table(
        "mcp_servers",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("endpoint", sa.String(length=500), nullable=False),
        sa.Column("allowed_tools_json", sa.JSON(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("auth_env_key", sa.String(length=120), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "timeout_seconds >= 1 AND timeout_seconds <= 60",
            name="ck_mcp_servers_timeout",
        ),
    )
    op.create_index("ix_mcp_servers_enterprise", "mcp_servers", ["enterprise_id"])

    op.create_table(
        "scheduled_jobs",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "datasource_id",
            sa.String(length=120),
            sa.ForeignKey("data_sources.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("schedule_spec", sa.String(length=64), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by_user_id",
            sa.String(length=120),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('anomaly_scan', 'weekly_report')",
            name="ck_scheduled_jobs_kind",
        ),
    )
    op.create_index("ix_scheduled_jobs_enterprise", "scheduled_jobs", ["enterprise_id"])
    op.create_index("ix_scheduled_jobs_next_run", "scheduled_jobs", ["enabled", "next_run_at"])

    op.create_table(
        "schedule_runs",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "job_id",
            sa.String(length=120),
            sa.ForeignKey("scheduled_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary_json", sa.JSON(), nullable=True),
        sa.Column("markdown", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
    )
    op.create_index("ix_schedule_runs_job", "schedule_runs", ["job_id", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_schedule_runs_job", table_name="schedule_runs")
    op.drop_table("schedule_runs")

    op.drop_index("ix_scheduled_jobs_next_run", table_name="scheduled_jobs")
    op.drop_index("ix_scheduled_jobs_enterprise", table_name="scheduled_jobs")
    op.drop_table("scheduled_jobs")

    op.drop_index("ix_mcp_servers_enterprise", table_name="mcp_servers")
    op.drop_table("mcp_servers")

    op.drop_index("ix_metric_grants_scope", table_name="metric_grants")
    op.drop_table("metric_grants")

    op.drop_index("ix_data_access_policies_datasource", table_name="data_access_policies")
    op.drop_index("ix_data_access_policies_scope", table_name="data_access_policies")
    op.drop_table("data_access_policies")

    with op.batch_alter_table("runs") as batch:
        batch.drop_column("actor_role")
