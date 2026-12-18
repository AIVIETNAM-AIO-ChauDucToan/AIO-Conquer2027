set dotenv-load

uv := `if [ -x .tools/uv/uv ]; then echo ./.tools/uv/uv; else echo uv; fi`

# Show the available commands.
default:
    @just --list

# Install locked dependencies and enable the repository's Git hooks.
setup:
    @sh setup.sh
    @if [ -d .githooks ]; then git config --local core.hooksPath .githooks; fi

# Build and start the demo in Docker. Open http://127.0.0.1:4173 after startup.
run: _local-env
    #!/bin/sh
    set -eu
    docker compose --profile seed build
    # Train missing models and download the test split; later runs reuse both.
    docker compose run --rm --no-deps -e AI_DEFAULT_MODEL="${AI_DEFAULT_MODEL:-}" ai python -m ai.prepare_demo
    # A supplied test.csv wins over the downloaded one.
    if [ -f "${DEMO_DATASET_DIR:-./dataset/raw_split}/test.csv" ]; then
        docker compose run --rm seed
    else
        docker compose run --rm seed python -m backend.seed_demo /ai-data/seed
    fi
    exec docker compose up --attach api --attach ui

_local-env:
    #!/bin/sh
    set -eu
    if [ -e .env ]; then
        exit 0
    fi
    umask 077
    mkdir -p .tools
    temporary_env=$(mktemp .tools/local-env.XXXXXX)
    trap 'rm -f "$temporary_env"' EXIT
    db_port=${DB_PORT:-5433}
    postgres_password=$(openssl rand -hex 24)
    member_password=$(openssl rand -hex 24)
    database_url="postgresql://aio:$postgres_password@127.0.0.1:$db_port/aio"
    {
        printf 'DB_PORT=%s\n' "$db_port"
        printf 'POSTGRES_PASSWORD=%s\n' "$postgres_password"
        printf 'DATABASE_URL=%s\n' "$database_url"
        printf 'TEST_DATABASE_URL=%s_test\n' "$database_url"
        printf 'DEMO_MEMBER_PASSWORD=%s\n' "$member_password"
    } > "$temporary_env"
    if ln "$temporary_env" .env 2>/dev/null; then
        echo "Created .env with private local database and demo member passwords."
    else
        test -f .env
    fi

# Run the dashboard entry point on port 4173.
ui:
    @exec "{{uv}}" run --locked --directory app app --server.address 127.0.0.1 --server.port 4173

# Start the API at http://127.0.0.1:8000/docs.
api:
    @exec "{{uv}}" run --locked --directory backend fastapi dev

# Start local PostgreSQL via Docker Compose.
db:
    @docker compose up -d --wait db

# Stop the Docker services.
db-down:
    @docker compose down

# Apply pending Alembic database migrations.
migrate:
    @"{{uv}}" run --locked --directory backend alembic upgrade head

# Load historical feedback into the local database.
[positional-arguments]
seed dataset="": _local-env
    @just _seed "$1"

# Reload dotenv after _local-env creates it on the first run.
[positional-arguments]
_seed dataset: db migrate
    @if [ -z "${AI_SERVICE_URL:-}" ]; then docker compose up -d --wait --build ai; fi
    @"{{uv}}" run --locked --project backend python -m backend.seed_demo -- "${1:-${DEMO_DATASET_DIR:-dataset/raw_split}}"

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
