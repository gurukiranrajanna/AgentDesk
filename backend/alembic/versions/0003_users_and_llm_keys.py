"""AD-68: users and llm_keys tables, plus the per-project key override.

Revision ID: 0003_users_and_llm_keys
Revises: 0002_core_tables
"""
import sqlalchemy as sa

from alembic import op

revision = "0003_users_and_llm_keys"
down_revision = "0002_core_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "llm_keys",
        sa.Column("id", sa.Integer),
        sa.Column("user_id", sa.Integer, nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("encrypted_key", sa.Text, nullable=False),
        sa.Column("last4", sa.String(4), nullable=False),
        sa.Column("is_default", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_llm_keys"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE", name="fk_llm_keys_user_id_users"),
    )
    op.create_index("ix_llm_keys_user_id", "llm_keys", ["user_id"])
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("llm_key_id", sa.Integer, nullable=True))
        batch.create_foreign_key(
            "fk_projects_llm_key_id_llm_keys", "llm_keys", ["llm_key_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint("fk_projects_llm_key_id_llm_keys", type_="foreignkey")
        batch.drop_column("llm_key_id")
    op.drop_table("llm_keys")
    op.drop_table("users")
