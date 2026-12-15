"""AD-73: usage table, one row per model call, for the daily spend cap.

Revision ID: 0005_usage_table
Revises: 0004_run_reply_link
"""
import sqlalchemy as sa

from alembic import op

revision = "0005_usage_table"
down_revision = "0004_run_reply_link"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "usage",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("llm_key_id", sa.Integer, sa.ForeignKey("llm_keys.id", ondelete="SET NULL"), nullable=True),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("tokens_in", sa.Integer, nullable=False),
        sa.Column("tokens_out", sa.Integer, nullable=False),
        sa.Column("cost_micros", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.CheckConstraint("tokens_in >= 0 AND tokens_out >= 0", name="tokens"),
        sa.CheckConstraint("cost_micros >= 0", name="cost"),
    )
    op.create_index("ix_usage_run_id", "usage", ["run_id"])
    op.create_index("ix_usage_created_at", "usage", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_usage_created_at", table_name="usage")
    op.drop_index("ix_usage_run_id", table_name="usage")
    op.drop_table("usage")
