"""AD-157: Discord accounts linked to members, link codes, /agentdesk requests, and each message's place in Discord.

Revision ID: 0031_discord_routing
Revises: 0030_discord
"""
import sqlalchemy as sa

from alembic import op

revision = "0031_discord_routing"
down_revision = "0030_discord"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discord_members",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("install_id", sa.Integer, sa.ForeignKey("discord_installs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("discord_user_id", sa.String(32), nullable=False),
        sa.Column("discord_username", sa.String(120), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("install_id", "discord_user_id", name="uq_discord_members_install_id"),
        sa.UniqueConstraint("install_id", "user_id", name="uq_discord_members_install_user"),
    )
    op.create_index("ix_discord_members_install_id", "discord_members", ["install_id"])
    op.create_index("ix_discord_members_user_id", "discord_members", ["user_id"])
    op.create_table(
        "discord_link_codes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("workspace_id", sa.Integer, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("user_id", name="uq_discord_link_codes_user_id"),
        sa.UniqueConstraint("code_hash", name="uq_discord_link_codes_code_hash"),
    )
    op.create_index("ix_discord_link_codes_workspace_id", "discord_link_codes", ["workspace_id"])
    op.create_table(
        "discord_requests",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("install_id", sa.Integer, sa.ForeignKey("discord_installs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_id", sa.String(32), nullable=False),
        sa.Column("interaction_id", sa.String(32), nullable=False),
        sa.Column("encrypted_token", sa.Text, nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("answered", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("interaction_id", name="uq_discord_requests_interaction_id"),
    )
    op.create_index("ix_discord_requests_install_id", "discord_requests", ["install_id"])
    op.create_index("ix_discord_requests_project_id", "discord_requests", ["project_id"])
    with op.batch_alter_table("messages") as batch:
        batch.add_column(sa.Column("discord_request_id", sa.Integer, nullable=True))
        batch.add_column(sa.Column("discord_message_id", sa.String(32), nullable=True))
        batch.create_foreign_key(
            "fk_messages_discord_request_id_discord_requests", "discord_requests", ["discord_request_id"], ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_messages_discord_request_id", ["discord_request_id"])


def downgrade() -> None:
    with op.batch_alter_table("messages") as batch:
        batch.drop_index("ix_messages_discord_request_id")
        batch.drop_constraint("fk_messages_discord_request_id_discord_requests", type_="foreignkey")
        batch.drop_column("discord_message_id")
        batch.drop_column("discord_request_id")
    op.drop_table("discord_requests")
    op.drop_table("discord_link_codes")
    op.drop_table("discord_members")
