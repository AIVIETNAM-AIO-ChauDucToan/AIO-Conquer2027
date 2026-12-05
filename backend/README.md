# Structure

- `src/backend/main.py` creates the FastAPI application and registers routers with `app.include_router()`.
- `src/backend/routers/health.py` defines `GET /health` using `APIRouter`.
- `src/backend/db/` is the PostgreSQL access layer (asyncpg) for the [schema](../db/README.md).
- `tests/` holds the pytest suite.
- `pyproject.toml` configures `backend.main:app` as the FastAPI CLI entry point and declares `fastapi[standard]`, asyncpg, and the editable local [`ai`](../ai/README.md) package.

The layout follows the [FastAPI guide for multi-file apps](https://fastapi.tiangolo.com/tutorial/bigger-applications/). The health endpoint checks that the API is running. Model inference and HTTP routes for the database are not wired up yet.

# Setup

With [uv](https://docs.astral.sh/uv/) installed, run these commands from `backend/`. Keep `ai/` next to `backend/` so uv can install it from `../ai`.

```sh
uv sync
uv run fastapi dev
```

Open [the API docs](http://127.0.0.1:8000/docs) or visit [`/health`](http://127.0.0.1:8000/health) to see `{"status":"ok"}`. No database is needed for this endpoint.

# Database

Every function in `backend.db` takes an asyncpg `Connection` or `Pool` first and returns plain `dict`s.

| Function | Purpose |
| --- | --- |
| `create_pool(dsn=None)` | Connection pool; uses `DATABASE_URL` when `dsn` is omitted |
| `init_schema(db)` | Apply `db/init.sql` (safe to repeat) |
| `create_user(db, username, email, password_hash, role="customer")` | Insert a user; pass a hash, never the plain password |
| `get_user(db, user_id)`, `get_user_by_username(db, username)` | Fetch one user or `None` |
| `get_user_credentials(db, email)` | Fetch a user with `password_hash`, for login only |
| `update_password_hash(db, user_id, password_hash)` | Change a password |
| `list_users(db, limit=100, offset=0)` | Users ordered by id |
| `delete_user(db, user_id)` | Delete a user with their reviews and keywords |
| `create_review(db, user_id, content, rating=None)` | Insert a review |
| `get_review(db, review_id, include_deleted=False)` | Fetch one review or `None` |
| `list_reviews(db, user_id=None, topic=None, sentiment=None, include_deleted=False, limit=100, offset=0)` | Newest reviews first, with optional filters |
| `list_unanalyzed_reviews(db, limit=100)` | Reviews with no model output yet |
| `soft_delete_review(db, review_id)`, `restore_review(db, review_id)` | Toggle `is_deleted` |
| `save_review_analysis(db, review_id, topic, sentiment, sentiment_score, model_version, keywords=())` | Store model output and replace keywords in one transaction |
| `add_keywords(db, review_id, [(term, weight), ...])` | Insert or update keywords |
| `get_keywords(db, review_id)` | Keywords by weight, highest first |
| `sentiment_counts(db, topic=None)` | `{"positive": n, "neutral": n, "negative": n}` |
| `top_keywords(db, limit=20, sentiment=None)` | Most frequent keywords |

Statistics and default listings ignore soft-deleted reviews. Only `get_user_credentials` returns `password_hash`; every other user function leaves it out so it cannot leak into API responses. Hashing is the caller's job, for example with `pwdlib`.

```python
import asyncio

from backend import db


async def main():
    pool = await db.create_pool("postgresql://localhost/aio")
    await db.init_schema(pool)

    user = await db.create_user(pool, "alice", "alice@example.com", password_hash="<argon2 hash>")
    review = await db.create_review(pool, user["id"], "The lecturer explains clearly", rating=5)
    await db.save_review_analysis(
        pool, review["id"],
        topic="lecturer", sentiment="positive", sentiment_score=0.92,
        model_version="numpy-v1", keywords=[("lecturer", 0.41), ("clearly", 0.27)],
    )
    print(await db.sentiment_counts(pool))
    await pool.close()


asyncio.run(main())
```

## Tests

The tests need a PostgreSQL database that they can wipe: they drop and recreate the three tables and enums before every test. Without `TEST_DATABASE_URL` they are skipped. As a safety check, they refuse to run unless the test database name ends in `_test` and is not the same database as `DATABASE_URL`.

With the [Docker database](../db/README.md#setup) running and `.env` copied from `.env.example`, run from `backend/`:

```sh
uv run --env-file ../.env pytest
```

With your own PostgreSQL server instead, create a throwaway database and pass its URL:

```sh
createdb aio_conquer_test
TEST_DATABASE_URL=postgresql://localhost/aio_conquer_test uv run pytest
```

The app reads `DATABASE_URL` the same way, for example `uv run --env-file ../.env fastapi dev`.
