# Structure

AIO-Conquer2027 is a demo project for a model built from scratch with NumPy. The planned flow is Streamlit → FastAPI → NumPy model, with FastAPI writing logs to PostgreSQL.

| Directory | Purpose |
| --- | --- |
| [`app/`](app/README.md) | Streamlit demo and HTTP client |
| [`backend/`](backend/README.md) | FastAPI service and routes |
| [`ai/`](ai/README.md) | NumPy model package |
| [`db/`](db/README.md) | PostgreSQL schema |
| [`notebooks/`](notebooks/README.md) | Experiments and exploration |

# Setup

Install [uv](https://docs.astral.sh/uv/) and [just](https://just.systems/). From the repository root, run:

```sh
just setup
cp .env.example .env  # First setup only
just db
just migrate
just migrate-status
just api
```

Once PostgreSQL is ready, `just migrate` creates the tables and seeds the default admin and user. Open the [API docs](http://127.0.0.1:8000/docs) after starting the API. Recipes load the root `.env` automatically. Existing shell variables take precedence.

Run `just test`, `just lint`, or `just format` for backend development. Use `just db-down` to stop PostgreSQL. See the [migration instructions](backend/README.md#database-migrations) before rolling back with `just migrate-down`. Run `just` to list all commands.

# Rules

See [RULES.md](RULES.md) for commit message conventions and the review process. Changes reach `main` through a pull request approved by another contributor or a repository maintainer.

# Acknowledgements

Thanks to AIO-ChauDucToan and to all project authors, contributors, and reviewers for their work on AIO-Conquer2027.

# License

This project is licensed under the GNU Affero General Public License version 3 (AGPLv3). See [LICENSE](LICENSE) for the full text.
