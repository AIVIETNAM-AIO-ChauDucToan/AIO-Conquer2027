# Structure

Alembic manages the PostgreSQL schema. `init.sql` remains as a legacy SQL reference.

| Table | Columns | Notes |
| --- | --- | --- |
| `users` | `id`, `username`, `email`, `password_hash`, `role`, `created_at` | `username` and `email` are unique; `password_hash` stores a hash, never the plain password; `role` defaults to `user` |
| `auth_sessions` | `id`, `user_id`, `access_digest`, `refresh_digest`, `access_expires_at`, `refresh_expires_at` | `user_id` → `users.id`; token digests are unique |
| `reviews` | `id`, `user_id`, `content`, `module_type`, `seed_source_id`, `rating`, `is_deleted`, `created_at`, `topic`, `sentiment`, `sentiment_score`, `model_version` | `user_id` → `users.id`; `module_type` defaults to General; seeded rows have a unique source ID; `rating` is 1–5 or NULL; `sentiment_score` is between -1 and 1 |
| `review_keywords` | `id`, `review_id`, `term`, `weight` | `review_id` → `reviews.id`; one row per `(review_id, term)` |

[Shared backend enums](../backend/src/backend/core/enums.py) (`UserRole`, `TopicLabel`, and `SentimentLabel`) correspond to `user_role` (`user`, `admin`), `topic_label` (`lecturer`, `curriculum`, `facility`, `others`), `sentiment_label` (`positive`, `neutral`, `negative`).

Deleting a user deletes their reviews, and deleting a review deletes its keywords (`ON DELETE CASCADE`). Normal review deletion is a soft delete through `is_deleted`.

The auth and reviews features own the [repositories that read and write these tables](../backend/README.md#database).

`create_test_db.sql` creates the `aio_test` database when the Docker container starts for the first time.

# Setup

## Docker (recommended)

With Docker running, from the repository root:

```sh
cp .env.example .env
docker compose up -d
```

On first startup, Docker creates empty application and test databases (`aio` and
`aio_test`) on `localhost:5433`. After PostgreSQL is ready, create the application
tables and both default accounts:

```sh
cd backend
uv run --env-file ../.env alembic upgrade head
```

Set private seed passwords before running migrations outside local development.
The [migration guide](../backend/README.md#database-migrations) lists the account
settings and the procedure for an existing database. Tests rebuild `aio_test`
separately.

If port 5433 is taken, set `DB_PORT` in `.env` and change the port in both database
URLs to match. From the repository root, open a SQL shell with
`docker compose exec db psql -U aio -d aio`.

## Your own PostgreSQL server

Create the application database, set its `DATABASE_URL` in the root `.env`, and
run the same Alembic upgrade from `backend/`. For integration tests, also create
a disposable database ending in `_test` and set `TEST_DATABASE_URL` to its URL.
