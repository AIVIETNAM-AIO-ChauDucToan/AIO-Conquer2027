"""Store confirmation receipts for retried review imports."""

import sqlalchemy as sa
from alembic import op

revision = "0006_review_import_receipts"
down_revision = "0005_auth_sessions"

id_type = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade():
    op.create_table(
        "review_import_receipts",
        sa.Column(
            "admin_id",
            id_type,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("idempotency_key", sa.Uuid(), primary_key=True),
        sa.Column("content_digest", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON()),
    )


def downgrade():
    op.drop_table("review_import_receipts")
