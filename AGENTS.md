# Repository Guidelines

## Project Structure & Module Organization

The intended flow is Streamlit UI (`app/`) → FastAPI (`backend/`) → NumPy model (`ai/`). Each Python module has source under `src/<module>/`, a `pyproject.toml`, and a `uv.lock`. The dashboard lives in `app/src/app/streamlit_app.py`; API routes live in `backend/src/backend/routers/`. `db/init.sql` is reserved for PostgreSQL, and `notebooks/` is for experiments.

## Build, Test, and Development Commands

Run `just setup` from the repository root to install the pinned Python runtime and locked dependencies. Use `just ui` for Streamlit at `127.0.0.1:4173` or `just api` for FastAPI at `127.0.0.1:8000`. On Windows, run these commands inside WSL.

## Coding Style & Naming Conventions

Use four-space indentation and `snake_case` for Python functions and modules; use FastAPI `APIRouter` for endpoints. Keep presentation in `app/`, service logic in `backend/`, and NumPy algorithms in `ai/`. Match nearby JavaScript and CSS style. No formatter or linter is configured.

## Testing Guidelines

There is no committed test suite, runner configuration, or coverage target. Add focused tests under the affected module's `tests/test_*.py` when introducing behavior, with test dependencies in its `pyproject.toml`. Until a runner exists, check `/health` for API changes and exercise affected Streamlit controls for UI changes.

## Commit & Pull Request Guidelines

Follow `RULES.md`: use `type(scope): verb phrase`, such as `feat(app): add feedback filter`; omit the scope for repository-wide changes (`docs: update setup`). Recent commits include scoped and unscoped messages. Branch from `main`; open a pull request describing changes and verification. Link relevant issues, include screenshots for visual changes, and update `uv.lock` when dependencies change. Obtain another contributor's approval before merging; never push directly to `main`.

## Configuration & Secrets

Do not commit credentials, `.env` files, or virtual environments. PostgreSQL logging and model inference are not yet wired into the dashboard or API.

## Agent skills

### Issue tracker

Issues and specs live as local Markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the five default triage roles as status values. See `docs/agents/triage-labels.md`.

### Domain docs

Use a single-context root glossary and `docs/adr/`. See `docs/agents/domain.md`.
