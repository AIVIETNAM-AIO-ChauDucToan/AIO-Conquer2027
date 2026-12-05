# Structure

`init.sql` holds the PostgreSQL schema:

| Table | Columns | Notes |
| --- | --- | --- |
| `users` | `id`, `username`, `email`, `password_hash`, `role`, `created_at` | `username` and `email` are unique; `password_hash` stores a hash, never the plain password; `role` defaults to `customer` |
| `reviews` | `id`, `user_id`, `content`, `rating`, `is_deleted`, `created_at`, `topic`, `sentiment`, `sentiment_score`, `model_version` | `user_id` → `users.id`; `rating` is 1–5 or NULL; `sentiment_score` is between -1 and 1; model columns stay NULL until the review is analysed |
| `review_keywords` | `id`, `review_id`, `term`, `weight` | `review_id` → `reviews.id`; one row per `(review_id, term)` |

Enums: `user_role` (`customer`, `admin`), `topic_label` (`lecturer`, `program`, `other`), `sentiment_label` (`positive`, `neutral`, `negative`).

Deleting a user deletes their reviews, and deleting a review deletes its keywords (`ON DELETE CASCADE`). Normal review deletion is a soft delete through `is_deleted`.

The Python functions that read and write these tables live in [`backend/src/backend/db/`](../backend/README.md#database).

`create_test_db.sql` creates the `aio_test` database when the Docker container starts for the first time.

# Setup

## Docker (recommended)

With Docker running, from the repository root:

```sh
cp .env.example .env
docker compose up -d
```

This starts PostgreSQL on `localhost:5433` (user `aio`, password `aio`) with two databases: `aio`, which already has the schema, and `aio_test`, which the backend tests wipe and rebuild. Port 5433 avoids clashing with a PostgreSQL server already using 5432. If 5433 is also taken (`port is already allocated`), set `DB_PORT` in `.env` to a free port and change the port in both URLs to match. The URLs for both are in `.env`.

The schema scripts only run when the data volume is empty. After changing `init.sql`, reset the database (this deletes its data):

```sh
docker compose down -v
docker compose up -d
```

Open a SQL shell with `docker compose exec db psql -U aio -d aio`.

## Your own PostgreSQL server

From `db/`, against a running PostgreSQL server and an existing database:

```sh
psql -v ON_ERROR_STOP=1 -h localhost -U db_user -d db_name -f init.sql
```

Replace `db_user` and `db_name` with your PostgreSQL role and database name. The script only creates objects that are missing, so running it again is safe. This folder has no `uv` project or lockfile.
