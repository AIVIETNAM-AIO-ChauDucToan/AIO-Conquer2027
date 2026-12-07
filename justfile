set dotenv-load

uv := `if [ -x .tools/uv/uv ]; then echo ./.tools/uv/uv; else echo uv; fi`

# Use the local Compose database unless .env or the shell specifies another.
export DATABASE_URL := env("DATABASE_URL", "postgresql://aio:aio@localhost:" + env("DB_PORT", "5433") + "/aio")

# Show the available commands.
default:
    @just --list

# Install locked dependencies and enable the repository's Git hooks.
setup:
    @sh setup.sh
    @if [ -d .githooks ]; then git config --local core.hooksPath .githooks; fi

# Start the whole app with `just run`. Open http://127.0.0.1:4173 after startup.
run: db migrate && _serve

[parallel]
_serve: api ui

# Run the dashboard entry point on port 4173.
ui:
    @exec "{{uv}}" run --locked --directory app app --server.address 127.0.0.1 --server.port 4173

# Start the API at http://127.0.0.1:8000/docs.
api:
    @exec "{{uv}}" run --locked --directory backend fastapi dev

# Start local PostgreSQL via Docker Compose.
db:
    @docker compose up -d --wait db

# Stop local PostgreSQL.
db-down:
    @docker compose down

# Apply pending Alembic database migrations.
migrate:
    @"{{uv}}" run --locked --directory backend alembic upgrade head

# Show the current Alembic database revision.
migrate-status:
    @"{{uv}}" run --locked --directory backend alembic current

# Roll back one migration or downgrade to a specified revision.
[positional-arguments]
migrate-down target="-1":
    @"{{uv}}" run --locked --directory backend alembic downgrade "$1"

# Run backend tests with optional pytest arguments.
[positional-arguments]
test *args:
    @"{{uv}}" run --locked --directory backend pytest "$@"

# Run Streamlit tests with optional unittest discovery arguments.
[positional-arguments]
test-ui *args:
    @"{{uv}}" run --locked --directory app python -m unittest discover -s tests "$@"

# Check backend lint and formatting.
lint:
    @"{{uv}}" run --locked --directory backend ruff check src tests alembic
    @"{{uv}}" run --locked --directory backend ruff format --check src tests alembic

# Format backend Python files.
format:
    @"{{uv}}" run --locked --directory backend ruff format src tests alembic
