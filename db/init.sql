-- Creates the database tables. Safe to run again.

BEGIN;

-- enums
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'user_role') THEN
        CREATE TYPE user_role AS ENUM ('user', 'admin');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'topic_label') THEN
        CREATE TYPE topic_label AS ENUM ('lecturer', 'curriculum', 'facility', 'others');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'sentiment_label') THEN
        CREATE TYPE sentiment_label AS ENUM ('positive', 'neutral', 'negative');
    END IF;
END
$$;

-- users
CREATE TABLE IF NOT EXISTS users (
    id             bigserial     PRIMARY KEY,
    username       varchar(50)   NOT NULL UNIQUE,
    email          varchar(255)  NOT NULL UNIQUE,
    password_hash  varchar(255)  NOT NULL,  -- hashed, never the real password
    role           user_role     NOT NULL DEFAULT 'user',
    created_at     timestamptz   NOT NULL DEFAULT now()
);

-- reviews (model columns stay empty until the model runs)
CREATE TABLE IF NOT EXISTS reviews (
    id               bigserial       PRIMARY KEY,
    user_id          bigint          NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    content          text            NOT NULL,
    rating           smallint        CHECK (rating BETWEEN 1 AND 5),
    is_deleted       boolean         NOT NULL DEFAULT false,
    created_at       timestamptz     NOT NULL DEFAULT now(),
    topic            topic_label,
    sentiment        sentiment_label,
    sentiment_score  numeric(5, 4)   CHECK (sentiment_score BETWEEN -1 AND 1),
    model_version    varchar(50)
);

CREATE INDEX IF NOT EXISTS reviews_user_id_idx    ON reviews (user_id);
CREATE INDEX IF NOT EXISTS reviews_created_at_idx ON reviews (created_at DESC);

-- review_keywords
CREATE TABLE IF NOT EXISTS review_keywords (
    id         bigserial      PRIMARY KEY,
    review_id  bigint         NOT NULL REFERENCES reviews (id) ON DELETE CASCADE,
    term       varchar(100)   NOT NULL,
    weight     numeric(8, 6)  NOT NULL,
    UNIQUE (review_id, term)
);

CREATE INDEX IF NOT EXISTS review_keywords_term_idx ON review_keywords (term);

COMMIT;
