# Structure

- `src/backend/main.py` creates the FastAPI application and registers routers with `app.include_router()`.
- `src/backend/health/router.py` defines `GET /health` using `APIRouter`.
- `src/backend/auth/` and `src/backend/reviews/` own their ORM entities and repository interfaces.
- `tests/` holds the pytest suite.
- `pyproject.toml` configures `backend.main:app` as the FastAPI CLI entry point and declares `fastapi[standard]`, SQLAlchemy asyncio, asyncpg, and the editable local [`ai`](../ai/README.md) package.

The layout follows the [FastAPI guide for multi-file apps](https://fastapi.tiangolo.com/tutorial/bigger-applications/). The health endpoint checks that the API is running. Model inference integrates with the standalone [`ai`](../ai/README.md) HTTP service when `AI_SERVICE_URL` is configured.

# Setup

From the repository root, complete the [team setup](../README.md#setup) and run `just api`.

Open [the API docs](http://127.0.0.1:8000/docs) or visit [`/health`](http://127.0.0.1:8000/health) to see `"status": "ok"` inside `data`. No database is needed for this endpoint.

# API contract

Request models inherit from `BaseRequest` in `src/backend/core/schemas.py`. They reject
unknown fields and preserve whitespace unless a field explicitly trims it. Response models
inherit from `BaseResponse`, which accepts object attributes and field names.

`src/backend/core/status_codes.py` groups immutable HTTP status, application code, and
default message constants under `SystemStatus`, `HealthStatus`, `AuthStatus`, and `AiStatus`.
`src/backend/core/exceptions.py` converts errors to the same public format. Clients
should branch on `code`. Clients that previously read user or health fields at the top
level must now read them from `data`. Validation details move from `detail` to `errors`.

Example request to `POST /auth/register` (fictional account):

```json
{"username":"Lan","email":"lan@example.com","password":"example-only"}
```

HTTP 201:

```json
{"code":"AUTH_201_REGISTERED","message":"Account registered successfully","data":{"id":1,"username":"Lan","email":"lan@example.com","role":"user"}}
```

HTTP 422 if the request also contains a `role` field:

```json
{"code":"SYS_422_VALIDATION_ERROR","message":"Request validation failed","errors":[{"field":"body.role","type":"extra_forbidden","message":"Extra inputs are not permitted"}]}
```

# Authentication

`auth/router.py` handles HTTP and `auth/dependencies.py` enforces access.
`auth/service.py` registers and authenticates accounts using the Argon2id helpers in
`core/security.py`. `auth/schemas.py` defines registration and public account fields.
`core/db.py` opens a transaction per request and commits before the response is sent.
Set `DATABASE_URL` and apply the migrations below before using account routes.
Protected requests use `Authorization: Bearer <access_token>`. Use HTTPS in deployment.

| Route | Access and result |
| --- | --- |
| `POST /auth/register` | Public. Send username, email and password (8–256 characters). Creates a user and returns 201. Duplicate usernames or emails return 409. |
| `POST /auth/login` | Send `email` and `password`. Returns the user, access token, refresh token, token type and access lifetime in seconds inside `data`. |
| `POST /auth/refresh` | Send `refresh_token`. Returns the same payload as login. Replace both tokens with the returned pair. |
| `POST /auth/logout` | Send `refresh_token`. Revokes both tokens for that session and returns 204. |
| `GET /auth/me` | Returns the authenticated user's ID, username, email and API role. |
| `GET /auth/user` | Regular users and admins. |
| `GET /auth/admin` | Admins only. Regular users receive 403. |

Invalid or expired bearer tokens return 401. A session expires at its original
refresh deadline. Each successful refresh replaces both tokens for that session.
PostgreSQL stores only token digests. Set `ACCESS_TOKEN_TTL_SECONDS` and
`REFRESH_TOKEN_TTL_SECONDS` to positive integers to adjust the lifetimes. They
default to 900 and 604800 seconds, respectively. The Streamlit browser cookie
expires after 604800 seconds, so a browser session lasts as long as the
refresh token.

Login failures are rate-limited per account (normalized email). Five failed
attempts within 900 seconds are allowed; the next attempt returns 429 with a
`Retry-After` header. Configure `LOGIN_RATE_LIMIT_MAX_FAILURES` and
`LOGIN_RATE_LIMIT_WINDOW_SECONDS` for a different limit. A successful login
clears that account's failures. The client IP is not used because logins reach
the API through the Streamlit server, so every user shares its address. The
current limiter is
per process, so production deployments with multiple workers should use a
shared rate-limit store or an API gateway.

The API and database share the lowercase values defined in `src/backend/core/enums.py`.
`UserRole` contains `user` and `admin`. `TopicLabel` contains `lecturer`, `curriculum`,
`facility`, and `others`. `SentimentLabel` contains `positive`, `neutral`, and `negative`.

## Feedback API

| Route | Request and result |
| --- | --- |
| `POST /reviews` | Send `review_text` and `module_type`. Returns 201 with the new review under the signed-in account. If `AI_SERVICE_URL` and an active or `AI_DEFAULT_MODEL` are configured, analyzes the review inline and fails open (logs a warning and keeps `sentiment` / `topic` as `null`) if the AI service has no loaded model or is unreachable. |
| `GET /reviews/me` | Lists the signed-in account's active reviews. |
| `DELETE /reviews/{id}` | Soft-deletes a review owned by the signed-in account and returns 204. A missing, deleted, or other account's review returns 404. |
| `GET /admin/reviews` | Lists active reviews for admins. Optional `module_type` selects one module. Omit it to list every module. |
| `GET /admin/reviews/urgent` | Lists active `negative` reviews ranked by lowest `sentiment_score` first (`NULLS LAST`), with optional `limit`, `module_type`, `topic`, `days`, and `query` filters. |
| `GET /admin/keywords/top` | Lists top-k keywords aggregated from `review_keywords` (`review_count`, `total_weight`), with optional `limit`, `sentiment`, `module_type`, `topic`, and `days` filters. |
| `PATCH /admin/reviews/{review_id}` | Manually updates `sentiment` and `topic` for one active review (`model_version` becomes `"manual"`). |
| `GET /admin/reviews/{review_id}/analysis` | Returns persisted `sentiment_score`, `model_version`, and `review_keywords` for one active review. |
| `POST /admin/reviews/analyze` | Analyzes up to `limit` (`1..500`, default `100`) unanalyzed active reviews, or an explicit `review_ids` list (including already-analyzed reviews for re-prediction), in one batch via the AI service and persists predictions and keywords. Returns `analyzed_count` and `remaining_unanalyzed`. |
| `POST /admin/reviews/{review_id}/analyze` | Analyzes or re-analyzes one active review by ID with the chosen `model_name` (or active model) and `variant`, persisting updated predictions and keywords. |
| `GET /admin/ai/models` | Lists available AI models and marks the currently active loaded model (`is_active`). |
| `GET /admin/ai/models/{model_name}` | Returns status (`unloaded` or `loaded`) and metrics for one AI model. |
| `POST /admin/ai/prewarm` | Loads `model_name` on the AI service and sets it as the active model for inference. |
| `DELETE /admin/ai/models/{model_name}` | Unloads a loaded model from memory and clears it as active if it matched. |
| `POST /admin/imports/preview` | Validates the CSV and returns `data.count`, up to 50 rows in `data.rows`, and the preview's UTC `data.default_timestamp`. |
| `POST /admin/imports/confirm` | Validates and saves the CSV in a single transaction, running fail-open AI prediction if a model is active. Returns `data.count`, `data.module_counts` across all imported rows, and `data.unanalyzed_count`. |

Set `AI_SERVICE_URL` (for example `http://ai:8001` in Docker Compose), optional
`AI_DEFAULT_MODEL`, and optional `AI_DEFAULT_VARIANT` (`augmented` or `uit_vsfc`) to
configure AI integration.

Send the original UTF-8 CSV bytes with `Content-Type: text/csv` for both import calls.
Include `user_id,review_text,module_type,timestamp` in the header. Each row needs an
existing user and nonblank review text. Valid modules are General and M01 through
M10. A blank module means General. Use ISO 8601 timestamps. The API treats CSV
timestamps without an offset as UTC and returns timestamps in UTC. A 422 identifies
missing CSV headers or invalid rows with fields such as `header.user_id` and
`row.4.timestamp`.

Rows with blank timestamps appear as `null` in the preview. Display the preview's
`data.default_timestamp` for those rows. Send that value as `Import-Default-Timestamp`
on confirmation to save it for the blank rows. Use `YYYY-MM-DDTHH:MM:SS` followed by
`Z` or a signed `HH:MM` offset. For fractional seconds, add a period and one to six
digits before the offset. Offset hours range from `00` to `23`, and minutes range
from `00` to `59`. An invalid header returns 422 before confirmation writes rows or
claims a retry key. When you omit the header, confirmation uses the save time for
blank rows.

For retry-safe confirmation, send the same UUID as `Idempotency-Key` on each attempt.
The same admin, key, CSV bytes, and default timestamp return the original result.
Equivalent offsets for the same instant count as the same timestamp. When you reuse
a key, changing the bytes or timestamp, adding the timestamp header, or removing it
returns 409. Each request without `Idempotency-Key` runs as a separate import.

## Database migrations

From the repository root, run `just db` and, once PostgreSQL is ready, `just migrate`. Check the revision with `just migrate-status`, then start FastAPI with `just api`. These commands load the root `.env` automatically.

Alembic manages the schema. Start PostgreSQL, put its `DATABASE_URL` in the root
`.env`, then run these commands from `backend/` before starting the API:

```sh
uv run --env-file ../.env alembic upgrade head
uv run --env-file ../.env alembic current
```

On a fresh database, revision 0001 creates the tables, 0002 seeds the admin, and
0003 seeds the regular user. Revision 0004 adds review modules and source IDs.
Existing reviews are assigned to General. Revision 0005 adds bearer sessions and
0006 adds review import receipts, and 0007 sets the default demo passwords.
Alembic records the current revision in
`alembic_version` and applies only pending revisions on subsequent runs. API startup
opens the database engine. Run the upgrade explicitly after pulling new migrations.

| Setting | Initial account value |
| --- | --- |
| `DEFAULT_ADMIN_USERNAME` | Defaults to `admin` |
| `DEFAULT_ADMIN_EMAIL` | Defaults to `admin@example.com` |
| Admin password | `admin1234` |
| `DEFAULT_USER_USERNAME` | Defaults to `user` |
| `DEFAULT_USER_EMAIL` | Defaults to `user@example.com` |
| User password | `user1234` |

Use distinct usernames and emails. Each seed migration preserves an existing account
when either identifier is already taken. Revision 0007 sets the two matching default
accounts to these passwords and revokes their existing API sessions. Protect offline
SQL generated by the migrations because it contains password hashes.

For a legacy database created by `db/init.sql` with no Alembic revision, back it up
and verify its schema matches 0001. Run
`uv run --env-file ../.env alembic stamp 0001_initial_schema` once, then upgrade to head.

To roll back one revision, run `just migrate-down` from the repository root or `uv run --env-file ../.env alembic downgrade -1`.
Use the original account identifiers and back up first. Downgrading 0003 or 0002 deletes
the account matching the configured email and role, even if it predates the
migration. Its reviews and keywords are deleted through foreign keys.

## Rotate existing account passwords

For a database initialized with the former defaults, back it up, stop the API, and
apply pending migrations with the original account identifiers. Rotate both
affected accounts in place. From `backend/`, run the following for each exact
stored account email. The command prompts privately, preserves the account and
its reviews, and revokes its API sessions.

```sh
uv run --locked --env-file ../.env python - account@example.com <<'PY'
import asyncio
import sys
from getpass import getpass

from sqlalchemy import delete

from backend.auth.models import AuthSession
from backend.auth.repository import SqlAlchemyUserRepository
from backend.core.db import create_engine_from_url, create_session_factory
from backend.core.security import hash_password


async def rotate(email, password):
    engine = create_engine_from_url()
    try:
        async with create_session_factory(engine).begin() as session:
            users = SqlAlchemyUserRepository(session)
            account = await users.find_by_email(email)
            if account is None:
                raise SystemExit("Account email was not found")
            await users.update_password_hash(account.id, await hash_password(password))
            await session.execute(delete(AuthSession).where(AuthSession.user_id == account.id))
    finally:
        await engine.dispose()


password = getpass("New password: ")
if not password.strip() or not 8 <= len(password) <= 256:
    raise SystemExit("Enter a nonblank password of 8–256 characters")
if password != getpass("Repeat new password: "):
    raise SystemExit("Passwords did not match")
asyncio.run(rotate(sys.argv[1], password))
print("Password rotated and API sessions revoked")
PY
```

Update any stored sign-in credentials and restart the API. See [database password rotation](../db/README.md#rotate-an-existing-database-password)
for the PostgreSQL role.

## Demo feedback seed

`just run` seeds feedback after database migrations and before starting the app.
If `dataset/raw_split` has no `test.csv`, it first downloads the UIT-VSFC test
split and uses that. Run `just seed` to run the database steps on their own, with a
CSV you supply. For manual configuration, set `DEMO_MEMBER_PASSWORD` to a private
value of 8 to 256 characters before creating demo accounts in a fresh database.

`just seed` reads from `dataset/raw_split` by default. Set `DEMO_DATASET_DIR` in
`.env` to use another directory. To override either location for one run, pass the
directory as an argument.

```sh
just seed /absolute/path/to/dataset/raw_split
```

For a separate PostgreSQL demo database, set its `DATABASE_URL` and account
passwords in the environment. From `backend/`, run these commands.

```sh
uv run --locked alembic upgrade head
uv run --locked python -m backend.seed_demo /absolute/path/to/dataset/raw_split
```

The seed reads `test.csv` from that directory, with the columns `id`, `source`,
`origin`, `text_raw`, `sentiment`, `topic`, `sentiment_label` and `topic_label`.
It assigns the 3,166 historical reviews to the configured default user. Keep the
same `DEFAULT_USER_EMAIL` and `DEFAULT_USER_USERNAME` for migration and seed.
The seed also creates five users with `DEMO_MEMBER_PASSWORD`.

| Name | Demo email |
| --- | --- |
| Qui Huynh | `qui.huynh@example.com` |
| Bao Ho | `bao.ho@example.com` |
| Long Truong | `long.truong@example.com` |
| Long Ho | `long.ho@example.com` |
| Toan Chau | `toan.chau@example.com` |

Once the accounts exist, reruns can omit `DEMO_MEMBER_PASSWORD`. Existing
accounts retain their passwords. Seed source IDs preserve review identities and
dates on repeat runs.

# Database

The request path is **router → service → repository → database**. For example, the registration
route receives a `UserRepository` and passes it to `register_user`. The service hashes
the password and calls `UserRepository.save(user)`. FastAPI supplies a
`SqlAlchemyUserRepository` in production. Unit tests pass an in-memory repository
directly to the same functions.

| Responsibility | Where it lives |
| --- | --- |
| Engine, sessions and transaction boundaries | `core/db.py` |
| Common CRUD interface and SQLAlchemy implementation | `core/repository.py` |
| Stored entities (including internal password hash) | `auth/models.py`, `reviews/models.py` |
| Email lookup and password updates | `auth/repository.py` |
| Review filtering, analysis and keyword statistics | `reviews/repository.py` |
| Public request and response DTOs | `auth/schemas.py`, `core/schemas.py` |

Repository writes flush within the caller’s transaction. A uniqueness conflict rolls back to
a savepoint. Saving review analysis replaces its keywords atomically. User routes explicitly
map stored entities to `UserPublic`.

`DATABASE_URL` selects the engine. Existing `postgres://` and `postgresql://` URLs select
asyncpg. Explicit async dialects such as `sqlite+aiosqlite:///:memory:` pass through.
Alembic manages schema revisions. Repository tests build PostgreSQL and SQLite tables at head.
A MySQL deployment would need an async driver, schema and data migrations, and integration
verification, including case-sensitive email uniqueness and lookup. MySQL has not been tested.

## Tests

Run `just test` from the repository root. Extra arguments go to pytest, for example `just test -q`.

Auth service unit tests, ASGI contract tests and SQLite repository tests run without PostgreSQL. Database integration tests need a PostgreSQL database that they can wipe: they drop and recreate the application tables and enums before every test. Without `TEST_DATABASE_URL` they are skipped. As a safety check, they refuse to run unless the test database name ends in `_test` and is not the same database as `DATABASE_URL`.

With the [Docker database](../db/README.md#setup) running and a private `TEST_DATABASE_URL` set in `.env`, run from `backend/`:

```sh
uv run --env-file ../.env pytest
```

With your own PostgreSQL server instead, create a throwaway database and pass its URL:

```sh
createdb aio_conquer_test
TEST_DATABASE_URL=postgresql://localhost/aio_conquer_test uv run pytest
```

The app reads `DATABASE_URL` the same way, for example `uv run --env-file ../.env fastapi dev`.

## Linting & formatting

From the repository root, `just lint` checks lint and formatting. Use `just format` to apply formatting.

From the repository root, run `git config core.hooksPath .githooks` once per clone.
Git then checks staged backend Python files before each commit. Run both hooks on
all tracked files with `uv run --project backend pre-commit run --all-files`.

From `backend/`, run `uv run ruff check src tests alembic` for lint and
`uv run ruff format --check src tests alembic` to check formatting. To apply
formatting, run `uv run ruff format src tests alembic` and stage the changes.
