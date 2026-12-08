# Structure

Alembic manages the PostgreSQL schema. `init.sql` remains as a legacy SQL reference.

| Table | Columns | Notes |
| --- | --- | --- |
| `users` | `id`, `username`, `email`, `password_hash`, `role`, `created_at` | `username` and `email` are unique; `password_hash` stores a hash, never the plain password; `role` defaults to `user` |
| `auth_sessions` | `id`, `user_id`, `access_digest`, `refresh_digest`, `access_expires_at`, `refresh_expires_at` | `user_id` → `users.id`; token digests are unique |
| `reviews` | `id`, `user_id`, `content`, `module_type`, `seed_source_id`, `rating`, `is_deleted`, `created_at`, `topic`, `sentiment`, `sentiment_score`, `model_version` | `user_id` → `users.id`; `module_type` defaults to General; seeded rows have a unique source ID; `rating` is 1–5 or NULL; `sentiment_score` is between -1 and 1 |
| `review_keywords` | `id`, `review_id`, `term`, `weight` | `review_id` → `reviews.id`; one row per `(review_id, term)` |
| `review_import_receipts` | `admin_id`, `idempotency_key`, `content_digest`, `result` | `admin_id` → `users.id`; one receipt per admin and confirmation UUID. The receipt and its reviews commit together. |

[Shared backend enums](../backend/src/backend/core/enums.py) (`UserRole`, `TopicLabel`, and `SentimentLabel`) correspond to `user_role` (`user`, `admin`), `topic_label` (`lecturer`, `curriculum`, `facility`, `others`), `sentiment_label` (`positive`, `neutral`, `negative`).

Deleting a user deletes their reviews, and deleting a review deletes its keywords (`ON DELETE CASCADE`). Normal review deletion is a soft delete through `is_deleted`.

The auth and reviews features own the [repositories that read and write these tables](../backend/README.md#database).

`create_test_db.sql` creates the `aio_test` database when the Docker container starts for the first time.

# Setup

## Docker (recommended)

With Docker running, from the repository root:

```sh
cp .env.example .env  # First setup only
```

Fill in the ignored `.env` with a private `POSTGRES_PASSWORD` and the matching
`DATABASE_URL`. Build the URL in the format shown in `.env.example`, with the
password percent-encoded if it contains URL special characters. Set an optional
`TEST_DATABASE_URL` for the disposable test database. Supply different private
account passwords in `DEFAULT_ADMIN_PASSWORD` and `DEFAULT_USER_PASSWORD` for
the initial migration.

```sh
just db
just migrate
```

On first startup, Docker creates empty databases `aio` and `aio_test` and publishes
PostgreSQL at `127.0.0.1:5433`. The migration creates the application tables and
seeds the default accounts.
The [migration guide](../backend/README.md#database-migrations) lists the account
settings and the procedure for an existing database. Tests rebuild `aio_test`
separately.

If port 5433 is taken, set `DB_PORT` in `.env` and change the port in both database
URLs to match. From the repository root, open a SQL shell with
`docker compose exec db psql -U aio -d aio`.

## Rotate an existing database password

For a Compose volume initialized with the former password, back up the database
and stop clients that use the role. Put a new private `POSTGRES_PASSWORD` in `.env`,
then open `docker compose exec db psql -U aio -d postgres` and run `\password aio`.
Enter the new password at the prompts. This updates the existing role in PostgreSQL.

Update `DATABASE_URL`, `TEST_DATABASE_URL` if used, and any other client secret
stores with the new password. Run `docker compose up -d --force-recreate db` to
apply the loopback port binding while retaining the named data volume. Verify
the new connection before restarting clients. For other deployments, use the
database administrator's equivalent password change and update the client secret
stores together.

## Your own PostgreSQL server

Create the application database, set its `DATABASE_URL` in the root `.env`, and
run the same Alembic upgrade from `backend/`. For integration tests, also create
a disposable database ending in `_test` and set `TEST_DATABASE_URL` to its URL.
