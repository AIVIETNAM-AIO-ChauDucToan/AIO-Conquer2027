# Repository Guidelines

## Project Structure & Module Organization

The flow is Streamlit UI (`app/`) → FastAPI (`backend/`) → AI service (`ai/`, scikit-learn and PyTorch), with PostgreSQL storage. Each Python module has source under `src/<module>/`, a `pyproject.toml`, and a `uv.lock`. The dashboard lives in `app/src/app/streamlit_app.py`; API routes live in `backend/src/backend/routers/`. The schema is managed by Alembic in `backend/alembic/` (`db/init.sql` is a legacy reference), and `notebooks/` is for experiments.

## Build, Test, and Development Commands

Run `just setup` from the repository root to install the pinned Python runtime and locked dependencies. Use `just ui` for Streamlit at `127.0.0.1:4173` or `just api` for FastAPI at `127.0.0.1:8000`, or `just run` for the whole stack in Docker. On Windows, run these commands inside WSL.

## Coding Style & Naming Conventions

Use four-space indentation and `snake_case` for Python functions and modules; use FastAPI `APIRouter` for endpoints. Keep presentation in `app/`, service logic in `backend/`, and preprocessing and models in `ai/`. Match nearby JavaScript and CSS style. No formatter or linter is configured.

## Testing Guidelines

Tests live in each module's `tests/` directory. Run `just test` (backend, needs `TEST_DATABASE_URL`), `just test-ui`, and `uv run --locked pytest` inside `ai/` and `notebooks/`. CI runs the same suites on pull requests. Add focused tests when introducing behavior.

## Commit & Pull Request Guidelines

Follow `RULES.md`: use `type(scope): verb phrase`, such as `feat(app): add feedback filter`; omit the scope for repository-wide changes (`docs: update setup`). Recent commits include scoped and unscoped messages. Branch from `main`; open a pull request describing changes and verification. Link relevant issues, include screenshots for visual changes, and update `uv.lock` when dependencies change. Obtain another contributor's approval before merging; never push directly to `main`.

## Configuration & Secrets

Do not commit credentials, `.env` files, or virtual environments. The demo passwords in `README.md` are for local and demo use only.
