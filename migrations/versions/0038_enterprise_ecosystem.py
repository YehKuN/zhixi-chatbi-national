"""Enterprise roles, monthly quotas and API keys."""

import sqlalchemy as sa
from alembic import op

revision = "0038_enterprise_ecosystem"
down_revision = "0037_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'analyst' WHERE role = 'employee'")

    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("ck_users_role", type_="check")
        batch.create_check_constraint(
            "ck_users_role",
            "role IN ('enterprise_admin', 'analyst', 'viewer')",
        )

    with op.batch_alter_table("enterprises") as batch:
        batch.add_column(sa.Column("monthly_run_quota", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("monthly_token_quota", sa.Integer(), nullable=True))

    op.create_table(
        "api_keys",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column(
            "enterprise_id",
            sa.String(length=120),
            sa.ForeignKey("enterprises.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("prefix", sa.String(length=16), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("scopes_json", sa.JSON(), nullable=False),
        sa.Column(
            "created_by_user_id",
            sa.String(length=120),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("key_hash", name="uq_api_keys_key_hash"),
    )
    op.create_index("ix_api_keys_enterprise", "api_keys", ["enterprise_id"])
    op.create_index("ix_api_keys_prefix", "api_keys", ["prefix"])


def downgrade() -> None:
    op.drop_index("ix_api_keys_prefix", table_name="api_keys")
    op.drop_index("ix_api_keys_enterprise", table_name="api_keys")
    op.drop_table("api_keys")

    with op.batch_alter_table("enterprises") as batch:
        batch.drop_column("monthly_token_quota")
        batch.drop_column("monthly_run_quota")

    op.execute("UPDATE users SET role = 'employee' WHERE role IN ('analyst', 'viewer')")

    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("ck_users_role", type_="check")
        batch.create_check_constraint(
            "ck_users_role",
            "role IN ('enterprise_admin', 'employee')",
        )
