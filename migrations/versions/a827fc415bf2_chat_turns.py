"""Private knowledge base conversations."""

import sqlalchemy as sa
from alembic import op

revision = "a827fc415bf2"
down_revision = "213d6709330c"


def upgrade():
    op.create_table(
        "chat_turns",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("conversation_id", sa.String(36), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column(
            "knowledge_base_id",
            sa.Integer,
            sa.ForeignKey("knowledge_bases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("result", sa.JSON, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("conversation_id", "position", name="uq_turn_position"),
    )
    op.create_index(
        "ix_turn_owner",
        "chat_turns",
        ["user_id", "knowledge_base_id", "conversation_id"],
    )


def downgrade():
    op.drop_table("chat_turns")
