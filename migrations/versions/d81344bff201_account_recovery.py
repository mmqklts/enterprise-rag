"""Account recovery and session revocation."""

import sqlalchemy as sa
from alembic import op

revision = "d81344bff201"
down_revision = "a827fc415bf2"


def upgrade():
    op.add_column(
        "users",
        sa.Column("auth_version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("users", sa.Column("recovery_digest", sa.String(64)))
    op.add_column("users", sa.Column("recovery_until", sa.Integer()))


def downgrade():
    for name in ("recovery_until", "recovery_digest", "auth_version"):
        op.drop_column("users", name)
