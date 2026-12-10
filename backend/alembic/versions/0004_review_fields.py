"""Store review modules and source IDs for the demo seed."""

import sqlalchemy as sa
from alembic import op

revision = "0004_review_fields"
down_revision = "0003_seed_default_user"


def upgrade():
    op.add_column(
        "reviews", sa.Column("module_type", sa.String(7), server_default="General", nullable=False)
    )
    op.add_column("reviews", sa.Column("seed_source_id", sa.String(64)))
    op.create_index("reviews_seed_source_id_idx", "reviews", ["seed_source_id"], unique=True)


def downgrade():
    op.drop_index("reviews_seed_source_id_idx", table_name="reviews")
    op.drop_column("reviews", "seed_source_id")
    op.drop_column("reviews", "module_type")
