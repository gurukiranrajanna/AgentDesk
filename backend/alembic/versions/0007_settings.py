"""AD-94: owner settings (daily spend cap and time zone).

Revision ID: 0007_settings
Revises: 0006_run_usage_cost
"""
import sqlalchemy as sa

from alembic import op

revision = "0007_settings"
down_revision = "0006_run_usage_cost"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "settings",
        sa.Column("key", sa.String(60), primary_key=True),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("settings")
