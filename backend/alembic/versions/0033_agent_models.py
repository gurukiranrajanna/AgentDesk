"""AD-159: an agent can run on its own key and model, so cheap and local models take the routine roles.

Revision ID: 0033_agent_models
Revises: 0032_llm_providers
"""
import sqlalchemy as sa

from alembic import op

revision = "0033_agent_models"
down_revision = "0032_llm_providers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.add_column(sa.Column("llm_key_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("model", sa.String(120), nullable=True))
        batch.create_foreign_key("fk_agents_llm_key_id_llm_keys", "llm_keys", ["llm_key_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.drop_constraint("fk_agents_llm_key_id_llm_keys", type_="foreignkey")
        batch.drop_column("model")
        batch.drop_column("llm_key_id")
