"""AD-158: each LLM key keeps the model it runs and, for Ollama, the server address.

Revision ID: 0032_llm_providers
Revises: 0031_discord_routing
"""
import sqlalchemy as sa

from alembic import op

revision = "0032_llm_providers"
down_revision = "0031_discord_routing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("llm_keys") as batch:
        batch.add_column(sa.Column("model", sa.String(120), nullable=True))
        batch.add_column(sa.Column("base_url", sa.String(300), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("llm_keys") as batch:
        batch.drop_column("base_url")
        batch.drop_column("model")
