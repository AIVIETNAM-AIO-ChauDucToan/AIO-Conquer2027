"""Create users, reviews, and review keywords."""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None

id_type = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
role = sa.Enum("user", "admin", name="user_role", create_constraint=True)
topic = sa.Enum(
    "lecturer", "curriculum", "facility", "others", name="topic_label", create_constraint=True
)
sentiment = sa.Enum(
    "positive", "neutral", "negative", name="sentiment_label", create_constraint=True
)


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", id_type, primary_key=True),
        sa.Column("username", sa.String(50), nullable=False, unique=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", role, nullable=False, server_default="user"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_table(
        "reviews",
        sa.Column("id", id_type, primary_key=True),
        sa.Column(
            "user_id", id_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("rating", sa.SmallInteger()),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("topic", topic),
        sa.Column("sentiment", sentiment),
        sa.Column("sentiment_score", sa.Numeric(5, 4)),
        sa.Column("model_version", sa.String(50)),
        sa.CheckConstraint("rating BETWEEN 1 AND 5"),
        sa.CheckConstraint("sentiment_score BETWEEN -1 AND 1"),
    )
    op.create_index("reviews_user_id_idx", "reviews", ["user_id"])
    op.create_index("reviews_created_at_idx", "reviews", [sa.text("created_at DESC")])
    op.create_table(
        "review_keywords",
        sa.Column("id", id_type, primary_key=True),
        sa.Column(
            "review_id", id_type, sa.ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("term", sa.String(100), nullable=False),
        sa.Column("weight", sa.Numeric(8, 6), nullable=False),
        sa.UniqueConstraint("review_id", "term"),
    )
    op.create_index("review_keywords_term_idx", "review_keywords", ["term"])


def downgrade():
    op.drop_table("review_keywords")
    op.drop_table("reviews")
    op.drop_table("users")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for enum in (sentiment, topic, role):
            enum.drop(bind, checkfirst=not op.get_context().as_sql)
