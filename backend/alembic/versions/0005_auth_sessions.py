"""Store revocable bearer sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0005_auth_sessions"
down_revision = "0004_review_fields"

id_type = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade():
    op.create_table(
        "auth_sessions",
        sa.Column("id", id_type, primary_key=True),
        sa.Column(
            "user_id", id_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("access_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("refresh_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refresh_expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("auth_sessions_user_id_idx", "auth_sessions", ["user_id"])


def downgrade():
    op.drop_table("auth_sessions")
