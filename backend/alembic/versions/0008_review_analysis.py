"""Move predictions and keyword provenance out of reviews."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_review_analysis"
down_revision = "0007_default_demo_passwords"

id_type = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
parameters_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
topic_values = ("lecturer", "curriculum", "facility", "others")
sentiment_values = ("positive", "neutral", "negative")


def label_type(name, values):
    return sa.Enum(*values, name=name, create_constraint=True).with_variant(
        postgresql.ENUM(*values, name=name, create_type=False), "postgresql"
    )


def _postgres():
    return op.get_context().dialect.name == "postgresql"


def _create_model_runs():
    op.create_table(
        "model_runs",
        sa.Column("id", id_type, primary_key=True),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("parameters", parameters_type),
        sa.Column("accuracy", sa.Numeric(5, 4)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("model_name", "parameters", name="model_runs_config_key"),
    )


def _create_analysis():
    op.create_table(
        "review_analysis",
        sa.Column("id", id_type, primary_key=True),
        sa.Column(
            "review_id", id_type, sa.ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("run_id", id_type, sa.ForeignKey("model_runs.id", ondelete="SET NULL")),
        sa.Column(
            "rollback_keyword_run_id", id_type, sa.ForeignKey("model_runs.id", ondelete="SET NULL")
        ),
        sa.Column("source", sa.String(6), nullable=False),
        sa.Column("sentiment", label_type("sentiment_label", sentiment_values)),
        sa.Column("sentiment_score", sa.Numeric(5, 4)),
        sa.Column("topic", label_type("topic_label", topic_values)),
        sa.Column("topic_score", sa.Numeric(5, 4)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "source IN ('ai', 'manual', 'legacy')", name="review_analysis_source_check"
        ),
        sa.CheckConstraint(
            "source <> 'manual' OR "
            "(run_id IS NULL AND sentiment_score IS NULL AND topic_score IS NULL)",
            name="review_analysis_manual_fields_check",
        ),
        sa.CheckConstraint(
            "rollback_keyword_run_id IS NULL OR source = 'manual'",
            name="review_analysis_rollback_keyword_run_check",
        ),
        sa.CheckConstraint(
            "sentiment_score BETWEEN -1 AND 1", name="review_analysis_sentiment_score_check"
        ),
        sa.CheckConstraint("topic_score BETWEEN 0 AND 1", name="review_analysis_topic_score_check"),
    )
    op.create_index(
        "review_analysis_latest_idx",
        "review_analysis",
        ["review_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )


def _create_keywords(*, run_scoped):
    columns = [
        sa.Column("id", id_type, primary_key=True),
        sa.Column(
            "review_id", id_type, sa.ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("term", sa.String(100), nullable=False),
    ]
    if run_scoped:
        columns.extend(
            [
                sa.Column(
                    "run_id",
                    id_type,
                    sa.ForeignKey("model_runs.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("tfidf_weight", sa.Numeric(8, 6), nullable=False),
                sa.UniqueConstraint(
                    "review_id", "run_id", "term", name="review_keywords_run_term_key"
                ),
            ]
        )
    else:
        columns.extend(
            [
                sa.Column("weight", sa.Numeric(8, 6), nullable=False),
                sa.UniqueConstraint("review_id", "term"),
            ]
        )
    op.create_table("review_keywords", *columns)
    op.create_index("review_keywords_term_idx", "review_keywords", ["term"])


def _restore_keyword_sequence():
    if _postgres():
        op.execute("""
            SELECT setval(pg_get_serial_sequence('review_keywords', 'id'),
                          COALESCE(MAX(id), 1), COUNT(*) > 0)
            FROM review_keywords
        """)


def _legacy_configs():
    json_object = "jsonb_build_object" if _postgres() else "json_object"
    # The AI service stored versions in the form <name>-v<number>:<variant>.
    op.execute(f"""
        CREATE TEMPORARY TABLE legacy_model_configs AS
        WITH versions AS (
            SELECT DISTINCT model_version
            FROM legacy_review_labels
            WHERE model_version IS NOT NULL AND model_version <> 'manual'
        ),
        variants AS (
            SELECT model_version,
                   CASE
                       WHEN substr(model_version, length(model_version) - 9) = ':' || 'augmented'
                           THEN 'augmented'
                       WHEN substr(model_version, length(model_version) - 8) = ':' || 'uit_vsfc'
                           THEN 'uit_vsfc'
                   END AS variant
            FROM versions
        ),
        names AS (
            SELECT model_version, variant,
                   CASE WHEN variant IS NULL THEN model_version
                        ELSE substr(model_version, 1, length(model_version) - length(variant) - 1)
                   END AS base_version
            FROM variants
        )
        SELECT model_version,
               CASE WHEN rtrim(base_version, '0123456789') LIKE '%-v'
                    THEN substr(rtrim(base_version, '0123456789'), 1,
                                length(rtrim(base_version, '0123456789')) - 2)
                    ELSE base_version
               END AS model_name,
               {json_object}('model_version', model_version, 'variant', variant) AS parameters
        FROM names
    """)


def upgrade():
    if _postgres():
        op.execute("LOCK TABLE reviews, review_keywords IN ACCESS EXCLUSIVE MODE")
    # Stage dependent rows before rebuilding SQLite's reviews table with foreign keys enabled.
    op.execute("""
        CREATE TEMPORARY TABLE legacy_review_labels AS
        SELECT id, sentiment, sentiment_score, topic, model_version FROM reviews
    """)
    op.execute("CREATE TEMPORARY TABLE legacy_keywords AS SELECT * FROM review_keywords")
    op.drop_table("review_keywords")
    legacy_reviews = None
    if not _postgres():
        legacy_reviews = sa.Table("reviews", sa.MetaData(), autoload_with=op.get_bind())
        # Every legacy review check belongs to one of the columns being removed.
        for constraint in list(legacy_reviews.constraints):
            if isinstance(constraint, sa.CheckConstraint):
                legacy_reviews.constraints.remove(constraint)
    with op.batch_alter_table("reviews", copy_from=legacy_reviews) as batch:
        for column in ("rating", "topic", "sentiment", "sentiment_score", "model_version"):
            batch.drop_column(column)

    _create_model_runs()
    _create_analysis()
    _create_keywords(run_scoped=True)
    _legacy_configs()
    op.execute("""
        INSERT INTO model_runs (model_name, parameters)
        SELECT model_name, parameters FROM legacy_model_configs
    """)
    # Keywords without a known model still need a run to retain their original weights.
    op.execute("""
        INSERT INTO model_runs (model_name)
        SELECT 'legacy'
        WHERE EXISTS (
            SELECT 1
            FROM legacy_keywords AS k
            JOIN legacy_review_labels AS legacy ON legacy.id = k.review_id
            WHERE legacy.model_version IS NULL OR legacy.model_version = 'manual'
        )
    """)
    # The original submission time remains on reviews. Analysis times begin at backfill.
    op.execute("""
        INSERT INTO review_analysis (
            review_id, run_id, rollback_keyword_run_id, source, sentiment, sentiment_score, topic
        )
        SELECT legacy.id,
               CASE
                   WHEN legacy.model_version = 'manual' THEN NULL
                   WHEN run.id IS NOT NULL THEN run.id
                   WHEN keyword_owners.review_id IS NOT NULL THEN unknown_run.id
               END,
               CASE
                   WHEN legacy.model_version = 'manual' AND keyword_owners.review_id IS NOT NULL
                       THEN unknown_run.id
               END,
               CASE
                   WHEN legacy.model_version IS NULL THEN 'legacy'
                   WHEN legacy.model_version = 'manual' THEN 'manual'
                   ELSE 'ai'
               END,
               legacy.sentiment,
               CASE WHEN legacy.model_version = 'manual' THEN NULL ELSE legacy.sentiment_score END,
               legacy.topic
        FROM legacy_review_labels AS legacy
        LEFT JOIN (SELECT DISTINCT review_id FROM legacy_keywords) AS keyword_owners
               ON keyword_owners.review_id = legacy.id
        LEFT JOIN legacy_model_configs AS config ON config.model_version = legacy.model_version
        LEFT JOIN model_runs AS run ON run.model_name = config.model_name
                                   AND run.parameters = config.parameters
        LEFT JOIN model_runs AS unknown_run ON unknown_run.model_name = 'legacy'
                                           AND unknown_run.parameters IS NULL
        WHERE legacy.sentiment IS NOT NULL OR legacy.topic IS NOT NULL
           OR legacy.sentiment_score IS NOT NULL OR legacy.model_version IS NOT NULL
           OR keyword_owners.review_id IS NOT NULL
    """)
    op.execute("""
        INSERT INTO review_keywords (id, review_id, run_id, term, tfidf_weight)
        SELECT k.id, k.review_id, COALESCE(analysis.run_id, analysis.rollback_keyword_run_id),
               k.term, k.weight
        FROM legacy_keywords AS k
        JOIN review_analysis AS analysis ON analysis.review_id = k.review_id
    """)
    _restore_keyword_sequence()
    op.execute("DROP TABLE legacy_model_configs")
    op.execute("DROP TABLE legacy_review_labels")
    op.execute("DROP TABLE legacy_keywords")


def downgrade():
    if _postgres():
        op.execute(
            "LOCK TABLE reviews, model_runs, review_analysis, review_keywords "
            "IN ACCESS EXCLUSIVE MODE"
        )
    model_version = (
        "run.parameters ->> 'model_version'"
        if _postgres()
        else "json_extract(run.parameters, '$.model_version')"
    )
    op.execute(f"""
        CREATE TEMPORARY TABLE latest_review_labels AS
        WITH ranked AS (
            SELECT a.*, row_number() OVER (
                PARTITION BY review_id ORDER BY created_at DESC, id DESC
            ) AS rank
            FROM review_analysis AS a
        )
        SELECT r.review_id, r.sentiment, r.sentiment_score, r.topic,
               COALESCE(r.run_id, r.rollback_keyword_run_id) AS keyword_run_id,
               CASE WHEN r.source = 'manual' THEN 'manual' ELSE {model_version} END AS model_version
        FROM ranked AS r
        LEFT JOIN model_runs AS run ON run.id = r.run_id
        WHERE r.rank = 1
    """)
    op.execute("""
        CREATE TEMPORARY TABLE legacy_keywords AS
        SELECT k.id, k.review_id, k.term, k.tfidf_weight AS weight
        FROM review_keywords AS k
        JOIN latest_review_labels AS latest ON latest.review_id = k.review_id
                                          AND latest.keyword_run_id = k.run_id
    """)
    op.drop_table("review_keywords")
    op.drop_table("review_analysis")
    op.drop_table("model_runs")

    with op.batch_alter_table("reviews") as batch:
        batch.add_column(sa.Column("rating", sa.SmallInteger()))
        batch.add_column(sa.Column("topic", label_type("topic_label", topic_values)))
        batch.add_column(sa.Column("sentiment", label_type("sentiment_label", sentiment_values)))
        batch.add_column(sa.Column("sentiment_score", sa.Numeric(5, 4)))
        batch.add_column(sa.Column("model_version", sa.String(50)))
        batch.create_check_constraint("reviews_rating_check", "rating BETWEEN 1 AND 5")
        batch.create_check_constraint(
            "reviews_sentiment_score_check", "sentiment_score BETWEEN -1 AND 1"
        )
    op.execute("""
        UPDATE reviews
        SET sentiment = latest.sentiment, sentiment_score = latest.sentiment_score,
            topic = latest.topic, model_version = latest.model_version
        FROM latest_review_labels AS latest
        WHERE latest.review_id = reviews.id
    """)
    _create_keywords(run_scoped=False)
    op.execute("""
        INSERT INTO review_keywords (id, review_id, term, weight)
        SELECT id, review_id, term, weight FROM legacy_keywords
    """)
    _restore_keyword_sequence()
    op.execute("DROP TABLE latest_review_labels")
    op.execute("DROP TABLE legacy_keywords")
